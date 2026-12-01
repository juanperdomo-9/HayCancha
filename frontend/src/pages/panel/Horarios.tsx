import { Plus, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { type CanchaPanel, type Franja, useCanchas, useDeportes, useGuardarHorarios, useHistorialDePrecios, useHorarios, useReservasDesde } from '../../api/panel'
import { Aviso, Boton, Tarjeta } from '../../components/ui/Formulario'
import { plata } from '../../utils/formato'
import { EncabezadoSeccion } from './EncabezadoSeccion'

const DIAS = ['L', 'M', 'M', 'J', 'V', 'S', 'D']
const DIAS_LARGOS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
const DURACIONES = [30, 45, 60, 90, 120]

type FranjaEditable = Franja & { clave: number }

function minutos(hora: string): number {
  const [h, m] = hora.split(':').map(Number)
  return h * 60 + m
}

/** Cuántos turnos entran en la franja (si hasta <= desde, termina al día siguiente). */
function turnosEnFranja(f: Pick<Franja, 'desde' | 'hasta' | 'duracion_turno_min'>): number {
  const largo = (minutos(f.hasta) - minutos(f.desde) + 1440) % 1440
  return f.duracion_turno_min > 0 ? Math.floor(largo / f.duracion_turno_min) : 0
}

let siguienteClave = 1
const conClave = (f: Franja): FranjaEditable => ({ ...f, desde: f.desde.slice(0, 5), hasta: f.hasta.slice(0, 5), clave: siguienteClave++ })

export default function Horarios() {
  const { slug = '' } = useParams()
  const canchas = useCanchas(slug)
  const deportes = useDeportes(slug)
  const activas = useMemo(() => canchas.data?.filter((c) => c.activo) ?? [], [canchas.data])

  const deportesConCanchas = useMemo(() => {
    const vistos = new Map<string, string>()
    activas.forEach((c) => vistos.set(c.deporte, c.deporte_nombre))
    return [...vistos.entries()]
  }, [activas])

  const [deporte, setDeporte] = useState<string | null>(null)
  const deporteActual = deporte ?? deportesConCanchas[0]?.[0]

  if (canchas.isPending) return <p className="text-gris">Cargando…</p>
  if (canchas.error) return <Aviso>{mensaje(canchas.error)}</Aviso>
  if (!activas.length) {
    return (
      <div className="grid gap-5">
        <EncabezadoSeccion titulo="Horarios y precios" bajada="Primero cargá tus canchas." />
        <Link to={`/panel/${slug}/canchas`} className="font-semibold text-complejo-texto underline underline-offset-3">
          Ir a canchas →
        </Link>
      </div>
    )
  }

  const canchasDelDeporte = activas.filter((c) => c.deporte === deporteActual)
  const sugerida = deportes.data?.find((d) => d.codigo === deporteActual)?.duracion_sugerida_min ?? 60

  return (
    <div className="grid gap-6">
      <EncabezadoSeccion
        titulo="Horarios y precios"
        bajada="Cargá las franjas en que se alquila cada cancha. Si una franja termina después de medianoche (18 a 02), poné la hora de cierre y listo."
      />
      {deportesConCanchas.length > 1 && (
        <div className="flex flex-wrap gap-2" aria-label="Deporte">
          {deportesConCanchas.map(([codigo, nombre]) => (
            <button
              key={codigo}
              type="button"
              aria-pressed={codigo === deporteActual}
              onClick={() => setDeporte(codigo)}
              className="rounded-full border-[1.5px] border-linea bg-superficie px-4 py-2 text-sm font-semibold aria-pressed:border-noche aria-pressed:bg-noche aria-pressed:text-crema"
            >
              {nombre}
            </button>
          ))}
        </div>
      )}
      {deporteActual && (
        <EditorDeHorarios key={deporteActual} slug={slug} canchas={canchasDelDeporte} duracionSugerida={sugerida} />
      )}
    </div>
  )
}

function EditorDeHorarios({ slug, canchas, duracionSugerida }: { slug: string; canchas: CanchaPanel[]; duracionSugerida: number }) {
  // Arranca con los horarios de la primera cancha (si ya tiene).
  const existentes = useHorarios(slug, canchas[0]?.id)
  if (existentes.error) return <Aviso>{mensaje(existentes.error)}</Aviso>
  if (!existentes.data) return <p className="text-gris">Cargando…</p>
  const iniciales = existentes.data.length
    ? existentes.data
    : [{ dias: [0, 1, 2, 3, 4, 5, 6], desde: '09:00', hasta: '00:00', duracion_turno_min: duracionSugerida, precio: '' }]
  return <FormularioHorarios slug={slug} canchas={canchas} duracionSugerida={duracionSugerida} iniciales={iniciales} />
}

function FormularioHorarios({
  slug,
  canchas,
  duracionSugerida,
  iniciales,
}: {
  slug: string
  canchas: CanchaPanel[]
  duracionSugerida: number
  iniciales: Franja[]
}) {
  const [elegidas, setElegidas] = useState<string[]>(canchas.map((c) => c.id))
  const guardar = useGuardarHorarios(slug)
  const [franjas, setFranjas] = useState<FranjaEditable[]>(() => iniciales.map(conClave))
  const [ok, setOk] = useState<string | null>(null)
  // Desde qué fecha rigen los horarios y precios nuevos (hoy, o una fecha que viene).
  const [hoy] = useState(() => new Date().toLocaleDateString('sv-SE'))
  const [desde, setDesde] = useState(hoy)
  const afectadas = useReservasDesde(slug, elegidas, desde)

  function cambiar(clave: number, cambios: Partial<Franja>) {
    setOk(null)
    setFranjas((actuales) => actuales.map((f) => (f.clave === clave ? { ...f, ...cambios } : f)))
  }

  function alternarDia(franja: FranjaEditable, dia: number) {
    const dias = franja.dias.includes(dia) ? franja.dias.filter((d) => d !== dia) : [...franja.dias, dia].sort()
    cambiar(franja.clave, { dias })
  }

  function enviar() {
    setOk(null)
    guardar.mutate(
      {
        canchas: elegidas,
        franjas: franjas.map(({ clave: _clave, ...f }) => ({ ...f, precio: f.precio || '0', precio_efectivo: f.precio_efectivo || null })),
        vigente_desde: desde,
      },
      {
        onSuccess: (r) =>
          setOk(
            `Listo: ${r.franjas} ${r.franjas === 1 ? 'franja guardada' : 'franjas guardadas'} en ${r.canchas} ${r.canchas === 1 ? 'cancha' : 'canchas'}` +
              (desde !== hoy ? `, desde el ${fechaCorta(desde)}` : '') +
              '.' +
              (r.reservas_actualizadas
                ? ` Se actualizó el precio de ${r.reservas_actualizadas} ${r.reservas_actualizadas === 1 ? 'reserva' : 'reservas'} ya hechas (la seña no cambia).`
                : ''),
          ),
      },
    )
  }

  return (
    <>
      <Tarjeta titulo="¿A qué canchas se aplican?" descripcion="Se reemplazan los horarios de las canchas que marques.">
        <div className="flex flex-wrap gap-2">
          {canchas.map((c) => {
            const marcada = elegidas.includes(c.id)
            return (
              <label key={c.id} className="flex cursor-pointer items-center gap-2 rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
                <input
                  type="checkbox"
                  checked={marcada}
                  onChange={() => {
                    setOk(null)
                    setElegidas(marcada ? elegidas.filter((id) => id !== c.id) : [...elegidas, c.id])
                  }}
                  className="size-4 accent-[var(--complejo)]"
                />
                <span className="font-semibold">{c.nombre}</span>
                {c.caracteristicas && <span className="text-sm text-gris">{c.caracteristicas}</span>}
              </label>
            )
          })}
        </div>
      </Tarjeta>

      <Tarjeta titulo="Franjas" descripcion="Una fila por cada horario con su precio. Por ejemplo: de 9 a 18 a un precio y de 18 a 24 a otro.">
          <div className="grid gap-3">
            {franjas.map((franja) => {
              const turnos = turnosEnFranja(franja)
              return (
                <div key={franja.clave} className="grid gap-3 rounded-xl bg-superficie p-3.5 ring-1 ring-linea lg:grid-cols-[auto_1fr_auto] lg:items-center">
                  <fieldset className="flex gap-1">
                    <legend className="sr-only">Días</legend>
                    {DIAS.map((letra, dia) => (
                      <button
                        key={dia}
                        type="button"
                        aria-pressed={franja.dias.includes(dia)}
                        aria-label={DIAS_LARGOS[dia]}
                        onClick={() => alternarDia(franja, dia)}
                        className="size-9 rounded-lg bg-crema-oscuro/60 text-sm font-bold text-gris aria-pressed:bg-complejo aria-pressed:text-complejo-sobre"
                      >
                        {letra}
                      </button>
                    ))}
                  </fieldset>
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <label className="flex items-center gap-1.5">
                      de
                      <input
                        type="time"
                        value={franja.desde}
                        onChange={(e) => cambiar(franja.clave, { desde: e.target.value })}
                        className="rounded-lg border-[1.5px] border-linea px-2 py-1.5 text-[15px] tabular-nums"
                      />
                    </label>
                    <label className="flex items-center gap-1.5">
                      a
                      <input
                        type="time"
                        value={franja.hasta}
                        onChange={(e) => cambiar(franja.clave, { hasta: e.target.value })}
                        className="rounded-lg border-[1.5px] border-linea px-2 py-1.5 text-[15px] tabular-nums"
                      />
                    </label>
                    <label className="flex items-center gap-1.5">
                      turnos de
                      <select
                        value={franja.duracion_turno_min}
                        onChange={(e) => cambiar(franja.clave, { duracion_turno_min: Number(e.target.value) })}
                        className="rounded-lg border-[1.5px] border-linea bg-superficie px-2 py-1.5 text-[15px]"
                      >
                        {[...new Set([...DURACIONES, franja.duracion_turno_min])].sort((a, b) => a - b).map((d) => (
                          <option key={d} value={d}>
                            {d} min
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="flex items-center gap-1.5">
                      a
                      <span className="flex items-center rounded-lg border-[1.5px] border-linea bg-superficie">
                        <span className="pl-2 text-gris">$</span>
                        <input
                          type="number"
                          min={0}
                          step={500}
                          inputMode="numeric"
                          placeholder="85000"
                          value={franja.precio === '' ? '' : Number(franja.precio)}
                          onChange={(e) => cambiar(franja.clave, { precio: e.target.value })}
                          className="w-28 rounded-lg px-1.5 py-1.5 text-[15px] tabular-nums outline-none"
                          aria-label="Precio del turno"
                        />
                      </span>
                    </label>
                    <label className="flex items-center gap-1.5" title="Opcional: si el saldo se paga en efectivo. La seña sale siempre del precio normal.">
                      en efectivo
                      <span className="flex items-center rounded-lg border-[1.5px] border-linea bg-superficie">
                        <span className="pl-2 text-gris">$</span>
                        <input
                          type="number"
                          min={0}
                          step={500}
                          inputMode="numeric"
                          placeholder="opcional"
                          value={franja.precio_efectivo ? Number(franja.precio_efectivo) : ''}
                          onChange={(e) => cambiar(franja.clave, { precio_efectivo: e.target.value })}
                          className="w-28 rounded-lg px-1.5 py-1.5 text-[15px] tabular-nums outline-none"
                          aria-label="Precio si paga el saldo en efectivo (opcional)"
                        />
                      </span>
                    </label>
                  </div>
                  <div className="flex items-center justify-between gap-3 lg:justify-end">
                    <span className="text-[13px] text-gris">
                      {turnos} {turnos === 1 ? 'turno' : 'turnos'}
                      {franja.precio ? ` de ${plata(franja.precio)}` : ''}
                      {franja.precio_efectivo ? ` (${plata(franja.precio_efectivo)} en efectivo)` : ''}
                    </span>
                    <button
                      type="button"
                      onClick={() => setFranjas(franjas.filter((f) => f.clave !== franja.clave))}
                      className="grid size-9 place-items-center rounded-lg text-gris hover:bg-red-50 hover:text-red-700"
                      aria-label="Quitar franja"
                    >
                      <Trash2 className="size-4" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              )
            })}
            <Boton
              variante="suave"
              className="justify-self-start"
              onClick={() => {
                const ultima = franjas.at(-1)
                setFranjas([
                  ...franjas,
                  conClave({
                    dias: ultima?.dias ?? [0, 1, 2, 3, 4, 5, 6],
                    desde: ultima?.hasta ?? '18:00',
                    hasta: '00:00',
                    duracion_turno_min: ultima?.duracion_turno_min ?? duracionSugerida,
                    precio: '',
                  }),
                ])
              }}
            >
              <Plus className="size-4" aria-hidden="true" />
              Agregar franja
            </Boton>
          </div>
      </Tarjeta>

      <Tarjeta
        titulo="¿Desde qué fecha?"
        descripcion="Por ejemplo, para avisar un aumento con tiempo. Las reservas ya hechas desde esa fecha toman el precio nuevo; la seña que pagaron no cambia y el saldo se recalcula."
      >
        <div className="mt-2 flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-[13px] font-semibold">
            Rige desde
            <input
              type="date"
              min={hoy}
              value={desde}
              onChange={(e) => setDesde(e.target.value || hoy)}
              className="rounded-[10px] border-[1.5px] border-linea bg-superficie px-3 py-2 text-[15px]"
            />
          </label>
          {desde !== hoy && (
            <button type="button" onClick={() => setDesde(hoy)} className="pb-2 text-sm font-semibold text-cesped underline-offset-2 hover:underline">
              Desde hoy
            </button>
          )}
        </div>
        {(afectadas.data?.reservas ?? 0) > 0 && (
          <p className="mt-3 text-sm text-gris">
            Hay {afectadas.data?.reservas} {afectadas.data?.reservas === 1 ? 'reserva ya hecha' : 'reservas ya hechas'} desde esa fecha en estas canchas: las que caigan en
            un horario con otro precio se actualizan.
          </p>
        )}
      </Tarjeta>

      <HistorialDePrecios slug={slug} cancha={canchas.find((c) => elegidas.includes(c.id))} />

      <div className="grid gap-3">
        {guardar.error && <Aviso>{mensaje(guardar.error)}</Aviso>}
        {ok && <Aviso tipo="ok">{ok}</Aviso>}
        <Boton onClick={enviar} cargando={guardar.isPending} disabled={!elegidas.length} className="justify-self-start px-6 py-3 text-base">
          Guardar horarios en {elegidas.length} {elegidas.length === 1 ? 'cancha' : 'canchas'}
        </Boton>
      </div>
    </>
  )
}

function fechaCorta(iso: string | null): string {
  if (!iso) return ''
  const [a, m, d] = iso.split('-')
  return `${Number(d)}/${Number(m)}/${a}`
}

const DIAS_CORTOS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']

/** Las versiones de precios de una cancha: la programada, la de hoy y las anteriores. */
function HistorialDePrecios({ slug, cancha }: { slug: string; cancha: CanchaPanel | undefined }) {
  const historial = useHistorialDePrecios(slug, cancha?.id)
  const versiones = historial.data ?? []
  if (!cancha || versiones.length <= 1) return null
  const titulo = { programado: 'Programado', vigente: 'Rige hoy', anterior: 'Anterior' }
  return (
    <Tarjeta titulo={`Historial de precios · ${cancha.nombre}`}>
      <ul className="mt-2 grid gap-2">
        {versiones.map((v) => {
          const precios = [...new Set(v.franjas.map((f) => Number(f.precio)))].sort((a, b) => a - b)
          const dias = [...new Set(v.franjas.map((f) => f.dia))].sort()
          return (
            <li key={`${v.desde}-${v.hasta}`} className="flex flex-wrap items-baseline justify-between gap-2 rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea">
              <span>
                <b className={v.estado === 'programado' ? 'text-cesped' : ''}>{titulo[v.estado]}</b>
                <span className="text-sm text-gris">
                  {' '}
                  · {v.desde ? `desde el ${fechaCorta(v.desde)}` : 'desde el principio'}
                  {v.hasta ? ` hasta el ${fechaCorta(v.hasta)}` : ''}
                </span>
              </span>
              <span className="text-sm">
                {precios.map((p) => plata(p)).join(' / ')}
                <span className="text-gris"> · {dias.map((d) => DIAS_CORTOS[d]).join(', ')}</span>
              </span>
            </li>
          )
        })}
      </ul>
    </Tarjeta>
  )
}
