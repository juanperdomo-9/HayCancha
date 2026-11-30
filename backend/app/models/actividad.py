import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UuidPk

ACTORES = ("dueno", "empleado", "superadmin", "jugador", "sistema")
CATEGORIAS = (
    "reservas",
    "turnos_fijos",
    "pagos",
    "precios",
    "canchas",
    "equipo",
    "configuracion",
    "feriados",
)


class Actividad(Base):
    """Un movimiento del complejo: quién hizo qué y cuándo (historial de actividad).

    Es de solo lectura: app_user puede leer e insertar, nunca modificar ni borrar
    (migración 0028), así nadie puede ocultar lo que hizo."""

    __tablename__ = "actividad"
    __table_args__ = (
        CheckConstraint(f"actor_tipo IN {ACTORES}", name="actor_valido"),
        CheckConstraint(f"categoria IN {CATEGORIAS}", name="categoria_valida"),
        Index("ix_actividad_negocio_creado", "negocio_id", "creado_a"),
    )

    id: Mapped[UuidPk]
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"))
    # clock_timestamp(): cada movimiento con su instante, aunque sean de la misma transacción.
    creado_a: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()")
    )
    actor_tipo: Mapped[str] = mapped_column(String)
    # El usuario del panel, si fue alguien del complejo (o el superadmin).
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuarios.id"))
    actor_nombre: Mapped[str] = mapped_column(String)
    categoria: Mapped[str] = mapped_column(String)
    # Código corto ("reserva_cancelada") y la frase lista para mostrar.
    accion: Mapped[str] = mapped_column(String)
    descripcion: Mapped[str] = mapped_column(Text)
    # La cancha afectada (para filtrar), y qué cosa cambió.
    recurso_id: Mapped[uuid.UUID | None]
    entidad: Mapped[str | None] = mapped_column(String)
    entidad_id: Mapped[uuid.UUID | None]
    antes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    despues: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
