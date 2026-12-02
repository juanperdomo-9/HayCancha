"""Permisos por empleado: el backend los controla en cada ruta (no alcanza con ocultar
botones), el dueño pasa siempre, y los cambios quedan en el historial. Y Caja y Clientes."""

import pytest

from tests.test_agenda import cargar, complejo, entrar  # noqa: F401

# (permiso, método, ruta relativa al panel, cuerpo)
CASOS = [
    ("agenda.ver", "get", "/agenda", None),
    ("turnos_fijos", "get", "/turnos-fijos", None),
    ("historias", "get", "/historia", None),
    ("caja.ver", "get", "/caja", None),
    ("clientes.ver", "get", "/clientes", None),
    ("canchas.ver", "get", "/canchas", None),
    ("precios.ver", "get", "/horarios/reservas-desde?desde=2099-01-01&canchas={cancha}", None),
    ("config.feriados", "get", "/feriados", None),
    ("actividad.ver", "get", "/actividad", None),
    ("config.servicios", "get", "/cumpleanos", None),
    ("config.cancelacion", "patch", "/configuracion", {"horas_cancelacion": 12}),
    ("canchas.modificar", "patch", "/canchas/{cancha}", {"caracteristicas": "techada"}),
]


def equipo(dueno, complejo) -> dict:  # noqa: F811
    return {u["email"]: u for u in dueno.get(f"/panel/{complejo['slug']}/equipo").json()}


def dar(dueno, complejo, permisos: list[str]):  # noqa: F811
    empleado = equipo(dueno, complejo)[complejo["empleado"]]
    r = dueno.patch(
        f"/panel/{complejo['slug']}/equipo/{empleado['id']}", json={"permisos": permisos}
    )
    assert r.status_code == 200, r.text
    return r.json()


def pedir(cliente, complejo, metodo, ruta, cuerpo):  # noqa: F811
    url = f"/panel/{complejo['slug']}" + ruta.format(cancha=complejo["canchas"][0])
    return getattr(cliente, metodo)(url, **({"json": cuerpo} if cuerpo is not None else {}))


@pytest.mark.parametrize(("permiso", "metodo", "ruta", "cuerpo"), CASOS)
def test_cada_ruta_exige_su_permiso(complejo, permiso, metodo, ruta, cuerpo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    dar(dueno, complejo, [])
    empleado = entrar(complejo["empleado"])
    assert pedir(empleado, complejo, metodo, ruta, cuerpo).status_code == 403
    dar(dueno, complejo, [permiso])
    assert pedir(empleado, complejo, metodo, ruta, cuerpo).status_code == 200
    # El dueño pasa siempre.
    assert pedir(dueno, complejo, metodo, ruta, cuerpo).status_code == 200


def test_el_empleado_de_siempre_y_los_controles_finos(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    empleado = entrar(complejo["empleado"])
    base = f"/panel/{complejo['slug']}"
    # Por defecto: maneja la agenda y cobra, pero no ve la caja ni configura.
    assert "agenda.ver" in empleado.get(base).json()["permisos"]
    reserva = cargar(empleado, complejo, 0, 19).json()
    url = f"{base}/reservas/{reserva['id']}"
    assert empleado.patch(url, json={"cobro": {"efectivo": "1000"}}).status_code == 200
    assert empleado.get(f"{base}/caja").status_code == 403
    assert empleado.get(f"{base}/marca/logo").status_code in (403, 405)
    assert empleado.get(f"{base}/equipo").status_code == 403

    # Sin "registrar cobros" puede marcar asistencia pero no cobrar.
    dar(dueno, complejo, ["agenda.ver", "reservas.modificar"])
    assert empleado.patch(url, json={"asistencia": "vino"}).status_code == 200
    assert empleado.patch(url, json={"saldo_cobrado": False}).status_code == 403
    assert empleado.post(f"{url}/cancelar").status_code == 403

    # Con "seña y cancelación" cambia la seña, pero no el nombre ni los colores.
    dar(dueno, complejo, ["config.cancelacion"])
    assert empleado.patch(f"{base}/configuracion", json={"sena_valor": "25"}).status_code == 200
    assert empleado.patch(f"{base}/configuracion", json={"nombre": "Otro"}).status_code == 403

    # El cambio de permisos queda en el historial con el antes y el después.
    movimientos = dueno.get(f"{base}/actividad", params={"categoria": "equipo"}).json()
    assert movimientos["movimientos"][0]["accion"] == "permisos_cambiados"
    # El catálogo para la pantalla de Equipo.
    grupos = dueno.get(f"{base}/permisos").json()
    assert any(p["clave"] == "caja.ver" for g in grupos for p in g["permisos"])


def test_caja_y_clientes(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    base = f"/panel/{complejo['slug']}"
    reserva = cargar(dueno, complejo, 0, 19, sena_en_efectivo=True, sena_monto="10000").json()
    dueno.patch(
        f"{base}/reservas/{reserva['id']}",
        json={"cobro": {"efectivo": "50000", "transferencia": "20000"}},
    )
    hoy = dueno.get(f"{base}/caja").json()
    assert hoy["totales"]["efectivo"] == "10000.00"  # la seña, cargada hoy
    manana = complejo["fecha"].isoformat()
    caja = dueno.get(f"{base}/caja", params={"desde": hoy["desde"], "hasta": manana}).json()
    assert (caja["totales"]["efectivo"], caja["totales"]["transferencia"]) == (
        "60000.00",
        "20000.00",
    )
    assert caja["total"] == "80000.00"
    assert {m["tipo"] for m in caja["movimientos"]} == {"sena_efectivo", "saldo"}

    clientes = dueno.get(f"{base}/clientes", params={"buscar": "martín"}).json()
    assert [c["nombre"] for c in clientes] == ["Martín Gómez"]
    assert dueno.get(f"{base}/clientes", params={"buscar": "5555"}).json()[0]["reservas"] == 1
    detalle = dueno.get(f"{base}/clientes/{clientes[0]['id']}").json()
    assert detalle["historial"][0]["cancha"] == "Cancha 1"
