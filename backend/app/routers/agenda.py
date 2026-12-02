"""Agenda del panel (/panel/{slug}/agenda y /reservas). La manejan el dueño y los empleados.

Todo corre con la sesión del negocio (RLS) y filtra por negocio_id. Las reglas de que
dos reservas no se pisen las pone la base: acá solo se traducen los errores.
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import sesion_de_negocio
from app.dependencias import requiere
from app.models import (
    BloqueoFijo,
    Cliente,
    Cumpleanos,
    Deporte,
    Negocio,
    Recurso,
    Reserva,
    TurnoFijo,
)
from app.schemas import agenda as esquemas
from app.services import actividad
from app.services.adicionales import AdicionalInvalido, Pedido, fijar_adicionales, pedidos_de
from app.services.agenda import (
    agenda_del_dia,
    minutos_para_pagar,
    resumen,
    saldo,
    saldo_efectivo,
)
from app.services.bloqueos_fijos import Ocurrencia, esta_bloqueado, ocurrencias
from app.services.cancelaciones import cancelar
from app.services.cobros import devolucion_de, devolver, pago_aprobado_de, proveedor_para
from app.services.disponibilidad import (
    ahora,
    hoy_en_el_negocio,
    reservas_que_ocupan,
    zona_del_negocio,
)
from app.services.reservas import (
    EXCLUSION_VIOLATION,
    DatosCliente,
    TurnoInvalido,
    TurnoNoDisponible,
    buscar_o_crear_cliente,
    esperar_turno_para_reservar,
    reservar,
    turno_de_la_cancha,
)
from app.services.sena import calcular_sena
from app.services.turnos import se_superponen

router = APIRouter(prefix="/panel/{slug}", tags=["agenda"])

# Hasta dónde se puede mirar la agenda (para atrás, para ver lo que pasó).
DIAS_PARA_ATRAS = 60
DIAS_PARA_ADELANTE = 90


def _validar_fecha(negocio: Negocio, fecha: date | None) -> date:
    hoy = hoy_en_el_negocio(negocio)
    fecha = fecha or hoy
    if (
        not hoy - timedelta(days=DIAS_PARA_ATRAS)
        <= fecha
        <= hoy + timedelta(days=DIAS_PARA_ADELANTE)
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Esa fecha está fuera de la agenda.")
    return fecha


def _hora(momento, negocio: Negocio) -> str:
    return momento.astimezone(zona_del_negocio(negocio)).strftime("%H:%M")


@router.get("/agenda")
def ver_agenda(panel: requiere("agenda.ver"), fecha: date | None = None) -> esquemas.Agenda:
    negocio = panel.negocio
    fecha = _validar_fecha(negocio, fecha)
    momento = ahora()
    with sesion_de_negocio(negocio.id) as s:
        canchas = agenda_del_dia(s, negocio, fecha)
        total = resumen(canchas)
        cumpleanos = _nombres_de_cumpleanos(s, negocio.id)
        return esquemas.Agenda(
            fecha=fecha,
            hoy=hoy_en_el_negocio(negocio),
            resumen=esquemas.Resumen(**vars(total)),
            canchas=[
                esquemas.CanchaEnAgenda(
                    id=c.recurso.id,
                    nombre=c.recurso.nombre,
                    deporte=c.deporte.codigo,
                    deporte_nombre=c.deporte.nombre,
                    caracteristicas=c.recurso.caracteristicas,
                    turnos=[
                        esquemas.TurnoEnAgenda(
                            inicio=t.turno.inicio,
                            fin=t.turno.fin,
                            hora=_hora(t.turno.inicio, negocio),
                            hora_fin=_hora(t.turno.fin, negocio),
                            precio=t.turno.precio,
                            sena=calcular_sena(negocio, t.turno.precio),
                            pasado=t.turno.fin <= momento,
                            reserva=esquemas.ReservaEnAgenda(
                                id=t.reserva.id,
                                estado=t.reserva.estado,
                                cliente=t.cliente.nombre if t.cliente else None,
                                precio=t.reserva.precio,
                                sena=t.reserva.sena,
                                sena_en_efectivo=t.reserva.sena_en_efectivo,
                                saldo=saldo(t.reserva),
                                saldo_cobrado=t.reserva.saldo_cobrado,
                                saldo_efectivo=saldo_efectivo(t.reserva),
                                saldo_en_efectivo=t.reserva.saldo_en_efectivo,
                                cobrado_efectivo=t.reserva.cobrado_efectivo,
                                cobrado_transferencia=t.reserva.cobrado_transferencia,
                                origen=t.reserva.origen,
                                asistencia=t.reserva.asistencia,
                                motivo_bloqueo=t.reserva.motivo_bloqueo,
                                minutos_para_pagar=minutos_para_pagar(t.reserva),
                                cumpleanos=cumpleanos.get(t.reserva.cumpleanos_id),
                                turno_fijo=t.reserva.turno_fijo_id is not None,
                            )
                            if t.reserva
                            else _fijo_en_agenda(t.fijo)
                            if t.fijo
                            else None,
                        )
                        for t in c.turnos
                    ],
                )
                for c in canchas
            ],
        )


@router.get("/semana")
def ver_semana(
    panel: requiere("agenda.ver"), desde: date | None = None
) -> list[esquemas.DiaDeLaSemana]:
    negocio = panel.negocio
    desde = _validar_fecha(negocio, desde)
    dias = []
    with sesion_de_negocio(negocio.id) as s:
        for i in range(7):
            fecha = desde + timedelta(days=i)
            total = resumen(agenda_del_dia(s, negocio, fecha))
            dias.append(
                esquemas.DiaDeLaSemana(
                    fecha=fecha,
                    ocupados=total.ocupados,
                    libres=total.libres,
                    bloqueados=total.bloqueados,
                )
            )
    return dias


# --- Reservas ---


def _buscar_reserva(s: Session, panel, reserva_id: uuid.UUID) -> Reserva:
    reserva = s.scalar(
        select(Reserva).where(Reserva.id == reserva_id, Reserva.negocio_id == panel.negocio_id)
    )
    if reserva is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa reserva.")
    return reserva


def _nombres_de_cumpleanos(s: Session, negocio_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict(
        s.execute(
            select(Cumpleanos.id, Cumpleanos.nombre).where(Cumpleanos.negocio_id == negocio_id)
        ).all()
    )


DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábados", "domingos"]


def _texto_turno_fijo(s: Session, turno_fijo_id: uuid.UUID | None) -> str | None:
    fijo = s.get(TurnoFijo, turno_fijo_id) if turno_fijo_id else None
    if fijo is None:
        return None
    return f"Todos los {DIAS[fijo.dia_semana]} a las {fijo.desde:%H:%M}" + (
        "" if fijo.activo else " (dado de baja)"
    )


def _detalle(s: Session, negocio: Negocio, reserva: Reserva) -> esquemas.ReservaDetalle:
    recurso, deporte = s.execute(
        select(Recurso, Deporte)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.id == reserva.recurso_id, Recurso.negocio_id == negocio.id)
    ).one()
    cliente = s.get(Cliente, reserva.cliente_id) if reserva.cliente_id else None
    zona = zona_del_negocio(negocio)
    devuelto = devolucion_de(s, negocio, reserva)
    return esquemas.ReservaDetalle(
        id=reserva.id,
        estado=reserva.estado,
        cancha_id=recurso.id,
        cancha=recurso.nombre,
        deporte=deporte.codigo,
        deporte_nombre=deporte.nombre,
        fecha=reserva.inicio.astimezone(zona).date(),
        inicio=reserva.inicio,
        fin=reserva.fin,
        hora=_hora(reserva.inicio, negocio),
        hora_fin=_hora(reserva.fin, negocio),
        precio=reserva.precio,
        sena=reserva.sena,
        sena_en_efectivo=reserva.sena_en_efectivo,
        saldo=saldo(reserva),
        saldo_cobrado=reserva.saldo_cobrado,
        saldo_efectivo=saldo_efectivo(reserva),
        saldo_en_efectivo=reserva.saldo_en_efectivo,
        cobrado_efectivo=reserva.cobrado_efectivo,
        cobrado_transferencia=reserva.cobrado_transferencia,
        asistencia=reserva.asistencia,
        origen=reserva.origen,
        motivo_bloqueo=reserva.motivo_bloqueo,
        espejo=reserva.reserva_origen_id is not None,
        adicionales=[
            esquemas.AdicionalDeReserva(
                adicional_id=p.adicional_id, nombre=p.nombre, cantidad=p.cantidad, precio=p.precio
            )
            for p in pedidos_de(s, reserva)
        ],
        total_adicionales=reserva.total_adicionales,
        cumpleanos=_nombres_de_cumpleanos(s, negocio.id).get(reserva.cumpleanos_id),
        nota=reserva.nota,
        turno_fijo_id=reserva.turno_fijo_id,
        turno_fijo=_texto_turno_fijo(s, reserva.turno_fijo_id),
        minutos_para_pagar=minutos_para_pagar(reserva),
        cliente=esquemas.Cliente(
            nombre=cliente.nombre, telefono=cliente.telefono, email=cliente.email
        )
        if cliente
        else None,
        creado_a=reserva.creado_a,
        sena_online=pago_aprobado_de(s, negocio, reserva) is not None,
        devolucion=devuelto.devolucion if devuelto else None,
    )


def _cancha(s: Session, panel, recurso_id: uuid.UUID) -> tuple[Recurso, Deporte]:
    fila = s.execute(
        select(Recurso, Deporte)
        .join(Deporte, Deporte.id == Recurso.deporte_id)
        .where(Recurso.id == recurso_id, Recurso.negocio_id == panel.negocio_id)
    ).first()
    if fila is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa cancha.")
    return fila


@router.post("/reservas", status_code=status.HTTP_201_CREATED)
def cargar_reserva(
    datos: esquemas.ReservaManual, panel: requiere("reservas.crear")
) -> esquemas.ReservaDetalle:
    """Reserva de alguien que llamó o vino. Nace confirmada y ocupa el turno para la web."""
    with sesion_de_negocio(panel.negocio_id) as s:
        _, deporte = _cancha(s, panel, datos.recurso_id)
        try:
            reserva = reservar(
                s,
                panel.negocio,
                deporte_codigo=deporte.codigo,
                recurso_id=datos.recurso_id,
                inicio=datos.inicio,
                cliente=DatosCliente(datos.nombre, datos.telefono, datos.email),
                origen="panel",
                estado="confirmada",
                cobrar_sena=datos.sena_en_efectivo,
                sena_en_efectivo=datos.sena_en_efectivo,
                creado_por=panel.usuario.id,
            )
        except TurnoNoDisponible as error:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ese turno ya está ocupado.") from error
        except (TurnoInvalido, ValueError) as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        if datos.sena_en_efectivo and datos.sena_monto is not None:
            _fijar_sena_en_efectivo(reserva, datos.sena_monto)
        sena = f" (dejó {actividad.plata(reserva.sena)} de seña)" if reserva.sena > 0 else ""
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "reservas",
            "reserva_cargada",
            f"Cargó la reserva de {actividad.la_reserva(s, panel.negocio, reserva)}{sena}",
            recurso_id=reserva.recurso_id,
            entidad="reserva",
            entidad_id=reserva.id,
        )
        s.commit()
        return _detalle(s, panel.negocio, reserva)


def _fijar_cobro(reserva: Reserva, cobro: esquemas.CobroEnCancha) -> None:
    """El saldo cobrado en la cancha, con lo que pagó de cada forma. El precio en efectivo
    (si el complejo lo tiene) vale solo si pagó todo en efectivo."""
    if cobro.efectivo + cobro.transferencia <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Poné cuánto pagó en efectivo o transferencia."
        )
    reserva.saldo_cobrado = True
    reserva.saldo_en_efectivo = cobro.transferencia == 0
    reserva.cobrado_efectivo = cobro.efectivo.quantize(Decimal("0.01"))
    reserva.cobrado_transferencia = cobro.transferencia.quantize(Decimal("0.01"))


def _fijar_sena_en_efectivo(reserva: Reserva, monto: Decimal) -> None:
    """Lo que dejó de seña en efectivo, aunque no sea la seña calculada (0: no dejó)."""
    if reserva.precio is not None and monto > reserva.precio:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "La seña no puede ser más que el turno."
        )
    reserva.sena = monto.quantize(Decimal("0.01"))
    reserva.sena_en_efectivo = monto > 0


@router.get("/reservas/{reserva_id}")
def ver_reserva(reserva_id: uuid.UUID, panel: requiere("agenda.ver")) -> esquemas.ReservaDetalle:
    with sesion_de_negocio(panel.negocio_id) as s:
        return _detalle(s, panel.negocio, _buscar_reserva(s, panel, reserva_id))


@router.patch("/reservas/{reserva_id}")
def cambiar_reserva(
    reserva_id: uuid.UUID,
    cambios: esquemas.CambiosDeReserva,
    panel: requiere("agenda.ver"),
    tareas: BackgroundTasks,
) -> esquemas.ReservaDetalle:
    """Marcar si vino o no vino, y si el saldo se cobró en la cancha."""
    with sesion_de_negocio(panel.negocio_id) as s:
        reserva = _buscar_reserva(s, panel, reserva_id)
        if reserva.estado != "confirmada":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Solo se marcan las reservas confirmadas."
            )
        valores = cambios.model_dump(exclude_unset=True)
        if "asistencia" in valores:
            panel.exigir("reservas.modificar")
        if valores.keys() & {"cobro", "saldo_cobrado", "saldo_en_efectivo", "sena_efectivo"}:
            panel.exigir("pagos.registrar")
        antes = {
            "asistencia": reserva.asistencia,
            "sena": reserva.sena,
            "saldo_cobrado": reserva.saldo_cobrado,
            "cobrado_efectivo": reserva.cobrado_efectivo,
            "cobrado_transferencia": reserva.cobrado_transferencia,
        }
        if "sena_efectivo" in valores:
            monto = valores.pop("sena_efectivo")
            if pago_aprobado_de(s, panel.negocio, reserva) is not None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "La seña ya se pagó por Mercado Pago.",
                )
            _fijar_sena_en_efectivo(reserva, monto if monto is not None else Decimal("0"))
        if valores.pop("cobro", None) is not None:
            _fijar_cobro(reserva, cambios.cobro)
        elif valores.get("saldo_cobrado") is False:
            reserva.cobrado_efectivo = reserva.cobrado_transferencia = None
        for campo, valor in valores.items():
            setattr(reserva, campo, valor)
        _registrar_cambios(s, panel, reserva, antes)
        if (
            reserva.asistencia == "no_vino"
            and antes["asistencia"] != "no_vino"
            and reserva.turno_fijo_id is not None
        ):
            _falta_de_turno_fijo(s, panel, reserva, tareas)
        s.commit()
        return _detalle(s, panel.negocio, reserva)


def _falta_de_turno_fijo(s: Session, panel, reserva: Reserva, tareas: BackgroundTasks) -> None:
    """Si con esta falta el turno fijo llegó al límite del complejo, se aplica la regla
    (avisar o darlo de baja) y se le avisa al dueño."""
    from app.services import avisos
    from app.services.turnos_fijos import al_marcar_falta, faltas

    fijo = s.get(TurnoFijo, reserva.turno_fijo_id)
    consecuencia = al_marcar_falta(s, panel.negocio, fijo)
    if consecuencia is None:
        return
    cliente = s.get(Cliente, fijo.cliente_id)
    cantidad = faltas(s, panel.negocio, fijo)
    turno = f"{DIAS[fijo.dia_semana]} a las {fijo.desde:%H:%M}"
    if consecuencia == "dado_de_baja":
        texto = (
            f"Se dio de baja el turno fijo de {cliente.nombre} ({turno}) por llegar a "
            f"{cantidad} faltas sin aviso"
        )
    else:
        texto = f"El turno fijo de {cliente.nombre} ({turno}) llegó a {cantidad} faltas sin aviso"
    actividad.registrar(
        s,
        panel.negocio_id,
        actividad.SISTEMA,
        "turnos_fijos",
        "turno_fijo_"
        + ("baja_por_faltas" if consecuencia == "dado_de_baja" else "limite_de_faltas"),
        texto,
        recurso_id=fijo.recurso_id,
        entidad="turno_fijo",
        entidad_id=fijo.id,
    )
    detalle = (
        "Se liberaron las fechas que venían. Si querés, lo podés reactivar desde Agenda → Fijos."
        if consecuencia == "dado_de_baja"
        else "Según tus reglas, solo te avisamos: el turno fijo sigue activo."
    )
    tareas.add_task(avisos.turno_fijo, panel.negocio_id, texto + ".", [detalle])


def _registrar_cambios(s: Session, panel, reserva: Reserva, antes: dict) -> None:
    """Asistencia, seña en efectivo y cobro del saldo, cada uno con su movimiento."""
    de = actividad.la_reserva(s, panel.negocio, reserva)
    actor = actividad.del_panel(panel)

    def anotar(categoria: str, accion: str, texto: str, campos: list[str]) -> None:
        actividad.registrar(
            s,
            panel.negocio_id,
            actor,
            categoria,
            accion,
            texto,
            recurso_id=reserva.recurso_id,
            entidad="reserva",
            entidad_id=reserva.id,
            antes={c: antes[c] for c in campos},
            despues={c: getattr(reserva, c) for c in campos},
        )

    if reserva.asistencia != antes["asistencia"]:
        texto = {"vino": "Marcó que vino", "no_vino": "Marcó que no vino"}.get(
            reserva.asistencia or "", "Quitó la asistencia"
        )
        anotar("reservas", "asistencia", f"{texto}: {de}", ["asistencia"])
    if reserva.sena != antes["sena"]:
        anotar(
            "pagos",
            "sena_en_efectivo",
            f"Registró {actividad.plata(reserva.sena)} de seña en efectivo: {de}",
            ["sena"],
        )
    if reserva.saldo_cobrado != antes["saldo_cobrado"] or (
        reserva.saldo_cobrado and reserva.cobrado_efectivo != antes["cobrado_efectivo"]
    ):
        campos = ["saldo_cobrado", "cobrado_efectivo", "cobrado_transferencia"]
        if not reserva.saldo_cobrado:
            anotar("pagos", "saldo_no_cobrado", f"Marcó el saldo como no cobrado: {de}", campos)
        else:
            partes = [
                f"{actividad.plata(m)} {forma}"
                for m, forma in (
                    (reserva.cobrado_efectivo, "en efectivo"),
                    (reserva.cobrado_transferencia, "por transferencia"),
                )
                if m
            ]
            detalle = f" ({' + '.join(partes)})" if partes else ""
            anotar("pagos", "saldo_cobrado", f"Cobró el saldo{detalle}: {de}", campos)


@router.put("/reservas/{reserva_id}/adicionales")
def cambiar_adicionales(
    reserva_id: uuid.UUID,
    pedidos: list[esquemas.PedidoDeAdicional],
    panel: requiere("reservas.modificar"),
) -> esquemas.ReservaDetalle:
    """Lo que el jugador pidió aparte (o sumó en la cancha). Se cobra con el saldo."""
    with sesion_de_negocio(panel.negocio_id) as s:
        reserva = _buscar_reserva(s, panel, reserva_id)
        if reserva.cliente_id is None or reserva.estado not in ("pendiente_pago", "confirmada"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Los adicionales se suman a reservas activas.",
            )
        try:
            fijar_adicionales(s, reserva, [Pedido(p.id, p.cantidad) for p in pedidos])
        except AdicionalInvalido as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
        s.commit()
        return _detalle(s, panel.negocio, reserva)


@router.post("/reservas/{reserva_id}/cancelar")
def cancelar_reserva(
    reserva_id: uuid.UUID,
    panel: requiere("reservas.cancelar"),
    datos: esquemas.Cancelacion | None = None,
) -> esquemas.ReservaDetalle:
    """Cancela una reserva o levanta un bloqueo, con sus espejos de canchas combinadas.
    Si la seña se pagó online, se devuelve salvo que el dueño elija no hacerlo."""
    datos = datos or esquemas.Cancelacion()
    with sesion_de_negocio(panel.negocio_id) as s:
        reserva = _buscar_reserva(s, panel, reserva_id)
        if reserva.reserva_origen_id is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Este turno está ocupado porque se usa en otra cancha (canchas unidas): "
                "cancelá o mové esa reserva.",
            )
        if reserva.estado not in ("pendiente_pago", "confirmada", "bloqueada"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Esa reserva ya no está activa."
            )
        pago = cancelar(
            s, panel.negocio, reserva, devolver_sena=datos.devolver_sena, por="complejo"
        )
        bloqueo = reserva.cliente_id is None
        texto = (
            "Levantó el bloqueo de " if bloqueo else "Canceló la reserva de "
        ) + actividad.la_reserva(s, panel.negocio, reserva)
        if pago is not None:
            texto += " y pidió devolver la seña"
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "reservas",
            "bloqueo_levantado" if bloqueo else "reserva_cancelada",
            texto,
            recurso_id=reserva.recurso_id,
            entidad="reserva",
            entidad_id=reserva.id,
        )
        s.commit()
        if pago is not None:
            devolver(s, panel.negocio, pago, proveedor_para(panel.negocio))
        return _detalle(s, panel.negocio, reserva)


@router.post("/reservas/{reserva_id}/mover")
def mover_reserva(
    reserva_id: uuid.UUID, destino: esquemas.Movimiento, panel: requiere("reservas.modificar")
) -> esquemas.ReservaDetalle:
    """A otra cancha del mismo deporte y/o a otro horario libre."""
    with sesion_de_negocio(panel.negocio_id) as s:
        reserva = _buscar_reserva(s, panel, reserva_id)
        if reserva.estado not in ("pendiente_pago", "confirmada"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Solo se mueven reservas activas."
            )
        if reserva.cumpleanos_id is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Un cumpleaños no se mueve: cancelalo y que lo vuelvan a reservar.",
            )
        _, deporte_actual = _cancha(s, panel, reserva.recurso_id)
        cancha, deporte = _cancha(s, panel, destino.recurso_id)
        if deporte.id != deporte_actual.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Solo se puede mover a una cancha del mismo deporte.",
            )
        turno = turno_de_la_cancha(s, panel.negocio, cancha, destino.inicio)
        if turno is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Ese horario no es un turno de esa cancha."
            )
        if esta_bloqueado(s, panel.negocio, cancha.id, turno.inicio, turno.fin):
            raise HTTPException(status.HTTP_409_CONFLICT, "Ese horario tiene un bloqueo fijo.")
        esperar_turno_para_reservar(s, panel.negocio_id)
        antes = actividad.la_reserva(s, panel.negocio, reserva)
        previo = {"recurso_id": reserva.recurso_id, "inicio": reserva.inicio}
        reserva.recurso_id, reserva.inicio, reserva.fin = cancha.id, turno.inicio, turno.fin
        reserva.precio, reserva.precio_efectivo = turno.precio, turno.precio_efectivo
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "reservas",
            "reserva_movida",
            f"Movió la reserva de {antes} a {cancha.nombre}, "
            f"{actividad.cuando(panel.negocio, turno.inicio)}",
            recurso_id=cancha.id,
            entidad="reserva",
            entidad_id=reserva.id,
            antes=previo,
            despues={"recurso_id": cancha.id, "inicio": turno.inicio},
        )
        try:
            s.commit()
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", None) == EXCLUSION_VIOLATION:
                raise HTTPException(
                    status.HTTP_409_CONFLICT, "Ese turno ya está ocupado."
                ) from error
            raise
        return _detalle(s, panel.negocio, reserva)


# --- Bloqueos ---


@router.post("/bloqueos")
def bloquear(
    datos: esquemas.Bloqueo, panel: requiere("reservas.crear")
) -> esquemas.ResultadoDeBloqueo:
    """Cierra uno o varios turnos (torneo, lluvia, mantenimiento). Los que ya están
    ocupados se saltean: se informan como omitidos."""
    bloqueados = omitidos = 0
    with sesion_de_negocio(panel.negocio_id) as s:
        canchas = {
            r.id: r
            for r in s.scalars(
                select(Recurso).where(
                    Recurso.negocio_id == panel.negocio_id,
                    Recurso.id.in_({t.recurso_id for t in datos.turnos}),
                )
            )
        }
        esperar_turno_para_reservar(s, panel.negocio_id)
        for pedido in datos.turnos:
            cancha = canchas.get(pedido.recurso_id)
            turno = turno_de_la_cancha(s, panel.negocio, cancha, pedido.inicio) if cancha else None
            if turno is None:
                omitidos += 1
                continue
            try:
                with s.begin_nested():
                    s.add(
                        Reserva(
                            negocio_id=panel.negocio_id,
                            recurso_id=cancha.id,
                            inicio=turno.inicio,
                            fin=turno.fin,
                            estado="bloqueada",
                            motivo_bloqueo=datos.motivo,
                            origen="panel",
                            creado_por=panel.usuario.id,
                        )
                    )
                    s.flush()
                bloqueados += 1
            except IntegrityError as error:
                if getattr(error.orig, "sqlstate", None) != EXCLUSION_VIOLATION:
                    raise
                omitidos += 1
        if bloqueados:
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "reservas",
                "turnos_bloqueados",
                f"Bloqueó {bloqueados} {'turno' if bloqueados == 1 else 'turnos'}"
                + (f" ({datos.motivo})" if datos.motivo else ""),
            )
        s.commit()
    return esquemas.ResultadoDeBloqueo(bloqueados=bloqueados, omitidos=omitidos)


def _fijo_en_agenda(fijo: Ocurrencia) -> esquemas.ReservaEnAgenda:
    return esquemas.ReservaEnAgenda(
        id=fijo.bloqueo_id,
        estado="bloqueada",
        cliente=None,
        precio=None,
        sena=Decimal("0"),
        sena_en_efectivo=False,
        saldo=Decimal("0"),
        saldo_cobrado=False,
        origen="panel",
        asistencia=None,
        motivo_bloqueo=fijo.motivo,
        minutos_para_pagar=None,
        fijo=True,
    )


# --- Bloqueos fijos (todas las semanas) ---


def _texto_fijo(b: BloqueoFijo, canchas: dict[uuid.UUID, str]) -> esquemas.BloqueoFijo:
    return esquemas.BloqueoFijo(
        id=b.id,
        dia_semana=b.dia_semana,
        desde=b.desde,
        hasta=b.hasta,
        recurso_id=b.recurso_id,
        cancha=canchas.get(b.recurso_id) if b.recurso_id else None,
        motivo=b.motivo,
    )


def _nombres_de_canchas(s: Session, negocio_id: uuid.UUID) -> dict[uuid.UUID, str]:
    return dict(
        s.execute(select(Recurso.id, Recurso.nombre).where(Recurso.negocio_id == negocio_id)).all()
    )


@router.get("/bloqueos-fijos")
def ver_bloqueos_fijos(panel: requiere("turnos_fijos")) -> list[esquemas.BloqueoFijo]:
    with sesion_de_negocio(panel.negocio_id) as s:
        canchas = _nombres_de_canchas(s, panel.negocio_id)
        filas = s.scalars(
            select(BloqueoFijo)
            .where(BloqueoFijo.negocio_id == panel.negocio_id)
            .order_by(BloqueoFijo.dia_semana, BloqueoFijo.desde)
        )
        return [_texto_fijo(b, canchas) for b in filas]


@router.post("/bloqueos-fijos", status_code=status.HTTP_201_CREATED)
def crear_bloqueo_fijo(
    datos: esquemas.NuevoBloqueoFijo, panel: requiere("turnos_fijos")
) -> esquemas.BloqueoFijoCreado:
    """Bloquea ese día y horario todas las semanas. No cancela reservas que ya existan:
    avisa cuántas hay en las próximas 8 semanas para que el dueño decida."""
    if datos.desde == datos.hasta:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "El horario tiene que durar algo."
        )
    with sesion_de_negocio(panel.negocio_id) as s:
        canchas = _nombres_de_canchas(s, panel.negocio_id)
        if datos.recurso_id is not None and datos.recurso_id not in canchas:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos esa cancha.")
        bloqueo = BloqueoFijo(negocio_id=panel.negocio_id, **datos.model_dump())
        s.add(bloqueo)
        s.flush()
        momento = ahora()
        ids = [datos.recurso_id] if datos.recurso_id else list(canchas)
        fijos = ocurrencias(s, panel.negocio, ids, momento, momento + timedelta(weeks=8))
        existentes = {
            r.id
            for r in reservas_que_ocupan(
                s, panel.negocio_id, ids, momento, momento + timedelta(weeks=8)
            )
            if r.cliente_id is not None
            and any(
                o.bloqueo_id == bloqueo.id and se_superponen(r.inicio, r.fin, o.inicio, o.fin)
                for o in fijos.get(r.recurso_id, [])
            )
        }
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "reservas",
            "bloqueo_fijo_creado",
            f"Creó un bloqueo fijo: {_describir_bloqueo_fijo(bloqueo, canchas)}",
            recurso_id=bloqueo.recurso_id,
            entidad="bloqueo_fijo",
            entidad_id=bloqueo.id,
        )
        s.commit()
        return esquemas.BloqueoFijoCreado(
            bloqueo=_texto_fijo(bloqueo, canchas), reservas_existentes=len(existentes)
        )


@router.delete("/bloqueos-fijos/{bloqueo_id}", status_code=status.HTTP_204_NO_CONTENT)
def borrar_bloqueo_fijo(bloqueo_id: uuid.UUID, panel: requiere("turnos_fijos")) -> None:
    with sesion_de_negocio(panel.negocio_id) as s:
        bloqueo = s.scalar(
            select(BloqueoFijo).where(
                BloqueoFijo.id == bloqueo_id, BloqueoFijo.negocio_id == panel.negocio_id
            )
        )
        if bloqueo is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos ese bloqueo.")
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "reservas",
            "bloqueo_fijo_borrado",
            "Quitó el bloqueo fijo: "
            + _describir_bloqueo_fijo(bloqueo, _nombres_de_canchas(s, panel.negocio_id)),
            recurso_id=bloqueo.recurso_id,
            entidad="bloqueo_fijo",
            entidad_id=bloqueo.id,
        )
        s.delete(bloqueo)
        s.commit()


def _describir_bloqueo_fijo(b: BloqueoFijo, canchas: dict[uuid.UUID, str]) -> str:
    donde = canchas.get(b.recurso_id, "cancha") if b.recurso_id else "todas las canchas"
    motivo = f" ({b.motivo})" if b.motivo else ""
    return f"{DIAS[b.dia_semana]} de {b.desde:%H:%M} a {b.hasta:%H:%M}, {donde}{motivo}"


# --- Turnos fijos de juego (un cliente que juega todas las semanas) ---


def _turno_fijo(
    s: Session, fijo: TurnoFijo, canchas: dict[uuid.UUID, str], negocio=None
) -> esquemas.TurnoFijo:
    from app.services.turnos_fijos import faltas, liberaciones_del_mes

    cliente = s.get(Cliente, fijo.cliente_id)
    numeros = {}
    if negocio is not None:
        numeros = {
            "liberaciones_mes": liberaciones_del_mes(s, negocio, fijo, hoy_en_el_negocio(negocio)),
            "faltas": faltas(s, negocio, fijo),
            "proximas": s.scalar(
                select(func.count())
                .select_from(Reserva)
                .where(
                    Reserva.turno_fijo_id == fijo.id,
                    Reserva.estado == "confirmada",
                    Reserva.inicio > ahora(),
                )
            ),
        }
    return esquemas.TurnoFijo(
        id=fijo.id,
        dia_semana=fijo.dia_semana,
        desde=fijo.desde,
        recurso_id=fijo.recurso_id,
        cancha=canchas.get(fijo.recurso_id, ""),
        cliente=cliente.nombre,
        telefono=cliente.telefono,
        activo=fijo.activo,
        baja_a=fijo.baja_a,
        motivo_baja=fijo.motivo_baja,
        **numeros,
    )


@router.get("/turnos-fijos")
def ver_turnos_fijos(
    panel: requiere("turnos_fijos"), todos: bool = False
) -> list[esquemas.TurnoFijo]:
    """Los activos (con todos=true, también los dados de baja)."""
    with sesion_de_negocio(panel.negocio_id) as s:
        canchas = _nombres_de_canchas(s, panel.negocio_id)
        condiciones = [TurnoFijo.negocio_id == panel.negocio_id]
        if not todos:
            condiciones.append(TurnoFijo.activo)
        filas = s.scalars(
            select(TurnoFijo)
            .where(*condiciones)
            .order_by(TurnoFijo.activo.desc(), TurnoFijo.dia_semana, TurnoFijo.desde)
        )
        return [_turno_fijo(s, f, canchas, panel.negocio) for f in filas]


def _buscar_turno_fijo(s: Session, panel, turno_fijo_id: uuid.UUID) -> TurnoFijo:
    fijo = s.scalar(
        select(TurnoFijo).where(
            TurnoFijo.id == turno_fijo_id, TurnoFijo.negocio_id == panel.negocio_id
        )
    )
    if fijo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos ese turno fijo.")
    return fijo


def _texto_de_fijo(fijo: TurnoFijo, canchas: dict[uuid.UUID, str]) -> str:
    return f"{DIAS[fijo.dia_semana]} a las {fijo.desde:%H:%M}, {canchas.get(fijo.recurso_id, '')}"


@router.patch("/turnos-fijos/{turno_fijo_id}")
def cambiar_turno_fijo(
    turno_fijo_id: uuid.UUID, cambios: esquemas.CambiosDeTurnoFijo, panel: requiere("turnos_fijos")
) -> esquemas.TurnoFijoCreado:
    """Cambiar el titular (las fechas que vienen pasan a su nombre) o el día, la hora o la
    cancha (se liberan las fechas viejas y se reservan las nuevas)."""
    from app.services.turnos_fijos import Generadas, inicio_en, regenerar

    with sesion_de_negocio(panel.negocio_id) as s:
        fijo = _buscar_turno_fijo(s, panel, turno_fijo_id)
        canchas = _nombres_de_canchas(s, panel.negocio_id)
        cliente = s.get(Cliente, fijo.cliente_id)
        antes = {
            "titular": cliente.nombre,
            "telefono": cliente.telefono,
            "turno": _texto_de_fijo(fijo, canchas),
        }
        if cambios.nombre is not None or cambios.telefono is not None:
            nombre = cambios.nombre or cliente.nombre
            telefono = cambios.telefono or cliente.telefono
            nuevo_id = buscar_o_crear_cliente(s, panel.negocio_id, DatosCliente(nombre, telefono))
            nuevo = s.get(Cliente, nuevo_id)
            nuevo.nombre = nombre
            if nuevo_id != fijo.cliente_id:
                fijo.cliente_id = nuevo_id
                s.execute(
                    update(Reserva)
                    .where(
                        Reserva.turno_fijo_id == fijo.id,
                        Reserva.estado == "confirmada",
                        Reserva.inicio > ahora(),
                    )
                    .values(cliente_id=nuevo_id)
                )
        resultado = Generadas()
        horario = {
            k: v
            for k, v in cambios.model_dump(exclude_unset=True).items()
            if k in ("recurso_id", "dia_semana", "desde") and v is not None
        }
        if horario and any(getattr(fijo, k) != v for k, v in horario.items()):
            cancha, _ = _cancha(s, panel, horario.get("recurso_id", fijo.recurso_id))
            dia = horario.get("dia_semana", fijo.dia_semana)
            desde = horario.get("desde", fijo.desde)
            hoy = hoy_en_el_negocio(panel.negocio)
            proximo = hoy + timedelta(days=(dia - hoy.weekday()) % 7)
            if not any(
                inicio_en(s, panel.negocio, cancha, proximo + timedelta(weeks=i), desde)
                for i in range(2)
            ):
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "Esa hora no es un turno de esa cancha ese día. Revisá los horarios.",
                )
            fijo.recurso_id, fijo.dia_semana, fijo.desde = cancha.id, dia, desde
            if fijo.activo:
                resultado = regenerar(s, panel.negocio, fijo)
        s.flush()
        cliente = s.get(Cliente, fijo.cliente_id)
        despues = {
            "titular": cliente.nombre,
            "telefono": cliente.telefono,
            "turno": _texto_de_fijo(fijo, canchas),
        }
        if antes != despues:
            actividad.registrar(
                s,
                panel.negocio_id,
                actividad.del_panel(panel),
                "turnos_fijos",
                "turno_fijo_cambiado",
                f"Cambió el turno fijo de {antes['titular']}",
                recurso_id=fijo.recurso_id,
                entidad="turno_fijo",
                entidad_id=fijo.id,
                antes=antes,
                despues=despues,
            )
        s.commit()
        return esquemas.TurnoFijoCreado(
            turno_fijo=_turno_fijo(s, fijo, canchas, panel.negocio),
            creadas=resultado.creadas,
            omitidas=resultado.omitidas,
        )


@router.post("/turnos-fijos/{turno_fijo_id}/reactivar")
def reactivar_turno_fijo(
    turno_fijo_id: uuid.UUID, panel: requiere("turnos_fijos")
) -> esquemas.TurnoFijoCreado:
    """Recuperar un turno fijo dado de baja: se vuelven a reservar las semanas que vienen."""
    from app.services.turnos_fijos import reactivar

    with sesion_de_negocio(panel.negocio_id) as s:
        fijo = _buscar_turno_fijo(s, panel, turno_fijo_id)
        if fijo.activo:
            raise HTTPException(status.HTTP_409_CONFLICT, "Ese turno fijo ya está activo.")
        resultado = reactivar(s, panel.negocio, fijo)
        canchas = _nombres_de_canchas(s, panel.negocio_id)
        cliente = s.get(Cliente, fijo.cliente_id)
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "turnos_fijos",
            "turno_fijo_reactivado",
            f"Reactivó el turno fijo de {cliente.nombre}: {_texto_de_fijo(fijo, canchas)}",
            recurso_id=fijo.recurso_id,
            entidad="turno_fijo",
            entidad_id=fijo.id,
        )
        s.commit()
        return esquemas.TurnoFijoCreado(
            turno_fijo=_turno_fijo(s, fijo, canchas, panel.negocio),
            creadas=resultado.creadas,
            omitidas=resultado.omitidas,
        )


@router.get("/turnos-fijos/{turno_fijo_id}/historial")
def historial_de_turno_fijo(
    turno_fijo_id: uuid.UUID, panel: requiere("turnos_fijos")
) -> list[esquemas.FechaDeTurnoFijo]:
    """Todas sus fechas: jugadas, liberadas por el jugador, faltas y las que vienen."""
    with sesion_de_negocio(panel.negocio_id) as s:
        fijo = _buscar_turno_fijo(s, panel, turno_fijo_id)
        filas = s.scalars(
            select(Reserva)
            .where(Reserva.turno_fijo_id == fijo.id)
            .order_by(Reserva.inicio.desc())
            .limit(120)
        )
        return [
            esquemas.FechaDeTurnoFijo(
                id=r.id,
                inicio=r.inicio,
                estado=r.estado,
                asistencia=r.asistencia,
                cancelada_por=r.cancelada_por,
            )
            for r in filas
        ]


@router.post("/turnos-fijos", status_code=status.HTTP_201_CREATED)
def crear_turno_fijo(
    datos: esquemas.NuevoTurnoFijo, panel: requiere("turnos_fijos")
) -> esquemas.TurnoFijoCreado:
    """Reserva ese turno a nombre del cliente todas las semanas (las próximas 4, y la tarea
    periódica sigue con las demás). Las fechas que ya están ocupadas se saltean."""
    from app.services.turnos_fijos import generar, inicio_en

    with sesion_de_negocio(panel.negocio_id) as s:
        cancha, _ = _cancha(s, panel, datos.recurso_id)
        hoy = hoy_en_el_negocio(panel.negocio)
        proximo = hoy + timedelta(days=(datos.dia_semana - hoy.weekday()) % 7)
        if not any(
            inicio_en(s, panel.negocio, cancha, proximo + timedelta(weeks=i), datos.desde)
            for i in range(2)
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Esa hora no es un turno de esa cancha ese día. Revisá los horarios.",
            )
        cliente_id = buscar_o_crear_cliente(
            s, panel.negocio_id, DatosCliente(datos.nombre, datos.telefono)
        )
        fijo = TurnoFijo(
            negocio_id=panel.negocio_id,
            recurso_id=cancha.id,
            cliente_id=cliente_id,
            dia_semana=datos.dia_semana,
            desde=datos.desde,
        )
        s.add(fijo)
        s.flush()
        resultado = generar(s, panel.negocio, fijo)
        if datos.sena_monto and resultado.primera is not None:
            _fijar_sena_en_efectivo(resultado.primera, datos.sena_monto)
        canchas = _nombres_de_canchas(s, panel.negocio_id)
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "turnos_fijos",
            "turno_fijo_creado",
            f"Creó el turno fijo de {datos.nombre}: {DIAS[fijo.dia_semana]} a las "
            f"{fijo.desde:%H:%M}, {canchas.get(fijo.recurso_id, 'cancha')}",
            recurso_id=fijo.recurso_id,
            entidad="turno_fijo",
            entidad_id=fijo.id,
        )
        s.commit()
        return esquemas.TurnoFijoCreado(
            turno_fijo=_turno_fijo(
                s, fijo, _nombres_de_canchas(s, panel.negocio_id), panel.negocio
            ),
            creadas=resultado.creadas,
            omitidas=resultado.omitidas,
        )


@router.delete("/turnos-fijos/{turno_fijo_id}", status_code=status.HTTP_204_NO_CONTENT)
def liberar_turno_fijo(turno_fijo_id: uuid.UUID, panel: requiere("turnos_fijos")) -> None:
    """Liberar para siempre: cancela las reservas que vienen y no crea más."""
    from app.services.turnos_fijos import dar_de_baja

    with sesion_de_negocio(panel.negocio_id) as s:
        fijo = s.scalar(
            select(TurnoFijo).where(
                TurnoFijo.id == turno_fijo_id, TurnoFijo.negocio_id == panel.negocio_id
            )
        )
        if fijo is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No encontramos ese turno fijo.")
        dar_de_baja(s, fijo, "complejo")
        cliente = s.get(Cliente, fijo.cliente_id)
        actividad.registrar(
            s,
            panel.negocio_id,
            actividad.del_panel(panel),
            "turnos_fijos",
            "turno_fijo_dado_de_baja",
            f"Dio de baja el turno fijo de {cliente.nombre if cliente else 'un jugador'}: "
            f"{DIAS[fijo.dia_semana]} a las {fijo.desde:%H:%M}",
            recurso_id=fijo.recurso_id,
            entidad="turno_fijo",
            entidad_id=fijo.id,
        )
        s.commit()


# --- Historias de Instagram con los horarios libres ---


@router.get("/historia")
def disponibilidad_para_historia(
    panel: requiere("historias"), fecha: date | None = None
) -> esquemas.DisponibilidadParaHistoria:
    """Los horarios libres de cada cancha ese día, consultados en el momento (sin reservas,
    bloqueos, turnos cerrados por un feriado ni los que ya empezaron)."""
    from app.services.dias_especiales import del_dia

    hoy = hoy_en_el_negocio(panel.negocio)
    fecha = fecha or hoy
    if not hoy <= fecha <= hoy + timedelta(days=DIAS_PARA_ADELANTE):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Elegí un día que venga.")
    zona = zona_del_negocio(panel.negocio)
    momento = ahora()
    with sesion_de_negocio(panel.negocio_id) as s:
        canchas = agenda_del_dia(s, panel.negocio, fecha)
        dia = del_dia(s, panel.negocio_id, fecha)
    negocio = panel.negocio
    return esquemas.DisponibilidadParaHistoria(
        fecha=fecha,
        complejo=negocio.nombre,
        slug=negocio.slug,
        logo_url=negocio.logo_url,
        portada_url=negocio.portada_url,
        color_primario=negocio.color_primario,
        color_secundario=negocio.color_secundario,
        dia_especial=dia.nombre if dia and not dia.cerrado else None,
        canchas=[
            esquemas.CanchaParaHistoria(
                id=c.recurso.id,
                nombre=c.recurso.nombre,
                deporte=c.deporte.nombre,
                libres=[
                    t.turno.inicio.astimezone(zona).strftime("%H:%M")
                    for t in c.turnos
                    if t.reserva is None and t.fijo is None and t.turno.inicio > momento
                ],
            )
            for c in canchas
        ],
    )
