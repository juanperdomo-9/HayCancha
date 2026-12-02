"""permisos por empleado: el dueño elige qué puede hacer cada uno

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-02

- usuarios.permisos (jsonb): las claves de app/permisos.py. Los empleados que ya existen
  (y los nuevos, si no se elige otra cosa) quedan con lo que podían hacer antes: la agenda
  y cobrar en la cancha. Al dueño y al superadmin no se les mira: pueden todo.
- Las funciones de login (SECURITY DEFINER) devuelven también los permisos.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POR_DEFECTO = [
    "agenda.ver",
    "reservas.crear",
    "reservas.modificar",
    "reservas.cancelar",
    "turnos_fijos",
    "pagos.registrar",
    "historias",
]

COLUMNAS = "id uuid, negocio_id uuid, email text, password_hash text, rol text, activo boolean"
SELECT = "SELECT u.id, u.negocio_id, u.email, u.password_hash, u.rol, u.activo"


def _funciones(columnas: str, select: str) -> None:
    for nombre, parametro, donde in (
        ("auth_usuario_por_email", "p_email text", "u.email = lower(p_email)"),
        ("auth_usuario_por_id", "p_id uuid", "u.id = p_id"),
    ):
        tipo = parametro.split()[1]
        op.execute(f"DROP FUNCTION IF EXISTS {nombre}({tipo})")
        op.execute(
            f"""
            CREATE FUNCTION {nombre}({parametro})
              RETURNS TABLE ({columnas})
              LANGUAGE sql STABLE SECURITY DEFINER
              SET search_path = public, pg_temp
            AS $$ {select} FROM usuarios u WHERE {donde} $$
            """
        )
        op.execute(f"REVOKE ALL ON FUNCTION {nombre}({tipo}) FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {nombre}({tipo}) TO app_user")


def upgrade() -> None:
    op.add_column(
        "usuarios",
        sa.Column(
            "permisos",
            postgresql.JSONB(),
            server_default=sa.text(f"'{json.dumps(POR_DEFECTO)}'::jsonb"),
            nullable=False,
        ),
    )
    _funciones(f"{COLUMNAS}, permisos jsonb", f"{SELECT}, u.permisos")


def downgrade() -> None:
    _funciones(COLUMNAS, SELECT)
    op.drop_column("usuarios", "permisos")
