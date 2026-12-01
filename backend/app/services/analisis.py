"""Análisis del complejo para el dueño (Plan Pro): ocupación por cancha y por franja,
facturación día a día, cancelaciones, faltas, turnos fijos y clientes, comparado con el
período anterior. Y recomendaciones concretas que salen de reglas fijas sobre esos datos.

Todos los números los calcula este módulo con las reservas reales: la IA (informes.py)
solo los redacta, nunca los inventa ni los calcula."""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Cliente, Deporte, Horario, Negocio, Recurso, Reserva, TurnoFijo
from app.models.horario import vigente_en
from app.services.disponibilidad import zona_del_negocio

CERO = Decimal("0.00")
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábados", "domingos"]
DIA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

# Reglas de las recomendaciones.
OCUPACION_BAJA = 35  # % por debajo del cual conviene bajar el precio
OCUPACION_ALTA = 85  # % por encima del cual se puede evaluar subirlo
BAJA_SUGERIDA = 15  # % de descuento que se sugiere en las franjas flojas
SUBA_SUGERIDA = 10  # % de aumento que se sugiere en las franjas llenas
MINIMO_DE_TURNOS = 6  # una franja con menos turnos ofrecidos no alcanza para concluir
CANCHA_FLOJA = 0.6  # una cancha con menos del 60% de la ocupación promedio de su deporte
SEMANAS_SEGUIDAS = 3  # para ofrecer un turno fijo
FALTAS_DE_UN_CLIENTE = 2


@dataclass
class Celda:
    """Un horario de un día de la semana: turnos ofrecidos y reservados en el período."""

    ofrecidos: int = 0
    reservados: int = 0
    fin: str = ""  # hora en que termina el turno
    precios: Counter = field(default_factory=Counter)


def _minutos(t: time) -> int:
    return t.hour * 60 + t.minute


def _hora(minutos: int) -> str:
    return f"{(minutos // 60) % 24:02d}:{minutos % 60:02d}"


def _pct(parte: int, total: int) -> int:
    return min(100, round(100 * parte / total)) if total else 0


def _dias_de_la_semana(desde: date, hasta: date) -> Counter:
    """Cuántas veces cae cada día de la semana en [desde, hasta)."""
    veces: Counter = Counter()
    dia = desde
    while dia < hasta:
        veces[dia.weekday()] += 1
        dia += timedelta(days=1)
    return veces


def _reservas(session: Session, negocio: Negocio, desde: date, hasta: date, *estados: str):
    zona = zona_del_negocio(negocio)
    return session.scalars(
        select(Reserva).where(
            Reserva.negocio_id == negocio.id,
            Reserva.estado.in_(estados),
            Reserva.cliente_id.is_not(None),
            Reserva.inicio >= datetime.combine(desde, time(), zona),
            Reserva.inicio < datetime.combine(hasta, time(), zona),
        )
    ).all()


def _precio_cobrado(r: Reserva) -> Decimal:
    if r.saldo_cobrado and r.saldo_en_efectivo and r.precio_efectivo is not None:
        return r.precio_efectivo
    return r.precio or CERO


def _totales(session: Session, negocio: Negocio, desde: date, hasta: date) -> dict[str, Any]:
    confirmadas = _reservas(session, negocio, desde, hasta, "confirmada")
    canceladas = _reservas(session, negocio, desde, hasta, "cancelada")
    return {
        "reservas": len(confirmadas),
        "facturacion": sum((_precio_cobrado(r) for r in confirmadas), CERO),
        "cancelaciones": len(canceladas),
        "faltas": sum(1 for r in confirmadas if r.asistencia == "no_vino"),
        "de_turnos_fijos": sum(1 for r in confirmadas if r.turno_fijo_id is not None),
        "sin_intervencion": sum(1 for r in confirmadas if r.origen != "panel"),
    }


def _variacion(actual: Decimal | int, anterior: Decimal | int) -> int | None:
    if not anterior:
        return None
    return round(100 * (Decimal(actual) - Decimal(anterior)) / Decimal(anterior))


