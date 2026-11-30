"""Análisis, recomendaciones e informes (Plan Pro): números reales, reglas fijas y una IA
que solo redacta."""

import json
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import sesion_de_negocio
from app.models import Cliente, Informe, Negocio, Reserva
from app.services import ia, informes
from app.services.analisis import analizar
from app.services.disponibilidad import hoy_en_el_negocio
from tests.test_agenda import complejo, entrar  # noqa: F401

BA = ZoneInfo("America/Argentina/Buenos_Aires")


def cliente(admin: Session, negocio_id: uuid.UUID, nombre: str) -> uuid.UUID:
    c = Cliente(negocio_id=negocio_id, nombre=nombre, telefono=uuid.uuid4().hex[:10])
    admin.add(c)
    admin.flush()
    return c.id


def jugado(admin: Session, negocio_id, cancha, cliente_id, dia: date, hora: int, **extra):
    inicio = datetime.combine(dia, time(hora), tzinfo=BA)
    admin.add(
        Reserva(
            negocio_id=negocio_id,
            recurso_id=cancha,
            cliente_id=cliente_id,
            inicio=inicio,
            fin=inicio + timedelta(hours=1),
            estado="confirmada",
            precio=Decimal("80000"),
            origen="web",
            **extra,
        )  # fmt: skip
    )


@pytest.fixture(autouse=True)
def sin_ia(monkeypatch) -> None:
    """Los tests nunca llaman al proveedor de IA de verdad (aunque haya LLM_API_KEY)."""
    monkeypatch.setattr(ia, "disponible", lambda: False)


@pytest.fixture
def con_historia(complejo, admin: Session) -> dict:  # noqa: F811
    """3 semanas jugadas: las dos canchas llenas a las 21, la Cancha 1 también a las 22 y
    23; Juan los mismos día y hora 3 semanas seguidas; Pedro faltó 2 veces."""
    negocio = complejo["negocio"]
    hoy = hoy_en_el_negocio(negocio)
    desde = hoy - timedelta(days=21)
    c1, c2 = complejo["canchas"]
    habitual = cliente(admin, negocio.id, "Habitual")
    juan = cliente(admin, negocio.id, "Juan Pérez")
    pedro = cliente(admin, negocio.id, "Pedro Gómez")
    dia = desde
    while dia < hoy:
        for cancha, hora in ((c1, 21), (c2, 21), (c1, 22), (c1, 23)):
            jugado(admin, negocio.id, cancha, habitual, dia, hora)
        dia += timedelta(days=1)
    for semana in range(3):
        jugado(admin, negocio.id, c2, juan, hoy - timedelta(days=1 + 7 * semana), 19)
    for n in range(2):
        jugado(admin, negocio.id, c2, pedro, hoy - timedelta(days=3 + n), 18, asistencia="no_vino")
    negocio_db = admin.get(Negocio, negocio.id)
    negocio_db.plan = "pro"
    admin.commit()
    return {**complejo, "desde": desde, "hasta": hoy}


def test_numeros_y_recomendaciones(con_historia) -> None:
    negocio = con_historia["negocio"]
    with sesion_de_negocio(negocio.id) as s:
        a = analizar(s, negocio, con_historia["desde"], con_historia["hasta"])
    # 21 días x 4 reservas + 3 de Juan + 2 de Pedro.
    assert a["actual"]["reservas"] == 21 * 4 + 5
    assert a["actual"]["facturacion"] == Decimal("80000") * (21 * 4 + 5)
    assert a["actual"]["faltas"] == 2
    canchas = {c["cancha"]: c for c in a["por_cancha"]}
    # Cada cancha ofrece 6 turnos por día.
    assert canchas["Cancha 1"]["ofrecidos"] == 21 * 6
    assert canchas["Cancha 1"]["ocupacion"] == 50  # 63 de 126
    assert len(a["diario"]) == 21

    tipos = [r["tipo"] for r in a["recomendaciones"]]
    assert "precio_suba" in tipos and "precio_baja" in tipos
    suba = next(r for r in a["recomendaciones"] if r["tipo"] == "precio_suba")
    assert suba["datos"]["desde"] == "21:00" and suba["datos"]["ocupacion"] == 100
    assert "De lunes a domingo entre las 21:00 y las 22:00" in suba["texto"]
    floja = next(r for r in a["recomendaciones"] if r["tipo"] == "cancha_floja")
    assert floja["datos"]["cancha"] == "Cancha 2"
    fijos = {r["datos"]["cliente"]: r for r in a["recomendaciones"] if r["tipo"] == "turno_fijo"}
    assert fijos["Juan Pérez"]["datos"]["hora"] == "19:00"
    faltas = next(r for r in a["recomendaciones"] if r["tipo"] == "faltas")
    assert faltas["datos"] == {"cliente": "Pedro Gómez", "faltas": 2}


