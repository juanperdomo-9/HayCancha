"""Informes del complejo (Plan Pro): semanales, mensuales y a pedido.

Los números salen siempre de `analisis.analizar`. Las recomendaciones son las de las reglas,
tal cual. La IA solo redacta el resumen, lo positivo y las oportunidades a partir de esos
números; si usa un número que no está en el análisis, se descarta lo que escribió y queda
el texto armado por reglas. Nada se aplica solo: el dueño decide."""

import json
import logging
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Negocio
from app.models.informe import Informe
from app.services import ia
from app.services.actividad import _json, plata
from app.services.analisis import analizar
from app.services.disponibilidad import ahora, zona_del_negocio

logger = logging.getLogger(__name__)

PLAN_PRO = "pro"
# El semanal y el mensual se arman desde esta hora (local) del lunes y del día 1.
HORA_DEL_INFORME = time(6)
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]  # fmt: skip


def periodo_semanal(hoy: date) -> tuple[date, date]:
    """La última semana completa (lunes a domingo): [desde, hasta)."""
    lunes = hoy - timedelta(days=hoy.weekday())
    return lunes - timedelta(weeks=1), lunes


def periodo_mensual(hoy: date) -> tuple[date, date]:
    """El último mes completo: [desde, hasta)."""
    primero = hoy.replace(day=1)
    anterior = (primero - timedelta(days=1)).replace(day=1)
    return anterior, primero


def texto_del_periodo(tipo: str, desde: date, hasta_inclusive: date) -> str:
    if tipo == "mensual":
        return f"{MESES[desde.month - 1]} {desde.year}"
    return (
        f"del {desde.day} de {MESES[desde.month - 1]} al {hasta_inclusive.day} de "
        f"{MESES[hasta_inclusive.month - 1]}"
    )


def generar(s: Session, negocio: Negocio, tipo: str, desde: date, hasta: date) -> Informe:
    """Arma el informe de [desde, hasta) y lo agrega a la sesión (sin commit)."""
    datos = _json(analizar(s, negocio, desde, hasta))
    contenido, con_ia = redactar(negocio, tipo, datos)
    informe = Informe(
        negocio_id=negocio.id,
        tipo=tipo,
        desde=desde,
        hasta=hasta - timedelta(days=1),
        datos=datos,
        contenido=contenido,
        con_ia=con_ia,
    )
    s.add(informe)
    s.flush()
    return informe


# --- Texto ---


def _n(valor: Any) -> Decimal:
    return Decimal(str(valor or 0))


def por_reglas(tipo: str, datos: dict[str, Any]) -> dict[str, Any]:
    """El informe sin IA: frases armadas con los números del análisis."""
    a, ant, var = datos["actual"], datos["anterior"], datos["variacion"]
    periodo = {"semanal": "la semana", "mensual": "el mes"}.get(tipo, "el período")
    resumen = (
        f"En {periodo} tuviste {a['reservas']} reservas, una ocupación del {a['ocupacion']}% "
        f"y una facturación de {plata(_n(a['facturacion']))}."
    )
    if var["facturacion"] is not None:
        signo = "más" if var["facturacion"] >= 0 else "menos"
        resumen += (
            f" Son {abs(var['facturacion'])}% {signo} que en el período anterior "
            f"({plata(_n(ant['facturacion']))})."
        )
    positivos: list[str] = []
    oportunidades: list[str] = []
    if var["facturacion"] is not None and var["facturacion"] > 0:
        positivos.append(f"La facturación creció un {var['facturacion']}%.")
    if var["reservas"] is not None and var["reservas"] > 0:
        positivos.append(f"Las reservas subieron un {var['reservas']}%.")
    if a["sin_intervencion"]:
        positivos.append(
            f"{a['sin_intervencion']} reservas entraron solas, sin que tengas que intervenir."
        )
    canchas = sorted(datos["por_cancha"], key=lambda c: -c["ocupacion"])
    if canchas and canchas[0]["ocupacion"] >= 50:
        positivos.append(
            f"{canchas[0]['cancha']} fue la más usada, con un {canchas[0]['ocupacion']}% de "
            "ocupación."
        )
    if a["reservas"] and not a["faltas"]:
        positivos.append("Nadie faltó sin avisar.")
    if var["facturacion"] is not None and var["facturacion"] < 0:
        oportunidades.append(
            f"La facturación bajó un {abs(var['facturacion'])}% respecto del período anterior."
        )
    if a["cancelaciones"]:
        oportunidades.append(f"Hubo {a['cancelaciones']} cancelaciones.")
    if a["faltas"]:
        oportunidades.append(f"Hubo {a['faltas']} faltas sin aviso.")
    if a["ocupacion"] < 40:
        oportunidades.append(
            f"La ocupación general fue del {a['ocupacion']}%: hay muchos turnos libres para llenar."
        )
    if not positivos and not oportunidades:
        positivos.append("Todavía hay pocos datos para sacar conclusiones.")
    return {
        "resumen": resumen,
        "positivos": positivos,
        "oportunidades": oportunidades,
        "recomendaciones": [
            {"titulo": r["titulo"], "texto": r["texto"]} for r in datos["recomendaciones"]
        ],
    }


SISTEMA = (
    "Sos el analista de un complejo deportivo en Argentina y le escribís al dueño en español "
    "rioplatense, con voseo, claro y concreto. Te paso un JSON con el análisis del período "
    "(números reales). Escribí SOLO con esos números: no calcules otros ni inventes datos, "
    "porcentajes o montos. Si algo no está en el JSON, no lo menciones. Montos con formato "
    "$1.250.000. Hablá como alguien que conoce el negocio: nada de obviedades ni de datos en "
    "cero. Si hay pocos datos, decilo en el resumen y no fuerces cosas positivas (una lista "
    'puede quedar vacía). Respondé SOLO un JSON: {"resumen": "2 o 3 oraciones", "positivos": '
    '["…"], "oportunidades": ["…"]} (cada lista de 0 a 4 frases cortas).'
)


