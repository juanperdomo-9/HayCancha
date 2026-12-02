import { Cake, MessageCircle } from 'lucide-react'
import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'

import { ErrorApi } from '../../api/client'
import { type ComplejoDetalle, type CumpleanosPublico, useComplejo, useDisponibilidad } from '../../api/publico'
import { BotonCompartir } from '../../components/complejo/Compartir'
import { BotonVerFotos, GaleriaFotos, VisorDeFotos } from '../../components/complejo/GaleriaFotos'
import { GrillaTurnos } from '../../components/complejo/GrillaTurnos'
import { LogoComplejo } from '../../components/complejo/LogoComplejo'
import { MapaComplejo } from '../../components/complejo/MapaComplejo'
import { PortadaComplejo } from '../../components/complejo/PortadaComplejo'
import { ReservaEnCurso } from '../../components/complejo/ReservaEnCurso'
import { TiraDeFechas } from '../../components/complejo/TiraDeFechas'
import { PieComplejo } from '../../components/PieDePagina'
import { TemaComplejo } from '../../theme/TemaComplejo'
import { DIAS_CORTOS, desdeIso, plata } from '../../utils/formato'
import { recordarLlegada } from '../../utils/llegada'
import NoEncontrado from './NoEncontrado'
import { BotonModo } from '../../components/BotonModo'
import { ChatComplejo } from '../../components/complejo/ChatComplejo'

const ENTRADA = [0.2, 0.8, 0.2, 1] as const
const DIAS_EN_LA_TIRA = 14

export default function Complejo() {
  const { slug = '' } = useParams()
  const { data: complejo, isPending, error } = useComplejo(slug)

  if (isPending) return <Cargando />
  if (error) {
    return error instanceof ErrorApi && error.estado === 404 ? (
      <NoEncontrado />
    ) : (
      <div className="grid min-h-dvh place-items-center bg-lienzo p-6 text-center text-tenue">
        No pudimos cargar el complejo. Revisá tu conexión y volvé a intentar.
      </div>
    )
  }
  return <PaginaComplejo complejo={complejo} />
}

