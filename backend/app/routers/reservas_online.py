"""Reserva online del jugador: crear la reserva pendiente, verla, pagar la seña, cancelarla
y cambiarle el horario.

El turno queda en `pendiente_pago` hasta que se acredita el pago (webhook de Mercado Pago
o, solo en desarrollo, el pago simulado). El jugador no necesita cuenta: para cancelar o
cambiar el horario confirma con el teléfono que usó al reservar.
"""

import hashlib
import hmac
import uuid
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session, sesion_de_negocio
from app.models import Cliente, Cumpleanos, Deporte, Negocio, Recurso, Reserva
from app.routers.publico import DIAS_RESERVABLES, buscar_negocio
from app.schemas import reserva_online as esquemas
from app.services import actividad, avisos
from app.services.adicionales import AdicionalInvalido, Pedido, fijar_adicionales, pedidos_de
from app.services.agenda import saldo, saldo_efectivo
from app.services.cancelaciones import (
    CambioNoPermitido,
    a_tiempo,
    cambiar_como_jugador,
    cancelar_como_jugador,
    limite_para_cancelar,
    puede_cambiar,
)
from app.services.cobros import (
    ErrorDePago,
    ProveedorSimulado,
    Resultado,
    acreditar_pago,
    devolucion_de,
    devolver,
    link_de_la_reserva,
    nuevo_codigo,
    pago_aprobado_de,
    proveedor_para,
)
from app.services.disponibilidad import ahora, hoy_en_el_negocio, zona_del_negocio
from app.services.reservas import (
    DatosCliente,
    TurnoInvalido,
    TurnoNoDisponible,
    normalizar_telefono,
    reservar,
)
from app.services.sena import cargo_de_servicio

router = APIRouter(prefix="/publico/complejos/{slug}/reservas", tags=["reserva online"])

SesionPublica = Annotated[Session, Depends(get_session)]

# Reservas esperando el pago al mismo tiempo, por complejo: por teléfono y por conexión.
MAX_PENDIENTES_POR_TELEFONO = 2
MAX_PENDIENTES_POR_CONEXION = 4

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def _descripcion(negocio: Negocio, cancha: str, reserva: Reserva) -> str:
    """Lo que ve el jugador en Mercado Pago: "Seña: Cancha 1, sáb 3/10 21:00"."""
    inicio = reserva.inicio.astimezone(zona_del_negocio(negocio))
    return f"Seña: {cancha}, {DIAS[inicio.weekday()]} {inicio.day}/{inicio.month} {inicio:%H:%M}"


def _conexion(request: Request) -> str:
    """La conexión del jugador, transformada con una clave (no se guarda la IP).

    Detrás del proxy de Render, la IP real es la última de X-Forwarded-For (la que agrega
    el proxy; las anteriores las puede inventar cualquiera)."""
    reenviada = request.headers.get("x-forwarded-for", "")
    ip = reenviada.split(",")[-1].strip() if reenviada else ""
    ip = ip or (request.client.host if request.client else "desconocida")
    clave = get_settings().jwt_secret.encode()
    return hmac.new(clave, f"conexion:{ip}".encode(), hashlib.sha256).hexdigest()[:32]


def _pendientes(session: Session, negocio: Negocio, *condiciones) -> int:
    return session.scalar(
        select(func.count())
        .select_from(Reserva)
        .join(Cliente, Cliente.id == Reserva.cliente_id)
        .where(
            Reserva.negocio_id == negocio.id,
            Reserva.estado == "pendiente_pago",
            Reserva.vence_a > ahora(),
            *condiciones,
        )
    )


# Reservas por venir en un complejo sin seña (quedan confirmadas al reservar): por
# teléfono y por conexión, para que nadie trabe los turnos.
MAX_SIN_SENA_POR_TELEFONO = 2
MAX_SIN_SENA_POR_CONEXION = 4

# Cumpleaños por venir al mismo tiempo (no llevan seña): por teléfono y por conexión.
MAX_CUMPLEANOS_POR_TELEFONO = 1
MAX_CUMPLEANOS_POR_CONEXION = 2


