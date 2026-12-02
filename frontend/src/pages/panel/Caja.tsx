import { useState } from 'react'
import { useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { type MovimientoDeCaja, useCaja } from '../../api/panel'
import { Aviso, Tarjeta } from '../../components/ui/Formulario'
import { plata } from '../../utils/formato'
import { EncabezadoSeccion } from './EncabezadoSeccion'

const MEDIOS: [MovimientoDeCaja['medio'], string][] = [
  ['efectivo', 'Efectivo'],
  ['transferencia', 'Transferencia'],
  ['mercado_pago', 'Mercado Pago'],
  ['otro', 'Otro medio'],
]
const TIPO = { sena_online: 'Seña online', devolucion: 'Devolución', sena_efectivo: 'Seña en efectivo', saldo: 'Saldo en la cancha' }

const iso = (d: Date) => d.toLocaleDateString('sv-SE')

function periodos() {
  const hoy = new Date()
  const lunes = new Date(hoy)
  lunes.setDate(hoy.getDate() - ((hoy.getDay() + 6) % 7))
  return [
    { clave: 'hoy', texto: 'Hoy', desde: iso(hoy), hasta: iso(hoy) },
    { clave: 'ayer', texto: 'Ayer', desde: iso(new Date(hoy.getTime() - 86_400_000)), hasta: iso(new Date(hoy.getTime() - 86_400_000)) },
    { clave: 'semana', texto: 'Esta semana', desde: iso(lunes), hasta: iso(hoy) },
    { clave: 'mes', texto: 'Este mes', desde: iso(new Date(hoy.getFullYear(), hoy.getMonth(), 1)), hasta: iso(hoy) },
  ]
}

/** Lo que entró, por forma de pago: señas online y en efectivo, y el saldo cobrado en la
 * cancha (efectivo o transferencia). Las devoluciones restan. */
export default function Caja() {
  const { slug = '' } = useParams()
  const [opciones] = useState(periodos)
  const [elegido, setElegido] = useState(opciones[0])
  const caja = useCaja(slug, elegido.desde, elegido.hasta)
  const c = caja.data
  const hora = (m: MovimientoDeCaja) => {
    const d = new Date(m.momento)
    return `${d.toLocaleDateString('es-AR', { day: 'numeric', month: 'numeric' })} ${d.toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })}`
  }
  return (
    <div className="grid gap-6">
      <EncabezadoSeccion
        titulo="Caja"
        bajada="Lo que entró en cada forma de pago. Las señas en efectivo cuentan el día que se cargó la reserva; el saldo, el día del turno."
      />
      <div className="flex flex-wrap gap-2" role="group" aria-label="Período">
        {opciones.map((o) => (
          <button
            key={o.clave}
            type="button"
            aria-pressed={elegido.clave === o.clave}
            onClick={() => setElegido(o)}
            className="rounded-full bg-cal px-4 py-2 text-sm font-semibold ring-1 ring-linea aria-pressed:bg-noche aria-pressed:text-crema aria-pressed:ring-noche"
          >
            {o.texto}
          </button>
        ))}
      </div>
      {caja.error && <Aviso>{mensaje(caja.error)}</Aviso>}
      {!c && !caja.error && <p className="text-gris">Cargando…</p>}
      {c && (
        <>
          <div className="bloque-oscuro grid gap-1 rounded-2xl bg-bloque p-5 text-cal sm:p-6">
            <span className="text-sm font-semibold tracking-[.08em] text-cesped-claro uppercase">Total</span>
            <b className="numeros text-4xl" style={{ fontStretch: '80%' }}>
              {plata(c.total)}
            </b>
          </div>
          <ul className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            {MEDIOS.filter(([medio]) => medio !== 'otro' || Number(c.totales.otro)).map(([medio, texto]) => (
              <li key={medio} className="grid gap-1 rounded-2xl bg-cal p-4 ring-1 ring-linea">
                <span className="text-[13px] font-semibold text-gris">{texto}</span>
                <b className="numeros text-2xl" style={{ fontStretch: '80%' }}>
                  {plata(c.totales[medio])}
                </b>
              </li>
            ))}
          </ul>
          <Tarjeta titulo="Movimientos">
            {c.movimientos.length === 0 ? (
              <p className="mt-2 text-sm text-gris">No hubo movimientos en este período.</p>
            ) : (
              <ul className="mt-2 divide-y divide-linea">
                {c.movimientos.map((m, i) => (
                  <li key={`${m.reserva_id}-${m.tipo}-${m.medio}-${i}`} className="grid grid-cols-[1fr_auto] gap-x-3 py-2.5">
                    <span className="min-w-0">
                      <span className="block text-[15px]">{m.descripcion}</span>
                      <span className="text-[13px] text-gris">
                        {hora(m)} · {TIPO[m.tipo]} · {MEDIOS.find(([medio]) => medio === m.medio)?.[1]}
                      </span>
                    </span>
                    <b className={`numeros self-center text-lg ${Number(m.monto) < 0 ? 'text-red-700' : ''}`}>{plata(m.monto)}</b>
                  </li>
                ))}
              </ul>
            )}
          </Tarjeta>
        </>
      )}
    </div>
  )
}
