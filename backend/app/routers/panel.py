"""Panel de cada complejo: /panel/{slug}/... Todo corre con la sesión del negocio (RLS)
y filtra por negocio_id. La configuración es solo para el dueño (y el superadmin)."""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, UploadFile, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from starlette.concurrency import run_in_threadpool

from app.db import sesion_de_negocio
from app.dependencias import PanelActual, PanelDeConfiguracion, requiere
from app.models import (
    Adicional,
    Cumpleanos,
    Deporte,
    Foto,
    Horario,
    Negocio,
    Recurso,
    Reserva,
    ReservaAdicional,
    Usuario,
)
from app.models.horario import vigente_en
from app.permisos import CATALOGO, ETIQUETAS, POR_DEFECTO, TODOS
from app.schemas import panel as esquemas
from app.services import actividad, email
from app.services.archivos import ArchivoInvalido, borrar_imagen, guardar_imagen
from app.services.auth import Usuario as UsuarioAuth
from app.services.auth import link_de_invitacion
from app.services.combinadas import CombinacionInvalida, cambiar_partes, partes_por_cancha
from app.services.disponibilidad import hoy_en_el_negocio, zona_del_negocio
from app.services.horarios import FranjaNueva, HorariosInvalidos, validar_franjas
from app.services.metricas import metricas_del_mes

router = APIRouter(prefix="/panel/{slug}", tags=["panel"])


def _no_encontrado(que: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, f"No encontramos {que}.")


def _configuracion(negocio: Negocio) -> esquemas.Configuracion:
    return esquemas.Configuracion.model_validate(negocio, from_attributes=True)


@router.get("")
def ver_panel(panel: PanelActual) -> esquemas.PanelResumen:
    n = panel.negocio
    return esquemas.PanelResumen(
        slug=n.slug,
        nombre=n.nombre,
        color_primario=n.color_primario,
        color_secundario=n.color_secundario,
        logo_url=n.logo_url,
        rol=panel.usuario.rol,
        plan_pro=n.plan == PLAN_PRO,
        permisos=sorted(panel.permisos),
    )


# --- Resultados del mes (Plan Pro) ---

PLAN_PRO = "pro"


@router.get("/resultados")
def ver_resultados(panel: requiere("estadisticas"), mes: str | None = None) -> esquemas.Resultados:
    """Métricas de un mes ("2026-10"; sin mes, el actual). Solo con el Plan Pro."""
    negocio = panel.negocio
    if negocio.plan != PLAN_PRO:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Los resultados son parte del Plan Pro. Pedíselo a HayCanchas.",
        )
    hoy = hoy_en_el_negocio(negocio)
    try:
        anio, numero = (int(x) for x in mes.split("-")) if mes else (hoy.year, hoy.month)
        if not 1 <= numero <= 12 or not 2020 <= anio <= hoy.year + 1:
            raise ValueError
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Mes inválido.") from error
    with sesion_de_negocio(panel.negocio_id) as s:
        m = metricas_del_mes(s, negocio, anio, numero)
    return esquemas.Resultados(
        mes=m.mes,
        actual=esquemas.NumerosDelMes(**vars(m.actual)),
        anterior=esquemas.NumerosDelMes(**vars(m.anterior)),
        ocupacion_por_dia=m.ocupacion_por_dia,
        horarios_top=[esquemas.HorarioPedido(hora=h, reservas=n) for h, n in m.horarios_top],
    )


# --- Configuración del complejo ---


@router.get("/configuracion")
def ver_configuracion(panel: requiere("config.cancelacion")) -> esquemas.Configuracion:
    return _configuracion(panel.negocio)


@router.patch("/configuracion")
def cambiar_configuracion(
    cambios: esquemas.CambiosDeConfiguracion, panel: requiere("config.cancelacion")
) -> esquemas.Configuracion:
    valores = cambios.model_dump(exclude_unset=True)
    # Un empleado con este permiso cambia solo la seña y la cancelación; lo demás (la página,
    # los colores, el asistente) es del dueño.
    if panel.usuario.rol == "empleado" and valores.keys() - CAMPOS_DE_SENA_Y_CANCELACION:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Eso lo cambia el dueño del complejo.")
    if valores.get("whatsapp") == "":
        valores["whatsapp"] = None  # vacío: sin botón de WhatsApp
    sena_tipo = valores.get("sena_tipo", panel.negocio.sena_tipo)
    sena_valor = valores.get("sena_valor", panel.negocio.sena_valor)
    if sena_tipo == "porcentaje" and sena_valor > 100:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "La seña no puede ser más del 100% del turno."
        )
    with sesion_de_negocio(panel.negocio_id) as s:
        negocio = s.get(Negocio, panel.negocio_id)
        antes = {campo: getattr(negocio, campo) for campo in valores}
        for campo, valor in valores.items():
            setattr(negocio, campo, valor)
        s.flush()
        s.refresh(negocio)  # lo que quedó guardado (por ejemplo, 15000 -> 15000.00)
        cambiados = [c for c in valores if antes[c] != getattr(negocio, c)]
        if cambiados:
            nombres = ", ".join(CAMPOS_DE_CONFIGURACION.get(c, c) for c in cambiados)
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "configuracion",
                "configuracion_cambiada",
                f"Cambió la configuración: {nombres}",
                entidad="negocio",
                entidad_id=negocio.id,
                antes={c: antes[c] for c in cambiados},
                despues={c: getattr(negocio, c) for c in cambiados},
            )
        s.commit()
        return _configuracion(negocio)


