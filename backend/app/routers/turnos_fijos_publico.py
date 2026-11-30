"""El jugador gestiona su turno fijo desde la página del complejo, sin llamar a nadie:
libera una fecha o lo da de baja, con las reglas que puso el complejo.

Para entrar pone su nombre, apellido, teléfono, el día y la hora del turno: tienen que
coincidir con uno que cargó el complejo. Recibe un token firmado de 15 minutos para las
acciones. Hay un tope de intentos fallidos por conexión, así nadie prueba teléfonos al azar."""

import threading
import uuid
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from sqlalchemy import select

from app.db import sesion_de_negocio
from app.models import Cliente, Deporte, Negocio, Recurso, Reserva, TurnoFijo
from app.routers.publico import buscar_negocio
from app.routers.reservas_online import SesionPublica, _conexion
from app.schemas import turnos_fijos as esquemas
from app.services import actividad, avisos
from app.services.auth import TokenInvalido, firmar_token, leer_token
from app.services.cancelaciones import cancelar
from app.services.disponibilidad import ahora, hoy_en_el_negocio, zona_del_negocio
from app.services.turnos_fijos import dar_de_baja, identificar, liberaciones_del_mes

router = APIRouter(prefix="/publico/complejos/{slug}/turnos-fijos", tags=["turnos fijos"])

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábados", "domingos"]
DURACION_DEL_TOKEN = timedelta(minutes=15)
MAX_INTENTOS_FALLIDOS = 8  # por conexión y por día
_fallidos: Counter = Counter()
_candado = threading.Lock()


def _contar_fallido(conexion: str, negocio: Negocio) -> None:
    clave = (conexion, hoy_en_el_negocio(negocio))
    with _candado:
        _fallidos[clave] += 1


def _demasiados_intentos(conexion: str, negocio: Negocio) -> bool:
    with _candado:
        return _fallidos[(conexion, hoy_en_el_negocio(negocio))] >= MAX_INTENTOS_FALLIDOS


def _token(negocio: Negocio, fijo: TurnoFijo) -> str:
    return firmar_token(
        "turno_fijo", {"negocio": str(negocio.id), "fijo": str(fijo.id)}, DURACION_DEL_TOKEN
    )


def _del_token(s, negocio: Negocio, token: str) -> TurnoFijo:
    try:
        datos = leer_token(token, "turno_fijo")
    except TokenInvalido as error:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Pasó mucho tiempo: volvé a ingresar tus datos."
        ) from error
    if datos.get("negocio") != str(negocio.id):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Volvé a ingresar tus datos.")
    fijo = s.scalar(
        select(TurnoFijo)
        .where(TurnoFijo.id == uuid.UUID(datos["fijo"]), TurnoFijo.negocio_id == negocio.id)
        .with_for_update()
    )
    if fijo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos ese turno fijo.")
    return fijo


def _por_que_no(s, negocio: Negocio, fijo: TurnoFijo, reserva: Reserva) -> str | None:
    """Por qué no se puede liberar esa fecha (None: se puede)."""
    if reserva.inicio - timedelta(hours=negocio.tf_horas_para_liberar) < ahora():
        return (
            f"Se libera con {negocio.tf_horas_para_liberar} horas de anticipación: "
            "para esta fecha avisale al complejo."
        )
    maximo = negocio.tf_max_liberaciones_mes
    dia = reserva.inicio.astimezone(zona_del_negocio(negocio)).date()
    if maximo and liberaciones_del_mes(s, negocio, fijo, dia) >= maximo:
        return f"Ya liberaste {maximo} {'fecha' if maximo == 1 else 'fechas'} ese mes."
    return None


