"""La agenda del panel: la usan el dueño y los empleados."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

Origen = Literal["web", "panel", "bot"]
Estado = Literal["pendiente_pago", "confirmada", "vencida", "cancelada", "bloqueada"]


class ReservaEnAgenda(BaseModel):
    id: uuid.UUID
    estado: Estado
    cliente: str | None
    precio: Decimal | None
    sena: Decimal
    sena_en_efectivo: bool
    saldo: Decimal
    saldo_cobrado: bool
    # Si el complejo tiene precio en efectivo: lo que falta pagando así, y si se cobró así.
    saldo_efectivo: Decimal | None = None
    saldo_en_efectivo: bool = False
    # Cómo se cobró el saldo en la cancha (None: se marcó antes de guardarlo).
    cobrado_efectivo: Decimal | None = None
    cobrado_transferencia: Decimal | None = None
    origen: Origen
    asistencia: Literal["vino", "no_vino"] | None
    motivo_bloqueo: str | None
    minutos_para_pagar: int | None
    # El nombre del cumpleaños, si la reserva es uno.
    cumpleanos: str | None = None
    # Si es de un turno fijo de juego (se repite todas las semanas).
    turno_fijo: bool = False
    # Bloqueo fijo (todas las semanas): el id es el del bloqueo, no el de una reserva.
    fijo: bool = False


class TurnoEnAgenda(BaseModel):
    inicio: datetime
    fin: datetime
    hora: str
    hora_fin: str
    precio: Decimal
    # La seña que corresponde a este turno según la configuración del complejo.
    sena: Decimal
    pasado: bool
    reserva: ReservaEnAgenda | None


class CanchaEnAgenda(BaseModel):
    id: uuid.UUID
    nombre: str
    deporte: str
    deporte_nombre: str
    caracteristicas: str | None
    turnos: list[TurnoEnAgenda]


class Resumen(BaseModel):
    ocupados: int
    libres: int
    bloqueados: int
    senas_cobradas: Decimal
    saldo_por_cobrar: Decimal
    # Lo cobrado en la cancha ese día, en efectivo y por transferencia.
    cobrado_efectivo: Decimal = Decimal("0")
    cobrado_transferencia: Decimal = Decimal("0")


class Agenda(BaseModel):
    fecha: date
    hoy: date
    canchas: list[CanchaEnAgenda]
    resumen: Resumen


class DiaDeLaSemana(BaseModel):
    fecha: date
    ocupados: int
    libres: int
    bloqueados: int


class Cliente(BaseModel):
    nombre: str
    telefono: str
    email: str | None


class AdicionalDeReserva(BaseModel):
    adicional_id: uuid.UUID
    nombre: str
    cantidad: int
    precio: Decimal


class PedidoDeAdicional(BaseModel):
    id: uuid.UUID
    cantidad: Annotated[int, Field(ge=1, le=20)] = 1


class ReservaDetalle(BaseModel):
    id: uuid.UUID
    estado: Estado
    # Bloqueo automático porque la cancha comparte lugar con otra reservada (canchas
    # unidas). No se levanta solo: se cancela o se mueve la reserva original.
    espejo: bool = False
    # Lo que se alquila aparte (paletas, parrilla): ya está sumado en el saldo.
    adicionales: list[AdicionalDeReserva] = []
    total_adicionales: Decimal = Decimal("0")
    cumpleanos: str | None = None
    # Lo que contó el jugador al reservar el cumpleaños (quién cumple, cuántos chicos).
    nota: str | None = None
    # Si es de un turno fijo de juego: su id y "Todos los martes a las 21:00".
    turno_fijo_id: uuid.UUID | None = None
    turno_fijo: str | None = None
    cancha_id: uuid.UUID
    cancha: str
    deporte: str
    deporte_nombre: str
    fecha: date
    inicio: datetime
    fin: datetime
    hora: str
    hora_fin: str
    precio: Decimal | None
    sena: Decimal
    sena_en_efectivo: bool
    saldo: Decimal
    saldo_cobrado: bool
    # Si el complejo tiene precio en efectivo: lo que falta pagando así, y si se cobró así.
    saldo_efectivo: Decimal | None = None
    saldo_en_efectivo: bool = False
    # Cómo se cobró el saldo en la cancha (None: se marcó antes de guardarlo).
    cobrado_efectivo: Decimal | None = None
    cobrado_transferencia: Decimal | None = None
    asistencia: Literal["vino", "no_vino"] | None
    origen: Origen
    motivo_bloqueo: str | None
    minutos_para_pagar: int | None
    cliente: Cliente | None
    creado_a: datetime
    # La seña se pagó online (con Mercado Pago) y no se devolvió.
    sena_online: bool
    # Devolución de la seña pagada online: None, "pendiente" (en proceso) o "hecha".
    devolucion: Literal["pendiente", "hecha"] | None


# Lo que dejó de seña en efectivo (puede ser distinto de la seña calculada).
MontoDeSena = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class ReservaManual(BaseModel):
    """Alguien que llamó o vino en persona. Queda confirmada al instante."""

    recurso_id: uuid.UUID
    inicio: datetime
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    telefono: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=40)]
    email: EmailStr | None = None
    sena_en_efectivo: bool = False
    # Si dejó otro monto que la seña calculada. None: la calculada.
    sena_monto: MontoDeSena | None = None


Monto = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]


class CobroEnCancha(BaseModel):
    """Cómo pagó el saldo en la cancha: una parte de cada forma, o todo de una."""

    efectivo: Monto = Decimal("0")
    transferencia: Monto = Decimal("0")


class CambiosDeReserva(BaseModel):
    asistencia: Literal["vino", "no_vino"] | None = None
    saldo_cobrado: bool | None = None
    saldo_en_efectivo: bool | None = None
    # Marca el saldo como cobrado con lo que pagó de cada forma.
    cobro: CobroEnCancha | None = None
    # La seña que dejó en efectivo (0: no dejó). No se puede si la pagó online.
    sena_efectivo: MontoDeSena | None = None


class Cancelacion(BaseModel):
    # Solo cuenta si la seña se pagó online. Por defecto se devuelve.
    devolver_sena: bool = True


class Movimiento(BaseModel):
    recurso_id: uuid.UUID
    inicio: datetime


class TurnoABloquear(BaseModel):
    recurso_id: uuid.UUID
    inicio: datetime


class Bloqueo(BaseModel):
    turnos: Annotated[list[TurnoABloquear], Field(min_length=1, max_length=500)]
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ResultadoDeBloqueo(BaseModel):
    bloqueados: int
    omitidos: int


class NuevoBloqueoFijo(BaseModel):
    dia_semana: Annotated[int, Field(ge=0, le=6)]
    desde: time
    hasta: time
    # None: todas las canchas.
    recurso_id: uuid.UUID | None = None
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]


class BloqueoFijo(BaseModel):
    id: uuid.UUID
    dia_semana: int
    desde: time
    hasta: time
    recurso_id: uuid.UUID | None
    cancha: str | None
    motivo: str


class NuevoTurnoFijo(BaseModel):
    """Un cliente que juega todas las semanas en la misma cancha y hora."""

    recurso_id: uuid.UUID
    dia_semana: Annotated[int, Field(ge=0, le=6)]
    desde: time
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    telefono: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=40)]
    # Lo que dejó de seña en efectivo para el primer partido (las demás semanas se cargan
    # en cada reserva). None: no dejó.
    sena_monto: MontoDeSena | None = None


class TurnoFijo(BaseModel):
    id: uuid.UUID
    dia_semana: int
    desde: time
    recurso_id: uuid.UUID
    cancha: str
    cliente: str
    telefono: str
    activo: bool = True
    # Baja: cuándo y por qué (complejo, jugador o faltas).
    baja_a: datetime | None = None
    motivo_baja: str | None = None
    # Fechas liberadas por el jugador este mes, faltas sin aviso (desde el alta o la última
    # reactivación) y fechas reservadas que vienen.
    liberaciones_mes: int = 0
    faltas: int = 0
    proximas: int = 0


class CambiosDeTurnoFijo(BaseModel):
    """Cambiar el titular (nombre y teléfono), la cancha, el día o la hora."""

    nombre: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
        | None
    ) = None
    telefono: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=40)] | None
    ) = None
    recurso_id: uuid.UUID | None = None
    dia_semana: Annotated[int, Field(ge=0, le=6)] | None = None
    desde: time | None = None


class FechaDeTurnoFijo(BaseModel):
    """Una fecha del historial de un turno fijo."""

    id: uuid.UUID
    inicio: datetime
    estado: str
    asistencia: str | None
    cancelada_por: str | None


class TurnoFijoCreado(BaseModel):
    turno_fijo: TurnoFijo
    # Reservas creadas para las próximas semanas, y las fechas que ya estaban ocupadas.
    creadas: int
    omitidas: list[datetime]


class BloqueoFijoCreado(BaseModel):
    bloqueo: BloqueoFijo
    # Reservas que ya existen en ese horario (próximas 8 semanas): el bloqueo no las cancela.
    reservas_existentes: int


class CanchaParaHistoria(BaseModel):
    id: uuid.UUID
    nombre: str
    deporte: str
    # Horarios libres de verdad: sin reservas, bloqueos ni turnos que ya empezaron.
    libres: list[str]


class DisponibilidadParaHistoria(BaseModel):
    """Lo que hace falta para armar la historia de Instagram de un día."""

    fecha: date
    complejo: str
    slug: str
    logo_url: str | None
    portada_url: str | None
    color_primario: str
    color_secundario: str | None
    # Si es un feriado o día especial (por ejemplo, para ponerlo en la imagen).
    dia_especial: str | None = None
    canchas: list[CanchaParaHistoria]
