"""Complejo de demo para ver la gestión con datos que parecen reales: dos meses de
reservas, turnos fijos, cobros, faltas y cancelaciones, y los informes ya armados.

Todo es inventado (nombres, teléfonos y pagos, que llevan "demo-" en el id). El complejo
queda suspendido: no aparece en la página principal, en el buscador ni en el mapa, y su
página no abre, así que nadie puede reservar. Se entra desde /admin con "Configurar".
Como es Plan Pro y está activo, la tarea periódica le sigue armando los informes."""

import random
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ejemplo import Franja, borrar_negocio, cargar_canchas
from app.models import Cliente, Deporte, Negocio, Pago, Recurso, Reserva, TurnoFijo
from app.services.disponibilidad import ahora, hoy_en_el_negocio, zona_del_negocio
from app.services.sena import calcular_sena, cargo_de_servicio

SLUG = "demo-gestion"
DIAS_ATRAS = 63
DIAS_ADELANTE = 20

CANCHAS: dict[str, tuple[list[tuple[str, str]], int, list[Franja]]] = {
    "futbol7": (
        [
            ("Cancha 1", "Sintético, techada"),
            ("Cancha 2", "Sintético"),
            ("Cancha 3", "Sintético, descubierta"),
        ],
        60,
        [Franja(time(10), time(18), Decimal("60000")), Franja(time(18), time(0), Decimal("80000"))],
    ),
    "futbol5": (
        [("Cancha 4", "Sintético, techada"), ("Cancha 5", "Sintético")],
        60,
        [Franja(time(10), time(18), Decimal("45000")), Franja(time(18), time(0), Decimal("55000"))],
    ),
    "padel": (
        [("Pádel 1", "Blindex, techada"), ("Pádel 2", "Blindex")],
        90,
        [Franja(time(8), time(17), Decimal("30000")), Franja(time(17), time(23), Decimal("36000"))],
    ),
}

# Una cancha floja (descubierta) y otra un poco menos pedida, para que aparezcan en el análisis.
FACTOR_CANCHA = {"Cancha 3": 0.5, "Pádel 2": 0.8}

NOMBRES = [
    "Martín",
    "Sofía",
    "Lucas",
    "Julieta",
    "Tomás",
    "Nicolás",
    "Agustín",
    "Federico",
    "Camila",
    "Joaquín",
    "Valentina",
    "Matías",
    "Lucía",
    "Franco",
    "Micaela",
    "Santiago",
    "Florencia",
    "Gonzalo",
    "Rocío",
    "Ezequiel",
    "Carla",
    "Facundo",
    "Paula",
    "Ignacio",
    "Brenda",
    "Maximiliano",
    "Daniela",
    "Leandro",
    "Milagros",
    "Bruno",
    "Agustina",
    "Diego",
    "Antonella",
    "Emiliano",
    "Sabrina",
]
APELLIDOS = [
    "Gómez",
    "Ruiz",
    "Pereyra",
    "Martínez",
    "Acosta",
    "Benítez",
    "López",
    "Sosa",
    "Fernández",
    "Romero",
    "Díaz",
    "Álvarez",
    "Torres",
    "Medina",
    "Herrera",
    "Castro",
    "Molina",
    "Ortiz",
    "Silva",
    "Ríos",
    "Suárez",
    "Vega",
    "Ramos",
    "Luna",
    "Ibarra",
]

# (deporte, cancha, día de la semana, hora): los turnos fijos del complejo.
FIJOS = [
    ("futbol7", "Cancha 1", 1, time(21)),
    ("futbol7", "Cancha 2", 3, time(20)),
    ("futbol5", "Cancha 4", 0, time(21)),
    ("padel", "Pádel 1", 2, time(20)),
]
# Jugadores que vienen todas las semanas sin turno fijo: el análisis sugiere ofrecérselo.
HABITUALES = [
    ("futbol7", "Cancha 2", 4, time(22), 5),
    ("padel", "Pádel 1", 5, time(18, 30), 4),
]


def _probabilidad(codigo: str, dia: int, inicio: time) -> float:
    h = inicio.hour + inicio.minute / 60
    finde = dia >= 5
    if codigo == "padel":
        if h < 11:
            p = 0.15
        elif h < 17:
            p = 0.5 if finde else 0.2
        elif h < 18:
            p = 0.55
        elif h < 21:
            p = 0.88
        else:
            p = 0.6
    else:
        tabla = {18: 0.45, 19: 0.7, 20: 0.88, 21: 0.95, 22: 0.8, 23: 0.35}
        if h < 12:
            p = 0.4 if finde else 0.06
        elif h < 18:
            p = 0.35 if finde else 0.1
        else:
            p = tabla[int(h)]
        if dia == 4 and h >= 19:
            p += 0.05
        if dia == 6 and h >= 20:
            p *= 0.6
    return p


