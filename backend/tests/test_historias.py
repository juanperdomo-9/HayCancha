"""La historia de Instagram usa la disponibilidad real del día: sin reservas, bloqueos ni
turnos cerrados por un feriado."""

from tests.test_agenda import cargar, complejo, entrar  # noqa: F401


def test_solo_los_horarios_libres(complejo) -> None:  # noqa: F811
    dueno = entrar(complejo["dueno"])
    base = f"/panel/{complejo['slug']}"
    cargar(dueno, complejo, 0, 19)
    dueno.post(
        f"{base}/bloqueos",
        json={
            "turnos": [{"recurso_id": str(complejo["canchas"][1]),
                        "inicio": complejo["a_las"](20).isoformat()}],
            "motivo": "Torneo",
        },
    )  # fmt: skip
    historia = dueno.get(f"{base}/historia", params={"fecha": complejo["fecha"].isoformat()})
    assert historia.status_code == 200, historia.text
    canchas = {c["nombre"]: c["libres"] for c in historia.json()["canchas"]}
    assert canchas["Cancha 1"] == ["18:00", "20:00", "21:00", "22:00", "23:00"]
    assert canchas["Cancha 2"] == ["18:00", "19:00", "21:00", "22:00", "23:00"]

    # Un feriado con horario especial recorta los horarios.
    dueno.put(
        f"{base}/feriados/{complejo['fecha'].isoformat()}",
        json={"nombre": "Feriado", "desde": "18:00", "hasta": "21:00"},
    )
    historia = dueno.get(f"{base}/historia", params={"fecha": complejo["fecha"].isoformat()})
    canchas = {c["nombre"]: c["libres"] for c in historia.json()["canchas"]}
    assert canchas["Cancha 2"] == ["18:00", "19:00"]
    assert historia.json()["dia_especial"] == "Feriado"

    # También la puede armar un empleado; un día que ya pasó, no.
    assert entrar(complejo["empleado"]).get(f"{base}/historia").status_code == 200
    assert dueno.get(f"{base}/historia", params={"fecha": "2020-01-01"}).status_code == 422
