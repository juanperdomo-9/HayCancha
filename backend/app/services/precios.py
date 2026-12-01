"""Precios con fecha de vigencia: al cambiar precios desde una fecha, las reservas ya
hechas desde esa fecha toman el precio nuevo. La seña no cambia (la pagada se conserva y
la pendiente ya tiene su link de pago armado): el saldo se recalcula solo. No se cobra ni
se devuelve nada automáticamente."""

import uuid
from datetime import date, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Negocio, Recurso, Reserva
from app.services.disponibilidad import ahora, zona_del_negocio


def reservas_por_revisar(
    session: Session, negocio: Negocio, canchas: set[uuid.UUID], desde: date
) -> list[Reserva]:
    """Las reservas activas de esas canchas desde esa fecha (sin cumpleaños: tienen precio
    cerrado) que todavía no empezaron."""
    momento = max(ahora(), datetime.combine(desde, time(0), zona_del_negocio(negocio)))
    return session.scalars(
        select(Reserva).where(
            Reserva.negocio_id == negocio.id,
            Reserva.recurso_id.in_(canchas),
            Reserva.estado.in_(("pendiente_pago", "confirmada")),
            Reserva.cliente_id.is_not(None),
            Reserva.cumpleanos_id.is_(None),
            Reserva.inicio >= momento,
        )
    ).all()


def actualizar_reservas(
    session: Session, negocio: Negocio, canchas: set[uuid.UUID], desde: date
) -> int:
    """Les pone el precio que rige ahora a las reservas ya hechas desde `desde` (también las
    de los turnos fijos). Las que ya no caen en un turno de los horarios nuevos quedan como
    estaban. Devuelve cuántas cambiaron."""
    from app.services.reservas import turno_de_la_cancha

    cambiadas = 0
    por_id: dict[uuid.UUID, Recurso] = {}
    for reserva in reservas_por_revisar(session, negocio, canchas, desde):
        cancha = por_id.get(reserva.recurso_id) or session.get(Recurso, reserva.recurso_id)
        por_id[reserva.recurso_id] = cancha
        turno = turno_de_la_cancha(session, negocio, cancha, reserva.inicio)
        if turno is None or turno.fin != reserva.fin:
            continue
        if (turno.precio, turno.precio_efectivo) != (reserva.precio, reserva.precio_efectivo):
            reserva.precio, reserva.precio_efectivo = turno.precio, turno.precio_efectivo
            cambiadas += 1
    session.flush()
    return cambiadas
