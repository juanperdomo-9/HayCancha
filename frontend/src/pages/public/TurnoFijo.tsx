import { CalendarX2, Check, Repeat } from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useId, useState } from 'react'
import { Link, useParams } from 'react-router'

import { ErrorApi, mensaje } from '../../api/client'
import {
  type ComplejoDetalle,
  type MiTurnoFijo,
  useBajaTurnoFijo,
  useComplejo,
  useIdentificarTurnoFijo,
  useLiberarFechaFija,
  usePedirCambioFijo,
} from '../../api/publico'
import { BotonModo } from '../../components/BotonModo'
import { LogoComplejo } from '../../components/complejo/LogoComplejo'
import { PieComplejo } from '../../components/PieDePagina'
import { TemaComplejo } from '../../theme/TemaComplejo'
import NoEncontrado from './NoEncontrado'

const DIAS = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábados', 'domingos']
const DIA = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
const campo =
  'w-full rounded-[10px] border-[1.5px] border-borde bg-superficie px-3 py-2.5 text-[16px] text-tinta focus:border-complejo focus:outline-none'
const boton = 'rounded-xl bg-complejo px-4 py-3 font-bold text-complejo-sobre transition hover:brightness-105 active:scale-[.98] disabled:opacity-60'
const botonSuave = 'rounded-xl bg-lienzo px-4 py-3 font-semibold ring-1 ring-borde transition hover:bg-borde/40 disabled:opacity-60'

function fechaConHora(iso: string): string {
  const d = new Date(iso)
  const texto = d.toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long' })
  return `${texto.charAt(0).toUpperCase()}${texto.slice(1)}, ${d.toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })}`
}

/** /:slug/turno-fijo: el jugador libera una fecha o deja su turno fijo, sin llamar a nadie. */
export default function TurnoFijo() {
  const { slug = '' } = useParams()
  const complejo = useComplejo(slug)
  useEffect(() => {
    if (complejo.data) document.title = `Tu turno fijo · ${complejo.data.nombre}`
  }, [complejo.data])
  if (complejo.isPending) return <div className="min-h-dvh bg-lienzo" aria-busy="true" />
  if (complejo.error || !complejo.data) return <NoEncontrado />
  return <Pagina c={complejo.data} />
}

function Pagina({ c }: { c: ComplejoDetalle }) {
  const [mio, setMio] = useState<MiTurnoFijo | null>(null)
  const [vencido, setVencido] = useState(false)
  // Si el token venció (15 minutos), se vuelve a pedir los datos.
  const alFallar = (error: unknown) => {
    if (error instanceof ErrorApi && error.estado === 401) {
      setMio(null)
      setVencido(true)
    }
  }
  return (
    <TemaComplejo color={c.color_primario} secundario={c.color_secundario} className="flex min-h-dvh flex-col bg-lienzo text-tinta">
      <header className="border-b border-borde bg-superficie">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-2.5 sm:px-8">
          <Link to={`/${c.slug}`} className="flex min-w-0 items-center gap-2.5 font-semibold">
            <LogoComplejo nombre={c.nombre} logoUrl={c.logo_url} className="w-8 flex-none rounded-lg text-[32px] ring-0" />
            <span className="truncate">{c.nombre}</span>
          </Link>
          <BotonModo className="text-tinta hover:bg-lienzo" />
        </div>
      </header>
      <main className="flex-1 px-4 py-8 sm:py-14">
        <div className="mx-auto grid max-w-[560px] gap-5 rounded-[22px] bg-superficie p-6 shadow-[0_30px_60px_-40px_rgba(20,20,25,.35)] ring-1 ring-borde sm:p-9">
          {mio ? (
            <MiTurno slug={c.slug} mio={mio} onCambio={setMio} onFallo={alFallar} />
          ) : (
            <Identificarse slug={c.slug} vencido={vencido} onListo={(m) => (setVencido(false), setMio(m))} />
          )}
        </div>
      </main>
      <PieComplejo nombre={c.nombre} direccion={c.direccion} barrio={c.barrio} referencia={c.referencia} />
    </TemaComplejo>
  )
}

function Campo({ etiqueta, children }: { etiqueta: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div className="grid gap-1.5">
      <label htmlFor={id} className="text-[13px] font-semibold">
        {etiqueta}
      </label>
      {children(id)}
    </div>
  )
}

