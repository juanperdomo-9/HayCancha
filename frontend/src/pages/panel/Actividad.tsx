import { SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import { useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { type FiltrosDeActividad, type Movimiento, useActividad, useCanchas, useEquipo } from '../../api/panel'
import { Aviso, Boton } from '../../components/ui/Formulario'
import { DIAS, plata } from '../../utils/formato'
import { EncabezadoSeccion } from './EncabezadoSeccion'

const CATEGORIAS: [string, string][] = [
  ['reservas', 'Reservas'],
  ['turnos_fijos', 'Turnos fijos'],
  ['pagos', 'Caja y pagos'],
  ['precios', 'Precios'],
  ['canchas', 'Canchas'],
  ['equipo', 'Equipo'],
  ['configuracion', 'Configuración'],
  ['feriados', 'Feriados'],
]

const ROL: Record<Movimiento['actor_tipo'], string> = {
  dueno: 'Dueño',
  empleado: 'Empleado',
  superadmin: 'HayCanchas',
  jugador: 'Jugador',
  sistema: 'Automático',
}

// Cómo se llaman los campos que cambian (antes → después).
const CAMPOS: Record<string, string> = {
  asistencia: 'Asistencia',
  sena: 'Seña',
  saldo_cobrado: 'Saldo cobrado',
  cobrado_efectivo: 'En efectivo',
  cobrado_transferencia: 'Por transferencia',
  recurso_id: 'Cancha',
  inicio: 'Horario',
  activo: 'Activo',
  nombre: 'Nombre',
  caracteristicas: 'Características',
  sena_tipo: 'Tipo de seña',
  sena_valor: 'Seña',
  sin_sena: 'Sin seña',
  cargo_servicio_pct: 'Cargo de servicio (%)',
  cargo_dentro_de_sena: 'Cargo dentro de la seña',
  horas_cancelacion: 'Horas para cancelar',
  horas_anticipacion: 'Anticipación mínima (horas)',
  minutos_para_pagar: 'Minutos para pagar',
}

const DINERO = new Set(['sena', 'cobrado_efectivo', 'cobrado_transferencia', 'sena_valor', 'precio'])

const campo = 'w-full rounded-[10px] border-[1.5px] border-linea bg-superficie px-3 py-2 text-[15px]'

export default function Actividad() {
  const { slug = '' } = useParams()
  const [filtros, setFiltros] = useState<FiltrosDeActividad>({})
  const [verFiltros, setVerFiltros] = useState(false)
  const actividad = useActividad(slug, filtros)
  const canchas = useCanchas(slug)
  const equipo = useEquipo(slug)
  const movimientos = actividad.data?.pages.flatMap((p) => p.movimientos) ?? []
  const nombresDeCanchas = Object.fromEntries((canchas.data ?? []).map((c) => [c.id, c.nombre]))
  const quien = filtros.usuario_id ? `u:${filtros.usuario_id}` : filtros.actor_tipo ? `t:${filtros.actor_tipo}` : ''
  const activos = Object.values(filtros).filter(Boolean).length

  function cambiarQuien(valor: string) {
    const { usuario_id: _u, actor_tipo: _t, ...resto } = filtros
    if (valor.startsWith('u:')) setFiltros({ ...resto, usuario_id: valor.slice(2) })
    else if (valor.startsWith('t:')) setFiltros({ ...resto, actor_tipo: valor.slice(2) })
    else setFiltros(resto)
  }

  return (
    <div className="grid gap-6">
      <EncabezadoSeccion
        titulo="Historial de actividad"
        bajada="Todo lo que pasa en tu complejo: quién reservó, canceló, cobró o cambió precios, y cuándo. Nadie puede borrar ni editar estos registros."
      />

      <div className="grid gap-3">
        <button
          type="button"
          onClick={() => setVerFiltros(!verFiltros)}
          aria-expanded={verFiltros}
          className="inline-flex items-center gap-2 justify-self-start rounded-full bg-cal px-4 py-2 text-sm font-semibold ring-1 ring-linea sm:hidden"
        >
          <SlidersHorizontal className="size-4" aria-hidden="true" />
          Filtros{activos ? ` (${activos})` : ''}
        </button>
        <div className={`${verFiltros ? 'grid' : 'hidden'} gap-3 rounded-2xl bg-cal p-4 ring-1 ring-linea sm:grid sm:grid-cols-3 lg:grid-cols-5`}>
          <label className="grid gap-1 text-[13px] font-semibold">
            Desde
            <input type="date" value={filtros.desde ?? ''} onChange={(e) => setFiltros({ ...filtros, desde: e.target.value || undefined })} className={campo} />
          </label>
          <label className="grid gap-1 text-[13px] font-semibold">
            Hasta
            <input type="date" value={filtros.hasta ?? ''} onChange={(e) => setFiltros({ ...filtros, hasta: e.target.value || undefined })} className={campo} />
          </label>
          <label className="grid gap-1 text-[13px] font-semibold">
            Quién
            <select value={quien} onChange={(e) => cambiarQuien(e.target.value)} className={campo}>
              <option value="">Todos</option>
              {(equipo.data ?? []).map((u) => (
                <option key={u.id} value={`u:${u.id}`}>
                  {u.email} ({u.rol === 'dueno' ? 'dueño' : 'empleado'})
                </option>
              ))}
              <option value="t:jugador">Jugadores</option>
              <option value="t:sistema">Automático</option>
              <option value="t:superadmin">HayCanchas</option>
            </select>
          </label>
          <label className="grid gap-1 text-[13px] font-semibold">
            Tipo
            <select value={filtros.categoria ?? ''} onChange={(e) => setFiltros({ ...filtros, categoria: e.target.value || undefined })} className={campo}>
              <option value="">Todo</option>
              {CATEGORIAS.map(([valor, texto]) => (
                <option key={valor} value={valor}>
                  {texto}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-[13px] font-semibold">
            Cancha
            <select value={filtros.recurso_id ?? ''} onChange={(e) => setFiltros({ ...filtros, recurso_id: e.target.value || undefined })} className={campo}>
              <option value="">Todas</option>
              {(canchas.data ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {c.nombre}
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      {actividad.error && <Aviso>{mensaje(actividad.error)}</Aviso>}
      {actividad.isPending && <p className="text-gris">Cargando…</p>}
      {!actividad.isPending && movimientos.length === 0 && (
        <p className="rounded-2xl bg-cal p-5 text-gris ring-1 ring-linea">{activos ? 'No hay movimientos con esos filtros.' : 'Todavía no hay movimientos registrados.'}</p>
      )}

      <ol className="grid gap-6">
        {porDia(movimientos).map(([dia, delDia]) => (
          <li key={dia}>
            <h2 className="numeros mb-2 text-sm font-bold tracking-wide text-gris uppercase">{tituloDelDia(dia)}</h2>
            <ol className="grid gap-px overflow-hidden rounded-2xl bg-linea ring-1 ring-linea">
              {delDia.map((m) => (
                <FilaDeMovimiento key={m.id} m={m} canchas={nombresDeCanchas} />
              ))}
            </ol>
          </li>
        ))}
      </ol>

      {actividad.hasNextPage && (
        <Boton variante="secundario" className="justify-self-center" cargando={actividad.isFetchingNextPage} onClick={() => actividad.fetchNextPage()}>
          Ver más viejos
        </Boton>
      )}
    </div>
  )
}

function FilaDeMovimiento({ m, canchas }: { m: Movimiento; canchas: Record<string, string> }) {
  const [abierto, setAbierto] = useState(false)
  const cambios = cambiosDe(m, canchas)
  const hora = new Date(m.creado_a).toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit', hour12: false })
  return (
    <li className="grid grid-cols-[auto_1fr] gap-x-3 bg-cal px-4 py-3">
      <span className="numeros pt-0.5 text-[15px] font-bold tabular-nums">{hora}</span>
      <div className="min-w-0">
        <p className="text-[15px]">{m.descripcion}</p>
        <p className="mt-0.5 text-[13px] text-gris">
          <span className="font-semibold">{m.actor_tipo === 'jugador' || m.actor_tipo === 'sistema' ? ROL[m.actor_tipo] : m.actor_nombre}</span>
          {m.actor_tipo !== 'jugador' && m.actor_tipo !== 'sistema' && ` · ${ROL[m.actor_tipo]}`}
          {m.actor_tipo === 'jugador' && ` · ${m.actor_nombre}`}
        </p>
        {cambios.length > 0 && (
          <>
            <button type="button" onClick={() => setAbierto(!abierto)} aria-expanded={abierto} className="mt-1 text-[13px] font-semibold text-cesped underline-offset-2 hover:underline">
              {abierto ? 'Ocultar cambios' : 'Ver qué cambió'}
            </button>
            {abierto && (
              <dl className="mt-2 grid gap-1.5 rounded-xl bg-crema px-3 py-2.5 text-[13.5px]">
                {cambios.map(([nombre, antes, despues]) => (
                  <div key={nombre} className="grid gap-0.5">
                    <dt className="font-semibold">{nombre}</dt>
                    <dd className="text-gris">
                      <span className="whitespace-pre-line line-through decoration-1">{antes}</span>
                      {' → '}
                      <span className="whitespace-pre-line text-noche">{despues}</span>
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </>
        )}
      </div>
    </li>
  )
}

/** [campo, antes, después] legibles. Los horarios vienen como {cancha: [franjas]}. */
function cambiosDe(m: Movimiento, canchas: Record<string, string>): [string, string, string][] {
  if (!m.despues && !m.antes) return []
  const claves = [...new Set([...Object.keys(m.antes ?? {}), ...Object.keys(m.despues ?? {})])]
  return claves.map((clave) => [CAMPOS[clave] ?? clave, legible(clave, m.antes?.[clave], canchas), legible(clave, m.despues?.[clave], canchas)])
}

function legible(clave: string, valor: unknown, canchas: Record<string, string>): string {
  if (valor === null || valor === undefined || valor === '') return '—'
  if (Array.isArray(valor)) {
    if (valor.length === 0) return 'sin horarios'
    return valor
      .map((f) =>
        typeof f === 'object' && f && 'dia' in f
          ? `${DIAS[((f as { dia: number }).dia + 1) % 7]} ${(f as { desde: string }).desde}–${(f as { hasta: string }).hasta} ${plata((f as { precio: string }).precio)}`
          : String(f),
      )
      .join('\n')
  }
  if (typeof valor === 'boolean') return valor ? 'Sí' : 'No'
  if (clave === 'asistencia') return valor === 'vino' ? 'Vino' : 'No vino'
  if (clave === 'recurso_id') return canchas[String(valor)] ?? 'otra cancha'
  if (clave === 'inicio') return new Date(String(valor)).toLocaleString('es-AR', { weekday: 'short', day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
  if (DINERO.has(clave) && !Number.isNaN(Number(valor))) return plata(String(valor))
  return String(valor)
}

function porDia(movimientos: Movimiento[]): [string, Movimiento[]][] {
  const grupos = new Map<string, Movimiento[]>()
  for (const m of movimientos) {
    const dia = new Date(m.creado_a).toLocaleDateString('sv-SE')
    grupos.set(dia, [...(grupos.get(dia) ?? []), m])
  }
  return [...grupos.entries()]
}

function tituloDelDia(dia: string): string {
  const hoy = new Date().toLocaleDateString('sv-SE')
  const ayer = new Date(Date.now() - 86_400_000).toLocaleDateString('sv-SE')
  if (dia === hoy) return 'Hoy'
  if (dia === ayer) return 'Ayer'
  const [a, m, d] = dia.split('-').map(Number)
  const fecha = new Date(a, m - 1, d)
  return fecha.toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long' })
}
