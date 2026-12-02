"""La tarea periódica que llama un cron externo: clave, y que corre el tick."""

from fastapi.testclient import TestClient

from app.config import get_settings
from app.jobs import tick
from app.main import app

CLAVE = "clave-de-prueba-para-las-tareas-123"


def _cliente(monkeypatch, clave: str):
    monkeypatch.setattr(get_settings(), "tareas_clave", clave)
    return TestClient(app)


def test_sin_clave_configurada_no_existe(monkeypatch):
    r = _cliente(monkeypatch, "").post("/tareas/tick", headers={"X-Tareas-Clave": "algo"})
    assert r.status_code == 404


def test_clave_incorrecta_o_faltante(monkeypatch):
    cliente = _cliente(monkeypatch, CLAVE)
    assert cliente.post("/tareas/tick").status_code == 401
    assert cliente.post("/tareas/tick", headers={"X-Tareas-Clave": "otra"}).status_code == 401


def test_con_la_clave_corre_el_tick(monkeypatch):
    llamadas = []
    monkeypatch.setattr(tick, "main", lambda: llamadas.append(1))
    cliente = _cliente(monkeypatch, CLAVE)
    for _ in range(2):
        r = cliente.post("/tareas/tick", headers={"X-Tareas-Clave": CLAVE})
        assert r.status_code == 202
    # Cada llamado corrió y soltó el candado para el siguiente.
    assert llamadas == [1, 1]


def test_un_error_en_el_tick_no_traba_los_siguientes(monkeypatch):
    def falla():
        raise RuntimeError("se cayó la base")

    monkeypatch.setattr(tick, "main", falla)
    cliente = _cliente(monkeypatch, CLAVE)
    assert cliente.post("/tareas/tick", headers={"X-Tareas-Clave": CLAVE}).status_code == 202
    monkeypatch.setattr(tick, "main", lambda: None)
    r = cliente.post("/tareas/tick", headers={"X-Tareas-Clave": CLAVE})
    assert r.json() == {"estado": "en marcha"}