# Lo que puede cambiar un empleado con el permiso "config.cancelacion".
CAMPOS_DE_SENA_Y_CANCELACION = {
    "sena_tipo",
    "sena_valor",
    "sin_sena",
    "cargo_servicio_pct",
    "cargo_dentro_de_sena",
    "horas_cancelacion",
    "horas_anticipacion",
    "minutos_para_pagar",
    "reglas",
    "tf_horas_para_liberar",
    "tf_max_liberaciones_mes",
    "tf_max_faltas",
    "tf_al_limite",
    "tf_cambio_de_horario",
    "tf_condiciones",
}

# Cómo se nombra cada campo en el historial de actividad.
CAMPOS_DE_CONFIGURACION = {
    "nombre": "nombre",
    "direccion": "dirección",
    "barrio": "barrio",
    "referencia": "referencia",
    "whatsapp": "WhatsApp",
    "latitud": "ubicación",
    "longitud": "ubicación",
    "servicios": "servicios",
    "reglas": "reglas del predio",
    "color_primario": "color",
    "color_secundario": "color secundario",
    "sena_tipo": "tipo de seña",
    "sena_valor": "seña",
    "sin_sena": "sin seña",
    "cargo_servicio_pct": "cargo de servicio",
    "cargo_dentro_de_sena": "cómo se ve el cargo",
    "horas_cancelacion": "anticipación para cancelar",
    "horas_anticipacion": "reservas de último momento",
    "minutos_para_pagar": "minutos para pagar",
    "tf_horas_para_liberar": "anticipación para liberar un turno fijo",
    "tf_max_liberaciones_mes": "liberaciones de turno fijo por mes",
    "tf_max_faltas": "faltas permitidas en turnos fijos",
    "tf_al_limite": "qué pasa al llegar al límite de faltas",
    "tf_cambio_de_horario": "pedidos de cambio de horario",
    "tf_condiciones": "condiciones para recuperar un turno fijo",
    "asistente_activo": "asistente",
    "asistente_nombre": "nombre del asistente",
    "asistente_bienvenida": "bienvenida del asistente",
    "asistente_conocimiento": "conocimiento del asistente",
}


@router.post("/marca/{tipo}")
async def subir_imagen(
    tipo: Literal["logo", "portada"], archivo: UploadFile, panel: PanelDeConfiguracion
) -> esquemas.Configuracion:
    try:
        url = await run_in_threadpool(guardar_imagen, panel.negocio_id, tipo, await archivo.read())
    except ArchivoInvalido as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    with sesion_de_negocio(panel.negocio_id) as s:
        negocio = s.get(Negocio, panel.negocio_id)
        setattr(negocio, f"{tipo}_url", url)
        s.commit()
        s.refresh(negocio)
        return _configuracion(negocio)


@router.delete("/marca/{tipo}")
def quitar_imagen(
    tipo: Literal["logo", "portada"], panel: PanelDeConfiguracion
) -> esquemas.Configuracion:
    """Saca el logo o la portada: la página vuelve a las iniciales o al dibujo de la cancha."""
    with sesion_de_negocio(panel.negocio_id) as s:
        negocio = s.get(Negocio, panel.negocio_id)
        anterior = getattr(negocio, f"{tipo}_url")
        setattr(negocio, f"{tipo}_url", None)
        s.commit()
        s.refresh(negocio)
        borrar_imagen(anterior)
        return _configuracion(negocio)


# --- Galería de fotos ---

MAX_FOTOS = 12


def _fotos(s, negocio_id: uuid.UUID) -> list[esquemas.FotoDelPanel]:
    filas = s.scalars(
        select(Foto).where(Foto.negocio_id == negocio_id).order_by(Foto.orden, Foto.creado_a)
    )
    return [esquemas.FotoDelPanel(id=f.id, url=f.url, texto=f.texto) for f in filas]


@router.get("/fotos")
def ver_fotos(panel: PanelDeConfiguracion) -> list[esquemas.FotoDelPanel]:
    with sesion_de_negocio(panel.negocio_id) as s:
        return _fotos(s, panel.negocio_id)


@router.post("/fotos")
async def subir_foto(
    archivo: UploadFile, panel: PanelDeConfiguracion
) -> list[esquemas.FotoDelPanel]:
    with sesion_de_negocio(panel.negocio_id) as s:
        cantidad = s.scalar(select(func.count()).where(Foto.negocio_id == panel.negocio_id))
    if cantidad >= MAX_FOTOS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Ya tenés {MAX_FOTOS} fotos. Sacá alguna para subir otra.",
        )
    try:
        url = await run_in_threadpool(
            guardar_imagen, panel.negocio_id, "foto", await archivo.read()
        )
    except ArchivoInvalido as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    with sesion_de_negocio(panel.negocio_id) as s:
        ultimo = s.scalar(select(func.max(Foto.orden)).where(Foto.negocio_id == panel.negocio_id))
        s.add(Foto(negocio_id=panel.negocio_id, url=url, orden=(ultimo or 0) + 1))
        s.commit()
        return _fotos(s, panel.negocio_id)


@router.delete("/fotos/{foto_id}")
def quitar_foto(foto_id: uuid.UUID, panel: PanelDeConfiguracion) -> list[esquemas.FotoDelPanel]:
    with sesion_de_negocio(panel.negocio_id) as s:
        foto = s.scalar(select(Foto).where(Foto.id == foto_id, Foto.negocio_id == panel.negocio_id))
        if foto is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa foto.")
        url = foto.url
        s.delete(foto)
        s.commit()
        borrar_imagen(url)
        return _fotos(s, panel.negocio_id)


@router.put("/fotos/{foto_id}/texto")
def cambiar_texto_de_foto(
    foto_id: uuid.UUID, datos: esquemas.TextoDeFoto, panel: PanelDeConfiguracion
) -> list[esquemas.FotoDelPanel]:
    with sesion_de_negocio(panel.negocio_id) as s:
        foto = s.scalar(select(Foto).where(Foto.id == foto_id, Foto.negocio_id == panel.negocio_id))
        if foto is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa foto.")
        foto.texto = datos.texto or None
        s.commit()
        return _fotos(s, panel.negocio_id)


