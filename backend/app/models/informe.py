import uuid
from datetime import date
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreadoA, UuidPk


class Informe(Base):
    """Informe del complejo (semanal, mensual o pedido a mano): los números del análisis y
    el texto con lo positivo, las oportunidades y las recomendaciones."""

    __tablename__ = "informes"
    __table_args__ = (
        CheckConstraint("tipo IN ('semanal', 'mensual', 'a_pedido')", name="tipo_valido"),
        # Un solo informe semanal o mensual por período (la tarea periódica no lo repite).
        Index(
            "uq_informes_periodo",
            "negocio_id",
            "tipo",
            "desde",
            unique=True,
            postgresql_where=text("tipo <> 'a_pedido'"),
        ),
    )

    id: Mapped[UuidPk]
    negocio_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("negocios.id"))
    tipo: Mapped[str] = mapped_column(String)
    desde: Mapped[date]
    hasta: Mapped[date]  # inclusive
    # El análisis completo (services/analisis.py) y el texto: {resumen, positivos,
    # oportunidades, recomendaciones}. con_ia: si lo redactó la IA o salió de las reglas.
    datos: Mapped[dict[str, Any]] = mapped_column(JSONB)
    contenido: Mapped[dict[str, Any]] = mapped_column(JSONB)
    con_ia: Mapped[bool] = mapped_column(server_default=text("false"))
    creado_a: Mapped[CreadoA]