function Identificarse({ slug, vencido, onListo }: { slug: string; vencido: boolean; onListo: (m: MiTurnoFijo) => void }) {
  const identificar = useIdentificarTurnoFijo(slug)
  const [datos, setDatos] = useState({ nombre: '', apellido: '', telefono: '', dia_semana: 0, hora: '' })
  function enviar(e: FormEvent) {
    e.preventDefault()
    identificar.mutate(datos, { onSuccess: onListo })
  }
  return (
    <>
      <div>
        <h1 className="font-titulo text-[clamp(34px,8vw,46px)] leading-[.95] font-extrabold uppercase">Tu turno fijo</h1>
        <p className="mt-2 text-tenue">Si no podés venir una fecha, liberala acá así la usa otro. También podés dejar el turno fijo. Poné los datos con los que te anotó el complejo.</p>
      </div>
      {vencido && <p className="rounded-xl bg-lienzo px-3.5 py-2.5 text-sm ring-1 ring-borde">Pasó un rato: volvé a poner tus datos.</p>}
      <form onSubmit={enviar} className="grid gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Campo etiqueta="Nombre">
            {(id) => <input id={id} required autoComplete="given-name" value={datos.nombre} onChange={(e) => setDatos({ ...datos, nombre: e.target.value })} className={campo} />}
          </Campo>
          <Campo etiqueta="Apellido">
            {(id) => <input id={id} autoComplete="family-name" value={datos.apellido} onChange={(e) => setDatos({ ...datos, apellido: e.target.value })} className={campo} />}
          </Campo>
        </div>
        <Campo etiqueta="Teléfono">
          {(id) => <input id={id} required type="tel" autoComplete="tel" value={datos.telefono} onChange={(e) => setDatos({ ...datos, telefono: e.target.value })} className={campo} />}
        </Campo>
        <div className="grid grid-cols-2 gap-3">
          <Campo etiqueta="Día del turno">
            {(id) => (
              <select id={id} value={datos.dia_semana} onChange={(e) => setDatos({ ...datos, dia_semana: Number(e.target.value) })} className={campo}>
                {DIAS.map((d, i) => (
                  <option key={d} value={i}>
                    {DIA[i]}
                  </option>
                ))}
              </select>
            )}
          </Campo>
          <Campo etiqueta="Hora">
            {(id) => <input id={id} required type="time" step={900} value={datos.hora} onChange={(e) => setDatos({ ...datos, hora: e.target.value })} className={campo} />}
          </Campo>
        </div>
        {identificar.error && <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-sm text-red-900 ring-1 ring-red-200">{mensaje(identificar.error)}</p>}
        <button type="submit" disabled={identificar.isPending} className={boton}>
          {identificar.isPending ? 'Buscando…' : 'Ver mi turno fijo'}
        </button>
      </form>
    </>
  )
}

function MiTurno({
  slug,
  mio,
  onCambio,
  onFallo,
}: {
  slug: string
  mio: MiTurnoFijo
  onCambio: (m: MiTurnoFijo) => void
  onFallo: (e: unknown) => void
}) {
  const liberar = useLiberarFechaFija(slug)
  const baja = useBajaTurnoFijo(slug)
  const [confirmando, setConfirmando] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const turno = `los ${DIAS[mio.dia_semana]} a las ${mio.hora}`

  if (!mio.activo) {
    return (
      <div className="grid gap-3 text-center">
        <span className="mx-auto grid size-14 place-items-center rounded-full bg-complejo-suave text-complejo-texto">
          <Check className="size-7" aria-hidden="true" />
        </span>
        <h1 className="text-2xl font-bold">Dejaste tu turno fijo</h1>
        <p className="text-tenue">Ya no tenés reservados {turno}. Las fechas que venían quedaron libres. ¡Gracias por avisar!</p>
        {mio.condiciones && <p className="rounded-xl bg-lienzo px-3.5 py-2.5 text-sm ring-1 ring-borde">Para volver a tenerlo: {mio.condiciones}</p>}
      </div>
    )
  }

  const reglas = [
    `Se libera con ${mio.horas_para_liberar} horas de anticipación`,
    mio.max_liberaciones_mes ? `hasta ${mio.max_liberaciones_mes} ${mio.max_liberaciones_mes === 1 ? 'fecha' : 'fechas'} por mes` : null,
  ].filter(Boolean)

  return (
    <>
      <div>
        <span className="text-sm font-semibold tracking-[.08em] text-complejo-texto uppercase">Tu turno fijo</span>
        <h1 className="mt-1 text-2xl font-bold">
          {mio.titular}, jugás {turno}
        </h1>
        <p className="mt-1 text-tenue">
          {mio.cancha} · {mio.deporte}
        </p>
        <p className="mt-2 text-sm text-tenue">
          {reglas.join(', ')}.
          {mio.max_liberaciones_mes > 0 && ` Este mes liberaste ${mio.liberaciones_mes}.`}
        </p>
      </div>
      {aviso && <p className="rounded-xl bg-complejo-suave px-3.5 py-2.5 text-sm">{aviso}</p>}

      <section className="grid gap-2">
        <h2 className="font-bold">Próximas fechas</h2>
        {mio.proximas.length === 0 && <p className="text-sm text-tenue">No hay fechas reservadas por ahora.</p>}
        <ul className="grid gap-2">
          {mio.proximas.map((f) => (
            <li key={f.id} className="rounded-xl bg-lienzo px-3.5 py-3 ring-1 ring-borde">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">{fechaConHora(f.inicio)}</span>
                {f.puede_liberar && confirmando !== f.id && (
                  <button type="button" onClick={() => setConfirmando(f.id)} className="text-sm font-semibold text-complejo-texto underline-offset-2 hover:underline">
                    No voy esta fecha
                  </button>
                )}
              </div>
              {!f.puede_liberar && f.motivo && <p className="mt-1 text-[13px] text-tenue">{f.motivo}</p>}
              {confirmando === f.id && (
                <div className="mt-2 grid gap-2">
                  <p className="text-sm">El turno queda libre para otro jugador. Las demás fechas siguen reservadas.</p>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={liberar.isPending}
                      onClick={() =>
                        liberar.mutate(
                          { token: mio.token, reserva_id: f.id },
                          {
                            onSuccess: (m) => {
                              setConfirmando(null)
                              setAviso(`Listo: liberaste el ${fechaConHora(f.inicio).toLowerCase()}. Gracias por avisar.`)
                              onCambio(m)
                            },
                            onError: onFallo,
                          },
                        )
                      }
                      className={`${boton} flex-1 py-2.5 text-sm`}
                    >
                      {liberar.isPending ? 'Liberando…' : 'Sí, liberar esta fecha'}
                    </button>
                    <button type="button" onClick={() => setConfirmando(null)} className={`${botonSuave} py-2.5 text-sm`}>
                      No
                    </button>
                  </div>
                </div>
              )}
            </li>
          ))}
        </ul>
        {liberar.error && <p className="text-sm text-red-700">{mensaje(liberar.error)}</p>}
      </section>

      {mio.cambio_de_horario && <PedirCambio slug={slug} token={mio.token} onFallo={onFallo} />}

      <section className="grid gap-2 border-t border-borde pt-4">
        <h2 className="flex items-center gap-2 font-bold">
          <CalendarX2 className="size-[18px]" aria-hidden="true" />
          Dejar el turno fijo
        </h2>
        {confirmando === 'baja' ? (
          <div className="grid gap-2 rounded-xl bg-red-50 p-3.5 text-red-950 ring-1 ring-red-200">
            <p className="text-sm">Se liberan todas las fechas que vienen y ya no vas a tener {turno}. Para recuperarlo vas a tener que hablarlo con el complejo.</p>
            {mio.condiciones && <p className="text-sm">Condiciones del complejo: {mio.condiciones}</p>}
            <div className="flex gap-2">
              <button
                type="button"
                disabled={baja.isPending}
                onClick={() => baja.mutate(mio.token, { onSuccess: onCambio, onError: onFallo })}
                className="flex-1 rounded-xl bg-red-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-60"
              >
                {baja.isPending ? 'Dando de baja…' : 'Sí, dejar mi turno fijo'}
              </button>
              <button type="button" onClick={() => setConfirmando(null)} className={`${botonSuave} py-2.5 text-sm`}>
                No
              </button>
            </div>
          </div>
        ) : (
          <button type="button" onClick={() => setConfirmando('baja')} className={`${botonSuave} justify-self-start text-sm`}>
            Dar de baja mi turno fijo
          </button>
        )}
        {baja.error && <p className="text-sm text-red-700">{mensaje(baja.error)}</p>}
      </section>
    </>
  )
}

function PedirCambio({ slug, token, onFallo }: { slug: string; token: string; onFallo: (e: unknown) => void }) {
  const pedir = usePedirCambioFijo(slug)
  const [abierto, setAbierto] = useState(false)
  const [datos, setDatos] = useState({ dia_semana: 0, hora: '', comentario: '' })
  if (pedir.isSuccess) return <p className="rounded-xl bg-complejo-suave px-3.5 py-2.5 text-sm">{pedir.data.mensaje}</p>
  return (
    <section className="grid gap-2 border-t border-borde pt-4">
      <h2 className="flex items-center gap-2 font-bold">
        <Repeat className="size-[18px]" aria-hidden="true" />
        Cambiar de día u horario
      </h2>
      {!abierto ? (
        <button type="button" onClick={() => setAbierto(true)} className={`${botonSuave} justify-self-start text-sm`}>
          Pedir un cambio
        </button>
      ) : (
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            pedir.mutate({ token, ...datos }, { onError: onFallo })
          }}
        >
          <p className="text-sm text-tenue">Le avisamos al complejo y te contactan para confirmarlo.</p>
          <div className="grid grid-cols-2 gap-3">
            <Campo etiqueta="Día que querés">
              {(id) => (
                <select id={id} value={datos.dia_semana} onChange={(e) => setDatos({ ...datos, dia_semana: Number(e.target.value) })} className={campo}>
                  {DIAS.map((d, i) => (
                    <option key={d} value={i}>
                      {DIA[i]}
                    </option>
                  ))}
                </select>
              )}
            </Campo>
            <Campo etiqueta="Hora">
              {(id) => <input id={id} required type="time" step={900} value={datos.hora} onChange={(e) => setDatos({ ...datos, hora: e.target.value })} className={campo} />}
            </Campo>
          </div>
          <Campo etiqueta="Comentario (opcional)">
            {(id) => <input id={id} maxLength={300} value={datos.comentario} onChange={(e) => setDatos({ ...datos, comentario: e.target.value })} className={campo} />}
          </Campo>
          {pedir.error && <p className="text-sm text-red-700">{mensaje(pedir.error)}</p>}
          <button type="submit" disabled={pedir.isPending} className={boton}>
            {pedir.isPending ? 'Enviando…' : 'Enviar pedido'}
          </button>
        </form>
      )}
    </section>
  )
}
