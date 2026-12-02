"""Feriados y días especiales: /panel/{slug}/feriados. Solo el dueño (y el superadmin).

El calendario trae los feriados nacionales; cada complejo configura los que quiera
(cerrado, horario o precio especial, adicionales y cumpleaños) y agrega días propios. La
configuración de una fecha gana sobre el horario habitual. Las reservas ya hechas no se
tocan: se avisa cuántas hay."""

from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.data.feriados_ar import del_anio
from app.db import sesion_de_negocio
from app.dependencias import requiere
from app.models import Reserva
from app.models.dia_especial import DiaEspecial
from app.schemas import feriados as esquemas
from app.services import actividad
from app.services.disponibilidad import hoy_en_el_negocio, zona_del_negocio

router = APIRouter(prefix="/panel/{slug}/feriados", tags=["feriados"])


def _reservas_del_dia(s, panel, fecha: date) -> int:
    zona = zona_del_negocio(panel.negocio)
    return s.scalar(
        select(func.count())
        .select_from(Reserva)
        .where(
            Reserva.negocio_id == panel.negocio_id,
            Reserva.cliente_id.is_not(None),
            Reserva.estado.in_(("pendiente_pago", "confirmada")),
            Reserva.inicio >= datetime.combine(fecha, time(0), zona),
            Reserva.inicio < datetime.combine(fecha + timedelta(days=1), time(0), zona),
        )
    )


def _del_calendario(s, panel, fecha, nombre, origen, tipo, dia: DiaEspecial | None):
    return esquemas.DiaDelCalendario(
        fecha=fecha,
        nombre=dia.nombre if dia else nombre,
        origen=origen,
        tipo=tipo,
        configurado=dia is not None,
        reservas=_reservas_del_dia(s, panel, fecha)
        if fecha >= hoy_en_el_negocio(panel.negocio)
        else 0,
        **(
            {
                "cerrado": dia.cerrado,
                "desde": dia.desde,
                "hasta": dia.hasta,
                "precio_modo": dia.precio_modo,
                "precio_valor": dia.precio_valor,
                "adicionales_off": dia.adicionales_off or [],
                "cumpleanos": dia.cumpleanos,
                "nota": dia.nota,
            }
            if dia
            else {}
        ),
    )


@router.get("")
def ver_calendario(
    panel: requiere("config.feriados"), anio: int | None = None
) -> list[esquemas.DiaDelCalendario]:
    """Los feriados nacionales del año y los días propios, con su configuración."""
    anio = anio or hoy_en_el_negocio(panel.negocio).year
    with sesion_de_negocio(panel.negocio_id) as s:
        configurados = {
            d.fecha: d
            for d in s.scalars(
                select(DiaEspecial).where(
                    DiaEspecial.negocio_id == panel.negocio_id,
                    DiaEspecial.fecha >= date(anio, 1, 1),
                    DiaEspecial.fecha <= date(anio, 12, 31),
                )
            )
        }
        dias = []
        for fecha, nombre, tipo in del_anio(anio):
            dias.append(
                _del_calendario(
                    s, panel, fecha, nombre, "nacional", tipo, configurados.pop(fecha, None)
                )
            )
        for fecha, dia in configurados.items():
            dias.append(_del_calendario(s, panel, fecha, dia.nombre, dia.origen, None, dia))
        return sorted(dias, key=lambda d: d.fecha)


def _texto(datos: esquemas.ConfiguracionDelDia) -> str:
    if datos.cerrado:
        return "cerrado"
    partes = []
    if datos.desde and datos.hasta:
        partes.append(f"de {datos.desde:%H:%M} a {datos.hasta:%H:%M}")
    if datos.precio_modo == "fijo" and datos.precio_valor is not None:
        partes.append(f"precio {actividad.plata(datos.precio_valor)}")
    elif datos.precio_modo == "porcentaje" and datos.precio_valor:
        partes.append(f"precio {'+' if datos.precio_valor > 0 else ''}{datos.precio_valor:g}%")
    if datos.adicionales_off:
        partes.append("sin algunos adicionales")
    if not datos.cumpleanos:
        partes.append("sin cumpleaños")
    return ", ".join(partes) or "como un día normal"


@router.put("/{fecha}")
def configurar_dia(
    fecha: date, datos: esquemas.ConfiguracionDelDia, panel: requiere("config.feriados")
) -> esquemas.DiaDelCalendario:
    """Configura (o agrega, si no es feriado nacional) un día especial."""
    if (datos.desde is None) != (datos.hasta is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Poné el horario de apertura y de cierre."
        )
    if datos.precio_modo != "normal" and datos.precio_valor is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Poné el precio especial.")
    if datos.precio_modo == "fijo" and datos.precio_valor is not None and datos.precio_valor < 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El precio no puede ser negativo."
        )
    nacional = next((f for f in del_anio(fecha.year) if f[0] == fecha), None)
    with sesion_de_negocio(panel.negocio_id) as s:
        dia = s.scalar(
            select(DiaEspecial).where(
                DiaEspecial.negocio_id == panel.negocio_id, DiaEspecial.fecha == fecha
            )
        )
        antes = (
            _texto(esquemas.ConfiguracionDelDia.model_validate(dia, from_attributes=True))
            if dia
            else None
        )
        if dia is None:
            dia = DiaEspecial(
                negocio_id=panel.negocio_id,
                fecha=fecha,
                origen="nacional" if nacional else "propio",
                nombre=datos.nombre,
            )
            s.add(dia)
        valores = datos.model_dump()
        valores["adicionales_off"] = [str(i) for i in datos.adicionales_off]
        for campo, valor in valores.items():
            setattr(dia, campo, valor)
        s.flush()
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "feriados",
            "dia_especial",
            f"Configuró el {fecha:%d/%m} ({dia.nombre}): {_texto(datos)}",
            entidad="dia_especial",
            entidad_id=dia.id,
            antes={"configuracion": antes} if antes else None,
            despues={"configuracion": _texto(datos)},
        )
        s.commit()
        return _del_calendario(
            s, panel, fecha, dia.nombre, dia.origen, nacional[2] if nacional else None, dia
        )


@router.delete("/{fecha}", status_code=status.HTTP_204_NO_CONTENT)
def quitar_dia(fecha: date, panel: requiere("config.feriados")) -> None:
    """Vuelve a ser un día normal (un día propio desaparece del calendario)."""
    with sesion_de_negocio(panel.negocio_id) as s:
        dia = s.scalar(
            select(DiaEspecial).where(
                DiaEspecial.negocio_id == panel.negocio_id, DiaEspecial.fecha == fecha
            )
        )
        if dia is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Ese día no tiene configuración.")
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "feriados",
            "dia_especial_quitado",
            f"Volvió el {fecha:%d/%m} ({dia.nombre}) a un día normal",
            entidad="dia_especial",
            entidad_id=dia.id,
        )
        s.delete(dia)
        s.commit()