@router.put("/fotos/orden")
def ordenar_fotos(ids: list[uuid.UUID], panel: PanelDeConfiguracion) -> list[esquemas.FotoDelPanel]:
    """Recibe los ids en el orden nuevo (los que no vengan quedan al final)."""
    posicion = {foto_id: i for i, foto_id in enumerate(ids)}
    with sesion_de_negocio(panel.negocio_id) as s:
        for foto in s.scalars(select(Foto).where(Foto.negocio_id == panel.negocio_id)):
            foto.orden = posicion.get(foto.id, len(ids) + foto.orden)
        s.commit()
        return _fotos(s, panel.negocio_id)


# --- Canchas ---


def _canchas(session, negocio_id: uuid.UUID) -> list[esquemas.Cancha]:
    filas = session.execute(
        select(Recurso, Deporte)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.negocio_id == negocio_id)
        .order_by(Recurso.orden, Recurso.nombre)
    ).all()
    partes = partes_por_cancha(session, negocio_id)
    return [
        esquemas.Cancha(
            id=r.id,
            nombre=r.nombre,
            deporte=d.codigo,
            deporte_nombre=d.nombre,
            caracteristicas=r.caracteristicas,
            activo=r.activo,
            orden=r.orden,
            partes=partes.get(r.id, []),
        )
        for r, d in filas
    ]


@router.get("/deportes")
def listar_deportes(panel: PanelActual) -> list[esquemas.Deporte]:
    with sesion_de_negocio(panel.negocio_id) as s:
        return [
            esquemas.Deporte(
                codigo=d.codigo, nombre=d.nombre, duracion_sugerida_min=d.duracion_sugerida_min
            )
            for d in s.scalars(select(Deporte).order_by(Deporte.nombre))
        ]


@router.get("/canchas")
def listar_canchas(panel: requiere("canchas.ver")) -> list[esquemas.Cancha]:
    with sesion_de_negocio(panel.negocio_id) as s:
        return _canchas(s, panel.negocio_id)


@router.post("/canchas", status_code=status.HTTP_201_CREATED)
def crear_cancha(
    datos: esquemas.NuevaCancha, panel: requiere("canchas.modificar")
) -> esquemas.Cancha:
    with sesion_de_negocio(panel.negocio_id) as s:
        deporte = s.scalar(select(Deporte).where(Deporte.codigo == datos.deporte))
        if deporte is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ese deporte no existe.")
        ultimo = s.scalar(
            select(func.max(Recurso.orden)).where(Recurso.negocio_id == panel.negocio_id)
        )
        recurso = Recurso(
            negocio_id=panel.negocio_id,
            deporte_id=deporte.id,
            nombre=datos.nombre,
            caracteristicas=datos.caracteristicas or None,
            orden=(ultimo or 0) + 1,
        )
        s.add(recurso)
        try:
            s.flush()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Ya hay una cancha que se llama «{datos.nombre}»."
            ) from error
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "canchas",
            "cancha_creada",
            f"Agregó la cancha {recurso.nombre} ({deporte.nombre})",
            recurso_id=recurso.id,
            entidad="cancha",
            entidad_id=recurso.id,
        )
        s.commit()
        return next(c for c in _canchas(s, panel.negocio_id) if c.id == recurso.id)


@router.patch("/canchas/{cancha_id}")
def cambiar_cancha(
    cancha_id: uuid.UUID, cambios: esquemas.CambiosDeCancha, panel: requiere("canchas.modificar")
) -> esquemas.Cancha:
    with sesion_de_negocio(panel.negocio_id) as s:
        recurso = s.scalar(
            select(Recurso).where(Recurso.id == cancha_id, Recurso.negocio_id == panel.negocio_id)
        )
        if recurso is None:
            raise _no_encontrado("esa cancha")
        valores = cambios.model_dump(exclude_unset=True)
        antes = {campo: getattr(recurso, campo) for campo in valores}
        nombre_antes = recurso.nombre
        for campo, valor in valores.items():
            setattr(recurso, campo, valor)
        cambiados = [c for c in valores if antes[c] != getattr(recurso, c)]
        if cambiados:
            if "activo" in cambiados:
                texto = (
                    "Habilitó" if recurso.activo else "Deshabilitó"
                ) + f" la cancha {recurso.nombre}"
            elif "nombre" in cambiados:
                texto = f"Renombró la cancha {nombre_antes} a {recurso.nombre}"
            else:
                texto = f"Cambió la cancha {recurso.nombre}"
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "canchas",
                "cancha_cambiada",
                texto,
                recurso_id=recurso.id,
                entidad="cancha",
                entidad_id=recurso.id,
                antes={c: antes[c] for c in cambiados},
                despues={c: getattr(recurso, c) for c in cambiados},
            )
        try:
            s.commit()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ya hay otra cancha con ese nombre."
            ) from error
        return next(c for c in _canchas(s, panel.negocio_id) if c.id == cancha_id)


@router.put("/canchas/{cancha_id}/partes")
def cambiar_partes_de_cancha(
    cancha_id: uuid.UUID, datos: esquemas.PartesDeCancha, panel: requiere("canchas.modificar")
) -> esquemas.ResultadoDePartes:
    """Canchas unidas: con qué canchas se arma esta. Al reservarla se bloquean sus partes
    (y al reservar una parte, esta) automáticamente."""
    with sesion_de_negocio(panel.negocio_id) as s:
        try:
            se_pisan = cambiar_partes(s, panel.negocio_id, cancha_id, datos.partes)
        except CombinacionInvalida as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        s.commit()
        return esquemas.ResultadoDePartes(
            canchas=_canchas(s, panel.negocio_id),
            reservas_que_se_pisan=[
                esquemas.ReservaQueSePisa(cancha=r.cancha, inicio=r.inicio, nombre=r.nombre)
                for r in se_pisan
            ],
        )


