"""Feriados y días especiales: la configuración de una fecha gana sobre el horario
habitual de ese día de la semana.

Se aplica donde se arman los turnos de un día (`disponibilidad.turnos_de_canchas`), así
la página, el asistente, la carga a mano y los turnos fijos ven lo mismo. Un turno es del
día de su franja (el de la 01:00 de una franja que empieza el feriado es del feriado). Las
reservas ya hechas no se tocan: la agenda las sigue mostrando."""

import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.dia_especial import DiaEspecial
from app.services.turnos import Turno

CENTAVOS = Decimal("0.01")


def del_dia(session: Session, negocio_id: uuid.UUID, fecha: date) -> DiaEspecial | None:
    return session.scalar(
        select(DiaEspecial).where(DiaEspecial.negocio_id == negocio_id, DiaEspecial.fecha == fecha)
    )


def _precio(dia: DiaEspecial, precio: Decimal | None) -> Decimal | None:
    if precio is None or dia.precio_modo == "normal" or dia.precio_valor is None:
        return precio
    if dia.precio_modo == "fijo":
        return dia.precio_valor
    ajustado = precio * (1 + dia.precio_valor / 100)
    return max(Decimal("0"), ajustado).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


def aplicar(dia: DiaEspecial | None, turnos: list[Turno], fecha: date, zona) -> list[Turno]:
    """Los turnos de `fecha` con la configuración del día especial (si hay)."""
    if dia is None:
        return turnos
    if dia.cerrado:
        return []
    if dia.desde is not None and dia.hasta is not None:
        abre = datetime.combine(fecha, dia.desde, tzinfo=zona)
        cierra = datetime.combine(fecha, dia.hasta, tzinfo=zona)
        if dia.hasta <= dia.desde:
            cierra += timedelta(days=1)
        turnos = [t for t in turnos if t.inicio >= abre and t.fin <= cierra]
    if dia.precio_modo != "normal" and dia.precio_valor is not None:
        turnos = [
            replace(
                t,
                precio=_precio(dia, t.precio),
                # Con precio fijo no hay precio en efectivo aparte.
                precio_efectivo=None
                if dia.precio_modo == "fijo"
                else _precio(dia, t.precio_efectivo),
            )
            for t in turnos
        ]
    return turnos


def adicional_disponible(
    session: Session, negocio_id: uuid.UUID, fecha: date, adicional_id: uuid.UUID
) -> bool:
    dia = del_dia(session, negocio_id, fecha)
    return dia is None or str(adicional_id) not in (dia.adicionales_off or [])


def cumpleanos_disponibles(session: Session, negocio_id: uuid.UUID, fecha: date) -> bool:
    dia = del_dia(session, negocio_id, fecha)
    return dia is None or (dia.cumpleanos and not dia.cerrado)
