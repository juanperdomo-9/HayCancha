import { CalendarPlus } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { type ConfiguracionDelDia, type DiaDelCalendario, useAdicionales, useConfigurarDia, useFeriados, useQuitarDia } from '../../api/panel'
import { Aviso, Boton, Campo, Tarjeta } from '../../components/ui/Formulario'
import { plata } from '../../utils/formato'
import { EncabezadoSeccion } from './EncabezadoSeccion'

const HORAS = Array.from({ length: 48 }, (_, i) => `${String(Math.floor(i / 2)).padStart(2, '0')}:${i % 2 ? '30' : '00'}`)
const TIPO = { inamovible: 'Feriado', trasladable: 'Feriado trasladable', no_laborable: 'No laborable' }
const select = 'rounded-[10px] border-[1.5px] border-linea bg-superficie px-2.5 py-2 text-[15px]'

function fechaLinda(iso: string): string {
  const [a, m, d] = iso.split('-').map(Number)
  const texto = new Date(a, m - 1, d).toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long' })
  return texto.charAt(0).toUpperCase() + texto.slice(1)
}

function resumen(d: DiaDelCalendario): string {
  if (!d.configurado) return 'Día normal'
  if (d.cerrado) return 'Cerrado'
  const partes = []
  if (d.desde && d.hasta) partes.push(`De ${d.desde.slice(0, 5)} a ${d.hasta.slice(0, 5)}`)
  if (d.precio_modo === 'fijo' && d.precio_valor) partes.push(`precio ${plata(d.precio_valor)}`)
  if (d.precio_modo === 'porcentaje' && d.precio_valor) partes.push(`precio ${Number(d.precio_valor) > 0 ? '+' : ''}${Number(d.precio_valor)}%`)
  if (d.adicionales_off.length) partes.push('sin algunos adicionales')
  if (!d.cumpleanos) partes.push('sin cumpleaños')
  return partes.join(' · ') || 'Día normal'
}

/** Feriados y días especiales: cada fecha puede cerrar o tener otro horario, otro precio,
 * y apagar adicionales o cumpleaños. Gana sobre el horario de siempre. */
export default function Feriados() {
  const { slug = '' } = useParams()
  const [hoy] = useState(() => new Date())
  const [anio, setAnio] = useState(hoy.getFullYear())
  const feriados = useFeriados(slug, anio)
  const [abierto, setAbierto] = useState<string | null>(null)
  const [nuevo, setNuevo] = useState<{ fecha: string; nombre: string } | null>(null)
  const hoyIso = hoy.toLocaleDateString('sv-SE')
  const dias = (feriados.data ?? []).filter((d) => d.fecha >= hoyIso || anio > hoy.getFullYear())

  return (
    <div className="grid gap-6">
      <EncabezadoSeccion
        titulo="Feriados"
        bajada="Elegí qué hacer cada feriado: cerrar, abrir con otro horario o con otro precio, y si alquilás parrilla o tomás cumpleaños. Las reservas que ya están hechas no se tocan."
      />
      <div className="flex flex-wrap items-center gap-2">
        {[hoy.getFullYear(), hoy.getFullYear() + 1].map((a) => (
          <button
            key={a}
            type="button"
            aria-pressed={anio === a}
            onClick={() => setAnio(a)}
            className="rounded-full bg-cal px-4 py-2 text-sm font-semibold ring-1 ring-linea aria-pressed:bg-noche aria-pressed:text-crema aria-pressed:ring-noche"
          >
            {a}
          </button>
        ))}
        <Boton variante="secundario" className="ml-auto" onClick={() => setNuevo({ fecha: '', nombre: '' })}>
          <CalendarPlus className="size-4" aria-hidden="true" />
          Agregar un día especial
        </Boton>
      </div>

      {nuevo && (
        <Tarjeta titulo="Día especial propio" descripcion="Un día que no es feriado nacional pero querés manejar distinto: un torneo, el aniversario, el día del pueblo.">
          <form
            className="mt-3 grid gap-3 sm:grid-cols-[auto_1fr_auto] sm:items-end"
            onSubmit={(e: FormEvent) => {
              e.preventDefault()
              setAbierto(nuevo.fecha)
              setAnio(Number(nuevo.fecha.slice(0, 4)))
            }}
          >
            <Campo etiqueta="Fecha" type="date" required min={hoyIso} value={nuevo.fecha} onChange={(e) => setNuevo({ ...nuevo, fecha: e.target.value })} />
            <Campo etiqueta="Nombre" required minLength={2} maxLength={80} placeholder="Torneo de verano" value={nuevo.nombre} onChange={(e) => setNuevo({ ...nuevo, nombre: e.target.value })} />
            <Boton type="submit">Seguir</Boton>
          </form>
          {abierto === nuevo.fecha && nuevo.fecha && !dias.some((d) => d.fecha === nuevo.fecha) && (
            <FormularioDelDia
              slug={slug}
              dia={{ ...VACIO, fecha: nuevo.fecha, nombre: nuevo.nombre, origen: 'propio', tipo: null, configurado: false, reservas: 0, nombreInicial: nuevo.nombre }}
              onListo={() => (setNuevo(null), setAbierto(null))}
            />
          )}
        </Tarjeta>
      )}

      {feriados.error && <Aviso>{mensaje(feriados.error)}</Aviso>}
      {feriados.isPending && <p className="text-gris">Cargando…</p>}
      <ul className="grid gap-2">
        {dias.map((d) => (
          <li key={d.fecha} className="rounded-2xl bg-cal p-4 ring-1 ring-linea">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <span className="min-w-0">
                <b className="block">{fechaLinda(d.fecha)}</b>
                <span className="block text-sm text-gris">
                  {d.nombre} · {d.origen === 'propio' ? 'Día propio' : TIPO[d.tipo ?? 'inamovible']}
                </span>
                <span className={`mt-1 block text-sm font-semibold ${d.configurado ? 'text-cesped' : 'text-gris'}`}>{resumen(d)}</span>
                {d.reservas > 0 && (
                  <span className="block text-[13px] text-gris">
                    Ya hay {d.reservas} {d.reservas === 1 ? 'reserva' : 'reservas'} ese día: no se tocan.
                  </span>
                )}
              </span>
              <Boton variante={abierto === d.fecha ? 'suave' : 'secundario'} onClick={() => setAbierto(abierto === d.fecha ? null : d.fecha)}>
                {abierto === d.fecha ? 'Cerrar' : 'Configurar'}
              </Boton>
            </div>
            {abierto === d.fecha && <FormularioDelDia slug={slug} dia={{ ...d, nombreInicial: d.nombre }} onListo={() => setAbierto(null)} />}
          </li>
        ))}
      </ul>
    </div>
  )
}