def _turnos(desde: time, hasta: time, minutos: int) -> list[time]:
    inicio = desde.hour * 60 + desde.minute
    fin = (hasta.hour * 60 + hasta.minute) or 24 * 60
    return [time(m // 60, m % 60) for m in range(inicio, fin - minutos + 1, minutos)]


def cargar_demo_gestion(session: Session, *, reemplazar: bool = False) -> Negocio:
    """Crea el complejo de demo con todo. Usa la sesión de administrador."""
    existente = session.scalar(select(Negocio).where(Negocio.slug == SLUG))
    if existente is not None:
        if not reemplazar:
            return existente
        borrar_negocio(session, existente)

    azar = random.Random(2026)
    momento_actual = ahora()
    negocio = Negocio(
        slug=SLUG,
        nombre="Complejo Demo",
        color_primario="#1F6FB2",
        direccion="Calle Inventada 1234",
        barrio="Demo",
        servicios=["Vestuarios", "Estacionamiento", "Buffet"],
        sena_tipo="porcentaje",
        sena_valor=Decimal("20"),
        horas_cancelacion=24,
        plan="pro",
        estado_cuenta="suspendido",
    )
    session.add(negocio)
    session.flush()
    negocio.creado_a = momento_actual - timedelta(days=DIAS_ATRAS + 7)
    cargar_canchas(session, negocio, CANCHAS)

    zona = zona_del_negocio(negocio)
    hoy = hoy_en_el_negocio(negocio)
    primero = hoy - timedelta(days=DIAS_ATRAS)
    ultimo = hoy + timedelta(days=DIAS_ADELANTE)

    canchas: dict[str, Recurso] = {}
    deporte_de: dict[str, str] = {}
    for recurso, codigo in session.execute(
        select(Recurso, Deporte.codigo)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.negocio_id == negocio.id)
    ):
        canchas[recurso.nombre] = recurso
        deporte_de[recurso.nombre] = codigo

    # Jugadores: unos pocos que juegan seguido y muchos ocasionales.
    clientes: list[Cliente] = []
    usados: set[str] = set()
    while len(clientes) < 80:
        nombre = f"{azar.choice(NOMBRES)} {azar.choice(APELLIDOS)}"
        if nombre in usados:
            continue
        usados.add(nombre)
        cliente = Cliente(
            negocio_id=negocio.id, nombre=nombre, telefono=f"115550{len(clientes):04d}"
        )
        session.add(cliente)
        clientes.append(cliente)
    session.flush()
    pesos = [8 if i < 15 else 1 for i in range(len(clientes))]
    reservados = clientes[:6]  # titulares de turnos fijos y habituales, fuera del sorteo
    sorteables = clientes[6:]
    pesos = pesos[6:]

    ocupado: set[tuple[uuid.UUID, datetime]] = set()

    def momento(fecha: date, hora: time) -> datetime:
        return datetime.combine(fecha, hora, tzinfo=zona)

    def precio_de(nombre: str, hora: time) -> Decimal:
        for franja in CANCHAS[deporte_de[nombre]][2]:
            if franja.desde <= hora and (hora < franja.hasta or franja.hasta <= franja.desde):
                return franja.precio
        raise ValueError(hora)

    def reservar(
        nombre: str,
        inicio: datetime,
        cliente: Cliente,
        *,
        turno_fijo: TurnoFijo | None = None,
        falta: bool | None = None,
    ) -> None:
        recurso = canchas[nombre]
        if (recurso.id, inicio) in ocupado:
            return
        ocupado.add((recurso.id, inicio))
        minutos = CANCHAS[deporte_de[nombre]][1]
        precio = precio_de(nombre, inicio.astimezone(zona).time())
        paso = inicio <= momento_actual
        hecha = min(
            inicio - timedelta(hours=azar.randint(2, 96)),
            momento_actual - timedelta(minutes=azar.randint(5, 600)),
        )
        reserva = Reserva(
            negocio_id=negocio.id,
            recurso_id=recurso.id,
            cliente_id=cliente.id,
            inicio=inicio,
            fin=inicio + timedelta(minutes=minutos),
            estado="confirmada",
            precio=precio,
            sena=Decimal("0"),
            cargo_servicio=Decimal("0"),
            origen="panel",
            turno_fijo_id=turno_fijo.id if turno_fijo else None,
            creado_a=hecha,
        )
        tirada = azar.random()
        if turno_fijo is None and tirada < 0.05:
            reserva.estado = "cancelada"
            reserva.cancelada_por = "jugador"
        elif turno_fijo is None and tirada < 0.62:
            # Online, con la seña por Mercado Pago (pago inventado).
            reserva.origen = "web"
            reserva.llegada = "haycancha" if azar.random() < 0.35 else "directo"
            reserva.sena = calcular_sena(negocio, precio)
            reserva.cargo_servicio = cargo_de_servicio(negocio.cargo_servicio_pct, reserva.sena)
        elif turno_fijo is None and tirada < 0.75:
            reserva.sena = calcular_sena(negocio, precio)
            reserva.sena_en_efectivo = True
        if reserva.estado == "confirmada" and paso:
            no_vino = falta if falta is not None else azar.random() < 0.02
            if no_vino:
                reserva.asistencia = "no_vino"
            else:
                reserva.asistencia = "vino"
                reserva.saldo_cobrado = True
                saldo = precio - reserva.sena
                medio = azar.random()
                if medio < 0.62:
                    reserva.cobrado_efectivo, reserva.cobrado_transferencia = saldo, Decimal("0")
                elif medio < 0.94:
                    reserva.cobrado_efectivo, reserva.cobrado_transferencia = Decimal("0"), saldo
                else:
                    mitad = (saldo / 2).quantize(Decimal("1"))
                    reserva.cobrado_efectivo, reserva.cobrado_transferencia = mitad, saldo - mitad
        session.add(reserva)
        if reserva.origen == "web":
            session.flush()
            session.add(
                Pago(
                    negocio_id=negocio.id,
                    reserva_id=reserva.id,
                    mp_payment_id=f"demo-{reserva.id}",
                    monto=reserva.sena + reserva.cargo_servicio,
                    estado="approved",
                    detalle={"demo": True},
                    creado_a=hecha,
                )
            )

    # Turnos fijos: desde el principio y 30 días para adelante, como los genera el sistema.
    for k, (_, nombre, dia, hora) in enumerate(FIJOS):
        fijo = TurnoFijo(
            negocio_id=negocio.id,
            recurso_id=canchas[nombre].id,
            cliente_id=reservados[k].id,
            dia_semana=dia,
            desde=hora,
            generado_hasta=hoy + timedelta(days=30),
            creado_a=momento(primero, time(12)),
        )
        session.add(fijo)
        session.flush()
        fecha = primero + timedelta(days=(dia - primero.weekday()) % 7)
        semana = 0
        while fecha <= hoy + timedelta(days=30):
            # El de pádel faltó dos veces sin avisar.
            falta = k == 3 and semana in (2, 6)
            reservar(nombre, momento(fecha, hora), reservados[k], turno_fijo=fijo, falta=falta)
            fecha += timedelta(weeks=1)
            semana += 1

    # Los que vienen todas las semanas sin turno fijo.
    for k, (_, nombre, dia, hora, semanas) in enumerate(HABITUALES):
        ultimo_dia = hoy - timedelta(days=(hoy.weekday() - dia) % 7 or 7)
        for s in range(semanas):
            reservar(
                nombre,
                momento(ultimo_dia - timedelta(weeks=s), hora),
                reservados[4 + k],
                falta=False,
            )

    # Un jugador que faltó dos veces sin avisar en el último mes.
    faltador = sorteables[0]
    for dias, nombre, hora in ((9, "Cancha 5", time(20)), (23, "Cancha 4", time(22))):
        reservar(nombre, momento(hoy - timedelta(days=dias), hora), faltador, falta=True)

    # El resto: cada turno se ocupa según el día y la hora, y el complejo crece de a poco.
    fecha = primero
    while fecha <= ultimo:
        crecimiento = 0.82 + 0.2 * (fecha - primero).days / DIAS_ATRAS
        faltan = (fecha - hoy).days
        anticipacion = 1.0 if faltan <= 0 else 0.9 if faltan <= 2 else 0.6 if faltan <= 7 else 0.3
        for nombre in canchas:
            codigo = deporte_de[nombre]
            for franja in CANCHAS[codigo][2]:
                for hora in _turnos(franja.desde, franja.hasta, CANCHAS[codigo][1]):
                    p = _probabilidad(codigo, fecha.weekday(), hora) * FACTOR_CANCHA.get(nombre, 1)
                    if azar.random() < min(p * crecimiento * anticipacion, 0.97):
                        cliente = azar.choices(sorteables, weights=pesos)[0]
                        reservar(nombre, momento(fecha, hora), cliente)
        fecha += timedelta(days=1)

    # Un bloqueo por mantenimiento la semana que viene.
    inicio = momento(hoy + timedelta(days=5), time(10))
    if (canchas["Cancha 3"].id, inicio) not in ocupado:
        session.add(
            Reserva(
                negocio_id=negocio.id,
                recurso_id=canchas["Cancha 3"].id,
                inicio=inicio,
                fin=inicio + timedelta(hours=3),
                estado="bloqueada",
                motivo_bloqueo="Mantenimiento del césped",
                origen="panel",
            )
        )
    session.flush()
    return negocio


def armar_informes(negocio_id: uuid.UUID) -> int:
    """El informe de la semana pasada y el del mes pasado, como los arma la tarea los lunes
    y los días 1. Usa la IA si está configurada (si no, salen con los textos por reglas)."""
    from app.db import sesion_de_negocio
    from app.services.informes import generar

    hechos = 0
    with sesion_de_negocio(negocio_id) as s:
        negocio = s.get(Negocio, negocio_id)
        hoy = hoy_en_el_negocio(negocio)
        lunes = hoy - timedelta(days=hoy.weekday())
        primero_del_mes = hoy.replace(day=1)
        mes_pasado = (primero_del_mes - timedelta(days=1)).replace(day=1)
        for tipo, desde, hasta in (
            ("semanal", lunes - timedelta(weeks=1), lunes),
            ("mensual", mes_pasado, primero_del_mes),
        ):
            generar(s, negocio, tipo, desde, hasta)
            hechos += 1
        s.commit()
    return hechos
