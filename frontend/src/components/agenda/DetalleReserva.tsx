import { Check, MessageCircle, Minus, Phone, Plus, X } from 'lucide-react'
import { useState } from 'react'

import {
  type Agenda,
  type ReservaDetalle,
  useCambiarAdicionales,
  useCambiarReserva,
  useCancelarReserva,
  useLiberarTurnoFijo,
  useMoverReserva,
  useReserva,
} from '../../api/agenda'
import { mensaje } from '../../api/client'
import { useAdicionales, usePuede } from '../../api/panel'
import { fechaLarga, plata } from '../../utils/formato'
import { urlLlamar, urlWhatsapp } from '../../utils/telefono'
import { Aviso, Boton, Campo } from '../ui/Formulario'

const ORIGEN = { web: 'Reservó por la página', panel: 'Cargada a mano', bot: 'Reservó con el asistente' }
const ESTADO = {
  confirmada: ['Reservado', 'bg-noche text-crema'],
  pendiente_pago: ['Pendiente de pago', 'bg-amber-100 text-amber-900'],
  bloqueada: ['Bloqueado', 'bg-crema-oscuro text-noche'],
  cancelada: ['Cancelada', 'bg-red-100 text-red-800'],
  vencida: ['Vencida', 'bg-crema-oscuro text-gris'],
} as const

type Props = { slug: string; reservaId: string; agenda: Agenda | undefined; onListo: () => void }

export function DetalleReserva({ slug, reservaId, agenda, onListo }: Props) {
  const { data: r, error, isPending } = useReserva(slug, reservaId)
  if (isPending) return <p className="text-gris">Cargando…</p>
  if (error) return <Aviso>{mensaje(error)}</Aviso>
  return <Detalle slug={slug} r={r} agenda={agenda} onListo={onListo} />
}

