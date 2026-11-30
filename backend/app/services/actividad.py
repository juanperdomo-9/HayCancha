"""Historial de actividad: quién hizo qué y cuándo en cada complejo.

Cada acción registra su movimiento con `registrar`, dentro de la misma transacción: si la
acción no se guarda, el registro tampoco. La tabla es de solo lectura para la app."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Cliente, Negocio, Recurso, Reserva
from app.models.actividad import Actividad
from app.services.disponibilidad import zona_del_negocio

DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


@dataclass(frozen=True)
class Actor:
    tipo: str  # dueno, empleado, superadmin, jugador o sistema
    nombre: str
    usuario_id: uuid.UUID | None = None


SISTEMA = Actor("sistema", "HayCanchas")


def jugador(nombre: str) -> Actor:
    return Actor("jugador", nombre)


def del_panel(panel) -> Actor:
    """Quien usa el panel (dueño, empleado o el superadmin configurando el complejo)."""
    usuario = panel.usuario
    return Actor(usuario.rol, usuario.email, usuario.id)


def _json(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {k: _json(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_json(v) for v in valor]
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, (datetime, date, time)):
        return valor.isoformat()
    if isinstance(valor, uuid.UUID):
        return str(valor)
    return valor


def registrar(
    s: Session,
    negocio_id: uuid.UUID,
    actor: Actor,
    categoria: str,
    accion: str,
    descripcion: str,
    *,
    recurso_id: uuid.UUID | None = None,
    entidad: str | None = None,
    entidad_id: uuid.UUID | None = None,
    antes: dict | None = None,
    despues: dict | None = None,
) -> None:
    """Agrega el movimiento a la transacción de quien llama (sin commit)."""
    s.add(
        Actividad(
            negocio_id=negocio_id,
            actor_tipo=actor.tipo,
            usuario_id=actor.usuario_id,
            actor_nombre=actor.nombre,
            categoria=categoria,
            accion=accion,
            descripcion=descripcion,
            recurso_id=recurso_id,
            entidad=entidad,
            entidad_id=entidad_id,
            antes=_json(antes) if antes is not None else None,
            despues=_json(despues) if despues is not None else None,
        )
    )


def cuando(negocio: Negocio, momento: datetime) -> str:
    """ "mié 04/11 21:00", en la hora del complejo."""
    local = momento.astimezone(zona_del_negocio(negocio))
    return f"{DIAS[local.weekday()]} {local:%d/%m %H:%M}"


def la_reserva(s: Session, negocio: Negocio, reserva: Reserva, con_nombre: bool = True) -> str:
    """ "Martín Gómez, Cancha 1, mié 04/11 21:00" (sin el nombre si es un bloqueo, o si lo
    hizo el mismo jugador)."""
    cancha = s.scalar(select(Recurso.nombre).where(Recurso.id == reserva.recurso_id))
    partes = [cancha or "cancha", cuando(negocio, reserva.inicio)]
    if con_nombre and reserva.cliente_id is not None:
        nombre = s.scalar(select(Cliente.nombre).where(Cliente.id == reserva.cliente_id))
        partes.insert(0, nombre or "jugador")
    return ", ".join(partes)


def plata(monto: Decimal | None) -> str:
    """ "$10.000" (sin centavos si son cero)."""
    if monto is None:
        return "$0"
    entero = monto == monto.to_integral_value()
    texto = f"{monto:,.0f}" if entero else f"{monto:,.2f}"
    return "$" + texto.replace(",", "X").replace(".", ",").replace("X", ".")
