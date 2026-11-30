import { CalendarClock, Check, FileText, Lightbulb, Sparkles, TrendingDown, TrendingUp, TriangleAlert, Users } from 'lucide-react'
import { useState } from 'react'

import { mensaje } from '../../api/client'
import { type Analisis, type Informe, type Recomendacion, useAnalisis, useInforme, useInformes, usePedirInforme } from '../../api/panel'
import { Aviso, Boton, Tarjeta } from '../../components/ui/Formulario'
import { plata } from '../../utils/formato'
import { Barra, Numero } from './Resultados'

const DIAS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
const PERIODOS = [
  [7, 'Últimos 7 días'],
  [30, 'Últimos 30 días'],
  [90, 'Últimos 90 días'],
] as const

const iso = (d: Date) => d.toLocaleDateString('sv-SE')
const diasAtras = (n: number) => iso(new Date(Date.now() - n * 86_400_000))
const corta = (f: string) => {
  const [, m, d] = f.split('-')
  return `${Number(d)}/${Number(m)}`
}

/** Pestaña Análisis: el período elegido con su comparación y las recomendaciones. */
export function AnalisisDelComplejo({ slug }: { slug: string }) {
  const [dias, setDias] = useState<number>(30)
  const analisis = useAnalisis(slug, diasAtras(dias - 1), diasAtras(0))
  const a = analisis.data
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap gap-2" role="group" aria-label="Período">
        {PERIODOS.map(([n, texto]) => (
          <button
            key={n}
            type="button"
            aria-pressed={dias === n}
            onClick={() => setDias(n)}
            className="rounded-full bg-cal px-4 py-2 text-sm font-semibold ring-1 ring-linea aria-pressed:bg-noche aria-pressed:text-crema aria-pressed:ring-noche"
          >
            {texto}
          </button>
        ))}
      </div>
      {analisis.error && <Aviso>{mensaje(analisis.error)}</Aviso>}
      {!a && !analisis.error && <p className="text-gris">Analizando tus números…</p>}
      {a && <VistaDelAnalisis a={a} />}
    </div>
  )
}

function VistaDelAnalisis({ a, sinRecomendaciones }: { a: Analisis; sinRecomendaciones?: boolean }) {
  const contra = 'el período anterior'
  const maximo = Math.max(1, ...a.diario.map((d) => Number(d.facturacion)))
  return (
    <>
      {!sinRecomendaciones && <Recomendaciones lista={a.recomendaciones} />}
      <ul className="grid grid-cols-2 gap-3 lg:grid-cols-3">
        <Numero titulo="Reservas" valor={a.actual.reservas} antes={a.anterior.reservas} contra={contra} />
        <Numero titulo="Facturación" valor={a.actual.facturacion} antes={a.anterior.facturacion} plataje contra={contra} />
        <Numero titulo="Ocupación" valor={a.actual.ocupacion} antes={a.anterior.ocupacion} sufijo="%" contra={contra} />
        <Numero titulo="Cancelaciones" valor={a.actual.cancelaciones} antes={a.anterior.cancelaciones} alReves contra={contra} />
        <Numero titulo="Faltas sin aviso" valor={a.actual.faltas} antes={a.anterior.faltas} alReves contra={contra} />
        <Numero
          titulo="Turnos fijos"
          valor={a.actual.de_turnos_fijos}
          antes={a.anterior.de_turnos_fijos}
          contra={contra}
          nota={`${a.turnos_fijos_activos} ${a.turnos_fijos_activos === 1 ? 'activo' : 'activos'} · ${a.clientes.que_repiten} de ${a.clientes.distintos} jugadores repitieron`}
        />
      </ul>

      <Tarjeta titulo="Facturación día a día">
        <div className="mt-2 flex h-40 items-end gap-[3px] overflow-x-auto" role="img" aria-label="Facturación de cada día del período">
          {a.diario.map((d) => (
            <div key={d.fecha} className="group relative flex h-full min-w-[6px] flex-1 flex-col justify-end">
              <div
                className="rounded-t-[3px] bg-cesped transition group-hover:brightness-125"
                style={{ height: `${Math.max(Number(d.facturacion) ? 3 : 0, (100 * Number(d.facturacion)) / maximo)}%` }}
                title={`${corta(d.fecha)}: ${plata(d.facturacion)} (${d.reservas} reservas)`}
              />
            </div>
          ))}
        </div>
        <div className="mt-1 flex justify-between text-xs text-gris">
          <span>{corta(a.desde)}</span>
          <span>{corta(a.hasta)}</span>
        </div>
      </Tarjeta>

      <div className="grid gap-4 lg:grid-cols-2">
        <Tarjeta titulo="Ocupación por cancha">
          <ul className="mt-2 grid gap-2">
            {a.por_cancha.map((c) => (
              <Barra key={c.cancha} etiqueta={c.cancha} porcentaje={c.ocupacion} texto={`${c.ocupacion}%`} />
            ))}
          </ul>
        </Tarjeta>
        <MapaDeCalor a={a} />
      </div>
    </>
  )
}