function Detalle({ slug, r, agenda, onListo }: { slug: string; r: ReservaDetalle; agenda: Agenda | undefined; onListo: () => void }) {
  const cambiar = useCambiarReserva(slug)
  const cancelar = useCancelarReserva(slug)
  // Si la seña se pagó online, al cancelar se devuelve salvo que el dueño lo destilde.
  const [devolverSena, setDevolverSena] = useState(true)
  const [confirmarCancelacion, setConfirmarCancelacion] = useState(false)
  const puede = usePuede(slug)
  const [moviendo, setMoviendo] = useState(false)
  const [cobrando, setCobrando] = useState(false)
  const activa = r.estado === 'confirmada' || r.estado === 'pendiente_pago'
  const [etiqueta, colores] = ESTADO[r.estado]
  const error = cambiar.error ?? cancelar.error

  return (
    <div className="grid gap-4">
      <div className="rounded-2xl bg-cal p-4 ring-1 ring-linea">
        <span className={`inline-block rounded-md px-2 py-0.5 text-xs font-bold ${colores}`}>
          {etiqueta}
          {r.minutos_para_pagar !== null && ` · quedan ${r.minutos_para_pagar} min`}
        </span>
        <p className="numeros mt-2 text-4xl leading-none font-extrabold" style={{ fontStretch: '74%' }}>
          {r.hora} a {r.hora_fin}
        </p>
        <p className="mt-1 font-semibold">{fechaLarga(r.fecha)}</p>
        <p className="text-sm text-gris">
          {r.cancha} · {r.deporte_nombre}
        </p>
      </div>

      {r.estado === 'bloqueada' ? (
        <p className="rounded-xl bg-superficie px-4 py-3 ring-1 ring-linea">
          <b>Motivo:</b> {r.motivo_bloqueo}
          {r.espejo && (
            <span className="mt-1 block text-sm text-gris">
              Se bloqueó sola porque esta cancha comparte lugar con otra (canchas unidas). Para liberarla, cancelá o mové esa reserva.
            </span>
          )}
        </p>
      ) : (
        r.cliente && (
          <div className="grid gap-3 rounded-xl bg-superficie p-4 ring-1 ring-linea">
            <div>
              {r.cumpleanos && <p className="text-xs font-bold tracking-[.08em] text-cesped uppercase">{r.cumpleanos}</p>}
              <b className="text-lg">{r.cliente.nombre}</b>
              {r.nota && <p className="text-sm">Cumpleaños de: {r.nota}</p>}
              {r.turno_fijo && <p className="text-sm font-semibold text-cesped">Turno fijo · {r.turno_fijo}</p>}
              <p className="text-sm text-gris">
                {r.cliente.telefono}
                {r.cliente.email && ` · ${r.cliente.email}`}
              </p>
              <p className="mt-1 text-xs text-gris">
                {ORIGEN[r.origen]} el {new Date(r.creado_a).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })}
              </p>
            </div>
            <div className="flex gap-2">
              <a href={urlLlamar(r.cliente.telefono)} className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-crema-oscuro/70 px-3 py-2.5 font-semibold hover:bg-crema-oscuro">
                <Phone className="size-4" aria-hidden="true" />
                Llamar
              </a>
              <a
                href={urlWhatsapp(r.cliente.telefono)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-[#25D366]/15 px-3 py-2.5 font-semibold text-[#0b6b34] hover:bg-[#25D366]/25"
              >
                <MessageCircle className="size-4" aria-hidden="true" />
                WhatsApp
              </a>
            </div>
          </div>
        )
      )}

      {r.estado !== 'bloqueada' && (
        <dl className="grid gap-1.5 rounded-xl bg-superficie p-4 tabular-nums ring-1 ring-linea">
          <div className="flex justify-between">
            <dt className="text-gris">Turno</dt>
            <dd>{r.precio ? plata(r.precio) : '—'}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-gris">Seña</dt>
            <dd>
              {plata(r.sena)}
              {r.sena_en_efectivo && ' (efectivo)'}
              {r.sena_online && ' (Mercado Pago)'}
            </dd>
          </div>
          {r.estado === 'confirmada' && !r.sena_online && puede('pagos.registrar') && <EditarSena slug={slug} reservaId={r.id} sena={r.sena} />}
          {r.devolucion && (
            <div className="flex justify-between">
              <dt className="text-gris">Devolución de la seña</dt>
              <dd className={r.devolucion === 'pendiente' ? 'font-semibold text-amber-700' : ''}>
                {r.devolucion === 'hecha' ? 'Devuelta' : 'Pendiente (falta saldo en Mercado Pago; se reintenta sola)'}
              </dd>
            </div>
          )}
          {r.adicionales && r.adicionales.length > 0 && (
            <div className="flex justify-between gap-3">
              <dt className="text-gris">Adicionales</dt>
              <dd className="text-right">
                {r.adicionales.map((a) => `${a.cantidad > 1 ? `${a.cantidad} × ` : ''}${a.nombre}`).join(', ')} · {plata(r.total_adicionales ?? 0)}
              </dd>
            </div>
          )}
          <div className="flex justify-between font-bold">
            <dt>{r.saldo_cobrado ? 'Saldo' : 'Falta cobrar en la cancha'}</dt>
            <dd className="text-right">
              {r.saldo_cobrado ? textoCobrado(r) : plata(r.saldo)}
              {!r.saldo_cobrado && r.saldo_efectivo && <span className="block text-[13px] font-normal text-gris">{plata(r.saldo_efectivo)} en efectivo</span>}
            </dd>
          </div>
        </dl>
      )}

      {r.cliente && (r.estado === 'confirmada' || r.estado === 'pendiente_pago') && !r.saldo_cobrado && puede('reservas.modificar') && (
        <EditarAdicionales slug={slug} reservaId={r.id} pedidos={r.adicionales ?? []} />
      )}

      {r.estado === 'confirmada' && (
        <div className="grid gap-2">
          {puede('reservas.modificar') && (
          <div className="grid grid-cols-2 gap-2">
            {(
              [
                ['vino', 'Vino', Check],
                ['no_vino', 'No vino', X],
              ] as const
            ).map(([valor, texto, Icono]) => (
              <button
                key={valor}
                type="button"
                aria-pressed={r.asistencia === valor}
                disabled={cambiar.isPending}
                onClick={() => {
                  cambiar.mutate({ id: r.id, asistencia: r.asistencia === valor ? null : valor })
                  // Si vino y falta cobrar, se pregunta cómo pagó el resto.
                  if (valor === 'vino' && r.asistencia !== 'vino' && !r.saldo_cobrado && Number(r.saldo) > 0 && puede('pagos.registrar')) setCobrando(true)
                }}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-superficie px-3 py-2.5 font-semibold ring-1 ring-linea aria-pressed:bg-noche aria-pressed:text-crema aria-pressed:ring-noche"
              >
                <Icono className="size-4" aria-hidden="true" />
                {texto}
              </button>
            ))}
          </div>
          )}
          {!puede('pagos.registrar') ? null : r.saldo_cobrado ? (
            <Boton variante="suave" cargando={cambiar.isPending} onClick={() => cambiar.mutate({ id: r.id, saldo_cobrado: false, saldo_en_efectivo: false })}>
              Marcar saldo como no cobrado
            </Boton>
          ) : cobrando ? (
            <CobrarSaldo slug={slug} r={r} onListo={() => setCobrando(false)} />
          ) : (
            <Boton cargando={cambiar.isPending} onClick={() => setCobrando(true)}>
              Cobré el resto en la cancha
            </Boton>
          )}
        </div>
      )}

      {activa && !moviendo && puede('reservas.modificar') && (
        <Boton variante="secundario" onClick={() => setMoviendo(true)}>
          Mover a otra cancha u horario
        </Boton>
      )}
      {activa && moviendo && <Mover slug={slug} r={r} agenda={agenda} onCancelar={() => setMoviendo(false)} onListo={onListo} />}

      {error && <Aviso>{mensaje(error)}</Aviso>}

      {(activa || (r.estado === 'bloqueada' && !r.espejo)) &&
        puede('reservas.cancelar') &&
        (confirmarCancelacion ? (
          <div className="grid gap-2 rounded-xl bg-red-50 p-4 ring-1 ring-red-200">
            <p className="text-sm text-red-900">
              {r.estado === 'bloqueada' ? 'El turno vuelve a quedar libre en tu página.' : 'El turno se libera para otro jugador.'}
            </p>
            {r.sena_online && (
              <label className="flex items-center gap-2.5 text-sm font-semibold text-red-950">
                <input type="checkbox" checked={devolverSena} onChange={(e) => setDevolverSena(e.target.checked)} className="size-4 accent-red-700" />
                Devolver la seña de {plata(r.sena)}
              </label>
            )}
            <div className="flex gap-2">
              <Boton variante="peligro" className="flex-1" cargando={cancelar.isPending} onClick={() => cancelar.mutate({ id: r.id, devolverSena }, { onSuccess: onListo })}>
                {r.estado === 'bloqueada' ? 'Sí, desbloquear' : r.turno_fijo_id ? 'Sí, liberar este día' : 'Sí, cancelar'}
              </Boton>
              <Boton variante="suave" className="flex-1" onClick={() => setConfirmarCancelacion(false)}>
                No
              </Boton>
            </div>
          </div>
        ) : (
          <Boton variante="peligro" onClick={() => setConfirmarCancelacion(true)}>
            {r.estado === 'bloqueada' ? 'Desbloquear' : r.turno_fijo_id ? 'Liberar este día' : 'Cancelar reserva'}
          </Boton>
        ))}
      {r.turno_fijo_id && r.turno_fijo && !r.turno_fijo.includes('dado de baja') && puede('turnos_fijos') && <LiberarParaSiempre slug={slug} id={r.turno_fijo_id} texto={r.turno_fijo} onListo={onListo} />}
    </div>
  )
}

