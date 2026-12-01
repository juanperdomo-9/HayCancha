"""Feriados y días especiales: la configuración de la fecha gana sobre el horario habitual
(cerrado, horario o precio especial, adicionales y cumpleaños) y las reservas ya hechas no
se tocan."""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import sesion_de_negocio
from app.main import app
from app.models import Actividad
from tests.test_agenda import agenda, cargar, complejo, entrar, turno  # noqa: F401


def configurar(dueno, complejo, **datos):  # noqa: F811
    r = dueno.put(
        f"/panel/{complejo['slug']}/feriados/{complejo['fecha'].isoformat()}",
        json={"nombre": "Día del complejo"} | datos,
    )
    assert r.status_code == 200, r.text
    return r.json()


def libres(complejo) -> dict:  # noqa: F811
    r = TestClient(app).get(
        f"/publico/complejos/{complejo['slug']}/disponibilidad",
        params={"deporte": "futbol7", "fecha": complejo["fecha"].isoformat()},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_cerrado_no_toma_reservas_pero_conserva_las_hechas(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    assert cargar(dueno, complejo, 0, 19).status_code == 201
    dia = configurar(dueno, complejo, cerrado=True, nota="Cerramos por el feriado")
    assert dia["reservas"] == 1

    publico = libres(complejo)
    assert publico["turnos"] == []
    assert publico["dia_especial"]["nombre"] == "Día del complejo"
    assert publico["dia_especial"]["nota"] == "Cerramos por el feriado"
    # Ni a mano se puede cargar otra.
    assert cargar(dueno, complejo, 1, 20).status_code == 422
    # La agenda sigue mostrando la reserva hecha, y los demás turnos cerrados.
    grilla = agenda(dueno, complejo)
    assert turno(grilla, complejo["canchas"][0], "19:00")["reserva"]["cliente"] == "Martín Gómez"
    cerrado = turno(grilla, complejo["canchas"][0], "20:00")["reserva"]
    assert cerrado["estado"] == "bloqueada" and "cerrado" in cerrado["motivo_bloqueo"]

    # Volver a un día normal.
    assert (
        dueno.delete(
            f"/panel/{complejo['slug']}/feriados/{complejo['fecha'].isoformat()}"
        ).status_code
        == 204
    )
    assert len(libres(complejo)["turnos"]) == 6


def test_horario_y_precio_especial(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    configurar(dueno, complejo, desde="20:00", hasta="22:00", precio_modo="porcentaje",
               precio_valor="25")  # fmt: skip
    turnos = libres(complejo)["turnos"]
    assert [t["hora"] for t in turnos] == ["20:00", "21:00"]
    assert turnos[0]["libres"][0]["precio"] == "100000.00"  # 80.000 + 25%

    configurar(dueno, complejo, precio_modo="fijo", precio_valor="50000")
    turnos = libres(complejo)["turnos"]
    assert len(turnos) == 6 and turnos[0]["libres"][0]["precio"] == "50000.00"
    # La reserva toma el precio del día especial.
    assert cargar(dueno, complejo, 0, 18).json()["precio"] == "50000.00"


def test_adicionales_apagados_ese_dia(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    creados = dueno.post(
        f"/panel/{complejo['slug']}/adicionales", json={"nombre": "Parrilla", "precio": "10000"}
    ).json()
    parrilla = next(a for a in creados if a["nombre"] == "Parrilla")
    reserva = cargar(dueno, complejo, 0, 19).json()
    configurar(dueno, complejo, adicionales_off=[parrilla["id"]], cumpleanos=False)
    assert libres(complejo)["dia_especial"]["adicionales_off"] == [parrilla["id"]]
    r = dueno.put(
        f"/panel/{complejo['slug']}/reservas/{reserva['id']}/adicionales",
        json=[{"id": parrilla["id"], "cantidad": 1}],
    )
    assert r.status_code == 422


def test_calendario_con_feriados_nacionales_y_propios(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    configurar(dueno, complejo, cerrado=True)
    calendario = dueno.get(
        f"/panel/{complejo['slug']}/feriados", params={"anio": complejo["fecha"].year}
    ).json()
    navidad = next(d for d in calendario if d["fecha"] == f"{complejo['fecha'].year}-12-25")
    assert (navidad["origen"], navidad["configurado"]) == ("nacional", False)
    propio = next(d for d in calendario if d["fecha"] == complejo["fecha"].isoformat())
    assert propio["configurado"] is True and propio["cerrado"] is True
    with sesion_de_negocio(complejo["negocio"].id) as s:
        assert s.scalar(select(Actividad).where(Actividad.categoria == "feriados"))
    # El empleado no configura feriados.
    empleado = entrar(complejo["empleado"])
    r = empleado.put(
        f"/panel/{complejo['slug']}/feriados/{date(2027, 1, 1).isoformat()}",
        json={"nombre": "Año Nuevo", "cerrado": True},
    )
    assert r.status_code == 403
