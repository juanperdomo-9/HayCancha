"""Feriados y días especiales de cada complejo (panel)."""

import uuid
from datetime import date, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints


class ConfiguracionDelDia(BaseModel):
    """Lo que cambia ese día. Sin horario: el habitual. Precio normal, fijo por turno o con
    un porcentaje (+20 / -15)."""

    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    cerrado: bool = False
    desde: time | None = None
    hasta: time | None = None
    precio_modo: Literal["normal", "fijo", "porcentaje"] = "normal"
    precio_valor: Annotated[Decimal, Field(ge=-90, max_digits=12, decimal_places=2)] | None = None
    adicionales_off: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    cumpleanos: bool = True
    nota: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class DiaDelCalendario(BaseModel):
    fecha: date
    nombre: str
    # nacional (del calendario de feriados) o propio (lo agregó el complejo).
    origen: Literal["nacional", "propio"]
    tipo: str | None = None  # inamovible, trasladable o no_laborable (los nacionales)
    configurado: bool
    cerrado: bool = False
    desde: time | None = None
    hasta: time | None = None
    precio_modo: str = "normal"
    precio_valor: Decimal | None = None
    adicionales_off: list[str] = []
    cumpleanos: bool = True
    nota: str | None = None
    # Reservas activas que ya hay ese día (no se tocan al cambiar la configuración).
    reservas: int = 0
