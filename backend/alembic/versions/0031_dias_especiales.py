"""feriados y días especiales de cada complejo

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-01

- dias_especiales: la configuración de un feriado (nacional o propio) que gana sobre el
  horario habitual de ese día: cerrado, horario especial, precio especial (fijo o con
  porcentaje), adicionales que no se alquilan, si se toman cumpleaños y una nota.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0031"
down_revision: str | Sequence[str] | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "dias_especiales",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("negocio_id", sa.Uuid(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("nombre", sa.String(80), nullable=False),
        sa.Column("origen", sa.String(), nullable=False),
        sa.Column("cerrado", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("desde", sa.Time(), nullable=True),
        sa.Column("hasta", sa.Time(), nullable=True),
        sa.Column("precio_modo", sa.String(), server_default="normal", nullable=False),
        sa.Column("precio_valor", sa.Numeric(12, 2), nullable=True),
        sa.Column(
            "adicionales_off",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("cumpleanos", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("nota", sa.Text(), nullable=True),
        sa.Column(
            "creado_a", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "origen IN ('nacional', 'propio')", name=op.f("ck_dias_especiales_origen_valido")
        ),
        sa.CheckConstraint(
            "precio_modo IN ('normal', 'fijo', 'porcentaje')",
            name=op.f("ck_dias_especiales_precio_modo_valido"),
        ),
        sa.CheckConstraint(
            "(desde IS NULL) = (hasta IS NULL)", name=op.f("ck_dias_especiales_horario_completo")
        ),
        sa.ForeignKeyConstraint(
            ["negocio_id"], ["negocios.id"], name=op.f("fk_dias_especiales_negocio_id_negocios")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dias_especiales")),
        sa.UniqueConstraint("negocio_id", "fecha", name="uq_dias_especiales_fecha"),
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON dias_especiales TO app_user")
    op.execute("ALTER TABLE dias_especiales ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY aislamiento_negocio ON dias_especiales
          USING (negocio_id = NULLIF(current_setting('app.negocio_id', true), '')::uuid)
          WITH CHECK (negocio_id = NULLIF(current_setting('app.negocio_id', true), '')::uuid)
        """
    )


def downgrade() -> None:
    op.drop_table("dias_especiales")