# --- Adicionales (paletas, pelotas, parrilla) ---


def _adicionales(s, negocio_id: uuid.UUID) -> list[esquemas.Adicional]:
    codigos = {d.id: d.codigo for d in s.scalars(select(Deporte))}
    return [
        esquemas.Adicional(
            id=a.id,
            nombre=a.nombre,
            precio=a.precio,
            deporte=codigos.get(a.deporte_id) if a.deporte_id else None,
            activo=a.activo,
        )
        for a in s.scalars(
            select(Adicional)
            .where(Adicional.negocio_id == negocio_id)
            .order_by(Adicional.orden, Adicional.nombre)
        )
    ]


def _deporte_id(s, codigo: str | None) -> uuid.UUID | None:
    if codigo is None:
        return None
    deporte_id = s.scalar(select(Deporte.id).where(Deporte.codigo == codigo))
    if deporte_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ese deporte no existe.")
    return deporte_id


def _buscar_adicional(s, panel, adicional_id: uuid.UUID) -> Adicional:
    adicional = s.scalar(
        select(Adicional).where(
            Adicional.id == adicional_id, Adicional.negocio_id == panel.negocio_id
        )
    )
    if adicional is None:
        raise _no_encontrado("ese adicional")
    return adicional


@router.get("/adicionales")
def listar_adicionales(panel: PanelActual) -> list[esquemas.Adicional]:
    """También para los empleados: los suman a una reserva desde la agenda."""
    with sesion_de_negocio(panel.negocio_id) as s:
        return _adicionales(s, panel.negocio_id)


@router.post("/adicionales", status_code=status.HTTP_201_CREATED)
def crear_adicional(
    datos: esquemas.NuevoAdicional, panel: requiere("config.servicios")
) -> list[esquemas.Adicional]:
    with sesion_de_negocio(panel.negocio_id) as s:
        ultimo = s.scalar(
            select(func.max(Adicional.orden)).where(Adicional.negocio_id == panel.negocio_id)
        )
        s.add(
            Adicional(
                negocio_id=panel.negocio_id,
                nombre=datos.nombre,
                precio=datos.precio,
                deporte_id=_deporte_id(s, datos.deporte),
                orden=(ultimo or 0) + 1,
            )
        )
        try:
            s.commit()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Ya hay un adicional que se llama «{datos.nombre}»."
            ) from error
        return _adicionales(s, panel.negocio_id)


@router.patch("/adicionales/{adicional_id}")
def cambiar_adicional(
    adicional_id: uuid.UUID,
    cambios: esquemas.CambiosDeAdicional,
    panel: requiere("config.servicios"),
) -> list[esquemas.Adicional]:
    """El precio nuevo vale para las reservas que vienen: las ya hechas guardan el suyo."""
    with sesion_de_negocio(panel.negocio_id) as s:
        adicional = _buscar_adicional(s, panel, adicional_id)
        valores = cambios.model_dump(exclude_unset=True)
        if "deporte" in valores:
            adicional.deporte_id = _deporte_id(s, valores.pop("deporte"))
        for campo, valor in valores.items():
            setattr(adicional, campo, valor)
        try:
            s.commit()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ya hay otro adicional con ese nombre."
            ) from error
        return _adicionales(s, panel.negocio_id)


@router.delete("/adicionales/{adicional_id}")
def quitar_adicional(
    adicional_id: uuid.UUID, panel: requiere("config.servicios")
) -> list[esquemas.Adicional]:
    """Si nunca se pidió, se borra; si ya está en alguna reserva, se desactiva."""
    with sesion_de_negocio(panel.negocio_id) as s:
        adicional = _buscar_adicional(s, panel, adicional_id)
        pedido = s.scalar(
            select(func.count()).where(
                ReservaAdicional.negocio_id == panel.negocio_id,
                ReservaAdicional.adicional_id == adicional_id,
            )
        )
        if pedido:
            adicional.activo = False
        else:
            s.delete(adicional)
        s.commit()
        return _adicionales(s, panel.negocio_id)


# --- Cumpleaños (una cancha por un tiempo fijo, a precio cerrado) ---


def _cumpleanos(s, negocio_id: uuid.UUID) -> list[esquemas.Cumpleanos]:
    codigos = {d.id: d.codigo for d in s.scalars(select(Deporte))}
    return [
        esquemas.Cumpleanos(
            id=c.id,
            nombre=c.nombre,
            deporte=codigos[c.deporte_id],
            duracion_min=c.duracion_min,
            precio=c.precio,
            incluye=c.incluye,
            condiciones=c.condiciones,
            franjas=c.franjas,
            activo=c.activo,
        )
        for c in s.scalars(
            select(Cumpleanos)
            .where(Cumpleanos.negocio_id == negocio_id)
            .order_by(Cumpleanos.orden, Cumpleanos.nombre)
        )
    ]


def _buscar_cumpleanos(s, panel, cumpleanos_id: uuid.UUID) -> Cumpleanos:
    cumpleanos = s.scalar(
        select(Cumpleanos).where(
            Cumpleanos.id == cumpleanos_id, Cumpleanos.negocio_id == panel.negocio_id
        )
    )
    if cumpleanos is None:
        raise _no_encontrado("ese cumpleaños")
    return cumpleanos


@router.get("/cumpleanos")
def listar_cumpleanos(panel: requiere("config.servicios")) -> list[esquemas.Cumpleanos]:
    with sesion_de_negocio(panel.negocio_id) as s:
        return _cumpleanos(s, panel.negocio_id)


