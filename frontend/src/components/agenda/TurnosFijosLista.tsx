import { History, MessageCircle, Pencil, RotateCcw } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import {
  type CanchaEnAgenda,
  type TurnoFijo,
  useCambiarTurnoFijo,
  useHistorialTurnoFijo,
  useLiberarTurnoFijo,
  useReactivarTurnoFijo,
  useTurnosFijos,
} from '../../api/agenda'
import { mensaje } from '../../api/client'
import { urlWhatsapp } from '../../utils/telefono'
import { Aviso, Boton } from '../ui/Formulario'

const DIAS = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
const HORAS = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`)
const MOTIVO = { complejo: 'lo diste de baja vos', jugador: 'lo dejó el jugador', faltas: 'por faltas' }
const campo = 'w-full rounded-[10px] border-[1.5px] border-linea bg-superficie px-2.5 py-2 text-[15px]'

const corta = (hora: string) => hora.slice(0, 5)
const fecha = (iso: string) => new Date(iso).toLocaleDateString('es-AR', { weekday: 'short', day: 'numeric', month: 'numeric' })

/** Los turnos fijos de juego: activos con sus números, editar, historial, dar de baja y
 * reactivar los que se dieron de baja. */
export function TurnosFijosLista({ slug, canchas }: { slug: string; canchas: CanchaEnAgenda[] }) {
  const turnos = useTurnosFijos(slug)
  const activos = turnos.data?.filter((t) => t.activo) ?? []
  const deBaja = turnos.data?.filter((t) => !t.activo) ?? []
  return (
    <div className="grid gap-2">
      <b className="text-sm">Turnos fijos de juego</b>
      <p className="text-[13px] text-gris">
        Cada jugador puede liberar una fecha o dejar su turno fijo solo, desde tu página (<span className="font-semibold">/{slug}/turno-fijo</span>). Con el
        botón de WhatsApp le mandás el link. Las reglas
        se cambian en Seña y cancelación.
      </p>
      {turnos.data && activos.length === 0 && <p className="text-sm text-gris">Todavía no hay turnos fijos.</p>}
      <ul className="grid gap-2">
        {activos.map((t) => (
          <Fila key={t.id} slug={slug} t={t} canchas={canchas} />
        ))}
      </ul>
      {deBaja.length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer text-sm font-semibold text-gris">Dados de baja ({deBaja.length})</summary>
          <ul className="mt-2 grid gap-2">
            {deBaja.map((t) => (
              <Fila key={t.id} slug={slug} t={t} canchas={canchas} />
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

function Fila({ slug, t, canchas }: { slug: string; t: TurnoFijo; canchas: CanchaEnAgenda[] }) {
  const liberar = useLiberarTurnoFijo(slug)
  const reactivar = useReactivarTurnoFijo(slug)
  const [vista, setVista] = useState<'nada' | 'editar' | 'historial'>('nada')
  const [aviso, setAviso] = useState<string | null>(null)
  const error = liberar.error ?? reactivar.error
  return (
    <li className={`rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea ${t.activo ? '' : 'opacity-80'}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <span className="min-w-0">
          <b>
            Todos los {DIAS[t.dia_semana].toLowerCase()} · {corta(t.desde)}
          </b>
          <span className="block truncate text-sm text-gris">
            {t.cancha} · {t.cliente} · {t.telefono}
          </span>
          {t.activo ? (
            <span className="block text-[13px] text-gris">
              {t.proximas} {t.proximas === 1 ? 'fecha reservada' : 'fechas reservadas'} · liberó {t.liberaciones_mes} este mes ·{' '}
              <span className={t.faltas ? 'font-semibold text-red-700' : ''}>
                {t.faltas} {t.faltas === 1 ? 'falta' : 'faltas'} sin aviso
              </span>
            </span>
          ) : (
            <span className="block text-[13px] text-gris">
              Dado de baja{t.baja_a ? ` el ${fecha(t.baja_a)}` : ''}
              {t.motivo_baja ? ` (${MOTIVO[t.motivo_baja]})` : ''}
            </span>
          )}
        </span>
        <span className="flex flex-none flex-wrap gap-1">
          <BotonChico activo={vista === 'historial'} onClick={() => setVista(vista === 'historial' ? 'nada' : 'historial')} etiqueta="Historial">
            <History className="size-4" aria-hidden="true" />
          </BotonChico>
          {t.activo ? (
            <>
              <a
                href={`${urlWhatsapp(t.telefono)}?text=${encodeURIComponent(
                  `Hola ${t.cliente.split(' ')[0]}! Si algún ${DIAS[t.dia_semana].toLowerCase()} no podés venir a tu turno fijo de las ${corta(t.desde)}, liberalo desde acá así lo puede usar otro: ${window.location.origin}/${slug}/turno-fijo`,
                )}`}
                target="_blank"
                rel="noreferrer"
                aria-label="Mandarle el link por WhatsApp"
                title="Mandarle el link por WhatsApp"
                className="grid size-9 place-items-center rounded-lg text-gris hover:bg-crema-oscuro"
              >
                <MessageCircle className="size-4" aria-hidden="true" />
              </a>
              <BotonChico activo={vista === 'editar'} onClick={() => setVista(vista === 'editar' ? 'nada' : 'editar')} etiqueta="Editar">
                <Pencil className="size-4" aria-hidden="true" />
              </BotonChico>
              <button
                type="button"
                onClick={() => window.confirm(`¿Dar de baja el turno fijo de ${t.cliente}? Se liberan las fechas que vienen.`) && liberar.mutate(t.id)}
                disabled={liberar.isPending}
                className="rounded-lg px-2.5 py-2 text-sm font-semibold text-gris hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
              >
                Dar de baja
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={reactivar.isPending}
              onClick={() =>
                reactivar.mutate(t.id, {
                  onSuccess: (r) => setAviso(`Reactivado: quedaron reservadas ${r.creadas} fechas${r.omitidas.length ? ` (${r.omitidas.length} ya estaban ocupadas)` : ''}.`),
                })
              }
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-sm font-semibold text-cesped hover:bg-cesped/10 disabled:opacity-50"
            >
              <RotateCcw className="size-4" aria-hidden="true" />
              Reactivar
            </button>
          )}
        </span>
      </div>
      {aviso && <p className="mt-2 text-sm text-cesped">{aviso}</p>}
      {error && (
        <div className="mt-2">
          <Aviso>{mensaje(error)}</Aviso>
        </div>
      )}
      {vista === 'editar' && <Editar slug={slug} t={t} canchas={canchas} onListo={(texto) => (setAviso(texto), setVista('nada'))} />}
      {vista === 'historial' && <Historial slug={slug} id={t.id} />}
    </li>
  )
}