def analizar(session: Session, negocio: Negocio, desde: date, hasta: date) -> dict[str, Any]:
    """El análisis de [desde, hasta) y del período anterior del mismo largo."""
    zona = zona_del_negocio(negocio)
    dias = (hasta - desde).days
    veces = _dias_de_la_semana(desde, hasta)

    canchas = session.execute(
        select(Recurso.id, Recurso.nombre, Deporte.nombre)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.negocio_id == negocio.id, Recurso.activo)
        .order_by(Recurso.orden, Recurso.nombre)
    ).all()
    nombre_de = {c[0]: c[1] for c in canchas}
    deporte_de = {c[0]: c[2] for c in canchas}

    # Turnos ofrecidos por cancha y por (día, hora), con su precio.
    celdas: dict[tuple[int, str], Celda] = defaultdict(Celda)
    ofrecidos_cancha: Counter = Counter()
    for h in session.scalars(
        select(Horario).where(
            Horario.negocio_id == negocio.id,
            Horario.recurso_id.in_(list(nombre_de)),
            # Los horarios del último día del período (si cambiaron en el medio, es una
            # aproximación: alcanza para comparar ocupación).
            vigente_en(hasta - timedelta(days=1)),
        )
    ):
        inicio, fin = _minutos(h.desde), _minutos(h.hasta)
        if fin <= inicio:
            fin += 24 * 60
        t = inicio
        while t + h.duracion_turno_min <= fin:
            dia = (h.dia_semana + t // (24 * 60)) % 7
            celda = celdas[(dia, _hora(t))]
            celda.ofrecidos += veces[dia]
            celda.fin = _hora(t + h.duracion_turno_min)
            celda.precios[h.precio] += 1
            ofrecidos_cancha[h.recurso_id] += veces[dia]
            t += h.duracion_turno_min

    confirmadas = _reservas(session, negocio, desde, hasta, "confirmada")
    reservas_cancha: Counter = Counter()
    por_fecha: dict[date, list] = defaultdict(lambda: [0, CERO])
    for r in confirmadas:
        local = r.inicio.astimezone(zona)
        celda = celdas.get((local.weekday(), local.strftime("%H:%M")))
        if celda is not None:
            celda.reservados += 1
        reservas_cancha[r.recurso_id] += 1
        por_fecha[local.date()][0] += 1
        por_fecha[local.date()][1] += _precio_cobrado(r)

    actual = _totales(session, negocio, desde, hasta)
    anterior = _totales(session, negocio, desde - timedelta(days=dias), desde)
    total_ofrecidos = sum(c.ofrecidos for c in celdas.values())
    actual["ocupacion"] = _pct(sum(c.reservados for c in celdas.values()), total_ofrecidos)
    anterior_ofrecidos = total_ofrecidos  # los mismos horarios: alcanza para comparar
    anterior["ocupacion"] = _pct(anterior["reservas"], anterior_ofrecidos)

    clientes = Counter(r.cliente_id for r in confirmadas)
    activos_fijos = session.scalars(
        select(TurnoFijo).where(TurnoFijo.negocio_id == negocio.id, TurnoFijo.activo)
    ).all()

    por_cancha = [
        {
            "cancha": nombre_de[cid],
            "deporte": deporte_de[cid],
            "ofrecidos": ofrecidos_cancha[cid],
            "reservas": reservas_cancha[cid],
            "ocupacion": _pct(reservas_cancha[cid], ofrecidos_cancha[cid]),
        }
        for cid in nombre_de
    ]
    franjas = [
        {
            "dia": dia,
            "hora": hora,
            "ofrecidos": c.ofrecidos,
            "reservas": c.reservados,
            "ocupacion": _pct(c.reservados, c.ofrecidos),
        }
        for (dia, hora), c in sorted(celdas.items())
        if c.ofrecidos
    ]
    diario = []
    dia = desde
    while dia < hasta:
        reservas, monto = por_fecha.get(dia, [0, CERO])
        diario.append({"fecha": dia.isoformat(), "reservas": reservas, "facturacion": monto})
        dia += timedelta(days=1)

    analisis = {
        "desde": desde.isoformat(),
        "hasta": (hasta - timedelta(days=1)).isoformat(),
        "dias": dias,
        "actual": actual,
        "anterior": anterior,
        "variacion": {
            "reservas": _variacion(actual["reservas"], anterior["reservas"]),
            "facturacion": _variacion(actual["facturacion"], anterior["facturacion"]),
            "ocupacion_puntos": actual["ocupacion"] - anterior["ocupacion"],
        },
        "por_cancha": por_cancha,
        "franjas": franjas,
        "diario": diario,
        "turnos_fijos_activos": len(activos_fijos),
        "clientes": {
            "distintos": len(clientes),
            "que_repiten": sum(1 for n in clientes.values() if n >= 2),
        },
    }
    analisis["recomendaciones"] = recomendaciones(
        session, negocio, desde, hasta, celdas, por_cancha, activos_fijos, confirmadas
    )
    return analisis


# --- Recomendaciones ---


def _texto_dias(dias: list[int]) -> str:
    """[0,1,2,3,4] -> "de lunes a viernes"; [5,6] -> "los sábados y domingos"."""
    dias = sorted(set(dias))
    if len(dias) >= 3 and dias == list(range(dias[0], dias[-1] + 1)):
        return f"de {DIA[dias[0]]} a {DIA[dias[-1]]}"
    nombres = [DIAS[d] for d in dias]
    if len(nombres) == 1:
        return f"los {nombres[0]}"
    return "los " + ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _bandas(celdas: dict[tuple[int, str], Celda], cumple) -> list[dict[str, Any]]:
    """Horarios seguidos de un mismo día que cumplen la condición, agrupados por horario
    entre días: "de lunes a viernes de 13:00 a 17:00"."""
    por_dia: dict[int, list[tuple[str, Celda]]] = defaultdict(list)
    for (dia, hora), c in sorted(celdas.items()):
        if c.ofrecidos:
            por_dia[dia].append((hora, c))
    tramos: dict[tuple[str, str], list[tuple[int, list[Celda]]]] = defaultdict(list)
    for dia, horas in por_dia.items():
        actual: list[tuple[str, Celda]] = []
        for hora, c in [*horas, ("", None)]:
            if (
                c is not None
                and cumple(_pct(c.reservados, c.ofrecidos))
                and (not actual or actual[-1][1].fin == hora)
            ):
                actual.append((hora, c))
                continue
            if actual:
                tramos[(actual[0][0], actual[-1][1].fin)].append((dia, [x[1] for x in actual]))
            actual = (
                [(hora, c)] if c is not None and cumple(_pct(c.reservados, c.ofrecidos)) else []
            )
    bandas = []
    for (inicio, fin), dias in tramos.items():
        todas = [c for _, cs in dias for c in cs]
        ofrecidos = sum(c.ofrecidos for c in todas)
        if ofrecidos < MINIMO_DE_TURNOS:
            continue
        precios: Counter = Counter()
        for c in todas:
            precios.update(c.precios)
        bandas.append(
            {
                "dias": sorted(d for d, _ in dias),
                "desde": inicio,
                "hasta": fin,
                "ofrecidos": ofrecidos,
                "reservas": sum(c.reservados for c in todas),
                "ocupacion": _pct(sum(c.reservados for c in todas), ofrecidos),
                "precio": precios.most_common(1)[0][0] if precios else None,
            }
        )
    return bandas


def recomendaciones(
    session: Session,
    negocio: Negocio,
    desde: date,
    hasta: date,
    celdas: dict[tuple[int, str], Celda],
    por_cancha: list[dict[str, Any]],
    activos_fijos: list[TurnoFijo],
    confirmadas,
) -> list[dict[str, Any]]:
    """Propuestas concretas, cada una con los datos reales que la justifican. No se aplica
    nada: el dueño decide."""
    from app.services.actividad import plata

    salida: list[dict[str, Any]] = []

    bajas = sorted(_bandas(celdas, lambda p: p < OCUPACION_BAJA), key=lambda b: b["ocupacion"])
    for b in bajas[:2]:
        precio = f" (hoy {plata(b['precio'])})" if b["precio"] else ""
        salida.append(
            {
                "tipo": "precio_baja",
                "titulo": "Horario con poca demanda",
                "texto": f"{_texto_dias(b['dias']).capitalize()} entre las {b['desde']} y las "
                f"{b['hasta']} tenés una ocupación del {b['ocupacion']}%. Te recomendamos "
                f"bajar el precio un {BAJA_SUGERIDA}% en esa franja{precio} para incentivar "
                "las reservas.",
                "datos": {**b, "descuento_sugerido": BAJA_SUGERIDA},
            }
        )

    altas = sorted(_bandas(celdas, lambda p: p >= OCUPACION_ALTA), key=lambda b: -b["ofrecidos"])
    for b in altas[:2]:
        precio = f" (hoy {plata(b['precio'])})" if b["precio"] else ""
        salida.append(
            {
                "tipo": "precio_suba",
                "titulo": "Horario casi lleno",
                "texto": f"{_texto_dias(b['dias']).capitalize()} entre las {b['desde']} y las "
                f"{b['hasta']} tenés una ocupación del {b['ocupacion']}%. Podrías evaluar un "
                f"aumento de alrededor del {SUBA_SUGERIDA}% en esa franja{precio}.",
                "datos": {**b, "aumento_sugerido": SUBA_SUGERIDA},
            }
        )

    por_deporte: dict[str, list[dict]] = defaultdict(list)
    for c in por_cancha:
        if c["ofrecidos"]:
            por_deporte[c["deporte"]].append(c)
    for deporte, canchas in por_deporte.items():
        if len(canchas) < 2:
            continue
        promedio = sum(c["ocupacion"] for c in canchas) / len(canchas)
        for c in canchas:
            if promedio >= 15 and c["ocupacion"] < promedio * CANCHA_FLOJA:
                salida.append(
                    {
                        "tipo": "cancha_floja",
                        "titulo": f"{c['cancha']} se usa menos",
                        "texto": f"{c['cancha']} tuvo una ocupación del {c['ocupacion']}%, "
                        f"contra un {round(promedio)}% promedio de las canchas de {deporte}. Te "
                        "recomendamos una promoción específica para esa cancha.",
                        "datos": {**c, "promedio_del_deporte": round(promedio)},
                    }
                )

    salida += _ofrecer_turnos_fijos(session, negocio, hasta, activos_fijos)

    faltas = Counter(r.cliente_id for r in confirmadas if r.asistencia == "no_vino")
    for cliente_id, n in faltas.most_common(3):
        if n < FALTAS_DE_UN_CLIENTE:
            break
        cliente = session.get(Cliente, cliente_id)
        salida.append(
            {
                "tipo": "faltas",
                "titulo": "Un jugador que falta seguido",
                "texto": f"{cliente.nombre} faltó {n} veces sin avisar en este período. Podrías "
                "pedirle seña en efectivo o recordarle que cancele desde su link.",
                "datos": {"cliente": cliente.nombre, "faltas": n},
            }
        )
    return salida


def _ofrecer_turnos_fijos(
    session: Session, negocio: Negocio, hasta: date, activos_fijos: list[TurnoFijo]
) -> list[dict[str, Any]]:
    """Jugadores que reservaron el mismo día y hora varias semanas seguidas y no tienen
    turno fijo ahí."""
    zona = zona_del_negocio(negocio)
    semanas = SEMANAS_SEGUIDAS + 1
    reservas = _reservas(session, negocio, hasta - timedelta(weeks=semanas), hasta, "confirmada")
    fijos = {(f.cliente_id, f.dia_semana, f.desde.strftime("%H:%M")) for f in activos_fijos}
    vistas: dict[tuple[uuid.UUID, int, str], set[int]] = defaultdict(set)
    for r in reservas:
        if r.turno_fijo_id is not None:
            continue
        local = r.inicio.astimezone(zona)
        semana = (hasta - local.date()).days // 7
        vistas[(r.cliente_id, local.weekday(), local.strftime("%H:%M"))].add(semana)
    # Una sugerencia por jugador: su horario con más semanas.
    mejor: dict[uuid.UUID, tuple[int, int, str]] = {}
    for (cliente_id, dia, hora), en_semanas in vistas.items():
        seguidas = max(
            (sum(1 for k in range(SEMANAS_SEGUIDAS) if s + k in en_semanas) for s in en_semanas),
            default=0,
        )
        if seguidas < SEMANAS_SEGUIDAS or (cliente_id, dia, hora) in fijos:
            continue
        if cliente_id not in mejor or len(en_semanas) > mejor[cliente_id][0]:
            mejor[cliente_id] = (len(en_semanas), dia, hora)
    salida = []
    for cliente_id, (_, dia, hora) in mejor.items():
        cliente = session.get(Cliente, cliente_id)
        dia_texto = DIAS[dia]
        salida.append(
            {
                "tipo": "turno_fijo",
                "titulo": "Un jugador para turno fijo",
                "texto": f"{cliente.nombre} reservó los {dia_texto} a las {hora} durante las "
                f"últimas {SEMANAS_SEGUIDAS} semanas seguidas. Podrías ofrecerle un turno fijo "
                "en ese horario.",
                "datos": {
                    "cliente": cliente.nombre,
                    "telefono": cliente.telefono,
                    "dia": dia,
                    "hora": hora,
                    "semanas": SEMANAS_SEGUIDAS,
                },
            }
        )
    return salida[:3]
