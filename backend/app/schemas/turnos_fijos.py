"""El jugador gestiona su turno fijo desde la página del complejo."""

import uuid
from datetime import datetime, time
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Nombre = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class Identificacion(BaseModel):
    """Los datos del titular y del turno: tienen que coincidir con uno que cargó el complejo."""

    nombre: Nombre
    apellido: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    telefono: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=40)]
    dia_semana: Annotated[int, Field(ge=0, le=6)]
    hora: time


class ConToken(BaseModel):
    token: Annotated[str, StringConstraints(max_length=1000)]


class Liberacion(ConToken):
    reserva_id: uuid.UUID


class PedidoDeCambio(ConToken):
    dia_semana: Annotated[int, Field(ge=0, le=6)]
    hora: time
    comentario: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class FechaDelTurno(BaseModel):
    id: uuid.UUID
    inicio: datetime
    # Si se puede liberar, y si no, por qué ("Falta poco: …").
    puede_liberar: bool
    motivo: str | None = None


class MiTurnoFijo(BaseModel):
    token: str
    titular: str  # solo el nombre de pila
    cancha: str
    deporte: str
    dia_semana: int
    hora: str
    activo: bool
    proximas: list[FechaDelTurno]
    liberaciones_mes: int
    # Reglas del complejo (0: sin límite).
    max_liberaciones_mes: int
    horas_para_liberar: int
    cambio_de_horario: bool
    condiciones: str | None