@router.post("/cumpleanos", status_code=status.HTTP_201_CREATED)
def crear_cumpleanos(
    datos: esquemas.NuevoCumpleanos, panel: requiere("config.servicios")
) -> list[esquemas.Cumpleanos]:
    with sesion_de_negocio(panel.negocio_id) as s:
        ultimo = s.scalar(
            select(func.max(Cumpleanos.orden)).where(Cumpleanos.negocio_id == panel.negocio_id)
        )
        s.add(
            Cumpleanos(
                negocio_id=panel.negocio_id,
                nombre=datos.nombre,
                deporte_id=_deporte_id(s, datos.deporte),
                duracion_min=datos.duracion_min,
                precio=datos.precio,
                incluye=datos.incluye or None,
                condiciones=datos.condiciones or None,
                franjas=[f.model_dump(mode="json") for f in datos.franjas],
                orden=(ultimo or 0) + 1,
            )
        )
        try:
            s.commit()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Ya hay un cumpleaños que se llama «{datos.nombre}»."
            ) from error
        return _cumpleanos(s, panel.negocio_id)


@router.patch("/cumpleanos/{cumpleanos_id}")
def cambiar_cumpleanos(
    cumpleanos_id: uuid.UUID,
    cambios: esquemas.CambiosDeCumpleanos,
    panel: requiere("config.servicios"),
) -> list[esquemas.Cumpleanos]:
    """Los cambios valen para los cumpleaños que se reserven después: los ya reservados
    guardan su horario y su precio."""
    with sesion_de_negocio(panel.negocio_id) as s:
        cumpleanos = _buscar_cumpleanos(s, panel, cumpleanos_id)
        valores = cambios.model_dump(exclude_unset=True)
        if "franjas" in valores:
            valores.pop("franjas")
            cumpleanos.franjas = [f.model_dump(mode="json") for f in cambios.franjas or []]
        if "deporte" in valores:
            deporte_id = _deporte_id(s, valores.pop("deporte"))
            if deporte_id is not None:
                cumpleanos.deporte_id = deporte_id
        for campo, valor in valores.items():
            if valor is None and campo not in ("incluye", "condiciones"):
                continue
            setattr(cumpleanos, campo, valor if valor != "" else None)
        try:
            s.commit()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ya hay otro cumpleaños con ese nombre."
            ) from error
        return _cumpleanos(s, panel.negocio_id)


@router.delete("/cumpleanos/{cumpleanos_id}")
def quitar_cumpleanos(
    cumpleanos_id: uuid.UUID, panel: requiere("config.servicios")
) -> list[esquemas.Cumpleanos]:
    """Si nunca se reservó, se borra; si ya tiene reservas, se desactiva."""
    with sesion_de_negocio(panel.negocio_id) as s:
        cumpleanos = _buscar_cumpleanos(s, panel, cumpleanos_id)
        reservado = s.scalar(
            select(func.count()).where(
                Reserva.negocio_id == panel.negocio_id, Reserva.cumpleanos_id == cumpleanos_id
            )
        )
        if reservado:
            cumpleanos.activo = False
        else:
            s.delete(cumpleanos)
        s.commit()
        return _cumpleanos(s, panel.negocio_id)


# --- Horarios ---


@router.get("/canchas/{cancha_id}/horarios")
def ver_horarios(cancha_id: uuid.UUID, panel: requiere("precios.ver")) -> list[esquemas.Franja]:
    """Las franjas de una cancha, agrupando los días que tienen el mismo horario y precio."""
    with sesion_de_negocio(panel.negocio_id) as s:
        filas = s.scalars(
            select(Horario)
            .where(
                Horario.negocio_id == panel.negocio_id,
                Horario.recurso_id == cancha_id,
                vigente_en(hoy_en_el_negocio(panel.negocio)),
            )
            .order_by(Horario.desde, Horario.dia_semana)
        ).all()
    agrupadas: dict[tuple, list[int]] = {}
    for h in filas:
        clave = (h.desde, h.hasta, h.duracion_turno_min, h.precio, h.precio_efectivo)
        agrupadas.setdefault(clave, []).append(h.dia_semana)
    return [
        esquemas.Franja(
            dias=sorted(dias),
            desde=desde,
            hasta=hasta,
            duracion_turno_min=duracion,
            precio=precio,
            precio_efectivo=efectivo,
        )
        for (desde, hasta, duracion, precio, efectivo), dias in agrupadas.items()
    ]


