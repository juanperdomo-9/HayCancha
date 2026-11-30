"""historial de actividad: quién hizo qué y cuándo en cada complejo

Revision ID: 0028
Revises: 0027
Create Date: 2026-11-30

- actividad: un registro por movimiento (reservas, pagos, precios, canchas, equipo…), con
  el actor (dueño, empleado, superadmin, jugador o sistema) y lo que había antes y después.
  app_user solo puede leer e insertar: nadie puede modificar ni borrar un registro.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ACTORES = "('dueno', 'empleado', 'superadmin', 'jugador', 'sistema')"
CATEGORIAS = (
    "('reservas', 'turnos_fijos', 'pagos', 'precios', 'canchas', 'equipo', "
    "'configuracion', 'feriados')"
)


def upgrade() -> None:
    op.create_table(
        "actividad",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("negocio_id", sa.Uuid(), nullable=False),
        # clock_timestamp(): cada movimiento con su instante, aunque sean de la misma
        # transacción (now() es el mismo para toda la transacción).
        sa.Column(
            "creado_a",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("actor_tipo", sa.String(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("actor_nombre", sa.String(), nullable=False),
        sa.Column("categoria", sa.String(), nullable=False),
        sa.Column("accion", sa.String(), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False),
        sa.Column("recurso_id", sa.Uuid(), nullable=True),
        sa.Column("entidad", sa.String(), nullable=True),
        sa.Column("entidad_id", sa.Uuid(), nullable=True),
        sa.Column("antes", postgresql.JSONB(), nullable=True),
        sa.Column("despues", postgresql.JSONB(), nullable=True),
        sa.CheckConstraint(f"actor_tipo IN {ACTORES}", name=op.f("ck_actividad_actor_valido")),
        sa.CheckConstraint(
            f"categoria IN {CATEGORIAS}", name=op.f("ck_actividad_categoria_valida")
        ),
        sa.ForeignKeyConstraint(
            ["negocio_id"], ["negocios.id"], name=op.f("fk_actividad_negocio_id_negocios")
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"], ["usuarios.id"], name=op.f("fk_actividad_usuario_id_usuarios")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_actividad")),
    )
    op.create_index("ix_actividad_negocio_creado", "actividad", ["negocio_id", "creado_a"])
    # Solo leer e insertar: el historial no se modifica ni se borra desde la app.
    op.execute("GRANT SELECT, INSERT ON actividad TO app_user")
    op.execute("ALTER TABLE actividad ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY aislamiento_negocio ON actividad
          USING (negocio_id = NULLIF(current_setting('app.negocio_id', true), '')::uuid)
          WITH CHECK (negocio_id = NULLIF(current_setting('app.negocio_id', true), '')::uuid)
        """
    )


def downgrade() -> None:
    op.drop_table("actividad")