function PaginaComplejo({ complejo }: { complejo: ComplejoDetalle }) {
  // Desde el buscador o un link se puede llegar con ?deporte=futbol5&fecha=2026-10-04.
  const [parametros] = useSearchParams()
  const [foto, setFoto] = useState<number | null>(null)
  useEffect(() => recordarLlegada(complejo.slug, parametros), [complejo.slug, parametros])
  const [deporte, setDeporte] = useState(() => {
    const pedido = parametros.get('deporte')
    return complejo.deportes.some((d) => d.codigo === pedido) ? pedido! : complejo.deportes[0]?.codigo
  })
  const [fecha, setFecha] = useState(() => {
    const pedida = parametros.get('fecha')
    return pedida && /^\d{4}-\d{2}-\d{2}$/.test(pedida) && pedida >= complejo.hoy ? pedida : complejo.hoy
  })
  const [inicio, setInicio] = useState<string | null>(null)
  const [canchaId, setCanchaId] = useState<string | null>(null)
  const [hojaAbierta, setHojaAbierta] = useState(false)
  // Un cumpleaños del complejo en vez de un turno (usa las canchas de su deporte).
  const [cumpleId, setCumpleId] = useState<string | null>(null)
  const cumple = complejo.cumpleanos?.find((c) => c.id === cumpleId)
  const { data: disponibilidad, isPending, isPlaceholderData } = useDisponibilidad(complejo.slug, deporte, fecha, cumpleId)

  useEffect(() => {
    document.title = `${complejo.nombre} · HayCanchas`
  }, [complejo.nombre])

  const deporteActual = complejo.deportes.find((d) => d.codigo === deporte)
  const vigente = !isPlaceholderData && disponibilidad?.fecha === fecha && disponibilidad.deporte === deporte
  const turnos = vigente ? disponibilidad.turnos : undefined
  const turno = turnos?.find((t) => t.inicio === inicio && t.libres.length > 0)
  const cancha = turno && (canchaId ? turno.libres.find((c) => c.id === canchaId) : turno.libres[0])

  function limpiarSeleccion() {
    setInicio(null)
    setCanchaId(null)
    setHojaAbierta(false)
  }

  return (
    <TemaComplejo color={complejo.color_primario} secundario={complejo.color_secundario} className="min-h-dvh bg-lienzo text-tinta">
      <header className="border-b border-borde bg-superficie">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-2.5 sm:px-8">
          <span className="flex min-w-0 items-center gap-2.5 font-semibold">
            <LogoComplejo nombre={complejo.nombre} logoUrl={complejo.logo_url} className="w-8 flex-none rounded-lg text-[32px] ring-0" />
            <span className="truncate">{complejo.nombre}</span>
          </span>
          <span className="flex items-center gap-3">
            <BotonCompartir slug={complejo.slug} nombre={complejo.nombre} className="text-complejo-texto" />
            <a href="#info" className="hidden text-sm font-semibold whitespace-nowrap text-complejo-texto sm:inline">
              Cómo llegar
            </a>
            <BotonModo className="text-tinta hover:bg-lienzo" />
          </span>
        </div>
      </header>

      <section className="relative isolate overflow-hidden bg-oscuro text-white">
        <PortadaComplejo
          portadaUrl={complejo.portada_url}
          deporte={complejo.deportes[0]?.codigo ?? 'futbol5'}
          animado
          className="absolute inset-0 -z-10"
        />
        <div className="absolute inset-0 -z-10 bg-linear-to-t from-oscuro via-oscuro/60 to-oscuro/10" />
        <div className="mx-auto flex max-w-6xl flex-wrap items-end gap-5 px-4 pt-32 pb-8 sm:px-8 sm:pt-52 sm:pb-10">
          <motion.div initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: ENTRADA }}>
            <LogoComplejo
              nombre={complejo.nombre}
              logoUrl={complejo.logo_url}
              className="w-20 text-[80px] shadow-[0_10px_24px_rgba(0,0,0,.4)] sm:w-26 sm:text-[104px]"
            />
          </motion.div>
          <motion.div
            className="min-w-0 flex-[1_1_280px]"
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6, ease: ENTRADA, delay: 0.1 }}
          >
            <h1 className="numeros text-[clamp(48px,8.4vw,104px)] leading-[.86] font-extrabold text-balance" style={{ fontStretch: '70%' }}>
              {complejo.nombre}
            </h1>
            {complejo.barrio && <p className="mt-3 text-white/75">{complejo.barrio}</p>}
            <ul className="mt-4 flex flex-wrap gap-2">
              {complejo.deportes.map((d) => (
                <li key={d.codigo} className="rounded-full border border-white/25 bg-superficie/7 px-3 py-1 text-[13px]">
                  <b className="font-semibold">{d.nombre}</b> · {d.canchas.length} {d.canchas.length === 1 ? 'cancha' : 'canchas'} ·
                  turnos de {d.duraciones_min.join(' y ')} min
                </li>
              ))}
            </ul>
          </motion.div>
          {complejo.fotos.length > 0 && (
            <div className="w-full sm:ml-auto sm:w-auto sm:self-end">
              <BotonVerFotos cantidad={complejo.fotos.length} onAbrir={() => setFoto(0)} />
            </div>
          )}
        </div>
      </section>

      <main className="mx-auto grid max-w-6xl gap-9 px-4 pt-8 pb-14 sm:px-8 lg:grid-cols-[minmax(0,1fr)_370px] lg:items-start">
        <section aria-labelledby="reservar" className={`min-w-0 ${turno ? 'max-lg:pb-24' : ''}`}>
          <h2 id="reservar" className="numeros text-[clamp(32px,4vw,42px)] leading-none font-extrabold" style={{ fontStretch: '76%' }}>
            Reservá tu turno
          </h2>
          <p className="mt-1.5 text-tenue">
            Elegí {complejo.deportes.length > 1 ? 'el deporte, ' : ''}el día y el horario.{' '}
            <Link to={`/${complejo.slug}/turno-fijo`} className="font-semibold whitespace-nowrap text-complejo-texto underline underline-offset-2">
              ¿Tenés turno fijo?
            </Link>
          </p>

          {(complejo.deportes.length > 1 || complejo.cumpleanos?.length > 0) && (
            <div className="-mx-0.5 mt-5 flex gap-2 overflow-x-auto p-0.5 [scrollbar-width:none]" aria-label="Deporte">
              {complejo.deportes.map((d) => (
                <button
                  key={d.codigo}
                  type="button"
                  aria-pressed={d.codigo === deporte && !cumple}
                  onClick={() => {
                    setDeporte(d.codigo)
                    setCumpleId(null)
                    limpiarSeleccion()
                  }}
                  className="grid min-w-[136px] flex-none gap-px rounded-xl border-[1.5px] border-borde bg-superficie px-4 py-2.5 text-left transition-colors hover:border-complejo-linea aria-pressed:border-complejo aria-pressed:bg-complejo-suave aria-pressed:shadow-[inset_0_0_0_1px_var(--complejo)]"
                >
                  <b className="text-[15.5px]">{d.nombre}</b>
                  <span className="text-[12.5px] text-tenue tabular-nums">
                    {d.duraciones_min.join(' y ')} min{d.precio_desde && ` · desde ${plata(d.precio_desde)}`}
                  </span>
                </button>
              ))}
              {complejo.cumpleanos?.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={c.id === cumpleId}
                  onClick={() => {
                    setDeporte(c.deporte)
                    setCumpleId(c.id)
                    limpiarSeleccion()
                  }}
                  className="grid min-w-[136px] flex-none gap-px rounded-xl border-[1.5px] border-borde bg-superficie px-4 py-2.5 text-left transition-colors hover:border-complejo-linea aria-pressed:border-complejo aria-pressed:bg-complejo-suave aria-pressed:shadow-[inset_0_0_0_1px_var(--complejo)]"
                >
                  <b className="flex items-center gap-1.5 text-[15.5px]">
                    <Cake className="size-4 text-complejo-texto" aria-hidden="true" />
                    {c.nombre}
                  </b>
                  <span className="text-[12.5px] text-tenue tabular-nums">
                    {duracionTexto(c.duracion_min)} · {plata(c.precio)}
                  </span>
                </button>
              ))}
            </div>
          )}

          {cumple && <InfoCumpleanos cumple={cumple} />}

          <TiraDeFechas
            hoy={complejo.hoy}
            dias={Math.min(DIAS_EN_LA_TIRA, complejo.dias_reservables)}
            valor={fecha}
            onCambiar={(nueva) => {
              setFecha(nueva)
              limpiarSeleccion()
            }}
          />

          <div className="mt-5 mb-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[13px] text-tenue" aria-hidden="true">
            <span>
              <i className="mr-1.5 inline-block h-[5px] w-4 rounded-full bg-complejo align-[2px]" />
              cancha libre
            </span>
            <span>
              <i className="mr-1.5 inline-block h-[5px] w-4 rounded-full bg-borde align-[2px]" />
              cancha ocupada
            </span>
          </div>

          {disponibilidad?.dia_especial && vigente && (
            <p className="mb-3 rounded-xl bg-complejo-suave px-3.5 py-2.5 text-sm">
              <b>{disponibilidad.dia_especial.cerrado ? `Cerrado: ${disponibilidad.dia_especial.nombre}` : disponibilidad.dia_especial.nombre}</b>
              {disponibilidad.dia_especial.nota && <span className="block">{disponibilidad.dia_especial.nota}</span>}
              {cumpleId && !disponibilidad.dia_especial.cumpleanos && <span className="block">Ese día no se festejan cumpleaños.</span>}
            </p>
          )}
          <GrillaTurnos
            key={`${deporte}-${cumpleId}-${fecha}`}
            turnos={turnos}
            cargando={isPending || !vigente}
            seleccionado={turno?.inicio ?? null}
            onElegir={(nuevo) => {
              setInicio(nuevo === inicio ? null : nuevo)
              setCanchaId(null)
            }}
          />

        </section>

        <aside className="hidden rounded-[18px] border border-borde bg-superficie p-5.5 shadow-[0_24px_50px_-32px_rgba(20,20,25,.3)] lg:sticky lg:top-6 lg:block">
          {turno && cancha && deporteActual ? (
            <ReservaEnCurso
              slug={complejo.slug}
              turno={turno}
              fecha={fecha}
              deporte={deporteActual}
              cancha={cancha}
              canchaElegida={canchaId !== null}
              onElegirCancha={setCanchaId}
              reservasOnline={complejo.reservas_online}
              minutosParaPagar={complejo.minutos_para_pagar}
              reglas={complejo.reglas ?? []}
              adicionales={(complejo.adicionales ?? []).filter((a) => !disponibilidad?.dia_especial?.adicionales_off.includes(a.id))}
              cumpleanos={cumple}
            />
          ) : (
            <SinTurnoElegido complejo={complejo} />
          )}
        </aside>
      </main>

      <GaleriaFotos fotos={complejo.fotos} nombre={complejo.nombre} onAbrir={setFoto} />
      <VisorDeFotos fotos={complejo.fotos} nombre={complejo.nombre} indice={foto} onCambiar={setFoto} onCerrar={() => setFoto(null)} />

      <section
        id="info"
        className="mx-auto grid max-w-6xl gap-8 border-t border-borde px-4 pt-10 pb-16 sm:px-8 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]"
      >
        <div className="lg:row-span-2">
          <h3 className="numeros mb-3 text-[23px] font-bold" style={{ fontStretch: '80%' }}>
            Dónde queda
          </h3>
          <MapaComplejo
            nombre={complejo.nombre}
            direccion={complejo.direccion}
            barrio={complejo.barrio}
            referencia={complejo.referencia}
            latitud={complejo.latitud}
            longitud={complejo.longitud}
          />
          {complejo.whatsapp && (
            <a
              href={`https://wa.me/${complejo.whatsapp}`}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-3 inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold ring-[1.5px] ring-borde ring-inset hover:ring-tinta"
            >
              <MessageCircle className="size-4" aria-hidden="true" />
              Consultar por WhatsApp
            </a>
          )}
        </div>
        {complejo.servicios.length > 0 && (
          <div>
            <h3 className="numeros mb-2 text-[23px] font-bold" style={{ fontStretch: '80%' }}>
              Servicios
            </h3>
            <ul className="flex flex-wrap gap-1.5">
              {complejo.servicios.map((s) => (
                <li key={s} className="rounded-full border border-borde bg-superficie px-3 py-1 text-[13.5px]">
                  {s}
                </li>
              ))}
            </ul>
          </div>
        )}
        <div>
          <h3 className="numeros mb-2 text-[23px] font-bold" style={{ fontStretch: '80%' }}>
            {complejo.sin_sena ? 'Reservas y cancelación' : 'Seña y cancelación'}
          </h3>
          {complejo.sin_sena ? (
            <p className="max-w-[46ch] text-tenue">
              Este complejo no cobra seña: el turno queda reservado al instante y pagás todo en la cancha. Si no podés ir, cancelalo desde el link de tu reserva así lo puede usar otro.
            </p>
          ) : (
            <>
          <p className="mb-2 max-w-[46ch] text-tenue">
            Para reservar pagás una seña {complejo.sena_tipo === 'fija' ? `de ${plata(complejo.sena_valor)}` : `del ${Number(complejo.sena_valor)}% del turno`} con Mercado Pago. El resto lo pagás en la cancha.
          </p>
          <p className="max-w-[46ch] text-tenue">
            Si cancelás con más de {complejo.horas_cancelacion} horas de anticipación, te devolvemos la seña. Con menos, se pierde.
          </p>
            </>
          )}
          <Link to={`/${complejo.slug}/turno-fijo`} className="mt-3 inline-block font-semibold text-complejo-texto underline-offset-2 hover:underline">
            ¿Tenés turno fijo? Liberá una fecha o dalo de baja acá
          </Link>
        </div>
      </section>

      <PieComplejo nombre={complejo.nombre} direccion={complejo.direccion} barrio={complejo.barrio} referencia={complejo.referencia} />
      {complejo.asistente && <ChatComplejo slug={complejo.slug} nombre={complejo.asistente.nombre} bienvenida={complejo.asistente.bienvenida} />}

      {/* En el celular, la reserva sube como una hoja desde abajo. */}
      <AnimatePresence>
        {turno && cancha && deporteActual && (
          <>
            {hojaAbierta && (
              <motion.div
                key="fondo"
                className="fixed inset-0 z-40 bg-black/50 lg:hidden"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                onClick={() => setHojaAbierta(false)}
              />
            )}
            <motion.div
              key="hoja"
              className="fixed inset-x-0 bottom-0 z-50 max-h-[88dvh] overflow-y-auto rounded-t-[20px] bg-superficie shadow-[0_-14px_40px_-18px_rgba(0,0,0,.35)] lg:hidden"
              initial={{ y: '110%' }}
              animate={{ y: 0 }}
              exit={{ y: '110%' }}
              transition={{ type: 'spring', stiffness: 380, damping: 38 }}
            >
              {hojaAbierta ? (
                <div className="px-4 pt-4 pb-[calc(22px+env(safe-area-inset-bottom))]">
                  <ReservaEnCurso
                    slug={complejo.slug}
                    reservasOnline={complejo.reservas_online}
                    minutosParaPagar={complejo.minutos_para_pagar}
              reglas={complejo.reglas ?? []}
              adicionales={(complejo.adicionales ?? []).filter((a) => !disponibilidad?.dia_especial?.adicionales_off.includes(a.id))}
                    cumpleanos={cumple}
                    turno={turno}
                    fecha={fecha}
                    deporte={deporteActual}
                    cancha={cancha}
                    canchaElegida={canchaId !== null}
              onElegirCancha={setCanchaId}
                    onCerrar={() => setHojaAbierta(false)}
                  />
                </div>
              ) : (
                <div className="flex items-center justify-between gap-3 px-4 pt-3 pb-[calc(12px+env(safe-area-inset-bottom))]">
                  <div className="min-w-0">
                    <b className="block tabular-nums">
                      {DIAS_CORTOS[desdeIso(fecha).getDay()]} {desdeIso(fecha).getDate()}/{desdeIso(fecha).getMonth() + 1} · {turno.hora}
                    </b>
                    <span className="text-[13px] text-tenue">
                      {cumple ? `${cumple.nombre} · ${plata(cumple.precio)}` : `${deporteActual.nombre} · seña ${plata(cancha.sena)}`}
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setHojaAbierta(true)}
                    className="flex-none rounded-xl bg-complejo px-5 py-3 font-bold text-complejo-sobre"
                  >
                    Continuar
                  </button>
                </div>
              )}
            </motion.div>
          </>
        )}
      </AnimatePresence>
    </TemaComplejo>
  )
}

