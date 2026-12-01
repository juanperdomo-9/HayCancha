"""precios con fecha de vigencia: cada versión de los horarios tiene desde y hasta cuándo rige

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-01

- horarios.vigente_desde / vigente_hasta (date, null = sin límite). Al guardar horarios y
  precios con una fecha, la versión anterior termina el día antes y la nueva empieza esa
  fecha: queda el historial y se pueden programar cambios. Las filas que ya existen
  rigen desde siempre.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("horarios", sa.Column("vigente_desde", sa.Date(), nullable=True))
    op.add_column("horarios", sa.Column("vigente_hasta", sa.Date(), nullable=True))
    op.create_check_constraint(
        "vigencia_valida",
        "horarios",
        "vigente_desde IS NULL OR vigente_hasta IS NULL OR vigente_hasta >= vigente_desde",
    )


def downgrade() -> None:
    op.drop_constraint("vigencia_valida", "horarios", type_="check")
    op.drop_column("horarios", "vigente_hasta")
    op.drop_column("horarios", "vigente_desde")
