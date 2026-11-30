"""El jugador gestiona su turno fijo: se identifica, libera una fecha o lo da de baja, con
las reglas del complejo. Y el panel: faltas, cambios de titular u horario, y reactivar."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import sesion_de_negocio
from app.main import app
from app.models import Actividad, Reserva, TurnoFijo
from app.routers import turnos_fijos_publico
from tests.test_agenda import agenda, complejo, entrar, turno  # noqa: F401
from tests.test_turnos_fijos import crear_fijo


@pytest.fixture(autouse=True)
def sin_intentos_previos() -> None:
    turnos_fijos_publico._fallidos.clear()


def url(complejo, accion: str) -> str:  # noqa: F811
    return f"/publico/complejos/{complejo['slug']}/turnos-fijos/{accion}"


def identificarse(complejo, **cambios):  # noqa: F811
    datos = {
        "nombre": "martín",
        "apellido": "FIJO",
        "telefono": "11 5555-7777",
        "dia_semana": complejo["fecha"].weekday(),
        "hora": "21:00",
    } | cambios
    return TestClient(app).post(url(complejo, "identificar"), json=datos)


def reglas(complejo, **valores) -> None:  # noqa: F811
    r = entrar(complejo["dueno"]).patch(f"/panel/{complejo['slug']}/configuracion", json=valores)
    assert r.status_code == 200, r.text


def test_se_identifica_solo_el_titular(complejo) -> None:  # noqa: F811
    assert crear_fijo(entrar(complejo["dueno"]), complejo).status_code == 201
    assert identificarse(complejo, telefono="11 0000-0000").status_code == 404
    assert identificarse(complejo, nombre="Pedro").status_code == 404
    assert identificarse(complejo, apellido="Otro").status_code == 404
    assert identificarse(complejo, hora="22:00").status_code == 404
    mio = identificarse(complejo)
    assert mio.status_code == 200, mio.text
    datos = mio.json()
    assert (datos["titular"], datos["hora"], datos["activo"]) == ("Martín", "21:00", True)
    assert len(datos["proximas"]) >= 4 and all(f["puede_liberar"] for f in datos["proximas"])


def test_tope_de_intentos_fallidos(complejo) -> None:  # noqa: F811
    for _ in range(turnos_fijos_publico.MAX_INTENTOS_FALLIDOS):
        assert identificarse(complejo, telefono="11 0000-0000").status_code == 404
    assert identificarse(complejo).status_code == 429


def test_liberar_una_fecha_con_las_reglas(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    crear_fijo(dueno, complejo)
    reglas(complejo, tf_max_liberaciones_mes=1)
    mio = identificarse(complejo).json()
    primera = mio["proximas"][0]
    del_mismo_mes = [f for f in mio["proximas"][1:] if f["inicio"][:7] == primera["inicio"][:7]]

    liberada = TestClient(app).post(
        url(complejo, "liberar"), json={"token": mio["token"], "reserva_id": primera["id"]}
    )
    assert liberada.status_code == 200, liberada.text
    assert liberada.json()["liberaciones_mes"] in (0, 1)
    with sesion_de_negocio(complejo["negocio"].id) as s:
        reserva = s.get(Reserva, primera["id"])
        assert (reserva.estado, reserva.cancelada_por) == ("cancelada", "jugador")
        assert s.scalar(select(Actividad).where(Actividad.accion == "fecha_liberada"))
    # El turno quedó libre en la agenda; las demás fechas siguen.
    assert turno(agenda(dueno, complejo), complejo["canchas"][0], "21:00")["reserva"] is None
    assert len(liberada.json()["proximas"]) == len(mio["proximas"]) - 1
    # Tope de 1 por mes.
    if del_mismo_mes:
        otra = TestClient(app).post(
            url(complejo, "liberar"),
            json={"token": mio["token"], "reserva_id": del_mismo_mes[0]["id"]},
        )
        assert otra.status_code == 409


def test_sin_la_anticipacion_no_se_libera(complejo) -> None:  # noqa: F811
    crear_fijo(entrar(complejo["dueno"]), complejo)
    reglas(complejo, tf_horas_para_liberar=24 * 14)
    mio = identificarse(complejo).json()
    assert mio["proximas"][0]["puede_liberar"] is False
    r = TestClient(app).post(
        url(complejo, "liberar"),
        json={"token": mio["token"], "reserva_id": mio["proximas"][0]["id"]},
    )
    assert r.status_code == 409


def test_el_jugador_da_de_baja_su_turno_fijo(complejo) -> None:  # noqa: F811
    creado = crear_fijo(entrar(complejo["dueno"]), complejo).json()
    mio = identificarse(complejo).json()
    baja = TestClient(app).post(url(complejo, "baja"), json={"token": mio["token"]})
    assert baja.status_code == 200, baja.text
    assert (baja.json()["activo"], baja.json()["proximas"]) == (False, [])
    with sesion_de_negocio(complejo["negocio"].id) as s:
        fijo = s.get(TurnoFijo, creado["turno_fijo"]["id"])
        assert (fijo.activo, fijo.motivo_baja) == (False, "jugador")
        assert {r.cancelada_por for r in s.scalars(select(Reserva))} == {"jugador"}
    # Ya no se puede identificar con un turno dado de baja.
    assert identificarse(complejo).status_code == 404


def test_pedir_cambio_de_horario(complejo) -> None:  # noqa: F811
    crear_fijo(entrar(complejo["dueno"]), complejo)
    mio = identificarse(complejo).json()
    pedido = {"token": mio["token"], "dia_semana": 2, "hora": "20:00", "comentario": "Por laburo"}
    assert TestClient(app).post(url(complejo, "pedir-cambio"), json=pedido).status_code == 202
    reglas(complejo, tf_cambio_de_horario=False)
    assert TestClient(app).post(url(complejo, "pedir-cambio"), json=pedido).status_code == 409


@pytest.mark.parametrize("al_limite", ["avisar", "dar_de_baja"])
def test_faltas_hasta_el_limite(complejo, al_limite) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    creado = crear_fijo(dueno, complejo).json()
    reglas(complejo, tf_max_faltas=1, tf_al_limite=al_limite)
    reserva = turno(agenda(dueno, complejo), complejo["canchas"][0], "21:00")["reserva"]
    r = dueno.patch(
        f"/panel/{complejo['slug']}/reservas/{reserva['id']}", json={"asistencia": "no_vino"}
    )
    assert r.status_code == 200, r.text
    fijos = dueno.get(f"/panel/{complejo['slug']}/turnos-fijos", params={"todos": True}).json()
    fijo = next(f for f in fijos if f["id"] == creado["turno_fijo"]["id"])
    assert fijo["faltas"] == 1
    if al_limite == "dar_de_baja":
        assert (fijo["activo"], fijo["motivo_baja"]) == (False, "faltas")
    else:
        assert fijo["activo"] is True


def test_el_dueno_cambia_horario_titular_y_reactiva(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    creado = crear_fijo(dueno, complejo).json()
    fijo_id = creado["turno_fijo"]["id"]
    base = f"/panel/{complejo['slug']}/turnos-fijos/{fijo_id}"

    cambiado = dueno.patch(base, json={"desde": "22:00", "nombre": "Lucas Nuevo",
                                       "telefono": "11 4444-3333"})  # fmt: skip
    assert cambiado.status_code == 200, cambiado.text
    assert cambiado.json()["turno_fijo"]["cliente"] == "Lucas Nuevo"
    grilla = agenda(dueno, complejo)
    assert turno(grilla, complejo["canchas"][0], "21:00")["reserva"] is None
    assert turno(grilla, complejo["canchas"][0], "22:00")["reserva"]["cliente"] == "Lucas Nuevo"
    # Ahora se identifica el nuevo titular, con la hora nueva.
    assert identificarse(complejo, hora="22:00").status_code == 404
    assert (
        identificarse(
            complejo, nombre="Lucas", apellido="Nuevo", telefono="1144443333", hora="22:00"
        ).status_code
        == 200
    )

    assert dueno.delete(base).status_code == 204
    reactivado = dueno.post(f"{base}/reactivar")
    assert reactivado.status_code == 200, reactivado.text
    assert reactivado.json()["turno_fijo"]["activo"] is True
    assert reactivado.json()["creadas"] >= 4
    historial = dueno.get(f"{base}/historial").json()
    assert {f["cancelada_por"] for f in historial if f["estado"] == "cancelada"} == {"complejo"}