function duracionTexto(minutos: number): string {
  if (minutos % 60) return `${minutos} min`
  return minutos === 60 ? '1 hora' : `${minutos / 60} horas`
}

const DIAS_PLURAL = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábados', 'domingos']

function textoFranjas(franjas: NonNullable<CumpleanosPublico['franjas']>): string {
  return franjas.map((f) => `${DIAS_PLURAL[f.dia_semana]} de ${f.desde.slice(0, 5)} a ${f.hasta.slice(0, 5)}`).join(', ')
}

/** Qué incluye el cumpleaños y las condiciones del complejo para festejarlo. */
function InfoCumpleanos({ cumple }: { cumple: CumpleanosPublico }) {
  return (
    <div className="mt-4 rounded-xl bg-complejo-suave/60 px-4 py-3 text-[14px] ring-1 ring-complejo-linea">
      <p>
        <b>{cumple.nombre}</b>: {duracionTexto(cumple.duracion_min)} de cancha por {plata(cumple.precio)}, sin seña. Elegí el día y a qué hora
        empieza.
      </p>
      {cumple.franjas && cumple.franjas.length > 0 && <p className="mt-1.5 text-tenue">Se festeja: {textoFranjas(cumple.franjas)}.</p>}
      {cumple.incluye && <p className="mt-1.5 whitespace-pre-line text-tenue">Incluye: {cumple.incluye}</p>}
      {cumple.condiciones && (
        <p className="mt-1.5 whitespace-pre-line text-tenue">
          <b className="text-tinta">Condiciones del complejo:</b> {cumple.condiciones}
        </p>
      )}
    </div>
  )
}