/** Mover a otra cancha del mismo deporte o a otro horario libre del mismo día. */
function Mover({ slug, r, agenda, onCancelar, onListo }: { slug: string; r: ReservaDetalle; agenda: Agenda | undefined; onCancelar: () => void; onListo: () => void }) {
  const mover = useMoverReserva(slug)
  const mismoDia = agenda?.fecha === r.fecha
  const canchas = mismoDia ? agenda.canchas.filter((c) => c.deporte === r.deporte) : []
  const [canchaId, setCanchaId] = useState(r.cancha_id)
  const cancha = canchas.find((c) => c.id === canchaId)
  const libres = cancha?.turnos.filter((t) => !t.reserva && !t.pasado) ?? []
  const [inicio, setInicio] = useState('')

  if (!mismoDia) return <Aviso tipo="info">Abrí la agenda del día de esta reserva para moverla.</Aviso>

  return (
    <div className="grid gap-3 rounded-xl bg-superficie p-4 ring-1 ring-linea">
      <label className="grid gap-1.5 text-[13px] font-semibold">
        Cancha
        <select
          value={canchaId}
          onChange={(e) => {
            setCanchaId(e.target.value)
            setInicio('')
          }}
          className="rounded-[10px] border-[1.5px] border-linea bg-superficie px-3 py-2.5 text-[16px] font-normal"
        >
          {canchas.map((c) => (
            <option key={c.id} value={c.id}>
              {c.nombre}
            </option>
          ))}
        </select>
      </label>
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-semibold">Horario libre</legend>
        {libres.length ? (
          <div className="flex flex-wrap gap-1.5">
            {libres.map((t) => (
              <button
                key={t.inicio}
                type="button"
                aria-pressed={inicio === t.inicio}
                onClick={() => setInicio(t.inicio)}
                className="numeros rounded-lg px-3 py-1.5 font-bold ring-1 ring-linea aria-pressed:bg-noche aria-pressed:text-crema aria-pressed:ring-noche"
              >
                {t.hora}
              </button>
            ))}
          </div>
        ) : (
          <p className="text-sm text-gris">Esa cancha no tiene horarios libres este día.</p>
        )}
      </fieldset>
      {mover.error && <Aviso>{mensaje(mover.error)}</Aviso>}
      <div className="flex gap-2">
        <Boton className="flex-1" disabled={!inicio} cargando={mover.isPending} onClick={() => mover.mutate({ id: r.id, recurso_id: canchaId, inicio }, { onSuccess: onListo })}>
          Mover
        </Boton>
        <Boton variante="suave" className="flex-1" onClick={onCancelar}>
          Volver
        </Boton>
      </div>
    </div>
  )
}