@router.put("/horarios")
def guardar_horarios(
    datos: esquemas.HorariosDeCanchas, panel: requiere("precios.modificar")
) -> dict:
    """Las nuevas franjas de las canchas elegidas (por ejemplo, "las 4 de fútbol 7"), desde
    hoy o desde la fecha que diga `vigente_desde`.

    La versión que regía termina el día antes (queda en el historial) y la que estaba
    programada desde esa fecha en adelante se reemplaza. Las reservas ya hechas desde esa
    fecha toman el precio nuevo; la seña no cambia (el saldo se recalcula solo)."""
    from app.services.precios import actualizar_reservas

    franjas = [FranjaNueva(**f.model_dump(exclude={"vigente_desde"})) for f in datos.franjas]
    try:
        validar_franjas(franjas)
    except HorariosInvalidos as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    hoy = hoy_en_el_negocio(panel.negocio)
    desde = datos.vigente_desde or hoy
    if desde < hoy:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "La fecha tiene que ser hoy o más adelante."
        )

    canchas = set(datos.canchas)
    with sesion_de_negocio(panel.negocio_id) as s, s.begin():
        propias = set(
            s.scalars(
                select(Recurso.id).where(
                    Recurso.negocio_id == panel.negocio_id, Recurso.id.in_(canchas)
                )
            )
        )
        if propias != canchas:
            raise _no_encontrado("alguna de esas canchas")
        antes = _franjas_para_historial(s, panel.negocio_id, canchas, desde)
        de_estas = [Horario.negocio_id == panel.negocio_id, Horario.recurso_id.in_(canchas)]
        # Lo programado desde esa fecha en adelante se reemplaza.
        s.execute(delete(Horario).where(*de_estas, Horario.vigente_desde >= desde))
        # Lo que regía en esa fecha termina el día antes (o se borra si nunca llegó a regir).
        s.execute(
            update(Horario)
            .where(*de_estas, vigente_en(desde))
            .values(vigente_hasta=desde - timedelta(days=1))
        )
        s.execute(
            delete(Horario).where(
                *de_estas,
                Horario.vigente_desde.is_not(None),
                Horario.vigente_hasta < Horario.vigente_desde,
            )
        )
        for cancha_id in canchas:
            for franja in franjas:
                for dia in sorted(set(franja.dias)):
                    s.add(
                        Horario(
                            negocio_id=panel.negocio_id,
                            recurso_id=cancha_id,
                            dia_semana=dia,
                            desde=franja.desde,
                            hasta=franja.hasta,
                            duracion_turno_min=franja.duracion_turno_min,
                            precio=franja.precio,
                            precio_efectivo=franja.precio_efectivo,
                            vigente_desde=desde,
                        )
                    )
        s.flush()
        actualizadas = actualizar_reservas(s, panel.negocio, canchas, desde)
        despues = _franjas_para_historial(s, panel.negocio_id, canchas, desde)
        if antes != despues:
            nombres = dict(
                s.execute(select(Recurso.id, Recurso.nombre).where(Recurso.id.in_(canchas))).all()
            )
            precios_antes = sorted({f["precio"] for fs in antes.values() for f in fs})
            precios_despues = sorted({f["precio"] for fs in despues.values() for f in fs})
            detalle = ""
            if precios_antes != precios_despues:
                detalle = (
                    f" (precios: {_lista_de_precios(precios_antes)} → "
                    f"{_lista_de_precios(precios_despues)})"
                )
            cuando = "" if desde == hoy else f", desde el {desde:%d/%m/%Y}"
            reservas = (
                f". Se actualizó el precio de {actualizadas} "
                f"{'reserva' if actualizadas == 1 else 'reservas'} ya hechas"
                if actualizadas
                else ""
            )
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "precios",
                "horarios_y_precios",
                "Cambió horarios y precios de "
                + ", ".join(sorted(nombres[c] for c in canchas))
                + detalle
                + cuando
                + reservas,
                recurso_id=next(iter(canchas)) if len(canchas) == 1 else None,
                entidad="horarios",
                antes={nombres[c]: antes.get(c, []) for c in canchas},
                despues={nombres[c]: despues.get(c, []) for c in canchas},
            )
    return {
        "canchas": len(canchas),
        "franjas": len(franjas),
        "vigente_desde": desde,
        "reservas_actualizadas": actualizadas,
    }


@router.get("/horarios/reservas-desde")
def reservas_desde(
    panel: requiere("precios.ver"), desde: date, canchas: Annotated[list[uuid.UUID], Query()]
) -> dict[str, int]:
    """Cuántas reservas ya hechas hay desde esa fecha en esas canchas (antes de guardar
    precios nuevos: las que caigan en un horario con otro precio se actualizan)."""
    from app.services.precios import reservas_por_revisar

    with sesion_de_negocio(panel.negocio_id) as s:
        return {"reservas": len(reservas_por_revisar(s, panel.negocio, set(canchas), desde))}


@router.get("/canchas/{cancha_id}/precios")
def historial_de_precios(cancha_id: uuid.UUID, panel: requiere("precios.ver")) -> list[dict]:
    """Las versiones de horarios y precios de la cancha: la programada, la de hoy y las
    anteriores (de la más nueva a la más vieja)."""
    with sesion_de_negocio(panel.negocio_id) as s:
        filas = s.scalars(
            select(Horario)
            .where(Horario.negocio_id == panel.negocio_id, Horario.recurso_id == cancha_id)
            .order_by(Horario.dia_semana, Horario.desde)
        ).all()
    versiones: dict[tuple, list] = {}
    for h in filas:
        versiones.setdefault((h.vigente_desde, h.vigente_hasta), []).append(
            {
                "dia": h.dia_semana,
                "desde": h.desde.strftime("%H:%M"),
                "hasta": h.hasta.strftime("%H:%M"),
                "precio": h.precio,
                "precio_efectivo": h.precio_efectivo,
            }
        )
    hoy = hoy_en_el_negocio(panel.negocio)
    salida = [
        {
            "desde": desde,
            "hasta": hasta,
            "estado": "programado"
            if desde and desde > hoy
            else ("anterior" if hasta and hasta < hoy else "vigente"),
            "franjas": franjas,
        }
        for (desde, hasta), franjas in versiones.items()
    ]
    return sorted(salida, key=lambda v: v["desde"] or date.min, reverse=True)


def _franjas_para_historial(s, negocio_id: uuid.UUID, canchas: set[uuid.UUID], fecha: date) -> dict:
    """{cancha: [{dia, desde, hasta, precio, precio_efectivo}]} que rigen en `fecha`."""
    resultado: dict = {}
    filas = s.scalars(
        select(Horario)
        .where(
            Horario.negocio_id == negocio_id,
            Horario.recurso_id.in_(canchas),
            vigente_en(fecha),
        )
        .order_by(Horario.dia_semana, Horario.desde)
    )
    for h in filas:
        resultado.setdefault(h.recurso_id, []).append(
            {
                "dia": h.dia_semana,
                "desde": h.desde.strftime("%H:%M"),
                "hasta": h.hasta.strftime("%H:%M"),
                "precio": str(h.precio),
                "precio_efectivo": str(h.precio_efectivo) if h.precio_efectivo else None,
            }
        )
    return resultado