@router.post("", status_code=status.HTTP_201_CREATED)
def reservar_online(
    slug: str,
    datos: esquemas.NuevaReserva,
    request: Request,
    session: SesionPublica,
    tareas: BackgroundTasks,
) -> esquemas.ReservaCreada:
    negocio = buscar_negocio(session, slug)
    if datos.cumpleanos_id is not None:
        creada = crear_cumpleanos_online(negocio, datos, _conexion(request))
        tareas.add_task(avisos.reserva_confirmada, negocio.id, creada.id)
        return creada
    creada = crear_reserva_online(negocio, datos, _conexion(request))
    if negocio.sin_sena:
        tareas.add_task(avisos.reserva_confirmada, negocio.id, creada.id)
    return creada


def _validar_inicio(negocio: Negocio, datos: esquemas.NuevaReserva) -> None:
    # La página solo ofrece turnos por venir dentro del plazo; el backend lo exige igual.
    if datos.inicio <= ahora():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Ese turno ya empezó. Elegí otro."
        )
    if datos.inicio <= ahora() + timedelta(hours=negocio.horas_anticipacion or 0):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Este complejo toma reservas online con {negocio.horas_anticipacion} horas de "
            "anticipación. Elegí un turno más adelante.",
        )
    fecha = datos.inicio.astimezone(zona_del_negocio(negocio)).date()
    if fecha >= hoy_en_el_negocio(negocio) + timedelta(days=DIAS_RESERVABLES):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Se puede reservar hasta {DIAS_RESERVABLES} días para adelante.",
        )


def _sin_sena_por_venir(session: Session, negocio: Negocio, *condiciones) -> int:
    return session.scalar(
        select(func.count())
        .select_from(Reserva)
        .join(Cliente, Cliente.id == Reserva.cliente_id)
        .where(
            Reserva.negocio_id == negocio.id,
            Reserva.origen.in_(("web", "bot")),
            Reserva.cumpleanos_id.is_(None),
            Reserva.estado == "confirmada",
            Reserva.inicio > ahora(),
            *condiciones,
        )
    )


def crear_reserva_sin_sena(
    negocio: Negocio, datos: esquemas.NuevaReserva, conexion: str, origen: str
) -> esquemas.ReservaCreada:
    """Complejo que no cobra seña: la reserva queda confirmada al instante, sin Mercado
    Pago (decisión del dueño del producto, como los cumpleaños). Para que nadie trabe los
    turnos hay un tope de reservas por venir; el que no viene se marca "No vino"."""
    _validar_inicio(negocio, datos)
    telefono = normalizar_telefono(datos.telefono)
    with sesion_de_negocio(negocio.id) as s:
        if (
            _sin_sena_por_venir(s, negocio, Cliente.telefono == telefono)
            >= MAX_SIN_SENA_POR_TELEFONO
            or _sin_sena_por_venir(s, negocio, Reserva.conexion == conexion)
            >= MAX_SIN_SENA_POR_CONEXION
        ):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Ya tenés varias reservas por venir en este complejo. Si necesitás otra, "
                "escribiles.",
            )
        try:
            reserva = reservar(
                s,
                negocio,
                deporte_codigo=datos.deporte,
                inicio=datos.inicio,
                recurso_id=datos.recurso_id,
                cliente=DatosCliente(datos.nombre, datos.telefono, datos.email),
                origen=origen,
                estado="confirmada",
                cobrar_sena=False,
            )
        except TurnoNoDisponible as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ese horario ya no está disponible. Elegí otro."
            ) from error
        except (TurnoInvalido, ValueError) as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        if datos.adicionales:
            try:
                fijar_adicionales(s, reserva, [Pedido(a.id, a.cantidad) for a in datos.adicionales])
            except AdicionalInvalido as error:
                s.rollback()
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        reserva.conexion = conexion
        reserva.llegada = datos.llegada
        reserva.codigo = nuevo_codigo(negocio, reserva)
        _registrar_reserva(s, negocio, reserva)
        s.commit()
        return esquemas.ReservaCreada(
            id=reserva.id, url_pago=None, link=link_de_la_reserva(negocio, reserva)
        )


