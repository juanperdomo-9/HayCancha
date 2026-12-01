import uuid
from datetime import date, time
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreadoA, UuidPk


class DiaEspecial(Base):
    """Un feriado (nacional o propio del complejo) con su configuración. Gana sobre el
    horario habitual de ese día de la semana: puede cerrar, cambiar el horario y el precio,
    y apagar adicionales y cumpleaños. Un feriado nacional sin fila es un día normal.
    Las reservas ya hechas no se tocan."""

    __tablename__ = "dias_especiales"
    __table_args__ = (
        UniqueConstraint("negocio_id", "fecha", name="uq_dias_especiales_fecha"),
        CheckConstraint("origen IN ('nacional', 'propio')", name="origen_valido"),
        CheckConstraint(
            "precio_modo IN ('normal', 'fijo', 'porcentaje')", name="precio_modo_valido"
        ),
        CheckConstraint("(desde IS NULL) = (hasta IS NULL)", name="horario_completo"),
    )

    id: Mapped[UuidPk]
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"))
    fecha: Mapped[date]
    nombre: Mapped[str] = mapped_column(String(80))
    origen: Mapped[str] = mapped_column(String)
    cerrado: Mapped[bool] = mapped_column(server_default=text("false"))
    # Horario especial (hora local; hasta <= desde: termina al día siguiente). Null: el
    # habitual. Recorta los turnos de ese día a esa franja.
    desde: Mapped[time | None]
    hasta: Mapped[time | None]
    # Precio: el habitual, uno fijo por turno o un porcentaje (+20: 20% más; -15: 15% menos).
    precio_modo: Mapped[str] = mapped_column(String, server_default="normal")
    precio_valor: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # Adicionales que no se alquilan ese día (ids) y si se toman cumpleaños.
    adicionales_off: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    cumpleanos: Mapped[bool] = mapped_column(server_default=text("true"))
    # Lo que ve el jugador ese día ("Feriado: abrimos de 10 a 20").
    nota: Mapped[str | None] = mapped_column(Text)
    creado_a: Mapped[CreadoA]