/** Días x horarios: qué tan llena está cada franja. */
function MapaDeCalor({ a }: { a: Analisis }) {
  // Lo de después de medianoche (hasta las 6) va al final: es la continuación de la noche.
  const orden = (h: string) => (h < '06:00' ? `2${h}` : `1${h}`)
  const horas = [...new Set(a.franjas.map((f) => f.hora))].sort((x, y) => orden(x).localeCompare(orden(y)))
  const celda = new Map(a.franjas.map((f) => [`${f.dia}-${f.hora}`, f]))
  return (
    <Tarjeta titulo="Ocupación por franja" descripcion="Más oscuro, más lleno. Tocá una franja para ver el número.">
      <div className="mt-2 overflow-x-auto">
        <table className="w-full border-separate border-spacing-[3px] text-xs">
          <thead>
            <tr>
              <th className="sr-only">Hora</th>
              {DIAS.map((d) => (
                <th key={d} className="font-semibold text-gris">
                  {d}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {horas.map((h) => (
              <tr key={h}>
                <th className="numeros pr-1 text-right font-semibold whitespace-nowrap">{h}</th>
                {DIAS.map((d, i) => {
                  const f = celda.get(`${i}-${h}`)
                  return (
                    <td
                      key={d}
                      title={f ? `${d} ${h}: ${f.ocupacion}% (${f.reservas} de ${f.ofrecidos})` : `${d} ${h}: sin turnos`}
                      className="h-6 min-w-8 rounded-[4px] text-center font-semibold"
                      style={
                        f
                          ? { background: `color-mix(in oklab, var(--color-cesped) ${Math.max(8, f.ocupacion)}%, var(--color-crema-oscuro))`, color: f.ocupacion > 55 ? '#fff' : undefined }
                          : { background: 'transparent' }
                      }
                    >
                      {f ? f.ocupacion : ''}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Tarjeta>
  )
}

const ICONO: Record<string, typeof Lightbulb> = {
  precio_baja: TrendingDown,
  precio_suba: TrendingUp,
  cancha_floja: TriangleAlert,
  turno_fijo: CalendarClock,
  faltas: Users,
}

function Recomendaciones({ lista }: { lista: (Recomendacion | { titulo: string; texto: string; tipo?: string })[] }) {
  return (
    <section className="grid gap-3">
      <div>
        <h2 className="flex items-center gap-2 text-lg font-bold">
          <Lightbulb className="size-5 text-cesped" aria-hidden="true" />
          Recomendaciones
        </h2>
        <p className="text-sm text-gris">Salen de tus reservas reales. Son propuestas: no se cambia nada solo, vos decidís.</p>
      </div>
      {lista.length === 0 ? (
        <p className="rounded-2xl bg-cal p-4 text-sm text-gris ring-1 ring-linea">Por ahora no hay nada para recomendarte en este período.</p>
      ) : (
        <ul className="grid gap-3 lg:grid-cols-2">
          {lista.map((r, i) => {
            const Icono = ICONO[r.tipo ?? ''] ?? Lightbulb
            return (
              <li key={i} className="grid grid-cols-[auto_1fr] gap-3 rounded-2xl bg-cal p-4 ring-1 ring-linea">
                <span className="grid size-9 place-items-center rounded-full bg-cesped/12 text-cesped">
                  <Icono className="size-[18px]" aria-hidden="true" />
                </span>
                <div>
                  <b className="block">{r.titulo}</b>
                  <p className="mt-0.5 text-[15px] text-gris">{r.texto}</p>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}

const TIPO = { semanal: 'Semanal', mensual: 'Mensual', a_pedido: 'A pedido' }

/** Pestaña Informes: los semanales y mensuales que se arman solos, y uno a pedido. */
export function InformesDelComplejo({ slug, abierto, onAbrir }: { slug: string; abierto: string | null; onAbrir: (id: string | null) => void }) {
  const informes = useInformes(slug)
  const pedir = usePedirInforme(slug)
  if (abierto) return <InformeCompleto slug={slug} id={abierto} onVolver={() => onAbrir(null)} />
  return (
    <div className="grid gap-5">
      <Tarjeta
        titulo="Informes de tu complejo"
        descripcion="Cada lunes te llega el de la semana y cada 1° el del mes, también por email. Si querés uno ahora, armalo con tus últimos días."
      >
        <div className="mt-3 flex flex-wrap gap-2">
          {[7, 30].map((n) => (
            <Boton
              key={n}
              variante={n === 7 ? 'principal' : 'secundario'}
              cargando={pedir.isPending && pedir.variables?.desde === diasAtras(n - 1)}
              onClick={() => pedir.mutate({ desde: diasAtras(n - 1), hasta: diasAtras(0) }, { onSuccess: (i) => onAbrir(i.id) })}
            >
              <Sparkles className="size-4" aria-hidden="true" />
              Informe de los últimos {n} días
            </Boton>
          ))}
        </div>
        {pedir.error && (
          <div className="mt-3">
            <Aviso>{mensaje(pedir.error)}</Aviso>
          </div>
        )}
      </Tarjeta>
      {informes.error && <Aviso>{mensaje(informes.error)}</Aviso>}
      {informes.data?.length === 0 && <p className="text-gris">Todavía no hay informes. El primero semanal llega el lunes.</p>}
      <ul className="grid gap-3">
        {informes.data?.map((i) => (
          <li key={i.id}>
            <button
              type="button"
              onClick={() => onAbrir(i.id)}
              className="grid w-full grid-cols-[auto_1fr] gap-3 rounded-2xl bg-cal p-4 text-left ring-1 ring-linea transition hover:ring-cesped"
            >
              <FileText className="mt-0.5 size-5 text-cesped" aria-hidden="true" />
              <span>
                <b className="block">
                  {TIPO[i.tipo]} · {corta(i.desde)} al {corta(i.hasta)}
                </b>
                <span className="mt-0.5 line-clamp-2 text-[15px] text-gris">{i.resumen}</span>
                {i.recomendaciones > 0 && (
                  <span className="mt-1 block text-[13px] font-semibold text-cesped">
                    {i.recomendaciones} {i.recomendaciones === 1 ? 'recomendación' : 'recomendaciones'}
                  </span>
                )}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

function InformeCompleto({ slug, id, onVolver }: { slug: string; id: string; onVolver: () => void }) {
  const informe = useInforme(slug, id)
  const i: Informe | undefined = informe.data
  return (
    <div className="grid gap-5">
      <button type="button" onClick={onVolver} className="justify-self-start text-sm font-semibold text-cesped underline-offset-2 hover:underline">
        ← Todos los informes
      </button>
      {informe.error && <Aviso>{mensaje(informe.error)}</Aviso>}
      {!i && !informe.error && <p className="text-gris">Cargando…</p>}
      {i && (
        <>
          <div className="bloque-oscuro grid gap-2 rounded-2xl bg-bloque p-5 text-cal sm:p-6">
            <span className="text-sm font-semibold tracking-[.08em] text-cesped-claro uppercase">
              Informe {TIPO[i.tipo].toLowerCase()} · {corta(i.desde)} al {corta(i.hasta)}
            </span>
            <p className="text-[17px] leading-relaxed">{i.contenido.resumen}</p>
            <span className="text-xs text-cal/60">{i.con_ia ? 'Redactado con IA a partir de tus números reales.' : 'Armado con tus números reales.'}</span>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Lista titulo="Lo que anduvo bien" items={i.contenido.positivos} icono={<Check className="size-4 text-cesped" aria-hidden="true" />} />
            <Lista titulo="Problemas y oportunidades" items={i.contenido.oportunidades} icono={<TriangleAlert className="size-4 text-amber-600" aria-hidden="true" />} />
          </div>
          <Recomendaciones lista={i.datos.recomendaciones.length ? i.datos.recomendaciones : i.contenido.recomendaciones} />
          <VistaDelAnalisis a={i.datos} sinRecomendaciones />
        </>
      )}
    </div>
  )
}

function Lista({ titulo, items, icono }: { titulo: string; items: string[]; icono: React.ReactNode }) {
  return (
    <Tarjeta titulo={titulo}>
      {items.length ? (
        <ul className="mt-2 grid gap-2">
          {items.map((t) => (
            <li key={t} className="grid grid-cols-[auto_1fr] gap-2 text-[15px]">
              <span className="mt-1">{icono}</span>
              {t}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-sm text-gris">Nada para destacar.</p>
      )}
    </Tarjeta>
  )
}
