"""Caja y Clientes del panel: /panel/{slug}/caja y /panel/{slug}/clientes.

La caja junta lo cobrado de cada forma: señas online (Mercado Pago) y sus devoluciones,
señas en efectivo y el saldo cobrado en la cancha (efectivo o transferencia). Los clientes
son los jugadores del complejo con su historial: reservas, faltas y cancelaciones."""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import case, func, or_, select

from app.db import sesion_de_negocio
from app.dependencias import requiere
from app.models import Cliente, Pago, Recurso, Reserva, TurnoFijo
from app.services.actividad import cuando
from app.services.agenda import saldo, saldo_efectivo
from app.services.disponibilidad import hoy_en_el_negocio, zona_del_negocio

router = APIRouter(prefix="/panel/{slug}", tags=["caja y clientes"])

CERO = Decimal("0.00")
MEDIOS = ("efectivo", "transferencia", "mercado_pago", "otro")


class Movimiento(BaseModel):
    momento: datetime
    tipo: str  # sena_online, devolucion, sena_efectivo, saldo
    medio: str  # efectivo, transferencia, mercado_pago, otro
    monto: Decimal  # negativo: salió plata (una devolución)
    descripcion: str
    reserva_id: uuid.UUID | None = None


class Caja(BaseModel):
    desde: date
    hasta: date
    totales: dict[str, Decimal]
    total: Decimal
    por_dia: list[dict]
    movimientos: list[Movimiento]


def _periodo(panel, desde: date | None, hasta: date | None) -> tuple[date, date]:
    hoy = hoy_en_el_negocio(panel.negocio)
    hasta = hasta or hoy
    desde = desde or hasta
    if desde > hasta or (hasta - desde).days > 92:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Elegí un período de hasta 3 meses."
        )
    return desde, hasta


@router.get("/caja")
def ver_caja(
    panel: requiere("caja.ver"), desde: date | None = None, hasta: date | None = None
) -> Caja:
    desde, hasta = _periodo(panel, desde, hasta)
    negocio = panel.negocio
    zona = zona_del_negocio(negocio)
    inicio = datetime.combine(desde, time(0), zona)
    fin = datetime.combine(hasta + timedelta(days=1), time(0), zona)
    movimientos: list[Movimiento] = []

    with sesion_de_negocio(panel.negocio_id) as s:
        canchas = dict(
            s.execute(
                select(Recurso.id, Recurso.nombre).where(Recurso.negocio_id == negocio.id)
            ).all()
        )

        def de(r: Reserva, nombre: str | None) -> str:
            return f"{nombre or 'Jugador'}, {canchas.get(r.recurso_id, 'cancha')}, " + cuando(
                negocio, r.inicio
            )

        # Señas online y devoluciones (Mercado Pago).
        for pago, reserva, nombre in s.execute(
            select(Pago, Reserva, Cliente.nombre)
            .join(Reserva, Reserva.id == Pago.reserva_id)
            .outerjoin(Cliente, Cliente.id == Reserva.cliente_id)
            .where(
                Pago.negocio_id == negocio.id,
                or_(
                    Pago.creado_a.between(inicio, fin),
                    Pago.devuelto_a.between(inicio, fin),
                ),
            )
        ):
            if inicio <= pago.creado_a < fin and pago.estado in ("approved", "refunded"):
                movimientos.append(
                    Movimiento(
                        momento=pago.creado_a,
                        tipo="sena_online",
                        medio="mercado_pago",
                        monto=pago.monto,
                        descripcion=f"Seña online: {de(reserva, nombre)}",
                        reserva_id=reserva.id,
                    )
                )
            if pago.devolucion == "hecha" and pago.devuelto_a and inicio <= pago.devuelto_a < fin:
                movimientos.append(
                    Movimiento(
                        momento=pago.devuelto_a,
                        tipo="devolucion",
                        medio="mercado_pago",
                        monto=-(pago.monto_devolucion or pago.monto),
                        descripcion=f"Devolución: {de(reserva, nombre)}",
                        reserva_id=reserva.id,
                    )
                )

        # Señas en efectivo (el día que se cargó la reserva).
        for reserva, nombre in s.execute(
            select(Reserva, Cliente.nombre)
            .outerjoin(Cliente, Cliente.id == Reserva.cliente_id)
            .where(
                Reserva.negocio_id == negocio.id,
                Reserva.sena_en_efectivo,
                Reserva.sena > 0,
                Reserva.creado_a >= inicio,
                Reserva.creado_a < fin,
            )
        ):
            movimientos.append(
                Movimiento(
                    momento=reserva.creado_a,
                    tipo="sena_efectivo",
                    medio="efectivo",
                    monto=reserva.sena,
                    descripcion=f"Seña en efectivo: {de(reserva, nombre)}",
                    reserva_id=reserva.id,
                )
            )

        # Saldos cobrados en la cancha (el día del turno).
        for reserva, nombre in s.execute(
            select(Reserva, Cliente.nombre)
            .outerjoin(Cliente, Cliente.id == Reserva.cliente_id)
            .where(
                Reserva.negocio_id == negocio.id,
                Reserva.saldo_cobrado,
                Reserva.inicio >= inicio,
                Reserva.inicio < fin,
            )
        ):
            texto = f"Saldo en la cancha: {de(reserva, nombre)}"
            partes = [
                ("efectivo", reserva.cobrado_efectivo),
                ("transferencia", reserva.cobrado_transferencia),
            ]
            if reserva.cobrado_efectivo is None and reserva.cobrado_transferencia is None:
                # Cobrados antes de guardar cómo se pagó.
                monto = (saldo_efectivo(reserva) if reserva.saldo_en_efectivo else None) or saldo(
                    reserva
                )
                partes = [("efectivo" if reserva.saldo_en_efectivo else "otro", monto)]
            for medio, monto in partes:
                if monto:
                    movimientos.append(
                        Movimiento(
                            momento=reserva.inicio,
                            tipo="saldo",
                            medio=medio,
                            monto=monto,
                            descripcion=texto,
                            reserva_id=reserva.id,
                        )
                    )

    totales = {medio: CERO for medio in MEDIOS}
    dias: dict[date, dict[str, Decimal]] = {}
    for m in movimientos:
        totales[m.medio] += m.monto
        dia = m.momento.astimezone(zona).date()
        dias.setdefault(dia, {medio: CERO for medio in MEDIOS})[m.medio] += m.monto
    return Caja(
        desde=desde,
        hasta=hasta,
        totales=totales,
        total=sum(totales.values(), CERO),
        por_dia=[{"fecha": d, **valores} for d, valores in sorted(dias.items())],
        movimientos=sorted(movimientos, key=lambda m: m.momento, reverse=True),
    )


