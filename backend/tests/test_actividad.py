"""Historial de actividad: cada acción queda registrada, nadie la puede borrar ni editar, y
cada complejo ve solo lo suyo."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.db import sesion_de_negocio
from app.models import Actividad
from app.services import actividad
from tests.test_agenda import cargar, complejo, entrar  # noqa: F401
from tests.test_cobro_mercadopago import (  # noqa: F401
    api_mp,
    avisar,
    cancelar,
    reservar,
)
from tests.test_cobro_mercadopago import complejo as complejo_mp  # noqa: F401
from tests.test_panel_y_admin import crear_usuario  # noqa: F401


def historial(cliente, slug: str, **filtros) -> list[dict]:
    respuesta = cliente.get(f"/panel/{slug}/actividad", params=filtros)
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["movimientos"]


def test_las_acciones_del_panel_quedan_registradas(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    reserva = cargar(dueno, complejo, 0, 19).json()
    url = f"/panel/{complejo['slug']}/reservas/{reserva['id']}"
    dueno.patch(url, json={"asistencia": "vino", "cobro": {"efectivo": "50000"}})
    dueno.post(f"{url}/cancelar")
    dueno.put(
        f"/panel/{complejo['slug']}/horarios",
        json={
            "canchas": [str(complejo["canchas"][1])],
            "franjas": [
                {
                    "dias": [0, 1, 2, 3, 4, 5, 6],
                    "desde": "18:00",
                    "hasta": "00:00",
                    "duracion_turno_min": 60,
                    "precio": "90000",
                }
            ],
        },  # fmt: skip
    )

    movimientos = historial(dueno, complejo["slug"])
    acciones = [m["accion"] for m in movimientos]
    assert acciones == [
        "horarios_y_precios",
        "reserva_cancelada",
        "saldo_cobrado",
        "asistencia",
        "reserva_cargada",
    ]
    assert {m["actor_tipo"] for m in movimientos} == {"dueno"}
    assert movimientos[-1]["descripcion"].startswith("Cargó la reserva de Martín Gómez, Cancha 1")
    assert "$50.000 en efectivo" in movimientos[2]["descripcion"]
    precios = movimientos[0]
    assert "$80.000 → $90.000" in precios["descripcion"]
    assert precios["antes"]["Cancha 2"][0]["precio"] == "80000.00"
    assert precios["despues"]["Cancha 2"][0]["precio"] == "90000.00"

    # Filtros: por categoría y por cancha.
    assert [m["accion"] for m in historial(dueno, complejo["slug"], categoria="precios")] == [
        "horarios_y_precios"
    ]
    cancha_1 = historial(dueno, complejo["slug"], recurso_id=str(complejo["canchas"][0]))
    assert "horarios_y_precios" not in [m["accion"] for m in cancha_1]
    # Paginado: de a 2.
    pagina = dueno.get(f"/panel/{complejo['slug']}/actividad", params={"limite": 2}).json()
    assert len(pagina["movimientos"]) == 2 and pagina["siguiente"] is not None


def test_el_empleado_queda_registrado_con_su_rol(complejo) -> None:  # noqa: F811
    empleado = entrar(complejo["empleado"])
    assert cargar(empleado, complejo, 0, 20).status_code == 201
    movimiento = historial(entrar(complejo["dueno"]), complejo["slug"])[0]
    assert (movimiento["actor_tipo"], movimiento["actor_nombre"]) == (
        "empleado",
        complejo["empleado"],
    )
    # El historial es del dueño: el empleado no lo ve.
    assert empleado.get(f"/panel/{complejo['slug']}/actividad").status_code == 403


def test_jugador_y_sistema(complejo_mp, api_mp) -> None:  # noqa: F811
    reserva_id = reservar(complejo_mp).json()["id"]
    assert avisar(complejo_mp, api_mp.pagar(reserva_id)).status_code == 200
    assert cancelar(complejo_mp, reserva_id).status_code == 200
    with sesion_de_negocio(complejo_mp["id"]) as s:
        filas = s.scalars(select(Actividad).order_by(Actividad.creado_a, Actividad.accion)).all()
    registro = [(f.actor_tipo, f.accion) for f in filas]
    assert ("jugador", "reserva_online") in registro
    assert ("sistema", "pago_acreditado") in registro
    assert ("jugador", "cancelada_por_jugador") in registro
    assert ("sistema", "devolucion_hecha") in registro


def test_nadie_puede_borrar_ni_editar_el_historial(complejo) -> None:  # noqa: F811
    negocio_id = complejo["negocio"].id
    with sesion_de_negocio(negocio_id) as s:
        actividad.registrar(s, negocio_id, actividad.SISTEMA, "reservas", "prueba", "Prueba")
        s.commit()
    for sql in ("UPDATE actividad SET descripcion = 'otra'", "DELETE FROM actividad"):
        with sesion_de_negocio(negocio_id) as s, pytest.raises(ProgrammingError):
            s.execute(text(sql))
            s.flush()


def test_cada_complejo_ve_solo_lo_suyo(complejo, crear_negocio) -> None:  # noqa: F811
    otro = crear_negocio()
    with sesion_de_negocio(complejo["negocio"].id) as s:
        actividad.registrar(
            s, complejo["negocio"].id, actividad.SISTEMA, "reservas", "prueba", "Prueba"
        )
        s.commit()
    with sesion_de_negocio(otro) as s:
        assert s.scalars(select(Actividad)).all() == []
        # Tampoco puede escribir en el historial de otro.
        with pytest.raises(ProgrammingError):
            actividad.registrar(
                s, complejo["negocio"].id, actividad.SISTEMA, "reservas", "prueba", "Prueba"
            )
            s.flush()
