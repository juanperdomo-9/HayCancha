"""Feriados nacionales de Argentina, con la fecha en que se toman (los trasladables ya
movidos) y los días no laborables con fines turísticos.

Fuente: api.argentinadatos.com (la página oficial de Presidencia se arma con JavaScript y
la de 2027 todavía no está publicada). 2027 sigue la Ley 27.399: los trasladables que
caen martes o miércoles pasan al lunes anterior, y los de jueves o viernes al lunes
siguiente. Puede cambiar con el decreto del año: actualizar esta lista cuando salga. Cada
complejo puede además agregar sus días y corregir cualquier fecha desde el panel."""

from datetime import date

# (fecha, nombre, tipo): tipo es "inamovible", "trasladable" o "no_laborable".
FERIADOS: list[tuple[date, str, str]] = [
    # 2026
    (date(2026, 1, 1), "Año Nuevo", "inamovible"),
    (date(2026, 2, 16), "Carnaval", "inamovible"),
    (date(2026, 2, 17), "Carnaval", "inamovible"),
    (date(2026, 3, 23), "Día no laborable con fines turísticos", "no_laborable"),
    (date(2026, 3, 24), "Día de la Memoria por la Verdad y la Justicia", "inamovible"),
    (date(2026, 4, 2), "Día del Veterano y de los Caídos en Malvinas", "inamovible"),
    (date(2026, 4, 3), "Viernes Santo", "inamovible"),
    (date(2026, 5, 1), "Día del Trabajador", "inamovible"),
    (date(2026, 5, 25), "Día de la Revolución de Mayo", "inamovible"),
    (date(2026, 6, 15), "Paso a la Inmortalidad de Güemes", "trasladable"),
    (date(2026, 6, 20), "Paso a la Inmortalidad de Belgrano", "inamovible"),
    (date(2026, 7, 9), "Día de la Independencia", "inamovible"),
    (date(2026, 7, 10), "Día no laborable con fines turísticos", "no_laborable"),
    (date(2026, 8, 17), "Paso a la Inmortalidad de San Martín", "trasladable"),
    (date(2026, 10, 12), "Día del Respeto a la Diversidad Cultural", "trasladable"),
    (date(2026, 11, 9), "Visita del papa León XIV", "inamovible"),
    (date(2026, 11, 23), "Día de la Soberanía Nacional", "trasladable"),
    (date(2026, 12, 7), "Día no laborable con fines turísticos", "no_laborable"),
    (date(2026, 12, 8), "Inmaculada Concepción de María", "inamovible"),
    (date(2026, 12, 25), "Navidad", "inamovible"),
    # 2027 (según la Ley 27.399; a confirmar con el decreto del año)
    (date(2027, 1, 1), "Año Nuevo", "inamovible"),
    (date(2027, 2, 8), "Carnaval", "inamovible"),
    (date(2027, 2, 9), "Carnaval", "inamovible"),
    (date(2027, 3, 24), "Día de la Memoria por la Verdad y la Justicia", "inamovible"),
    (date(2027, 3, 26), "Viernes Santo", "inamovible"),
    (date(2027, 4, 2), "Día del Veterano y de los Caídos en Malvinas", "inamovible"),
    (date(2027, 5, 1), "Día del Trabajador", "inamovible"),
    (date(2027, 5, 25), "Día de la Revolución de Mayo", "inamovible"),
    (date(2027, 6, 20), "Paso a la Inmortalidad de Belgrano", "inamovible"),
    (date(2027, 6, 21), "Paso a la Inmortalidad de Güemes", "trasladable"),
    (date(2027, 7, 9), "Día de la Independencia", "inamovible"),
    (date(2027, 8, 16), "Paso a la Inmortalidad de San Martín", "trasladable"),
    (date(2027, 10, 11), "Día del Respeto a la Diversidad Cultural", "trasladable"),
    (date(2027, 11, 20), "Día de la Soberanía Nacional", "trasladable"),
    (date(2027, 12, 8), "Inmaculada Concepción de María", "inamovible"),
    (date(2027, 12, 25), "Navidad", "inamovible"),
]


def del_anio(anio: int) -> list[tuple[date, str, str]]:
    return [f for f in FERIADOS if f[0].year == anio]


def nombre_de(fecha: date) -> str | None:
    return next((nombre for f, nombre, _ in FERIADOS if f == fecha), None)