def _numeros_permitidos(datos: Any, salida: set[int] | None = None) -> set[int]:
    salida = set() if salida is None else salida
    if isinstance(datos, dict):
        for v in datos.values():
            _numeros_permitidos(v, salida)
    elif isinstance(datos, list):
        for v in datos:
            _numeros_permitidos(v, salida)
    elif isinstance(datos, bool):
        pass
    elif isinstance(datos, (int, float, Decimal)):
        salida.add(abs(int(datos)))
    elif isinstance(datos, str):
        for parte in re.findall(r"\d+(?:\.\d+)?", datos):
            salida.add(int(Decimal(parte)))
    return salida


def _numeros_del_texto(texto: str) -> set[int]:
    numeros = set()
    for crudo in re.findall(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?", texto):
        entero = crudo.split(",")[0].replace(".", "")
        numeros.add(int(entero))
    return numeros


def solo_numeros_reales(contenido: dict[str, Any], datos: dict[str, Any]) -> bool:
    """Si todos los números del texto (de más de un dígito) están en el análisis, o son
    diferencias entre el período actual y el anterior."""
    permitidos = _numeros_permitidos(datos)
    a, ant = datos["actual"], datos["anterior"]
    for clave in ("reservas", "cancelaciones", "faltas", "ocupacion"):
        permitidos.add(abs(int(_n(a[clave]) - _n(ant[clave]))))
    permitidos.add(abs(int(_n(a["facturacion"]) - _n(ant["facturacion"]))))
    texto = " ".join([contenido["resumen"], *contenido["positivos"], *contenido["oportunidades"]])
    return all(n < 10 or n in permitidos for n in _numeros_del_texto(texto))


def redactar(negocio: Negocio, tipo: str, datos: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """(contenido, con_ia). Sin IA, o si la IA no cumple, el texto de las reglas."""
    base = por_reglas(tipo, datos)
    if not ia.disponible():
        return base, False
    para_la_ia = {k: v for k, v in datos.items() if k not in ("diario", "franjas")}
    mensajes = [
        {"role": "system", "content": SISTEMA},
        {
            "role": "user",
            "content": f"Complejo: {negocio.nombre}. Informe {tipo}.\n"
            + json.dumps(para_la_ia, ensure_ascii=False),
        },
    ]
    try:
        respuesta = ia.responder(mensajes, [])
    except ia.ErrorDeIA as error:
        logger.warning("Informe de %s sin IA: %s", negocio.slug, error)
        return base, False
    try:
        crudo = respuesta.texto.strip().removeprefix("```json").removeprefix("```")
        texto = json.loads(crudo.removesuffix("```").strip())
        contenido = {
            "resumen": str(texto["resumen"]).strip(),
            "positivos": [str(x).strip() for x in texto.get("positivos", [])][:4],
            "oportunidades": [str(x).strip() for x in texto.get("oportunidades", [])][:4],
            "recomendaciones": base["recomendaciones"],
        }
    except (ValueError, KeyError, TypeError, AttributeError):
        logger.warning("Informe de %s: la IA no devolvió un JSON válido", negocio.slug)
        return base, False
    if not contenido["resumen"] or not solo_numeros_reales(contenido, datos):
        logger.warning("Informe de %s: la IA usó números que no están en el análisis", negocio.slug)
        return base, False
    return contenido, True


# --- Tarea periódica ---


def _vencidos(negocio: Negocio, momento: datetime) -> list[tuple[str, date, date]]:
    """Los informes que ya corresponde tener (semanal desde el lunes a las 6, mensual desde
    el 1 a las 6), en la hora del complejo."""
    local = momento.astimezone(zona_del_negocio(negocio))
    hoy = local.date()
    pendientes = []
    lunes = hoy - timedelta(days=hoy.weekday())
    if local >= datetime.combine(lunes, HORA_DEL_INFORME, local.tzinfo):
        pendientes.append(("semanal", *periodo_semanal(hoy)))
    if local >= datetime.combine(hoy.replace(day=1), HORA_DEL_INFORME, local.tzinfo):
        pendientes.append(("mensual", *periodo_mensual(hoy)))
    return pendientes


def generar_pendientes(session_admin: Session) -> int:
    """Para la tarea periódica: arma los informes que faltan de los complejos con Plan Pro
    (solo de períodos en los que el complejo ya existía) y le avisa al dueño por email."""
    from app.db import sesion_de_negocio
    from app.services import email

    negocios = session_admin.scalars(
        select(Negocio).where(Negocio.plan == PLAN_PRO, Negocio.activo)
    ).all()
    momento = ahora()
    hechos = 0
    for negocio in negocios:
        for tipo, desde, hasta in _vencidos(negocio, momento):
            alta = negocio.creado_a.astimezone(zona_del_negocio(negocio)).date()
            if alta >= hasta:
                continue
            ya = session_admin.scalar(
                select(Informe.id).where(
                    Informe.negocio_id == negocio.id, Informe.tipo == tipo, Informe.desde == desde
                )
            )
            if ya:
                continue
            with sesion_de_negocio(negocio.id) as s:
                informe = generar(s, negocio, tipo, desde, hasta)
                s.commit()
                para = email.emails_de_duenos(s, negocio.id)
                if para:
                    email.enviar(email.informe_listo(negocio, para, informe))
            hechos += 1
    return hechos
