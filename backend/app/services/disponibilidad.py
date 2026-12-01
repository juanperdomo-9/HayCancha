"""Qué turnos quedan libres en un negocio, por deporte y día."""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models import ESTADOS_QUE_OCUPAN, Deporte, Horario, Negocio, Recurso, Reserva
from app.models.horario import vigente_en
from app.services.sena import calcular_sena, cargo_de_servicio
from app.services.turnos import Turno, se_superponen, turnos_del_dia


@dataclass
class CanchaLibre:
    recurso: Recurso
    precio: Decimal
    sena: Decimal
    precio_efectivo: Decimal | None = None
    cargo_servicio: Decimal = Decimal("0.00")


@dataclass
class TurnoDisponible:
    inicio: datetime
    fin: datetime
    canchas_total: int
    libres: list[CanchaLibre] = field(default_factory=list)

    @property
    def precio(self) -> Decimal | None:
        """El más barato de las canchas libres (casi siempre todas cuestan lo mismo)."""
        return min((c.precio for c in self.libres), default=None)


def ahora() -> datetime:
    return datetime.now(UTC)


def zona_del_negocio(negocio: Negocio) -> ZoneInfo:
    return ZoneInfo(negocio.zona_horaria)


def hoy_en_el_negocio(negocio: Negocio) -> date:
    return ahora().astimezone(zona_del_negocio(negocio)).date()


def canchas_del_deporte(
    session: Session, negocio_id: uuid.UUID, deporte_codigo: str
) -> list[Recurso]:
    """Canchas activas de un deporte del negocio."""
    return list(
        session.scalars(
            select(Recurso)
            .join(Deporte, Deporte.id == Recurso.deporte_id)
            .where(
                Recurso.negocio_id == negocio_id, Deporte.codigo == deporte_codigo, Recurso.activo
            )
            .order_by(Recurso.orden, Recurso.nombre)
        )
    )


def reservas_que_ocupan(
    session: Session,
    negocio_id: uuid.UUID,
    recurso_ids: list[uuid.UUID],
    desde: datetime,
    hasta: datetime,
) -> list[Reserva]:
    """Reservas activas que tocan el intervalo. Una pendiente de pago con vence_a pasado
    ya no ocupa, aunque el job todavía no la haya marcado como vencida."""
    return list(
        session.scalars(
            select(Reserva).where(
                Reserva.negocio_id == negocio_id,
                Reserva.recurso_id.in_(recurso_ids),
                Reserva.estado.in_(ESTADOS_QUE_OCUPAN),
                or_(
                    Reserva.estado != "pendiente_pago",
                    Reserva.vence_a.is_(None),
                    Reserva.vence_a > ahora(),
                ),
                and_(Reserva.inicio < hasta, Reserva.fin > desde),
            )
        )
    )


def turnos_de_canchas(
    session: Session, negocio: Negocio, canchas: list[Recurso], fecha: date, crudo: bool = False
) -> list[Turno]:
    """Los turnos de `fecha` según los horarios, con lo que diga el feriado o día especial
    de esa fecha (cerrado, horario o precio especial). `crudo`: sin el día especial."""
    from app.services import dias_especiales

    if not canchas:
        return []
    franjas = session.scalars(
        select(Horario).where(
            Horario.negocio_id == negocio.id,
            Horario.recurso_id.in_([c.id for c in canchas]),
            Horario.dia_semana == fecha.weekday(),
            vigente_en(fecha),
        )
    )
    zona = zona_del_negocio(negocio)
    turnos = sorted(turnos_del_dia(franjas, fecha, zona), key=lambda t: (t.inicio, t.fin))
    if crudo:
        return turnos
    return dias_especiales.aplicar(
        dias_especiales.del_dia(session, negocio.id, fecha), turnos, fecha, zona
    )


def disponibilidad(
    session: Session, negocio: Negocio, deporte_codigo: str, fecha: date
) -> list[TurnoDisponible]:
    """Turnos del día para un deporte, agrupando las canchas que tienen el mismo horario.
    Incluye los completos (sin canchas libres) y omite los que ya empezaron."""
    canchas = canchas_del_deporte(session, negocio.id, deporte_codigo)
    turnos = turnos_de_canchas(session, negocio, canchas, fecha)
    if not turnos:
        return []

    por_id = {c.id: c for c in canchas}
    reservas = reservas_que_ocupan(
        session, negocio.id, list(por_id), turnos[0].inicio, max(t.fin for t in turnos)
    )
    ocupacion: dict[uuid.UUID, list[Reserva]] = defaultdict(list)
    for reserva in reservas:
        ocupacion[reserva.recurso_id].append(reserva)

    from app.services.bloqueos_fijos import bloqueo_en, ocurrencias

    fijos = ocurrencias(
        session, negocio, list(por_id), turnos[0].inicio, max(t.fin for t in turnos)
    )
    momento = ahora()
    # Online solo se reserva con la anticipación mínima del complejo (el dueño igual carga a
    # mano turnos de último momento desde la agenda).
    primero = momento + timedelta(hours=negocio.horas_anticipacion or 0)
    agrupados: dict[tuple[datetime, datetime], TurnoDisponible] = {}
    for turno in turnos:
        if turno.inicio <= primero:
            continue
        grupo = agrupados.setdefault(
            (turno.inicio, turno.fin), TurnoDisponible(turno.inicio, turno.fin, 0)
        )
        grupo.canchas_total += 1
        ocupada = (
            any(
                se_superponen(turno.inicio, turno.fin, r.inicio, r.fin)
                for r in ocupacion[turno.recurso_id]
            )
            or bloqueo_en(fijos, turno.recurso_id, turno.inicio, turno.fin) is not None
        )
        if not ocupada:
            grupo.libres.append(
                CanchaLibre(
                    por_id[turno.recurso_id],
                    turno.precio,
                    sena := calcular_sena(negocio, turno.precio),
                    turno.precio_efectivo,
                    cargo_de_servicio(negocio.cargo_servicio_pct, sena),
                )
            )

    orden = {c.id: i for i, c in enumerate(canchas)}
    for grupo in agrupados.values():
        grupo.libres.sort(key=lambda c: orden[c.recurso.id])
    return list(agrupados.values())


def proximo_turno_libre(
    session: Session, negocio: Negocio, deportes: list[str], dias: int = 7
) -> TurnoDisponible | None:
    """El primer turno con alguna cancha libre, mirando hasta `dias` días para adelante."""
    hoy = hoy_en_el_negocio(negocio)
    for i in range(dias):
        fecha = hoy + timedelta(days=i)
        candidatos = [
            t
            for codigo in deportes
            for t in disponibilidad(session, negocio, codigo, fecha)
            if t.libres
        ]
        if candidatos:
            return min(candidatos, key=lambda t: t.inicio)
    return None