function textoSena(complejo: ComplejoDetalle): string {
  return complejo.sena_tipo === 'fija' ? plata(complejo.sena_valor) : `el ${Number(complejo.sena_valor)}% del turno`
}

function SinTurnoElegido({ complejo }: { complejo: ComplejoDetalle }) {
  return (
    <div>
      <b className="mb-1 block text-[17px]">Elegí un horario</b>
      <p className="text-tenue">Vas a ver el precio, la seña y a qué cancha vas.</p>
      <p className="mt-4 border-t border-borde pt-3.5 text-[13.5px] text-tenue">
        Seña: {textoSena(complejo)}. Tenés {complejo.minutos_para_pagar} minutos para pagarla con Mercado Pago; si no, el turno se libera.
      </p>
    </div>
  )
}

function Cargando() {
  return (
    <div className="min-h-dvh bg-lienzo" aria-busy="true">
      <div className="h-[52px] border-b border-borde bg-superficie" />
      <div className="h-[300px] animate-pulse bg-oscuro/90 sm:h-[420px]" />
      <div className="mx-auto grid max-w-6xl gap-3 px-4 pt-8 sm:px-8">
        <div className="h-10 w-64 animate-pulse rounded-lg bg-borde" />
        <div className="h-5 w-80 animate-pulse rounded bg-borde/70" />
      </div>
    </div>
  )
}
