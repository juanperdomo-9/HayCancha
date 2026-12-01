"""Crear reservas. Lo usan las reservas cargadas a mano (fase 1) y las online (fase 2).

La regla de que no se pisan la garantiza la base (reservas_sin_superposicion). Acá se
elige la cancha: la pedida, o la primera libre del deporte. Si otra transacción la
toma en el mismo instante, la base rechaza el INSERT y se prueba con la siguiente.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Cliente, Cumpleanos, Negocio, Recurso, Reserva
from app.services.disponibilidad import (
    ahora,
    canchas_del_deporte,
    turnos_de_canchas,
    zona_del_negocio,
)
from app.services.sena import calcular_sena
from app.services.turnos import Turno

EXCLUSION_VIOLATION = "23P01"


class TurnoNoDisponible(Exception):
    """Ese horario ya no está disponible."""


class TurnoInvalido(Exception):
    """El horario pedido no es un turno de esa cancha (fuera de horario o desalineado)."""


@dataclass(frozen=True)
class DatosCliente:
    nombre: str
    telefono: str
    email: str | None = None


def normalizar_telefono(telefono: str) -> str:
    return re.sub(r"\D", "", telefono)


def buscar_o_crear_cliente(
    session: Session, negocio_id: uuid.UUID, datos: DatosCliente
) -> uuid.UUID:
    """El jugador se identifica por teléfono dentro del negocio. Si ya existe, se
    actualizan su nombre y email con lo último que cargó."""
    telefono = normalizar_telefono(datos.telefono)
    if len(telefono) < 8:
        raise ValueError("El teléfono tiene que tener al menos 8 números.")
    valores = {"nombre": datos.nombre.strip(), "email": datos.email}
    consulta = (
        insert(Cliente)
        .values(negocio_id=negocio_id, telefono=telefono, **valores)
        .on_conflict_do_update(constraint="uq_clientes_negocio_id_telefono", set_=valores)
        .returning(Cliente.id)
    )
    return session.execute(consulta).scalar_one()


def liberar_vencidas(session: Session, negocio_id: uuid.UUID, recurso_ids: list[uuid.UUID]) -> None:
    """Marca como vencidas las pendientes de pago que ya pasaron su vence_a."""
    session.execute(
        update(Reserva)
        .where(
            Reserva.negocio_id == negocio_id,
            Reserva.recurso_id.in_(recurso_ids),
            Reserva.estado == "pendiente_pago",
            Reserva.vence_a < ahora(),
        )
        .values(estado="vencida")
    )


def turno_de_la_cancha(
    session: Session, negocio: Negocio, cancha: Recurso, inicio: datetime
) -> Turno | None:
    fecha_local = inicio.astimezone(zona_del_negocio(negocio)).date()
    # El turno puede ser de la franja de ese día o de la del día anterior que pasa la medianoche.
    for fecha in (fecha_local, fecha_local - timedelta(days=1)):
        for turno in turnos_de_canchas(session, negocio, [cancha], fecha):
            if turno.inicio == inicio:
                return turno
    return None


def _turno_a_reservar(
    session: Session,
    negocio: Negocio,
    cancha: Recurso,
    inicio: datetime,
    cumpleanos: Cumpleanos | None,
) -> Turno | None:
    """El turno que empieza en `inicio` o, para un cumpleaños, los turnos seguidos que
    cubren su duración (con el precio del cumpleaños)."""
    if cumpleanos is None:
        return turno_de_la_cancha(session, negocio, cancha, inicio)
    from app.services.cumpleanos import en_sus_franjas, fin_del_cumpleanos, turnos_alrededor
    from app.services.dias_especiales import cumpleanos_disponibles

    if not cumpleanos_disponibles(
        session, negocio.id, inicio.astimezone(zona_del_negocio(negocio)).date()
    ):
        return None

    fin = fin_del_cumpleanos(
        turnos_alrededor(session, negocio, cancha, inicio), inicio, cumpleanos.duracion_min
    )
    if fin is None or not en_sus_franjas(cumpleanos, inicio, fin, zona_del_negocio(negocio)):
        return None
    return Turno(cancha.id, inicio, fin, cumpleanos.precio)


def esperar_turno_para_reservar(session: Session, negocio_id: uuid.UUID) -> None:
    """Las reservas de un mismo complejo se crean de a una (lock hasta el commit).

    Sin esto, dos reservas simultáneas que prueban canchas en distinto orden pueden
    esperarse una a la otra en la regla de superposición y Postgres corta una por deadlock.
    """
    session.execute(
        select(func.pg_advisory_xact_lock(func.hashtextextended(f"reservas:{negocio_id}", 0)))
    )


def reservar(
    session: Session,
    negocio: Negocio,
    *,
    deporte_codigo: str,
    inicio: datetime,
    cliente: DatosCliente,
    origen: str,
    estado: str = "confirmada",
    recurso_id: uuid.UUID | None = None,
    vence_a: datetime | None = None,
    cobrar_sena: bool = True,
    sena_en_efectivo: bool = False,
    creado_por: uuid.UUID | None = None,
    cumpleanos: Cumpleanos | None = None,
    nota: str | None = None,
) -> Reserva:
    """Crea la reserva en `session` (del negocio, con RLS) sin hacer commit. Con
    `cumpleanos`, la reserva dura lo que dura el cumpleaños y tiene su precio."""
    canchas = canchas_del_deporte(session, negocio.id, deporte_codigo)
    if recurso_id is not None:
        canchas = [c for c in canchas if c.id == recurso_id]
    if not canchas:
        raise TurnoInvalido("Esa cancha no existe o no es de ese deporte.")

    turnos = {c.id: _turno_a_reservar(session, negocio, c, inicio, cumpleanos) for c in canchas}
    candidatas = [c for c in canchas if turnos[c.id] is not None]
    if not candidatas:
        raise TurnoInvalido(
            "Ese horario no alcanza para el cumpleaños en esa cancha."
            if cumpleanos
            else "Ese horario no es un turno de esa cancha."
        )
    from app.services.bloqueos_fijos import esta_bloqueado

    sin_bloqueo = [
        c
        for c in candidatas
        if not esta_bloqueado(session, negocio, c.id, turnos[c.id].inicio, turnos[c.id].fin)
    ]
    if not sin_bloqueo:
        raise TurnoNoDisponible("Ese horario ya no está disponible.")
    candidatas = sin_bloqueo

    esperar_turno_para_reservar(session, negocio.id)
    liberar_vencidas(session, negocio.id, [c.id for c in candidatas])
    cliente_id = buscar_o_crear_cliente(session, negocio.id, cliente)

    for cancha in candidatas:
        turno = turnos[cancha.id]
        assert turno is not None
        reserva = Reserva(
            cumpleanos_id=cumpleanos.id if cumpleanos else None,
            nota=nota,
            negocio_id=negocio.id,
            recurso_id=cancha.id,
            cliente_id=cliente_id,
            inicio=turno.inicio,
            fin=turno.fin,
            estado=estado,
            precio=turno.precio,
            precio_efectivo=turno.precio_efectivo,
            sena=calcular_sena(negocio, turno.precio) if cobrar_sena else Decimal("0.00"),
            sena_en_efectivo=sena_en_efectivo,
            vence_a=vence_a,
            origen=origen,
            creado_por=creado_por,
        )
        try:
            with session.begin_nested():
                session.add(reserva)
                session.flush()
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) != EXCLUSION_VIOLATION:
                raise
            continue  # otro la tomó: probamos con la siguiente cancha
        return reserva

    raise TurnoNoDisponible("Ese horario ya no está disponible.")


def vencer_pendientes(session: Session) -> int:
    """Marca como vencidas todas las pendientes de pago con vence_a pasado, de todos los
    negocios. Lo usa la tarea periódica (conexión de administrador), no las rutas."""
    resultado = session.execute(
        update(Reserva)
        .where(Reserva.estado == "pendiente_pago", Reserva.vence_a < ahora())
        .values(estado="vencida")
    )
    return resultado.rowcount
