"""Precios con fecha de vigencia: el precio nuevo rige desde esa fecha, para las reservas
nuevas y para las ya hechas desde esa fecha; la seña no cambia y queda el historial."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from app.main import app
from tests.test_agenda import cargar, complejo, entrar  # noqa: F401

BA = ZoneInfo("America/Argentina/Buenos_Aires")
FRANJA = {"dias": [0, 1, 2, 3, 4, 5, 6], "desde": "18:00", "hasta": "00:00",
          "duracion_turno_min": 60}  # fmt: skip


def reservar_el(dueno, complejo, dia, hora: int = 19):  # noqa: F811
    r = dueno.post(
        f"/panel/{complejo['slug']}/reservas",
        json={
            "recurso_id": str(complejo["canchas"][0]),
            "inicio": datetime.combine(dia, time(hora), tzinfo=BA).isoformat(),
            "nombre": "Martín Gómez",
            "telefono": "11 5555-1234",
            "sena_en_efectivo": True,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def precio_publico(complejo, dia) -> str:  # noqa: F811
    turnos = (
        TestClient(app)
        .get(
            f"/publico/complejos/{complejo['slug']}/disponibilidad",
            params={"deporte": "futbol7", "fecha": dia.isoformat()},
        )
        .json()["turnos"]
    )
    return turnos[0]["libres"][0]["precio"]


def test_el_precio_nuevo_rige_desde_la_fecha(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    base = f"/panel/{complejo['slug']}"
    manana = complejo["fecha"]
    vigencia = manana + timedelta(days=6)
    antes_de_la_fecha = reservar_el(dueno, complejo, manana)
    despues_de_la_fecha = reservar_el(dueno, complejo, manana + timedelta(days=9))
    assert despues_de_la_fecha["sena"] == "16000.00"  # 20% de 80.000

    previa = dueno.get(
        f"{base}/horarios/reservas-desde",
        params={"desde": vigencia.isoformat(), "canchas": [str(c) for c in complejo["canchas"]]},
    )
    assert previa.json() == {"reservas": 1}

    guardado = dueno.put(
        f"{base}/horarios",
        json={"canchas": [str(c) for c in complejo["canchas"]],
              "franjas": [FRANJA | {"precio": "100000"}], "vigente_desde": vigencia.isoformat()},
    )  # fmt: skip
    assert guardado.status_code == 200, guardado.text
    assert guardado.json()["reservas_actualizadas"] == 1

    # La página: precio viejo antes de la fecha, nuevo desde la fecha.
    assert precio_publico(complejo, manana) == "80000.00"
    assert precio_publico(complejo, vigencia) == "100000.00"
    # Las reservas: la de antes no cambia; la de después toma el precio nuevo y conserva la
    # seña que dejó (el saldo se recalcula).
    r1 = dueno.get(f"{base}/reservas/{antes_de_la_fecha['id']}").json()
    r2 = dueno.get(f"{base}/reservas/{despues_de_la_fecha['id']}").json()
    assert r1["precio"] == "80000.00"
    assert (r2["precio"], r2["sena"], r2["saldo"]) == ("100000.00", "16000.00", "84000.00")

    # Historial: la versión de hoy termina el día antes y la nueva está programada.
    versiones = dueno.get(f"{base}/canchas/{complejo['canchas'][0]}/precios").json()
    assert [v["estado"] for v in versiones] == ["programado", "vigente"]
    assert versiones[1]["hasta"] == (vigencia - timedelta(days=1)).isoformat()
    # El editor muestra lo que rige hoy.
    hoy = dueno.get(f"{base}/canchas/{complejo['canchas'][0]}/horarios").json()
    assert hoy[0]["precio"] == "80000.00"


def test_cambio_desde_hoy_y_fecha_pasada(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    base = f"/panel/{complejo['slug']}"
    reserva = cargar(dueno, complejo, 0, 20).json()
    canchas = [str(c) for c in complejo["canchas"]]
    r = dueno.put(f"{base}/horarios", json={"canchas": canchas,
                                            "franjas": [FRANJA | {"precio": "90000"}]})  # fmt: skip
    assert r.json()["reservas_actualizadas"] == 1
    assert dueno.get(f"{base}/reservas/{reserva['id']}").json()["precio"] == "90000.00"
    # Volver a guardar el mismo día no llena el historial.
    dueno.put(f"{base}/horarios", json={"canchas": canchas,
                                        "franjas": [FRANJA | {"precio": "95000"}]})  # fmt: skip
    versiones = dueno.get(f"{base}/canchas/{complejo['canchas'][0]}/precios").json()
    assert [v["estado"] for v in versiones] == ["vigente", "anterior"]
    ayer = complejo["fecha"] - timedelta(days=2)
    pasada = dueno.put(
        f"{base}/horarios",
        json={"canchas": canchas, "franjas": [FRANJA | {"precio": "1"}],
              "vigente_desde": ayer.isoformat()},
    )  # fmt: skip
    assert pasada.status_code == 422