def _lista_de_precios(precios: list[str]) -> str:
    from decimal import Decimal

    return " / ".join(actividad.plata(Decimal(p)) for p in precios) or "sin precios"


# --- Equipo ---


def _integrante(u: Usuario) -> esquemas.Integrante:
    return esquemas.Integrante(
        id=u.id,
        email=u.email,
        rol=u.rol,
        activo=u.activo,
        clave_definida=u.password_hash is not None,
        permisos=sorted(TODOS) if u.rol != "empleado" else sorted(set(u.permisos or ()) & TODOS),
    )


@router.get("/permisos")
def catalogo_de_permisos(panel: PanelDeConfiguracion) -> list[esquemas.GrupoDePermisos]:
    """Los permisos que se le pueden dar a un empleado, por grupo."""
    return [
        esquemas.GrupoDePermisos(
            grupo=grupo,
            permisos=[esquemas.Permiso(clave=c, texto=t) for c, t in permisos],
            por_defecto=[c for c, _ in permisos if c in POR_DEFECTO],
        )
        for grupo, permisos in CATALOGO
    ]


def _usuario_auth(u: Usuario) -> UsuarioAuth:
    return UsuarioAuth(u.id, u.negocio_id, u.email, u.password_hash, u.rol, u.activo)


@router.get("/equipo")
def listar_equipo(panel: PanelDeConfiguracion) -> list[esquemas.Integrante]:
    with sesion_de_negocio(panel.negocio_id) as s:
        usuarios = s.scalars(
            select(Usuario)
            .where(Usuario.negocio_id == panel.negocio_id)
            .order_by(Usuario.rol, Usuario.email)
        )
        return [_integrante(u) for u in usuarios]


@router.post("/equipo", status_code=status.HTTP_201_CREATED)
def invitar_empleado(
    datos: esquemas.NuevoIntegrante, panel: PanelDeConfiguracion, tareas: BackgroundTasks
) -> esquemas.IntegranteConLink:
    with sesion_de_negocio(panel.negocio_id) as s:
        usuario = Usuario(
            negocio_id=panel.negocio_id,
            email=datos.email.lower(),
            rol="empleado",
            permisos=sorted(set(datos.permisos) & TODOS)
            if datos.permisos is not None
            else POR_DEFECTO,
        )
        s.add(usuario)
        try:
            s.flush()
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "equipo",
                "empleado_agregado",
                f"Agregó a {usuario.email} como empleado",
                entidad="usuario",
                entidad_id=usuario.id,
            )
            s.commit()
        except IntegrityError as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ese email ya tiene una cuenta en HayCanchas."
            ) from error
        link = link_de_invitacion(_usuario_auth(usuario))
        tareas.add_task(
            email.enviar, email.invitacion(panel.negocio, usuario.email, link=link, rol="empleado")
        )
        return esquemas.IntegranteConLink(integrante=_integrante(usuario), link=link)


def _buscar_integrante(s, panel, usuario_id: uuid.UUID) -> Usuario:
    usuario = s.scalar(
        select(Usuario).where(Usuario.id == usuario_id, Usuario.negocio_id == panel.negocio_id)
    )
    if usuario is None:
        raise _no_encontrado("a esa persona en el equipo")
    return usuario


@router.post("/equipo/{usuario_id}/invitacion")
def nuevo_link(
    usuario_id: uuid.UUID, panel: PanelDeConfiguracion, tareas: BackgroundTasks
) -> esquemas.LinkDeInvitacion:
    with sesion_de_negocio(panel.negocio_id) as s:
        usuario = _buscar_integrante(s, panel, usuario_id)
        link = link_de_invitacion(_usuario_auth(usuario))
        tareas.add_task(
            email.enviar, email.invitacion(panel.negocio, usuario.email, link=link, rol=usuario.rol)
        )
        return esquemas.LinkDeInvitacion(link=link)


@router.patch("/equipo/{usuario_id}")
def cambiar_integrante(
    usuario_id: uuid.UUID, cambios: esquemas.CambiosDeIntegrante, panel: PanelDeConfiguracion
) -> esquemas.Integrante:
    with sesion_de_negocio(panel.negocio_id) as s, s.begin():
        usuario = _buscar_integrante(s, panel, usuario_id)
        if usuario.rol == "dueno":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Al dueño no se lo puede desactivar desde el panel. Escribinos a HayCanchas.",
            )
        if cambios.permisos is not None:
            nuevos = sorted(set(cambios.permisos) & TODOS)
            viejos = sorted(set(usuario.permisos or ()) & TODOS)
            if nuevos != viejos:
                actividad.registrar(
                    s,
                    panel.negocio_id,
                    actividad.del_panel(panel),
                    "equipo",
                    "permisos_cambiados",
                    f"Cambió los permisos de {usuario.email}",
                    entidad="usuario",
                    entidad_id=usuario.id,
                    antes={"permisos": [ETIQUETAS[p] for p in viejos]},
                    despues={"permisos": [ETIQUETAS[p] for p in nuevos]},
                )
                usuario.permisos = nuevos
        if cambios.activo is None:
            return _integrante(usuario)
        if usuario.activo != cambios.activo:
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "equipo",
                "acceso_devuelto" if cambios.activo else "acceso_quitado",
                ("Le devolvió el acceso a " if cambios.activo else "Le quitó el acceso a ")
                + usuario.email,
                entidad="usuario",
                entidad_id=usuario.id,
                antes={"activo": usuario.activo},
                despues={"activo": cambios.activo},
            )
        usuario.activo = cambios.activo
    return _integrante(usuario)


# --- Historial de actividad ---