def _cumpleanos_por_venir(session: Session, negocio: Negocio, *condiciones) -> int:
    return session.scalar(
        select(func.count())
        .select_from(Reserva)
        .join(Cliente, Cliente.id == Reserva.cliente_id)
        .where(
            Reserva.negocio_id == negocio.id,
            Reserva.cumpleanos_id.is_not(None),
            Reserva.estado == "confirmada",
            Reserva.inicio > ahora(),
            *condiciones,
        )
    )


def crear_cumpleanos_online(
    negocio: Negocio, datos: esquemas.NuevaReserva, conexion: str
) -> esquemas.ReservaCreada:
    """Un cumpleaños: por ahora sin seña, así que queda confirmado al reservarlo (es la
    única reserva online que no pasa por Mercado Pago). Para que nadie trabe horarios hay
    un tope por teléfono y por conexión, y el dueño lo ve en la agenda y lo puede cancelar.
    Los detalles se terminan de arreglar por WhatsApp desde la página de la reserva."""
    _validar_inicio(negocio, datos)
    telefono = normalizar_telefono(datos.telefono)
    with sesion_de_negocio(negocio.id) as s:
        cumpleanos = s.scalar(
            select(Cumpleanos).where(
                Cumpleanos.id == datos.cumpleanos_id,
                Cumpleanos.negocio_id == negocio.id,
                Cumpleanos.activo,
            )
        )
        if cumpleanos is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Este complejo no ofrece ese cumpleaños."
            )
        if (
            _cumpleanos_por_venir(s, negocio, Cliente.telefono == telefono)
            >= MAX_CUMPLEANOS_POR_TELEFONO
            or _cumpleanos_por_venir(s, negocio, Reserva.conexion == conexion)
            >= MAX_CUMPLEANOS_POR_CONEXION
        ):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Ya tenés un cumpleaños reservado en este complejo. Si querés otro, escribiles.",
            )
        deporte = s.scalar(select(Deporte.codigo).where(Deporte.id == cumpleanos.deporte_id))
        try:
            reserva = reservar(
                s,
                negocio,
                deporte_codigo=deporte,
                inicio=datos.inicio,
                recurso_id=datos.recurso_id,
                cliente=DatosCliente(datos.nombre, datos.telefono, datos.email),
                origen="web",
                estado="confirmada",
                cobrar_sena=False,
                cumpleanos=cumpleanos,
                nota=datos.nota,
            )
        except TurnoNoDisponible as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ese horario ya no está disponible. Elegí otro."
            ) from error
        except (TurnoInvalido, ValueError) as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        reserva.conexion = conexion
        reserva.llegada = datos.llegada
        reserva.codigo = nuevo_codigo(negocio, reserva)
        _registrar_reserva(s, negocio, reserva)
        s.commit()
        return esquemas.ReservaCreada(
            id=reserva.id, url_pago=None, link=link_de_la_reserva(negocio, reserva)
        )


def _registrar_reserva(s: Session, negocio: Negocio, reserva: Reserva) -> None:
    nombre = s.scalar(select(Cliente.nombre).where(Cliente.id == reserva.cliente_id)) or "Jugador"
    por = " con el asistente" if reserva.origen == "bot" else " desde la página"
    que = "un cumpleaños" if reserva.cumpleanos_id else "un turno"
    espera = " (esperando el pago de la seña)" if reserva.estado == "pendiente_pago" else ""
    actividad.registrar(
        s,
        negocio.id,
        actividad.jugador(nombre),
        "reservas",
        "reserva_online",
        f"Reservó {que}{por}{espera}: "
        + actividad.la_reserva(s, negocio, reserva, con_nombre=False),
        recurso_id=reserva.recurso_id,
        entidad="reserva",
        entidad_id=reserva.id,
    )