def test_informe_sin_ia_sale_de_las_reglas(con_historia) -> None:
    negocio = con_historia["negocio"]
    with sesion_de_negocio(negocio.id) as s:
        informe = informes.generar(
            s, negocio, "a_pedido", con_historia["desde"], con_historia["hasta"]
        )
        s.commit()
        assert informe.con_ia is False
        assert "89 reservas" in informe.contenido["resumen"]
        assert len(informe.contenido["recomendaciones"]) == len(informe.datos["recomendaciones"])


def _ia_que_responde(monkeypatch, contenido: dict) -> None:
    monkeypatch.setattr(ia, "disponible", lambda: True)
    monkeypatch.setattr(
        ia, "responder", lambda mensajes, herramientas: ia.Respuesta(texto=json.dumps(contenido))
    )


def test_la_ia_redacta_pero_no_inventa(con_historia, monkeypatch) -> None:
    negocio = con_historia["negocio"]
    real = {
        "resumen": "Tuviste 89 reservas y facturaste $7.120.000.",
        "positivos": ["La Cancha 1 llegó al 50% de ocupación."],
        "oportunidades": ["Hubo 2 faltas sin aviso."],
    }
    _ia_que_responde(monkeypatch, real)
    with sesion_de_negocio(negocio.id) as s:
        informe = informes.generar(
            s, negocio, "a_pedido", con_historia["desde"], con_historia["hasta"]
        )
        assert informe.con_ia is True
        assert informe.contenido["resumen"] == real["resumen"]
        # Las recomendaciones son siempre las de las reglas.
        assert (
            informe.contenido["recomendaciones"][0]["texto"]
            == (informe.datos["recomendaciones"][0]["texto"])
        )

        _ia_que_responde(monkeypatch, {**real, "resumen": "Facturaste $9.999.999, un 37% más."})
        inventado = informes.generar(
            s, negocio, "a_pedido", con_historia["desde"], con_historia["hasta"]
        )
        assert inventado.con_ia is False
        assert "9.999.999" not in inventado.contenido["resumen"]


def test_endpoints_del_plan_pro(con_historia) -> None:
    dueno = entrar(con_historia["dueno"])
    base = f"/panel/{con_historia['slug']}"
    analisis = dueno.get(f"{base}/analisis")
    assert analisis.status_code == 200, analisis.text
    assert analisis.json()["actual"]["reservas"] > 0
    creado = dueno.post(f"{base}/informes", json={})
    assert creado.status_code == 201, creado.text
    lista = dueno.get(f"{base}/informes").json()
    assert [i["id"] for i in lista] == [creado.json()["id"]]
    assert dueno.get(f"{base}/informes/{creado.json()['id']}").json()["contenido"]["resumen"]
    # El empleado no ve el análisis.
    assert entrar(con_historia["empleado"]).get(f"{base}/analisis").status_code == 403


def test_sin_plan_pro_no_hay_analisis(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    assert dueno.get(f"/panel/{complejo['slug']}/analisis").status_code == 403
    assert dueno.post(f"/panel/{complejo['slug']}/informes", json={}).status_code == 403


def test_la_tarea_arma_el_semanal_y_el_mensual_una_vez(con_historia, admin, monkeypatch) -> None:
    negocio = admin.get(Negocio, con_historia["negocio"].id)
    negocio.creado_a = datetime(2026, 1, 1, tzinfo=BA)
    admin.commit()
    # Lunes 30/11/2026 a las 10: corresponde la semana del 23 al 29 y el mes de octubre.
    monkeypatch.setattr(informes, "ahora", lambda: datetime(2026, 11, 30, 10, tzinfo=BA))
    assert informes.generar_pendientes(admin) >= 2
    with sesion_de_negocio(negocio.id) as s:
        hechos = {(i.tipo, i.desde) for i in s.scalars(select(Informe))}
    assert ("semanal", date(2026, 11, 23)) in hechos
    assert ("mensual", date(2026, 10, 1)) in hechos
    assert informes.generar_pendientes(admin) == 0