@router.get("/actividad")
def ver_actividad(
    panel: requiere("actividad.ver"),
    desde: date | None = None,
    hasta: date | None = None,
    usuario_id: uuid.UUID | None = None,
    actor_tipo: str | None = None,
    categoria: str | None = None,
    recurso_id: uuid.UUID | None = None,
    antes_de: datetime | None = None,
    limite: int = Query(50, ge=1, le=200),
) -> esquemas.HistorialDeActividad:
    """De solo lectura: los movimientos más nuevos primero, de a `limite`."""
    from app.models import Actividad
    from app.services.disponibilidad import zona_del_negocio

    zona = zona_del_negocio(panel.negocio)
    condiciones = [Actividad.negocio_id == panel.negocio_id]
    if desde:
        condiciones.append(Actividad.creado_a >= datetime.combine(desde, time(0), tzinfo=zona))
    if hasta:
        fin = datetime.combine(hasta + timedelta(days=1), time(0), tzinfo=zona)
        condiciones.append(Actividad.creado_a < fin)
    if usuario_id:
        condiciones.append(Actividad.usuario_id == usuario_id)
    if actor_tipo:
        condiciones.append(Actividad.actor_tipo == actor_tipo)
    if categoria:
        condiciones.append(Actividad.categoria == categoria)
    if recurso_id:
        condiciones.append(Actividad.recurso_id == recurso_id)
    if antes_de:
        condiciones.append(Actividad.creado_a < antes_de)
    with sesion_de_negocio(panel.negocio_id) as s:
        filas = list(
            s.scalars(
                select(Actividad)
                .where(*condiciones)
                .order_by(Actividad.creado_a.desc(), Actividad.id)
                .limit(limite + 1)
            )
        )
    hay_mas = len(filas) > limite
    filas = filas[:limite]
    return esquemas.HistorialDeActividad(
        movimientos=[esquemas.Movimiento.model_validate(f, from_attributes=True) for f in filas],
        siguiente=filas[-1].creado_a if hay_mas else None,
    )


# --- Análisis e informes (Plan Pro) ---

MAX_INFORMES_A_PEDIDO_POR_DIA = 5


def _exigir_plan_pro(panel) -> None:
    if panel.negocio.plan != PLAN_PRO:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "El análisis y los informes son parte del Plan Pro. Pedíselo a HayCanchas.",
        )


def _periodo(panel, desde: date | None, hasta: date | None) -> tuple[date, date]:
    """[desde, hasta] inclusive -> [desde, hasta + 1). Por defecto, los últimos 30 días."""
    hoy = hoy_en_el_negocio(panel.negocio)
    hasta = hasta or hoy
    desde = desde or hasta - timedelta(days=29)
    if desde > hasta or (hasta - desde).days > 366:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Período inválido.")
    return desde, hasta + timedelta(days=1)


@router.get("/analisis")
def ver_analisis(
    panel: requiere("estadisticas"), desde: date | None = None, hasta: date | None = None
) -> dict:
    """Ocupación por cancha y por franja, facturación día a día y recomendaciones."""
    from app.services.actividad import _json
    from app.services.analisis import analizar

    _exigir_plan_pro(panel)
    inicio, fin = _periodo(panel, desde, hasta)
    with sesion_de_negocio(panel.negocio_id) as s:
        return _json(analizar(s, panel.negocio, inicio, fin))


def _resumen_de_informe(i) -> dict:
    return {
        "id": i.id,
        "tipo": i.tipo,
        "desde": i.desde,
        "hasta": i.hasta,
        "creado_a": i.creado_a,
        "con_ia": i.con_ia,
        "resumen": i.contenido.get("resumen", ""),
        "recomendaciones": len(i.contenido.get("recomendaciones", [])),
    }


@router.get("/informes")
def listar_informes(panel: requiere("estadisticas")) -> list[dict]:
    from app.models import Informe

    _exigir_plan_pro(panel)
    with sesion_de_negocio(panel.negocio_id) as s:
        informes = s.scalars(
            select(Informe)
            .where(Informe.negocio_id == panel.negocio_id)
            .order_by(Informe.creado_a.desc())
            .limit(60)
        )
        return [_resumen_de_informe(i) for i in informes]


@router.get("/informes/{informe_id}")
def ver_informe(informe_id: uuid.UUID, panel: requiere("estadisticas")) -> dict:
    from app.models import Informe

    _exigir_plan_pro(panel)
    with sesion_de_negocio(panel.negocio_id) as s:
        informe = s.scalar(
            select(Informe).where(Informe.id == informe_id, Informe.negocio_id == panel.negocio_id)
        )
        if informe is None:
            raise _no_encontrado("ese informe")
        return {**_resumen_de_informe(informe), "contenido": informe.contenido,
                "datos": informe.datos}  # fmt: skip


@router.post("/informes", status_code=status.HTTP_201_CREATED)
def pedir_informe(datos: esquemas.PedidoDeInforme, panel: requiere("estadisticas")) -> dict:
    """Un informe de cualquier período, en el momento (con tope por día: usa la IA)."""
    from app.models import Informe
    from app.services.informes import generar

    _exigir_plan_pro(panel)
    inicio, fin = _periodo(panel, datos.desde, datos.hasta)
    zona = zona_del_negocio(panel.negocio)
    hoy = datetime.combine(hoy_en_el_negocio(panel.negocio), time(0), tzinfo=zona)
    with sesion_de_negocio(panel.negocio_id) as s:
        pedidos_hoy = s.scalar(
            select(func.count())
            .select_from(Informe)
            .where(
                Informe.negocio_id == panel.negocio_id,
                Informe.tipo == "a_pedido",
                Informe.creado_a >= hoy,
            )
        )
        if pedidos_hoy >= MAX_INFORMES_A_PEDIDO_POR_DIA:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Ya pediste varios informes hoy. Probá mañana.",
            )
        informe = generar(s, panel.negocio, "a_pedido", inicio, fin)
        s.commit()
        return {**_resumen_de_informe(informe), "contenido": informe.contenido,
                "datos": informe.datos}  # fmt: skip