const VACIO: ConfiguracionDelDia = {
  nombre: '',
  cerrado: false,
  desde: null,
  hasta: null,
  precio_modo: 'normal',
  precio_valor: null,
  adicionales_off: [],
  cumpleanos: true,
  nota: null,
}

function FormularioDelDia({ slug, dia, onListo }: { slug: string; dia: DiaDelCalendario & { nombreInicial: string }; onListo: () => void }) {
  const configurar = useConfigurarDia(slug)
  const quitar = useQuitarDia(slug)
  const adicionales = useAdicionales(slug)
  const [datos, setDatos] = useState<ConfiguracionDelDia>({
    nombre: dia.nombreInicial,
    cerrado: dia.cerrado,
    desde: dia.desde?.slice(0, 5) ?? null,
    hasta: dia.hasta?.slice(0, 5) ?? null,
    precio_modo: dia.precio_modo,
    precio_valor: dia.precio_valor ? String(Number(dia.precio_valor)) : null,
    adicionales_off: dia.adicionales_off,
    cumpleanos: dia.cumpleanos,
    nota: dia.nota,
  })
  const horario = datos.desde !== null
  function guardar(e: FormEvent) {
    e.preventDefault()
    configurar.mutate({ fecha: dia.fecha, ...datos, nota: datos.nota?.trim() || null }, { onSuccess: onListo })
  }
  return (
    <form onSubmit={guardar} className="mt-3 grid gap-4 rounded-xl bg-crema p-4 ring-1 ring-linea">
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 text-[13px] font-semibold">Ese día</legend>
        <div className="flex flex-wrap gap-2">
          {(
            [
              [false, 'Abro'],
              [true, 'Cierro'],
            ] as const
          ).map(([valor, texto]) => (
            <label key={texto} className="flex cursor-pointer items-center gap-2 rounded-xl bg-superficie px-3.5 py-2 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
              <input type="radio" name={`cerrado-${dia.fecha}`} checked={datos.cerrado === valor} onChange={() => setDatos({ ...datos, cerrado: valor })} className="accent-[var(--complejo)]" />
              {texto}
            </label>
          ))}
        </div>
      </fieldset>

      {!datos.cerrado && (
        <>
          <div className="grid gap-2">
            <label className="flex items-center gap-2 text-[15px]">
              <input
                type="checkbox"
                checked={horario}
                onChange={(e) => setDatos({ ...datos, desde: e.target.checked ? '10:00' : null, hasta: e.target.checked ? '20:00' : null })}
                className="size-4 accent-[var(--complejo)]"
              />
              Con otro horario
            </label>
            {horario && (
              <div className="flex flex-wrap items-center gap-2 text-[15px]">
                de
                <select aria-label="Abre" value={datos.desde ?? ''} onChange={(e) => setDatos({ ...datos, desde: e.target.value })} className={select}>
                  {HORAS.map((h) => (
                    <option key={h}>{h}</option>
                  ))}
                </select>
                a
                <select aria-label="Cierra" value={datos.hasta ?? ''} onChange={(e) => setDatos({ ...datos, hasta: e.target.value })} className={select}>
                  {HORAS.map((h) => (
                    <option key={h}>{h}</option>
                  ))}
                </select>
              </div>
            )}
          </div>

          <fieldset className="grid gap-2">
            <legend className="mb-1.5 text-[13px] font-semibold">Precio</legend>
            <div className="flex flex-wrap gap-2">
              {(
                [
                  ['normal', 'El de siempre'],
                  ['porcentaje', 'Con un porcentaje'],
                  ['fijo', 'Un precio fijo'],
                ] as const
              ).map(([valor, texto]) => (
                <label key={valor} className="flex cursor-pointer items-center gap-2 rounded-xl bg-superficie px-3.5 py-2 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
                  <input
                    type="radio"
                    name={`precio-${dia.fecha}`}
                    checked={datos.precio_modo === valor}
                    onChange={() => setDatos({ ...datos, precio_modo: valor, precio_valor: valor === 'normal' ? null : datos.precio_valor })}
                    className="accent-[var(--complejo)]"
                  />
                  {texto}
                </label>
              ))}
            </div>
            {datos.precio_modo !== 'normal' && (
              <div className="max-w-56">
                <Campo
                  etiqueta={datos.precio_modo === 'fijo' ? 'Precio por turno' : 'Porcentaje (+20 o -15)'}
                  prefijo={datos.precio_modo === 'fijo' ? '$' : '%'}
                  required
                  inputMode={datos.precio_modo === 'fijo' ? 'numeric' : 'text'}
                  value={datos.precio_valor ?? ''}
                  onChange={(e) => setDatos({ ...datos, precio_valor: e.target.value.replace(datos.precio_modo === 'fijo' ? /[^0-9]/g : /[^0-9-]/g, '') })}
                />
              </div>
            )}
          </fieldset>

          {(adicionales.data?.length ?? 0) > 0 && (
            <fieldset className="grid gap-1.5">
              <legend className="mb-1.5 text-[13px] font-semibold">Adicionales que alquilás ese día</legend>
              {adicionales.data?.filter((a) => a.activo).map((a) => (
                <label key={a.id} className="flex items-center gap-2 text-[15px]">
                  <input
                    type="checkbox"
                    checked={!datos.adicionales_off.includes(a.id)}
                    onChange={(e) =>
                      setDatos({ ...datos, adicionales_off: e.target.checked ? datos.adicionales_off.filter((i) => i !== a.id) : [...datos.adicionales_off, a.id] })
                    }
                    className="size-4 accent-[var(--complejo)]"
                  />
                  {a.nombre}
                </label>
              ))}
            </fieldset>
          )}

          <label className="flex items-center gap-2 text-[15px]">
            <input type="checkbox" checked={datos.cumpleanos} onChange={(e) => setDatos({ ...datos, cumpleanos: e.target.checked })} className="size-4 accent-[var(--complejo)]" />
            Tomo cumpleaños ese día
          </label>
        </>
      )}

      <Campo
        etiqueta="Aviso para los jugadores (opcional)"
        ayuda="Se ve en tu página al elegir ese día."
        maxLength={200}
        placeholder={datos.cerrado ? 'Cerramos por el feriado. ¡Felices fiestas!' : 'Feriado: abrimos de 10 a 20'}
        value={datos.nota ?? ''}
        onChange={(e) => setDatos({ ...datos, nota: e.target.value })}
      />

      {(configurar.error || quitar.error) && <Aviso>{mensaje(configurar.error ?? quitar.error)}</Aviso>}
      <div className="flex flex-wrap gap-2">
        <Boton type="submit" cargando={configurar.isPending}>
          Guardar
        </Boton>
        {dia.configurado && (
          <Boton variante="suave" cargando={quitar.isPending} onClick={() => quitar.mutate(dia.fecha, { onSuccess: onListo })}>
            {dia.origen === 'propio' ? 'Quitar este día' : 'Volver a día normal'}
          </Boton>
        )}
      </div>
    </form>
  )
}
