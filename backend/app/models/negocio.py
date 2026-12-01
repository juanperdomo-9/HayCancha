from datetime import datetime
from decimal import Decimal

from sqlalchemy import ARRAY, CheckConstraint, DateTime, Double, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreadoA, UuidPk


class Negocio(Base):
    """Un complejo (el cliente de HayCanchas)."""

    __tablename__ = "negocios"
    __table_args__ = (
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="slug_valido"),
        CheckConstraint("sena_tipo IN ('fija', 'porcentaje')", name="sena_tipo_valido"),
        CheckConstraint(
            "sena_valor >= 0 AND (sena_tipo <> 'porcentaje' OR sena_valor <= 100)",
            name="sena_valor_valido",
        ),
        CheckConstraint("minutos_para_pagar > 0", name="minutos_para_pagar_positivo"),
        CheckConstraint("horas_cancelacion >= 0", name="horas_cancelacion_valida"),
        CheckConstraint("cargo_servicio_pct BETWEEN 0 AND 30", name="cargo_servicio_pct_valido"),
        CheckConstraint("horas_anticipacion BETWEEN 0 AND 72", name="horas_anticipacion_valida"),
        CheckConstraint(
            "estado_cuenta IN ('al_dia', 'atrasado', 'suspendido')", name="estado_cuenta_valido"
        ),
    )

    id: Mapped[UuidPk]
    slug: Mapped[str] = mapped_column(String, unique=True)
    nombre: Mapped[str] = mapped_column(String)
    rubro: Mapped[str] = mapped_column(String, server_default="deportes")
    logo_url: Mapped[str | None] = mapped_column(String)
    portada_url: Mapped[str | None] = mapped_column(String)
    color_primario: Mapped[str] = mapped_column(String, server_default="#1E7A3E")
    color_secundario: Mapped[str | None] = mapped_column(String)
    zona_horaria: Mapped[str] = mapped_column(
        String, server_default="America/Argentina/Buenos_Aires"
    )
    direccion: Mapped[str | None] = mapped_column(String)
    barrio: Mapped[str | None] = mapped_column(String)
    # Cómo llegar: "al lado de la YPF". Se muestra, pero no se busca en el mapa.
    referencia: Mapped[str | None] = mapped_column(String)
    servicios: Mapped[list[str]] = mapped_column(
        ARRAY(String), server_default=text("'{}'::varchar[]")
    )
    # Reglas del predio: el jugador las ve antes de pagar la seña.
    reglas: Mapped[list[str]] = mapped_column(ARRAY(String), server_default=text("'{}'::varchar[]"))
    sena_tipo: Mapped[str] = mapped_column(String, server_default="porcentaje")
    sena_valor: Mapped[Decimal] = mapped_column(Numeric(12, 2), server_default="20")
    minutos_para_pagar: Mapped[int] = mapped_column(server_default="10")
    # Comisión de Mercado Pago (con IVA) que paga el jugador como cargo de servicio, para
    # que al complejo le quede la seña entera. 7,61 = 6,29% + IVA, cobrando al instante.
    # 0: sin cargo (migración 0025).
    cargo_servicio_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="7.61")
    # El jugador ve una sola seña (seña + cargo) en vez de los dos por separado. Por dentro
    # no cambia nada: el saldo y lo que se devuelve siguen saliendo de la seña sola.
    cargo_dentro_de_sena: Mapped[bool] = mapped_column(server_default=text("false"))
    # No cobra seña: la reserva online queda confirmada al instante (migración 0027).
    sin_sena: Mapped[bool] = mapped_column(server_default=text("false"))
    # Reglas de los turnos fijos (migración 0030): anticipación para liberar una fecha,
    # liberaciones por mes y faltas permitidas (0 = sin límite), qué pasa al llegar al
    # límite de faltas, si el jugador puede pedir un cambio de horario y las condiciones
    # para recuperar un turno fijo perdido (texto que ve el jugador).
    tf_horas_para_liberar: Mapped[int] = mapped_column(server_default=text("12"))
    tf_max_liberaciones_mes: Mapped[int] = mapped_column(server_default=text("2"))
    tf_max_faltas: Mapped[int] = mapped_column(server_default=text("0"))
    tf_al_limite: Mapped[str] = mapped_column(String, server_default="avisar")
    tf_cambio_de_horario: Mapped[bool] = mapped_column(server_default=text("true"))
    tf_condiciones: Mapped[str | None] = mapped_column(Text)
    # Dado de baja desde el superadmin (migración 0033): no aparece, no toma reservas y
    # su equipo no entra al panel, pero se conserva todo y se puede recuperar.
    archivado_a: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Sin valor por defecto: se acuerda con cada complejo en el alta.
    horas_cancelacion: Mapped[int]
    # Reservas online solo con esta anticipación mínima (0 = sin mínimo, migración 0018).
    horas_anticipacion: Mapped[int] = mapped_column(server_default=text("0"))
    plan: Mapped[str | None] = mapped_column(String)
    estado_cuenta: Mapped[str] = mapped_column(String, server_default="al_dia")
    # Mercado Pago (fase 2). Los tokens van encriptados y nunca salen del backend.
    # WhatsApp para consultas (opcional): si está, la página muestra "Consultar por WhatsApp".
    whatsapp: Mapped[str | None] = mapped_column(String)
    # Ubicación para el mapa de la página principal (la marca el dueño o el equipo).
    # Asistente de IA del complejo (fase 3).
    asistente_activo: Mapped[bool] = mapped_column(server_default=text("true"))
    asistente_nombre: Mapped[str | None] = mapped_column(String)
    asistente_bienvenida: Mapped[str | None] = mapped_column(String)
    asistente_conocimiento: Mapped[str | None] = mapped_column(Text)
    latitud: Mapped[float | None] = mapped_column(Double)
    longitud: Mapped[float | None] = mapped_column(Double)
    mp_user_id: Mapped[str | None] = mapped_column(String)
    mp_access_token_enc: Mapped[str | None] = mapped_column(String)
    mp_refresh_token_enc: Mapped[str | None] = mapped_column(String)
    mp_token_vence_a: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activo: Mapped[bool] = mapped_column(server_default=text("true"))
    creado_a: Mapped[CreadoA]