def crear_reserva_online(
    negocio: Negocio, datos: esquemas.NuevaReserva, conexion: str, origen: str = "web"
) -> esquemas.ReservaCreada:
    """La reserva pendiente de pago. La usan la página y el asistente del complejo (con
    los mismos topes y validaciones). Lanza HTTPException con el motivo si no se puede."""
    if negocio.sin_sena:
        return crear_reserva_sin_sena(negocio, datos, conexion, origen)
    proveedor = proveedor_para(negocio)
    if proveedor is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Este complejo todavía no toma reservas online."
        )
    _validar_inicio(negocio, datos)
    telefono = normalizar_telefono(datos.telefono)
    with sesion_de_negocio(negocio.id) as s:
        if (
            _pendientes(s, negocio, Cliente.telefono == telefono) >= MAX_PENDIENTES_POR_TELEFONO
            or _pendientes(s, negocio, Reserva.conexion == conexion) >= MAX_PENDIENTES_POR_CONEXION
        ):
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                "Ya tenés reservas esperando el pago. Pagalas o esperá unos minutos a que venzan.",
            )
        try:
            reserva = reservar(
                s,
                negocio,
                deporte_codigo=datos.deporte,
                inicio=datos.inicio,
                recurso_id=datos.recurso_id,
                cliente=DatosCliente(datos.nombre, datos.telefono, datos.email),
                origen=origen,
                estado="pendiente_pago",
                vence_a=ahora() + timedelta(minutes=negocio.minutos_para_pagar),
            )
        except TurnoNoDisponible as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ese horario ya no está disponible. Elegí otro."
            ) from error
        except (TurnoInvalido, ValueError) as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error

        if datos.adicionales:
            try:
                fijar_adicionales(s, reserva, [Pedido(a.id, a.cantidad) for a in datos.adicionales])
            except AdicionalInvalido as error:
                s.rollback()
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        reserva.conexion = conexion
        reserva.llegada = datos.llegada
        reserva.codigo = nuevo_codigo(negocio, reserva)
        reserva.cargo_servicio = cargo_de_servicio(negocio.cargo_servicio_pct, reserva.sena)
        cancha = s.get(Recurso, reserva.recurso_id).nombre
        try:
            reserva.url_pago = proveedor.crear_cobro(
                negocio, reserva, _descripcion(negocio, cancha, reserva)
            )
        except ErrorDePago as error:
            # Sin link de pago no se guarda la reserva: el turno sigue libre.
            s.rollback()
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY,
                "No pudimos preparar el pago con Mercado Pago. Probá de nuevo en un minuto.",
            ) from error
        _registrar_reserva(s, negocio, reserva)
        s.commit()
        return esquemas.ReservaCreada(
            id=reserva.id, url_pago=reserva.url_pago, link=link_de_la_reserva(negocio, reserva)
        )


def _buscar(
    s: Session, negocio: Negocio, reserva_id: uuid.UUID | None = None, codigo: str | None = None
) -> Reserva:
    clave = Reserva.id == reserva_id if codigo is None else Reserva.codigo == codigo.lower()
    reserva = s.scalar(
        select(Reserva)
        .where(
            clave,
            Reserva.negocio_id == negocio.id,
            Reserva.origen.in_(("web", "bot")),
        )
        .with_for_update()
    )
    if reserva is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa reserva.")
    # Si se le pasó el tiempo para pagar, está vencida aunque la tarea no haya corrido.
    if reserva.estado == "pendiente_pago" and reserva.vence_a and reserva.vence_a <= ahora():
        reserva.estado, reserva.url_pago = "vencida", None
        s.flush()
    return reserva


def _del_jugador(s: Session, negocio: Negocio, reserva_id: uuid.UUID, telefono: str) -> Reserva:
    """La reserva, si el teléfono es el que se usó al reservar."""
    reserva = _buscar(s, negocio, reserva_id)
    cliente = s.get(Cliente, reserva.cliente_id)
    if cliente is None or not hmac.compare_digest(cliente.telefono, normalizar_telefono(telefono)):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Ese no es el teléfono con el que se hizo la reserva."
        )
    return reserva


