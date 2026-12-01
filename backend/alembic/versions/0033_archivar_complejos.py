"""archivar complejos: la baja desde el superadmin conserva todo y se puede deshacer

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-01

- negocios.archivado_a: cuándo se archivó (null: no está archivado). Un complejo
  archivado no aparece en la web, no toma reservas y nadie de su equipo entra al panel;
  sus reservas, pagos e historial quedan guardados y se puede recuperar.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("negocios", sa.Column("archivado_a", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("negocios", "archivado_a")
