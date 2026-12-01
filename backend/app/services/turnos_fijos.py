"""Turnos fijos de juego: un cliente que juega todas las semanas en la misma cancha y hora.

Se guardan como reservas confirmadas de verdad para las próximas semanas (DIAS_ADELANTE),
así se manejan igual que cualquier otra (seña en efectivo, si vino, saldo) y suman a las
métricas. Liberar un día es cancelar esa reserva; dar de baja el turno fijo cancela las
que vienen. La tarea periódica va creando las semanas siguientes.
"""

import hmac
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Cliente, Deporte, Negocio, Recurso, Reserva, TurnoFijo
from app.services.disponibilidad import ahora, hoy_en_el_negocio, zona_del_negocio
from app.services.reservas import (
    DatosCliente,
    TurnoInvalido,
    TurnoNoDisponible,
    reservar,
    turno_de_la_cancha,
)

DIAS_ADELANTE = 30


@dataclass
class Generadas:
    creadas: int = 0
    # Fechas que no se pudieron reservar (ya estaban ocupadas o bloqueadas).
    omitidas: list[datetime] = field(default_factory=list)
    # La primera reserva creada (la del próximo partido), si hubo alguna.
    primera: Reserva | None = None


def inicio_en(
    session: Session, negocio: Negocio, cancha: Recurso, dia: date, hora
) -> datetime | None:
    """El inicio del turno de ese día a esa hora. Si la franja pasa la medianoche, el turno
    de "el viernes a la 1" empieza el sábado a la 1."""
    zona = zona_del_negocio(negocio)
    # De madrugada, primero el turno de la franja de ese día que sigue al día siguiente
    # (como lo muestra la agenda).
    fechas = (dia + timedelta(days=1), dia) if hora.hour < 6 else (dia,)
    for fecha in fechas:
        turno = turno_de_la_cancha(
            session, negocio, cancha, datetime.combine(fecha, hora, tzinfo=zona)
        )
        if turno is not None:
            return turno.inicio
    return None


def generar(
    session: Session, negocio: Negocio, fijo: TurnoFijo, hasta: date | None = None
) -> Generadas:
    """Crea las reservas del turno fijo que faltan hasta `hasta` (sin commit)."""
    hoy = hoy_en_el_negocio(negocio)
    hasta = hasta or hoy + timedelta(days=DIAS_ADELANTE)
    dia = max(hoy, fijo.generado_hasta + timedelta(days=1) if fijo.generado_hasta else hoy)
    cancha = session.get(Recurso, fijo.recurso_id)
    cliente = session.get(Cliente, fijo.cliente_id)
    deporte = session.scalar(select(Deporte.codigo).where(Deporte.id == cancha.deporte_id))
    resultado = Generadas()
    while dia <= hasta:
        if dia.weekday() == fijo.dia_semana:
            inicio = inicio_en(session, negocio, cancha, dia, fijo.desde)
            if inicio is not None and inicio > ahora():
                try:
                    reserva = reservar(
                        session,
                        negocio,
                        deporte_codigo=deporte,
                        inicio=inicio,
                        recurso_id=cancha.id,
                        cliente=DatosCliente(cliente.nombre, cliente.telefono, cliente.email),
                        origen="panel",
                        estado="confirmada",
                        cobrar_sena=False,
                    )
                    reserva.turno_fijo_id = fijo.id
                    session.flush()
                    resultado.creadas += 1
                    resultado.primera = resultado.primera or reserva
                except (TurnoNoDisponible, TurnoInvalido):
                    resultado.omitidas.append(inicio)
        dia += timedelta(days=1)
    fijo.generado_hasta = hasta
    return resultado


# Quién cancela las fechas que vienen según el motivo de la baja.
CANCELADA_POR = {"complejo": "complejo", "jugador": "jugador", "faltas": "sistema"}


def _cancelar_las_que_vienen(session: Session, fijo: TurnoFijo, por: str) -> int:
    canceladas = session.execute(
        update(Reserva)
        .where(
            Reserva.negocio_id == fijo.negocio_id,
            Reserva.turno_fijo_id == fijo.id,
            Reserva.estado == "confirmada",
            Reserva.inicio > ahora(),
        )
        .values(estado="cancelada", cancelada_por=por)
    )
    session.flush()
    return canceladas.rowcount


def dar_de_baja(session: Session, fijo: TurnoFijo, motivo: str = "complejo") -> int:
    """Libera para siempre: cancela las reservas que vienen y no crea más. Las pasadas
    quedan como historial."""
    fijo.activo = False
    fijo.baja_a, fijo.motivo_baja = ahora(), motivo
    return _cancelar_las_que_vienen(session, fijo, CANCELADA_POR[motivo])


def reactivar(session: Session, negocio: Negocio, fijo: TurnoFijo) -> Generadas:
    """Vuelve a reservar las semanas que vienen. Las faltas se cuentan de nuevo desde hoy."""
    fijo.activo = True
    fijo.baja_a = fijo.motivo_baja = None
    fijo.faltas_desde = hoy_en_el_negocio(negocio)
    fijo.generado_hasta = None
    return generar(session, negocio, fijo)