def _publica(s: Session, negocio: Negocio, reserva: Reserva) -> esquemas.ReservaPublica:
    recurso, deporte = s.execute(
        select(Recurso, Deporte)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.id == reserva.recurso_id, Recurso.negocio_id == negocio.id)
    ).one()
    cliente = s.get(Cliente, reserva.cliente_id)
    zona = zona_del_negocio(negocio)
    proveedor = proveedor_para(negocio)
    pendiente = reserva.estado == "pendiente_pago"
    activa = reserva.estado in ("pendiente_pago", "confirmada") and reserva.inicio > ahora()
    pagada = pago_aprobado_de(s, negocio, reserva) is not None
    devuelto = devolucion_de(s, negocio, reserva)
    return esquemas.ReservaPublica(
        id=reserva.id,
        link=link_de_la_reserva(negocio, reserva),
        estado=reserva.estado,
        complejo=negocio.nombre,
        slug=negocio.slug,
        color_primario=negocio.color_primario,
        color_secundario=negocio.color_secundario,
        logo_url=negocio.logo_url,
        jugador=cliente.nombre.split()[0] if cliente else "",
        cancha=recurso.nombre,
        deporte=deporte.nombre,
        fecha=reserva.inicio.astimezone(zona).date(),
        hora=reserva.inicio.astimezone(zona).strftime("%H:%M"),
        hora_fin=reserva.fin.astimezone(zona).strftime("%H:%M"),
        precio=reserva.precio,
        sena=reserva.sena,
        cargo_servicio=reserva.cargo_servicio,
        cargo_en_sena=negocio.cargo_dentro_de_sena,
        saldo=saldo(reserva),
        adicionales=[
            esquemas.AdicionalPedido(nombre=p.nombre, cantidad=p.cantidad, precio=p.precio)
            for p in pedidos_de(s, reserva)
        ],
        total_adicionales=reserva.total_adicionales,
        precio_efectivo=reserva.precio_efectivo,
        saldo_efectivo=saldo_efectivo(reserva),
        vence_a=reserva.vence_a if pendiente else None,
        url_pago=reserva.url_pago if pendiente else None,
        pago_simulado=pendiente and proveedor is not None and proveedor.simulado,
        horas_cancelacion=negocio.horas_cancelacion,
        direccion=negocio.direccion,
        barrio=negocio.barrio,
        referencia=negocio.referencia,
        deporte_codigo=deporte.codigo,
        cancha_id=recurso.id,
        sena_pagada=pagada,
        cancelable_hasta=limite_para_cancelar(negocio, reserva),
        puede_cancelar=activa,
        recupera_sena=pagada and a_tiempo(negocio, reserva),
        puede_cambiar=activa and reserva.cumpleanos_id is None and puede_cambiar(negocio, reserva),
        ya_cambio_horario=reserva.cambios_de_horario > 0,
        devolucion=devuelto.devolucion if devuelto else None,
        monto_devuelto=(devuelto.monto_devolucion or devuelto.monto) if devuelto else None,
        cumpleanos=_cumpleanos_publico(s, reserva),
        nota=reserva.nota,
        whatsapp=negocio.whatsapp,
    )


def _cumpleanos_publico(s: Session, reserva: Reserva) -> esquemas.CumpleanosDeReserva | None:
    if reserva.cumpleanos_id is None:
        return None
    cumpleanos = s.get(Cumpleanos, reserva.cumpleanos_id)
    return esquemas.CumpleanosDeReserva(
        nombre=cumpleanos.nombre, incluye=cumpleanos.incluye, condiciones=cumpleanos.condiciones
    )


@router.get("/{reserva_id}")
def ver_reserva(
    slug: str, reserva_id: uuid.UUID, session: SesionPublica
) -> esquemas.ReservaPublica:
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        reserva = _buscar(s, negocio, reserva_id)
        s.commit()
        return _publica(s, negocio, reserva)


@router.get("/por-codigo/{codigo}")
def ver_reserva_por_codigo(
    slug: str, codigo: str, session: SesionPublica
) -> esquemas.ReservaPublica:
    """La reserva por el código de su link (/{slug}/r/{codigo})."""
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        reserva = _buscar(s, negocio, codigo=codigo)
        s.commit()
        return _publica(s, negocio, reserva)