/** Sumar o sacar adicionales (paletas, parrilla) de una reserva. Solo si el complejo cargó alguno. */
function EditarAdicionales({ slug, reservaId, pedidos }: { slug: string; reservaId: string; pedidos: { adicional_id: string; cantidad: number }[] }) {
  const adicionales = useAdicionales(slug)
  const guardar = useCambiarAdicionales(slug)
  const [abierto, setAbierto] = useState(false)
  const [cantidades, setCantidades] = useState<Record<string, number>>(() => Object.fromEntries(pedidos.map((p) => [p.adicional_id, p.cantidad])))
  const activos = (adicionales.data ?? []).filter((a) => a.activo)
  if (!activos.length) return null
  if (!abierto) {
    return (
      <Boton variante="suave" onClick={() => setAbierto(true)}>
        <Plus className="size-4" aria-hidden="true" />
        {pedidos.length ? 'Cambiar adicionales' : 'Sumar adicionales'}
      </Boton>
    )
  }
  const cambiar = (id: string, paso: number) => setCantidades((c) => ({ ...c, [id]: Math.min(20, Math.max(0, (c[id] ?? 0) + paso)) }))
  return (
    <div className="grid gap-2 rounded-xl bg-superficie p-3 ring-1 ring-linea">
      {activos.map((a) => (
        <div key={a.id} className="flex items-center gap-3">
          <span className="min-w-0 flex-1 text-[15px]">
            {a.nombre} <span className="text-sm text-gris tabular-nums">{plata(a.precio)}</span>
          </span>
          <button type="button" onClick={() => cambiar(a.id, -1)} disabled={!cantidades[a.id]} aria-label={`Uno menos de ${a.nombre}`} className="grid size-8 place-items-center rounded-full ring-1 ring-linea disabled:opacity-40">
            <Minus className="size-4" aria-hidden="true" />
          </button>
          <span className="w-5 text-center font-bold tabular-nums">{cantidades[a.id] ?? 0}</span>
          <button type="button" onClick={() => cambiar(a.id, 1)} aria-label={`Uno más de ${a.nombre}`} className="grid size-8 place-items-center rounded-full bg-noche text-crema">
            <Plus className="size-4" aria-hidden="true" />
          </button>
        </div>
      ))}
      <Boton
        cargando={guardar.isPending}
        onClick={() =>
          guardar.mutate(
            { id: reservaId, pedidos: Object.entries(cantidades).filter(([, c]) => c > 0).map(([id, cantidad]) => ({ id, cantidad })) },
            { onSuccess: () => setAbierto(false) },
          )
        }
      >
        Guardar adicionales
      </Boton>
      {guardar.error && <Aviso>{mensaje(guardar.error)}</Aviso>}
    </div>
  )
}

/** La seña que dejó en efectivo: se carga o se corrige después (por ejemplo, si dejó otro
 * monto que la seña del complejo). */
function EditarSena({ slug, reservaId, sena }: { slug: string; reservaId: string; sena: string }) {
  const cambiar = useCambiarReserva(slug)
  const [abierto, setAbierto] = useState(false)
  const [monto, setMonto] = useState(String(Math.round(Number(sena))))
  if (!abierto) {
    return (
      <button type="button" onClick={() => setAbierto(true)} className="justify-self-end text-sm font-semibold text-cesped underline-offset-2 hover:underline">
        {Number(sena) > 0 ? 'Cambiar la seña en efectivo' : 'Dejó seña en efectivo'}
      </button>
    )
  }
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        cambiar.mutate({ id: reservaId, sena_efectivo: monto || '0' }, { onSuccess: () => setAbierto(false) })
      }}
    >
      <Campo etiqueta="Seña en efectivo" inputMode="numeric" value={monto} onChange={(e) => setMonto(e.target.value.replace(/[^0-9]/g, ''))} className="flex-1" />
      <Boton type="submit" cargando={cambiar.isPending}>
        Guardar
      </Boton>
      {cambiar.error && <Aviso>{mensaje(cambiar.error)}</Aviso>}
    </form>
  )
}