def _mi_turno(s, negocio: Negocio, fijo: TurnoFijo) -> esquemas.MiTurnoFijo:
    cliente = s.get(Cliente, fijo.cliente_id)
    cancha, deporte = s.execute(
        select(Recurso.nombre, Deporte.nombre)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.id == fijo.recurso_id)
    ).one()
    proximas = s.scalars(
        select(Reserva)
        .where(
            Reserva.turno_fijo_id == fijo.id,
            Reserva.estado == "confirmada",
            Reserva.inicio > ahora(),
        )
        .order_by(Reserva.inicio)
        .limit(8)
    ).all()
    fechas = []
    for r in proximas:
        motivo = _por_que_no(s, negocio, fijo, r)
        fechas.append(
            esquemas.FechaDelTurno(
                id=r.id, inicio=r.inicio, puede_liberar=motivo is None, motivo=motivo
            )
        )
    return esquemas.MiTurnoFijo(
        token=_token(negocio, fijo),
        titular=cliente.nombre.split()[0],
        cancha=cancha,
        deporte=deporte,
        dia_semana=fijo.dia_semana,
        hora=fijo.desde.strftime("%H:%M"),
        activo=fijo.activo,
        proximas=fechas,
        liberaciones_mes=liberaciones_del_mes(s, negocio, fijo, hoy_en_el_negocio(negocio)),
        max_liberaciones_mes=negocio.tf_max_liberaciones_mes,
        horas_para_liberar=negocio.tf_horas_para_liberar,
        cambio_de_horario=negocio.tf_cambio_de_horario,
        condiciones=negocio.tf_condiciones,
    )


@router.post("/identificar")
def identificarse(
    slug: str, datos: esquemas.Identificacion, request: Request, session: SesionPublica
) -> esquemas.MiTurnoFijo:
    negocio = buscar_negocio(session, slug)
    conexion = _conexion(request)
    if _demasiados_intentos(conexion, negocio):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Probaste muchas veces. Escribile al complejo o volvé a intentar mañana.",
        )
    with sesion_de_negocio(negocio.id) as s:
        fijo = identificar(
            s,
            negocio,
            nombre=datos.nombre,
            apellido=datos.apellido,
            telefono=datos.telefono,
            dia_semana=datos.dia_semana,
            desde=datos.hora.replace(second=0, microsecond=0),
        )
        if fijo is None:
            _contar_fallido(conexion, negocio)
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "No encontramos un turno fijo con esos datos. Revisá el día, la hora y el "
                "teléfono con el que te anotó el complejo.",
            )
        return _mi_turno(s, negocio, fijo)


@router.post("/ver")
def ver(slug: str, datos: esquemas.ConToken, session: SesionPublica) -> esquemas.MiTurnoFijo:
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        return _mi_turno(s, negocio, _del_token(s, negocio, datos.token))


def _titular(s, fijo: TurnoFijo) -> str:
    cliente = s.get(Cliente, fijo.cliente_id)
    return cliente.nombre if cliente else "Jugador"


@router.post("/liberar")
def liberar_fecha(
    slug: str, datos: esquemas.Liberacion, session: SesionPublica, tareas: BackgroundTasks
) -> esquemas.MiTurnoFijo:
    """Cancela solo esa fecha: las demás siguen reservadas y el turno queda libre para otro."""
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        fijo = _del_token(s, negocio, datos.token)
        reserva = s.scalar(
            select(Reserva)
            .where(
                Reserva.id == datos.reserva_id,
                Reserva.turno_fijo_id == fijo.id,
                Reserva.estado == "confirmada",
                Reserva.inicio > ahora(),
            )
            .with_for_update()
        )
        if reserva is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Esa fecha ya no está reservada.")
        motivo = _por_que_no(s, negocio, fijo, reserva)
        if motivo:
            raise HTTPException(status.HTTP_409_CONFLICT, motivo)
        cancelar(s, negocio, reserva, devolver_sena=False, por="jugador")
        nombre = _titular(s, fijo)
        cuando = actividad.cuando(negocio, reserva.inicio)
        actividad.registrar(
            s,
            negocio.id,
            actividad.jugador(nombre),
            "turnos_fijos",
            "fecha_liberada",
            f"Liberó la fecha del {cuando} de su turno fijo",
            recurso_id=reserva.recurso_id,
            entidad="reserva",
            entidad_id=reserva.id,
        )
        s.commit()
        tareas.add_task(
            avisos.turno_fijo,
            negocio.id,
            f"{nombre} liberó su turno fijo del {cuando}",
            ["Ese turno quedó libre en tu página para que lo reserve otro jugador.",
             "Las demás fechas de su turno fijo siguen reservadas."],
        )  # fmt: skip
        return _mi_turno(s, negocio, fijo)