def regenerar(session: Session, negocio: Negocio, fijo: TurnoFijo) -> Generadas:
    """Después de cambiarle el día, la hora o la cancha: cancela las fechas que vienen (las
    del horario viejo) y las vuelve a crear con el nuevo."""
    _cancelar_las_que_vienen(session, fijo, "complejo")
    fijo.generado_hasta = None
    return generar(session, negocio, fijo)


def _medianoche(dia: date, negocio: Negocio) -> datetime:
    return datetime.combine(dia, time(0), zona_del_negocio(negocio))


def liberaciones_del_mes(session: Session, negocio: Negocio, fijo: TurnoFijo, dia: date) -> int:
    """Cuántas fechas liberó el jugador en el mes de `dia`."""
    inicio = dia.replace(day=1)
    fin = (inicio + timedelta(days=32)).replace(day=1)
    return session.scalar(
        select(func.count())
        .select_from(Reserva)
        .where(
            Reserva.negocio_id == negocio.id,
            Reserva.turno_fijo_id == fijo.id,
            Reserva.estado == "cancelada",
            Reserva.cancelada_por == "jugador",
            Reserva.inicio >= _medianoche(inicio, negocio),
            Reserva.inicio < _medianoche(fin, negocio),
        )
    )


def faltas(session: Session, negocio: Negocio, fijo: TurnoFijo) -> int:
    """Faltas sin aviso desde el alta o la última reactivación."""
    desde = fijo.faltas_desde or fijo.creado_a.astimezone(zona_del_negocio(negocio)).date()
    return session.scalar(
        select(func.count())
        .select_from(Reserva)
        .where(
            Reserva.negocio_id == negocio.id,
            Reserva.turno_fijo_id == fijo.id,
            Reserva.asistencia == "no_vino",
            Reserva.inicio >= _medianoche(desde, negocio),
        )
    )


def al_marcar_falta(session: Session, negocio: Negocio, fijo: TurnoFijo) -> str | None:
    """Después de marcar "no vino" en una fecha del turno fijo: si llegó al límite de faltas
    del complejo, aplica lo que el complejo eligió. Devuelve "dado_de_baja", "aviso" o None
    (sin commit; el email lo manda quien llama)."""
    limite = negocio.tf_max_faltas
    if not limite or not fijo.activo:
        return None
    cantidad = faltas(session, negocio, fijo)
    if cantidad < limite:
        return None
    if negocio.tf_al_limite == "dar_de_baja":
        dar_de_baja(session, fijo, "faltas")
        return "dado_de_baja"
    return "aviso" if cantidad == limite else None


def _palabras(texto: str) -> list[str]:
    sin_tildes = unicodedata.normalize("NFKD", texto.lower())
    letras = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return "".join(c if c.isalpha() else " " for c in letras).split()


def es_el_titular(nombre_guardado: str, nombre: str, apellido: str) -> bool:
    """El nombre que escribe el jugador contra el del turno fijo, sin tildes ni mayúsculas:
    tiene que coincidir el primer nombre y, si el complejo cargó el apellido, también."""
    guardado = _palabras(nombre_guardado)
    escrito_nombre, escrito_apellido = _palabras(nombre), _palabras(apellido)
    if not guardado or not escrito_nombre or escrito_nombre[0] != guardado[0]:
        return False
    if len(guardado) > 1:
        return any(p in guardado[1:] for p in escrito_apellido)
    return True


def identificar(
    session: Session,
    negocio: Negocio,
    *,
    nombre: str,
    apellido: str,
    telefono: str,
    dia_semana: int,
    desde: time,
) -> TurnoFijo | None:
    """El turno fijo activo de ese teléfono, ese día y esa hora, si el nombre coincide."""
    from app.services.reservas import normalizar_telefono

    candidatos = session.execute(
        select(TurnoFijo, Cliente)
        .join(Cliente, Cliente.id == TurnoFijo.cliente_id)
        .where(
            TurnoFijo.negocio_id == negocio.id,
            TurnoFijo.activo,
            TurnoFijo.dia_semana == dia_semana,
            TurnoFijo.desde == desde,
        )
    ).all()
    escrito = normalizar_telefono(telefono)
    for fijo, cliente in candidatos:
        if hmac.compare_digest(cliente.telefono, escrito) and es_el_titular(
            cliente.nombre, nombre, apellido
        ):
            return fijo
    return None


def completar_todos(session_admin: Session) -> int:
    """Para la tarea periódica: crea las semanas que faltan de todos los turnos fijos."""
    from app.db import sesion_de_negocio

    # Los complejos archivados o inactivos no siguen creando reservas.
    negocio_ids = set(
        session_admin.scalars(
            select(TurnoFijo.negocio_id)
            .join(Negocio, Negocio.id == TurnoFijo.negocio_id)
            .where(TurnoFijo.activo, Negocio.activo)
        ).all()
    )
    creadas = 0
    for negocio_id in negocio_ids:
        with sesion_de_negocio(negocio_id) as s:
            negocio = s.get(Negocio, negocio_id)
            for fijo in s.scalars(
                select(TurnoFijo).where(TurnoFijo.negocio_id == negocio_id, TurnoFijo.activo)
            ):
                creadas += generar(s, negocio, fijo).creadas
            s.commit()
    return creadas