# --- Clientes ---


class ClienteResumen(BaseModel):
    id: uuid.UUID
    nombre: str
    telefono: str
    email: str | None
    reservas: int
    faltas: int
    cancelaciones: int
    ultima: datetime | None
    turno_fijo: bool


class ReservaDelCliente(BaseModel):
    id: uuid.UUID
    inicio: datetime
    cancha: str
    estado: str
    asistencia: str | None
    cancelada_por: str | None
    precio: Decimal | None
    turno_fijo: bool


class ClienteDetalle(ClienteResumen):
    historial: list[ReservaDelCliente]


def _resumenes(s, negocio_id: uuid.UUID, condiciones: list, limite: int) -> list[ClienteResumen]:
    confirmada = Reserva.estado == "confirmada"
    # La última vez que jugó: sin contar los turnos que todavía no llegaron.
    ultima = func.max(Reserva.inicio).filter(confirmada, Reserva.inicio <= func.now())
    filas = s.execute(
        select(
            Cliente,
            func.count(Reserva.id).filter(confirmada),
            func.count(Reserva.id).filter(confirmada, Reserva.asistencia == "no_vino"),
            func.count(Reserva.id).filter(Reserva.estado == "cancelada"),
            ultima,
        )
        .outerjoin(Reserva, Reserva.cliente_id == Cliente.id)
        .where(Cliente.negocio_id == negocio_id, *condiciones)
        .group_by(Cliente.id)
        .order_by(ultima.desc().nulls_last(), Cliente.nombre)
        .limit(limite)
    ).all()
    con_fijo = set(
        s.scalars(
            select(TurnoFijo.cliente_id).where(TurnoFijo.negocio_id == negocio_id, TurnoFijo.activo)
        )
    )
    return [
        ClienteResumen(
            id=c.id,
            nombre=c.nombre,
            telefono=c.telefono,
            email=c.email,
            reservas=reservas,
            faltas=faltas,
            cancelaciones=canceladas,
            ultima=ultima,
            turno_fijo=c.id in con_fijo,
        )
        for c, reservas, faltas, canceladas, ultima in filas
    ]


@router.get("/clientes")
def listar_clientes(
    panel: requiere("clientes.ver"), buscar: str | None = None
) -> list[ClienteResumen]:
    """Los jugadores del complejo (los últimos en jugar primero). Busca por nombre o teléfono."""
    condiciones = []
    if buscar and buscar.strip():
        texto = buscar.strip()
        digitos = "".join(c for c in texto if c.isdigit())
        condiciones.append(
            or_(
                Cliente.nombre.ilike(f"%{texto}%"),
                *([Cliente.telefono.contains(digitos)] if len(digitos) >= 3 else []),
            )
        )
    with sesion_de_negocio(panel.negocio_id) as s:
        return _resumenes(s, panel.negocio_id, condiciones, 200)


@router.get("/clientes/{cliente_id}")
def ver_cliente(cliente_id: uuid.UUID, panel: requiere("clientes.ver")) -> ClienteDetalle:
    with sesion_de_negocio(panel.negocio_id) as s:
        resumen = _resumenes(s, panel.negocio_id, [Cliente.id == cliente_id], 1)
        if not resumen:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos ese cliente.")
        filas = s.execute(
            select(Reserva, Recurso.nombre)
            .join(Recurso, Recurso.id == Reserva.recurso_id)
            .where(Reserva.negocio_id == panel.negocio_id, Reserva.cliente_id == cliente_id)
            .order_by(case((Reserva.estado == "confirmada", 0), else_=1), Reserva.inicio.desc())
            .limit(100)
        ).all()
        historial = sorted(
            (
                ReservaDelCliente(
                    id=r.id,
                    inicio=r.inicio,
                    cancha=cancha,
                    estado=r.estado,
                    asistencia=r.asistencia,
                    cancelada_por=r.cancelada_por,
                    precio=r.precio,
                    turno_fijo=r.turno_fijo_id is not None,
                )
                for r, cancha in filas
            ),
            key=lambda r: r.inicio,
            reverse=True,
        )
        return ClienteDetalle(**resumen[0].model_dump(), historial=historial)
