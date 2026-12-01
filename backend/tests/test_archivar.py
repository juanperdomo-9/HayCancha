"""Archivar un complejo desde el superadmin: deja de verse, no toma reservas y su equipo
no entra al panel; no se borra nada y se puede recuperar."""

from fastapi.testclient import TestClient

from app.main import app
from tests.test_agenda import cargar, complejo, entrar  # noqa: F401
from tests.test_panel_y_admin import crear_usuario  # noqa: F401


def test_archivar_y_recuperar(complejo, crear_usuario) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    reserva = cargar(dueno, complejo, 0, 19).json()
    superadmin = entrar(crear_usuario("superadmin"))
    negocio_id = complejo["negocio"].id
    publico = TestClient(app)
    slug = complejo["slug"]

    archivado = superadmin.patch(f"/admin/complejos/{negocio_id}", json={"archivado": True})
    assert archivado.status_code == 200, archivado.text
    assert archivado.json()["archivado_a"] is not None and archivado.json()["activo"] is False

    # No aparece en la web ni toma reservas.
    assert slug not in [c["slug"] for c in publico.get("/publico/complejos").json()]
    assert publico.get(f"/publico/complejos/{slug}").status_code == 404
    # Su equipo no entra al panel; HayCanchas sí, y la reserva sigue ahí.
    assert dueno.get(f"/panel/{slug}").status_code == 403
    assert entrar(complejo["empleado"]).get(f"/panel/{slug}/agenda").status_code == 403
    assert superadmin.get(f"/panel/{slug}/reservas/{reserva['id']}").status_code == 200
    # Queda en la lista del superadmin, marcado como archivado.
    lista = {c["slug"]: c for c in superadmin.get("/admin/complejos").json()}
    assert lista[slug]["archivado_a"] is not None

    recuperado = superadmin.patch(f"/admin/complejos/{negocio_id}", json={"archivado": False})
    assert (recuperado.json()["archivado_a"], recuperado.json()["activo"]) == (None, True)
    assert publico.get(f"/publico/complejos/{slug}").status_code == 200
    assert dueno.get(f"/panel/{slug}/reservas/{reserva['id']}").status_code == 200
    # Quedó en el historial del complejo.
    acciones = [m["accion"] for m in dueno.get(f"/panel/{slug}/actividad").json()["movimientos"]]
    assert acciones[:2] == ["complejo_recuperado", "complejo_archivado"]
    # Un dueño no puede archivar.
    assert (
        dueno.patch(f"/admin/complejos/{negocio_id}", json={"archivado": True}).status_code == 403
    )