/** Un turno fijo de juego que deja de venir: se cancelan las fechas que vienen. */
function LiberarParaSiempre({ slug, id, texto, onListo }: { slug: string; id: string; texto: string; onListo: () => void }) {
  const liberar = useLiberarTurnoFijo(slug)
  const [confirmar, setConfirmar] = useState(false)
  if (!confirmar) {
    return (
      <Boton variante="suave" onClick={() => setConfirmar(true)}>
        Liberar para siempre
      </Boton>
    )
  }
  return (
    <div className="grid gap-2 rounded-xl bg-red-50 p-4 ring-1 ring-red-200">
      <p className="text-sm text-red-900">Se dejan de reservar {texto.charAt(0).toLowerCase() + texto.slice(1)} y se liberan las fechas que vienen.</p>
      <div className="flex gap-2">
        <Boton variante="peligro" className="flex-1" cargando={liberar.isPending} onClick={() => liberar.mutate(id, { onSuccess: onListo })}>
          Sí, liberar para siempre
        </Boton>
        <Boton variante="suave" className="flex-1" onClick={() => setConfirmar(false)}>
          No
        </Boton>
      </div>
      {liberar.error && <Aviso>{mensaje(liberar.error)}</Aviso>}
    </div>
  )
}

/** "Cobrado: $50.000 en efectivo + $24.000 por transferencia". */
function textoCobrado(r: ReservaDetalle): string {
  const efectivo = Number(r.cobrado_efectivo ?? 0)
  const transferencia = Number(r.cobrado_transferencia ?? 0)
  if (r.cobrado_efectivo == null && r.cobrado_transferencia == null) return r.saldo_en_efectivo ? 'Cobrado en efectivo' : 'Cobrado'
  const partes = [efectivo > 0 && `${plata(efectivo)} en efectivo`, transferencia > 0 && `${plata(transferencia)} por transferencia`].filter(Boolean)
  return `Cobrado: ${partes.join(' + ')}`
}

/** Cómo pagó el resto en la cancha: todo de una forma o una parte de cada una. */
function CobrarSaldo({ slug, r, onListo }: { slug: string; r: ReservaDetalle; onListo: () => void }) {
  const cambiar = useCambiarReserva(slug)
  // En efectivo puede ser menos, si el complejo tiene precio especial pagando así.
  const enEfectivo = String(Math.round(Number(r.saldo_efectivo ?? r.saldo)))
  const total = String(Math.round(Number(r.saldo)))
  const [montos, setMontos] = useState({ efectivo: enEfectivo, transferencia: '0' })
  const cobrar = (efectivo: string, transferencia: string) =>
    cambiar.mutate({ id: r.id, cobro: { efectivo: efectivo || '0', transferencia: transferencia || '0' } }, { onSuccess: onListo })
  const soloNumeros = (v: string) => v.replace(/[^0-9]/g, '')
  return (
    <div className="grid gap-3 rounded-xl bg-cal p-3.5 ring-1 ring-linea">
      <b className="text-sm">¿Cómo pagó el resto?</b>
      <div className="grid grid-cols-2 gap-2">
        <Boton cargando={cambiar.isPending} onClick={() => cobrar(enEfectivo, '0')}>
          Todo en efectivo ({plata(enEfectivo)})
        </Boton>
        <Boton variante="suave" cargando={cambiar.isPending} onClick={() => cobrar('0', total)}>
          Todo por transferencia ({plata(total)})
        </Boton>
      </div>
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          cobrar(montos.efectivo, montos.transferencia)
        }}
      >
        <span className="text-sm text-gris">O una parte de cada uno:</span>
        <div className="grid grid-cols-2 gap-2">
          <Campo etiqueta="Efectivo" prefijo="$" inputMode="numeric" value={montos.efectivo} onChange={(e) => setMontos({ ...montos, efectivo: soloNumeros(e.target.value) })} />
          <Campo etiqueta="Transferencia" prefijo="$" inputMode="numeric" value={montos.transferencia} onChange={(e) => setMontos({ ...montos, transferencia: soloNumeros(e.target.value) })} />
        </div>
        <div className="flex gap-2">
          <Boton type="submit" variante="secundario" cargando={cambiar.isPending} className="flex-1">
            Guardar {plata(Number(montos.efectivo || 0) + Number(montos.transferencia || 0))}
          </Boton>
          <Boton variante="suave" onClick={onListo}>
            Cancelar
          </Boton>
        </div>
      </form>
      {cambiar.error && <Aviso>{mensaje(cambiar.error)}</Aviso>}
    </div>
  )
}
