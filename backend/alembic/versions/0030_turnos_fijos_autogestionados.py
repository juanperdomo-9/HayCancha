"""turnos fijos autogestionados: reglas por complejo, bajas y quién canceló cada reserva

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-30

- negocios.tf_*: reglas de los turnos fijos que decide cada complejo (anticipación para
  liberar una fecha, liberaciones por mes, faltas permitidas y qué pasa al llegar al
  límite, si el jugador puede pedir un cambio de horario, condiciones para recuperarlo).
- turnos_fijos.baja_a, motivo_baja (complejo, jugador o faltas) y faltas_desde (desde
  cuándo se cuentan las faltas: el alta o la última reactivación).
- reservas.cancelada_por (jugador, complejo o sistema): así se distingue una fecha
  liberada con aviso de una cancelación del complejo.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REGLAS = (
    "tf_horas_para_liberar, tf_max_liberaciones_mes, tf_max_faltas, tf_al_limite, "
    "tf_cambio_de_horario, tf_condiciones"
)


def upgrade() -> None:
    op.add_column(
        "negocios",
        sa.Column("tf_horas_para_liberar", sa.Integer(), server_default="12", nullable=False),
    )
    op.add_column(
        "negocios",
        sa.Column("tf_max_liberaciones_mes", sa.Integer(), server_default="2", nullable=False),
    )
    op.add_column(
        "negocios", sa.Column("tf_max_faltas", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "negocios",
        sa.Column("tf_al_limite", sa.String(), server_default="avisar", nullable=False),
    )
    op.add_column(
        "negocios",
        sa.Column("tf_cambio_de_horario", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column("negocios", sa.Column("tf_condiciones", sa.Text(), nullable=True))
    op.create_check_constraint(
        "reglas_de_turnos_fijos_validas",
        "negocios",
        "tf_horas_para_liberar >= 0 AND tf_max_liberaciones_mes >= 0 AND tf_max_faltas >= 0 "
        "AND tf_al_limite IN ('avisar', 'dar_de_baja')",
    )
    op.execute(f"GRANT UPDATE ({REGLAS}) ON negocios TO app_user")

    op.add_column("turnos_fijos", sa.Column("baja_a", sa.DateTime(timezone=True)))
    op.add_column("turnos_fijos", sa.Column("motivo_baja", sa.String()))
    op.add_column("turnos_fijos", sa.Column("faltas_desde", sa.Date()))
    op.create_check_constraint(
        "motivo_de_baja_valido",
        "turnos_fijos",
        "motivo_baja IS NULL OR motivo_baja IN ('complejo', 'jugador', 'faltas')",
    )

    op.add_column("reservas", sa.Column("cancelada_por", sa.String()))
    op.create_check_constraint(
        "cancelada_por_valido",
        "reservas",
        "cancelada_por IS NULL OR cancelada_por IN ('jugador', 'complejo', 'sistema')",
    )

    # Una reserva activa por fecha de cada turno fijo: las canceladas no cuentan, así se
    # puede reactivar un turno fijo o volver a un horario anterior.
    op.drop_index("uq_reservas_turno_fijo_inicio", table_name="reservas")
    op.create_index(
        "uq_reservas_turno_fijo_inicio",
        "reservas",
        ["turno_fijo_id", "inicio"],
        unique=True,
        postgresql_where=sa.text(
            "turno_fijo_id IS NOT NULL AND estado IN ('pendiente_pago', 'confirmada')"
        ),
    )


def downgrade() -> None:
    op.drop_index("uq_reservas_turno_fijo_inicio", table_name="reservas")
    op.create_index(
        "uq_reservas_turno_fijo_inicio",
        "reservas",
        ["turno_fijo_id", "inicio"],
        unique=True,
        postgresql_where=sa.text("turno_fijo_id IS NOT NULL"),
    )
    op.drop_constraint("cancelada_por_valido", "reservas", type_="check")
    op.drop_column("reservas", "cancelada_por")
    op.drop_constraint("motivo_de_baja_valido", "turnos_fijos", type_="check")
    for columna in ("faltas_desde", "motivo_baja", "baja_a"):
        op.drop_column("turnos_fijos", columna)
    op.execute(f"REVOKE UPDATE ({REGLAS}) ON negocios FROM app_user")
    op.drop_constraint("reglas_de_turnos_fijos_validas", "negocios", type_="check")
    for columna in REGLAS.split(", "):
        op.drop_column("negocios", columna)