@router.post("/baja")
def dar_de_baja_el_turno(
    slug: str, datos: esquemas.ConToken, session: SesionPublica, tareas: BackgroundTasks
) -> esquemas.MiTurnoFijo:
    """Deja el turno fijo: se liberan todas las fechas que vienen (las pasadas quedan)."""
    negocio = buscar_negocio(session, slug)
    with sesion_de_negocio(negocio.id) as s:
        fijo = _del_token(s, negocio, datos.token)
        if not fijo.activo:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ese turno fijo ya está dado de baja.")
        liberadas = dar_de_baja(s, fijo, "jugador")
        nombre = _titular(s, fijo)
        turno = f"{DIAS[fijo.dia_semana]} a las {fijo.desde:%H:%M}"
        actividad.registrar(
            s,
            negocio.id,
            actividad.jugador(nombre),
            "turnos_fijos",
            "turno_fijo_dejado",
            f"Dio de baja su turno fijo de los {turno}",
            recurso_id=fijo.recurso_id,
            entidad="turno_fijo",
            entidad_id=fijo.id,
        )
        s.commit()
        tareas.add_task(
            avisos.turno_fijo,
            negocio.id,
            f"{nombre} dejó su turno fijo de los {turno}",
            [f"Se liberaron {liberadas} {'fecha' if liberadas == 1 else 'fechas'} que venían "
             "y ya se pueden reservar desde tu página."],
        )  # fmt: skip
        return _mi_turno(s, negocio, fijo)


@router.post("/pedir-cambio", status_code=status.HTTP_202_ACCEPTED)
def pedir_cambio(
    slug: str, datos: esquemas.PedidoDeCambio, session: SesionPublica, tareas: BackgroundTasks
) -> dict[str, str]:
    """El jugador pide pasar su turno fijo a otro día u hora: le llega al dueño, que decide."""
    negocio = buscar_negocio(session, slug)
    if not negocio.tf_cambio_de_horario:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Este complejo no toma pedidos de cambio por acá."
        )
    with sesion_de_negocio(negocio.id) as s:
        fijo = _del_token(s, negocio, datos.token)
        nombre = _titular(s, fijo)
        cliente = s.get(Cliente, fijo.cliente_id)
        antes = f"los {DIAS[fijo.dia_semana]} a las {fijo.desde:%H:%M}"
        pedido = f"los {DIAS[datos.dia_semana]} a las {datos.hora:%H:%M}"
        actividad.registrar(
            s,
            negocio.id,
            actividad.jugador(nombre),
            "turnos_fijos",
            "cambio_pedido",
            f"Pidió pasar su turno fijo de {antes} a {pedido}"
            + (f" ({datos.comentario})" if datos.comentario else ""),
            recurso_id=fijo.recurso_id,
            entidad="turno_fijo",
            entidad_id=fijo.id,
        )
        s.commit()
    tareas.add_task(
        avisos.turno_fijo,
        negocio.id,
        f"{nombre} pide cambiar su turno fijo",
        [f"Hoy juega {antes} y le gustaría pasarlo a {pedido}.",
         *([f"Comentario: {datos.comentario}"] if datos.comentario else []),
         f"Si te sirve, cambialo desde Agenda → Fijos y avisale al {cliente.telefono}."],
    )  # fmt: skip
    return {"mensaje": "Listo: le avisamos al complejo. Te van a contactar para confirmarlo."}