function BotonChico({ activo, onClick, etiqueta, children }: { activo: boolean; onClick: () => void; etiqueta: string; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={etiqueta}
      aria-pressed={activo}
      title={etiqueta}
      className="grid size-9 place-items-center rounded-lg text-gris hover:bg-crema-oscuro aria-pressed:bg-crema-oscuro aria-pressed:text-noche"
    >
      {children}
    </button>
  )
}

function Editar({ slug, t, canchas, onListo }: { slug: string; t: TurnoFijo; canchas: CanchaEnAgenda[]; onListo: (aviso: string) => void }) {
  const cambiar = useCambiarTurnoFijo(slug)
  const [datos, setDatos] = useState({ nombre: t.cliente, telefono: t.telefono, recurso_id: t.recurso_id, dia_semana: t.dia_semana, desde: corta(t.desde) })
  const cambiaHorario = datos.recurso_id !== t.recurso_id || datos.dia_semana !== t.dia_semana || datos.desde !== corta(t.desde)
  function guardar(e: FormEvent) {
    e.preventDefault()
    cambiar.mutate(
      { id: t.id, ...datos },
      {
        onSuccess: (r) =>
          onListo(
            cambiaHorario
              ? `Listo: se liberaron las fechas viejas y quedaron reservadas ${r.creadas} nuevas${r.omitidas.length ? ` (${r.omitidas.length} ya estaban ocupadas)` : ''}.`
              : 'Listo: cambiamos el titular en las fechas que vienen.',
          ),
      },
    )
  }
  return (
    <form onSubmit={guardar} className="mt-3 grid gap-2.5 rounded-xl bg-cal p-3 ring-1 ring-linea">
      <div className="grid gap-2.5 sm:grid-cols-2">
        <label className="grid gap-1 text-[13px] font-semibold">
          Titular
          <input required minLength={2} value={datos.nombre} onChange={(e) => setDatos({ ...datos, nombre: e.target.value })} className={campo} />
        </label>
        <label className="grid gap-1 text-[13px] font-semibold">
          Teléfono
          <input required type="tel" minLength={6} value={datos.telefono} onChange={(e) => setDatos({ ...datos, telefono: e.target.value })} className={campo} />
        </label>
      </div>
      <div className="grid grid-cols-3 gap-2.5">
        <label className="grid gap-1 text-[13px] font-semibold">
          Día
          <select value={datos.dia_semana} onChange={(e) => setDatos({ ...datos, dia_semana: Number(e.target.value) })} className={campo}>
            {DIAS.map((d, i) => (
              <option key={d} value={i}>
                {d}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-[13px] font-semibold">
          Hora
          <select value={datos.desde} onChange={(e) => setDatos({ ...datos, desde: e.target.value })} className={campo}>
            {HORAS.map((h) => (
              <option key={h}>{h}</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-[13px] font-semibold">
          Cancha
          <select value={datos.recurso_id} onChange={(e) => setDatos({ ...datos, recurso_id: e.target.value })} className={campo}>
            {canchas.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </select>
        </label>
      </div>
      {cambiaHorario && <p className="text-[13px] text-gris">Se liberan las fechas que vienen en el horario de ahora y se reservan las del nuevo.</p>}
      {cambiar.error && <Aviso>{mensaje(cambiar.error)}</Aviso>}
      <div>
        <Boton type="submit" cargando={cambiar.isPending}>
          Guardar cambios
        </Boton>
      </div>
    </form>
  )
}

function Historial({ slug, id }: { slug: string; id: string }) {
  const historial = useHistorialTurnoFijo(slug, id)
  // El momento en que se abrió el historial: separa las fechas que vienen de las pasadas.
  const [ahora] = useState(() => new Date().toISOString())
  const texto = (f: NonNullable<typeof historial.data>[number]) => {
    if (f.estado === 'cancelada')
      return f.cancelada_por === 'jugador' ? ['Liberada por el jugador', 'text-gris'] : ['Cancelada', 'text-gris']
    if (f.asistencia === 'no_vino') return ['No vino (falta sin aviso)', 'font-semibold text-red-700']
    if (f.asistencia === 'vino') return ['Vino', 'text-cesped']
    return [new Date(f.inicio).toISOString() > ahora ? 'Reservada' : 'Sin marcar', 'text-gris']
  }
  if (historial.isPending) return <p className="mt-2 text-sm text-gris">Cargando…</p>
  return (
    <ul className="mt-2 grid max-h-64 gap-1 overflow-y-auto rounded-xl bg-cal p-2.5 text-sm ring-1 ring-linea">
      {historial.data?.length === 0 && <li className="text-gris">Todavía no tiene fechas.</li>}
      {historial.data?.map((f) => {
        const [estado, estilo] = texto(f)
        return (
          <li key={f.id} className="flex justify-between gap-3">
            <span className="numeros font-semibold">{fecha(f.inicio)}</span>
            <span className={estilo}>{estado}</span>
          </li>
        )
      })}
    </ul>
  )
}