@router.post("/{reserva_id}/cancelar")
def cancelar(
    slug: str,
    reserva_id: uuid.UUID,
    datos: esquemas.ConfirmacionDelJugador,
    session: SesionPublica,
    tareas: BackgroundTasks,
) -> esquemas.ReservaPublica:
    """Con la anticipación de la política del complejo, la seña se devuelve sola."""
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        reserva = _del_jugador(s, negocio, reserva_id, datos.telefono)
        confirmada = reserva.estado == "confirmada"
        try:
            pago = cancelar_como_jugador(s, negocio, reserva)
        except CambioNoPermitido as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
        nombre = s.scalar(select(Cliente.nombre).where(Cliente.id == reserva.cliente_id))
        actividad.registrar(
            s,
            negocio.id,
            actividad.jugador(nombre or "Jugador"),
            "reservas",
            "cancelada_por_jugador",
            f"Canceló su reserva: {actividad.la_reserva(s, negocio, reserva, con_nombre=False)}"
            + (" (se le devuelve la seña)" if pago is not None else ""),
            recurso_id=reserva.recurso_id,
            entidad="reserva",
            entidad_id=reserva.id,
        )
        s.commit()
        if pago is not None:
            devolver(s, negocio, pago, proveedor_para(negocio))
        if confirmada:  # una pendiente de pago que se cancela no le importa al dueño
            tareas.add_task(avisos.reserva_cancelada, negocio.id, reserva.id)
        return _publica(s, negocio, reserva)


@router.post("/{reserva_id}/cambiar")
def cambiar_horario(
    slug: str,
    reserva_id: uuid.UUID,
    datos: esquemas.CambioDeHorario,
    session: SesionPublica,
    tareas: BackgroundTasks,
) -> esquemas.ReservaPublica:
    """Una vez, con la anticipación de la política. La seña pagada se mantiene."""
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        reserva = _del_jugador(s, negocio, reserva_id, datos.telefono)
        antes = reserva.inicio
        try:
            cambiar_como_jugador(
                s, negocio, reserva, inicio=datos.inicio, recurso_id=datos.recurso_id
            )
        except CambioNoPermitido as error:
            raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
        except TurnoNoDisponible as error:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Ese horario ya no está disponible. Elegí otro."
            ) from error
        except TurnoInvalido as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        nombre = s.scalar(select(Cliente.nombre).where(Cliente.id == reserva.cliente_id))
        actividad.registrar(
            s,
            negocio.id,
            actividad.jugador(nombre or "Jugador"),
            "reservas",
            "horario_cambiado_por_jugador",
            f"Cambió el horario de su reserva del {actividad.cuando(negocio, antes)} al "
            f"{actividad.la_reserva(s, negocio, reserva, con_nombre=False)}",
            recurso_id=reserva.recurso_id,
            entidad="reserva",
            entidad_id=reserva.id,
            antes={"inicio": antes},
            despues={"inicio": reserva.inicio},
        )
        s.commit()
        tareas.add_task(avisos.horario_cambiado, negocio.id, reserva.id, antes)
        return _publica(s, negocio, reserva)


@router.post("/{reserva_id}/simular-pago")
def simular_pago(
    slug: str, reserva_id: uuid.UUID, session: SesionPublica, tareas: BackgroundTasks
) -> esquemas.ReservaPublica:
    """SOLO DESARROLLO: acredita un pago aprobado por el mismo camino que el webhook."""
    negocio = buscar_negocio(session, slug)
    proveedor = proveedor_para(negocio)
    if not isinstance(proveedor, ProveedorSimulado):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa reserva.")
    with sesion_de_negocio(negocio.id) as s:
        reserva = _buscar(s, negocio, reserva_id)
        # Como con Mercado Pago: el cobro vence junto con la reserva.
        if reserva.estado != "pendiente_pago":
            s.commit()
            raise HTTPException(status.HTTP_409_CONFLICT, "Esta reserva ya no se puede pagar.")
        resultado = acreditar_pago(s, negocio, ProveedorSimulado.pago_aprobado(reserva))
        if resultado is not Resultado.CONFIRMADA:
            s.rollback()
            raise HTTPException(status.HTTP_409_CONFLICT, "Esta reserva ya no se puede pagar.")
        s.commit()
        tareas.add_task(avisos.reserva_confirmada, negocio.id, reserva.id)
        return _publica(s, negocio, reserva)
