"""informes del complejo: semanales, mensuales y a pedido (Plan Pro)

Revision ID: 0029
Revises: 0028
Create Date: 2026-11-30

- informes: el análisis del período (jsonb) y el texto con lo positivo, las oportunidades y
  las recomendaciones. Un solo semanal o mensual por período.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "informes",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("negocio_id", sa.Uuid(), nullable=False),
        sa.Column("tipo", sa.String(), nullable=False),
        sa.Column("desde", sa.Date(), nullable=False),
        sa.Column("hasta", sa.Date(), nullable=False),
        sa.Column("datos", postgresql.JSONB(), nullable=False),
        sa.Column("contenido", postgresql.JSONB(), nullable=False),
        sa.Column("con_ia", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "creado_a", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "tipo IN ('semanal', 'mensual', 'a_pedido')", name=op.f("ck_informes_tipo_valido")
        ),
        sa.ForeignKeyConstraint(
            ["negocio_id"], ["negocios.id"], name=op.f("fk_informes_negocio_id_negocios")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_informes")),
    )
    op.create_index(
        "uq_informes_periodo",
        "informes",
        ["negocio_id", "tipo", "desde"],
        unique=True,
        postgresql_where=sa.text("tipo <> 'a_pedido'"),
    )
    op.execute("GRANT SELECT, INSERT ON informes TO app_user")
    op.execute("ALTER TABLE informes ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY aislamiento_negocio ON informes
          USING (negocio_id = NULLIF(current_setting('app.negocio_id', true), '')::uuid)
          WITH CHECK (negocio_id = NULLIF(current_setting('app.negocio_id', true), '')::uuid)
        """
    )


def downgrade() -> None:
    op.drop_table("informes")
