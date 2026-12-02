import { MessageCircle, Phone, Repeat, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { useCliente, useClientes } from '../../api/panel'
import { Aviso, Tarjeta } from '../../components/ui/Formulario'
import { plata } from '../../utils/formato'
import { urlLlamar, urlWhatsapp } from '../../utils/telefono'
import { EncabezadoSeccion } from './EncabezadoSeccion'

const fecha = (iso: string) => new Date(iso).toLocaleDateString('es-AR', { weekday: 'short', day: 'numeric', month: 'numeric', year: '2-digit' })
const hora = (iso: string) => new Date(iso).toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })

/** Los jugadores del complejo con su historial: cuántas veces jugaron, faltas y
 * cancelaciones. */
export default function Clientes() {
  const { slug = '' } = useParams()
  const [texto, setTexto] = useState('')
  const [buscar, setBuscar] = useState('')
  const [abierto, setAbierto] = useState<string | null>(null)
  // Busca medio segundo después de dejar de escribir.
  useEffect(() => {
    const t = setTimeout(() => setBuscar(texto.trim()), 400)
    return () => clearTimeout(t)
  }, [texto])
  const clientes = useClientes(slug, buscar)
  if (abierto) return <DetalleDelCliente slug={slug} id={abierto} onVolver={() => setAbierto(null)} />
  return (
    <div className="grid gap-6">
      <EncabezadoSeccion titulo="Clientes" bajada="Todos los que reservaron en tu complejo, los últimos en jugar primero. Tocá uno para ver su historial." />
      <label className="relative block max-w-md">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-gris" aria-hidden="true" />
        <span className="sr-only">Buscar por nombre o teléfono</span>
        <input
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Buscar por nombre o teléfono"
          className="w-full rounded-xl border-[1.5px] border-linea bg-superficie py-2.5 pr-3 pl-9 text-[16px]"
        />
      </label>
      {clientes.error && <Aviso>{mensaje(clientes.error)}</Aviso>}
      {clientes.data?.length === 0 && <p className="text-gris">{buscar ? 'Nadie con esos datos.' : 'Todavía no hay clientes.'}</p>}
      <ul className="grid gap-2">
        {clientes.data?.map((c) => (
          <li key={c.id}>
            <button
              type="button"
              onClick={() => setAbierto(c.id)}
              className="grid w-full grid-cols-[1fr_auto] gap-x-3 rounded-2xl bg-cal px-4 py-3 text-left ring-1 ring-linea transition hover:ring-cesped"
            >
              <span className="min-w-0">
                <b className="flex items-center gap-1.5">
                  {c.nombre}
                  {c.turno_fijo && <Repeat className="size-3.5 text-cesped" aria-label="Tiene turno fijo" />}
                </b>
                <span className="block text-sm text-gris">
                  {c.telefono}
                  {c.ultima && ` · jugó por última vez el ${fecha(c.ultima)}`}
                </span>
              </span>
              <span className="self-center text-right text-sm">
                <b className="numeros text-lg">{c.reservas}</b> <span className="text-gris">{c.reservas === 1 ? 'reserva' : 'reservas'}</span>
                {c.faltas > 0 && <span className="block text-[13px] font-semibold text-red-700">{c.faltas} {c.faltas === 1 ? 'falta' : 'faltas'}</span>}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

const ESTADO: Record<string, string> = { confirmada: 'Jugó', pendiente_pago: 'Sin pagar', vencida: 'Venció sin pagar', cancelada: 'Cancelada' }

function DetalleDelCliente({ slug, id, onVolver }: { slug: string; id: string; onVolver: () => void }) {
  const cliente = useCliente(slug, id)
  const c = cliente.data
  const [ahora] = useState(() => new Date().toISOString())
  const estado = (r: NonNullable<typeof c>['historial'][number]) => {
    if (r.estado === 'cancelada') return r.cancelada_por === 'jugador' ? 'Canceló él' : 'Cancelada'
    if (r.estado === 'confirmada' && new Date(r.inicio).toISOString() > ahora) return 'Reservada'
    if (r.asistencia === 'no_vino') return 'No vino'
    return ESTADO[r.estado] ?? r.estado
  }
  return (
    <div className="grid gap-5">
      <button type="button" onClick={onVolver} className="justify-self-start text-sm font-semibold text-cesped underline-offset-2 hover:underline">
        ← Todos los clientes
      </button>
      {cliente.error && <Aviso>{mensaje(cliente.error)}</Aviso>}
      {!c && !cliente.error && <p className="text-gris">Cargando…</p>}
      {c && (
        <>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h1 className="font-titulo text-[clamp(34px,6vw,52px)] leading-[.95] font-extrabold uppercase">{c.nombre}</h1>
              <p className="mt-1 text-gris">
                {c.telefono}
                {c.email && ` · ${c.email}`}
                {c.turno_fijo && ' · tiene turno fijo'}
              </p>
            </div>
            <span className="flex gap-2">
              <a
                href={urlWhatsapp(c.telefono)}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-2 rounded-xl bg-[#25D366] px-4 py-2.5 text-sm font-bold text-[#0b2e17]"
              >
                <MessageCircle className="size-4" aria-hidden="true" />
                WhatsApp
              </a>
              <a
                href={urlLlamar(c.telefono)}
                aria-label="Llamar"
                title="Llamar"
                className="grid size-10 place-items-center rounded-xl ring-1 ring-linea hover:bg-crema-oscuro"
              >
                <Phone className="size-4" aria-hidden="true" />
              </a>
            </span>
          </div>
          <ul className="grid grid-cols-3 gap-3">
            {(
              [
                ['Reservas', c.reservas],
                ['Faltas', c.faltas],
                ['Canceladas', c.cancelaciones],
              ] as const
            ).map(([titulo, n]) => (
              <li key={titulo} className="grid gap-1 rounded-2xl bg-cal p-4 ring-1 ring-linea">
                <span className="text-[13px] font-semibold text-gris">{titulo}</span>
                <b className="numeros text-3xl" style={{ fontStretch: '80%' }}>
                  {n}
                </b>
              </li>
            ))}
          </ul>
          <Tarjeta titulo="Historial de reservas">
            <ul className="mt-2 divide-y divide-linea">
              {c.historial.map((r) => (
                <li key={r.id} className="grid grid-cols-[1fr_auto] gap-x-3 py-2.5">
                  <span className="min-w-0">
                    <span className="block text-[15px]">
                      {fecha(r.inicio)} · {hora(r.inicio)} · {r.cancha}
                      {r.turno_fijo && <span className="text-gris"> · turno fijo</span>}
                    </span>
                    <span className={`text-[13px] ${estado(r) === 'No vino' ? 'font-semibold text-red-700' : 'text-gris'}`}>{estado(r)}</span>
                  </span>
                  {r.precio && <span className="self-center text-sm text-gris">{plata(r.precio)}</span>}
                </li>
              ))}
            </ul>
          </Tarjeta>
        </>
      )}
    </div>
  )
}
