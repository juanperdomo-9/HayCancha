import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { achicarImagen } from '../utils/achicarImagen'
import { ErrorApi, enviar, pedir, subirArchivo } from './client'

/** Sesión, panel de cada complejo y /admin. Espeja app/schemas/panel.py. */

export type Rol = 'superadmin' | 'dueno' | 'empleado'

export type UsuarioSesion = {
  email: string
  rol: Rol
  negocio: { slug: string; nombre: string; color_primario: string; logo_url: string | null } | null
}

export type PanelResumen = {
  slug: string
  nombre: string
  color_primario: string
  color_secundario: string | null
  logo_url: string | null
  rol: Rol
  plan_pro: boolean
  /** Lo que puede hacer quien entró (el dueño, todo). */
  permisos: string[]
}

export type Configuracion = {
  slug: string
  nombre: string
  direccion: string | null
  barrio: string | null
  referencia: string | null
  whatsapp: string | null
  latitud: number | null
  longitud: number | null
  asistente_activo: boolean
  asistente_nombre: string | null
  asistente_bienvenida: string | null
  asistente_conocimiento: string | null
  servicios: string[]
  reglas: string[]
  logo_url: string | null
  portada_url: string | null
  color_primario: string
  color_secundario: string | null
  sena_tipo: 'fija' | 'porcentaje'
  sena_valor: string
  /** Comisión de Mercado Pago que paga el jugador como cargo de servicio (0: sin cargo). */
  cargo_servicio_pct: string
  /** El jugador ve una sola seña (seña + cargo) en vez de los dos por separado. */
  cargo_dentro_de_sena?: boolean
  /** No cobra seña: la reserva online queda confirmada al instante. */
  sin_sena?: boolean
  /** Reglas de los turnos fijos (0: sin límite). */
  tf_horas_para_liberar?: number
  tf_max_liberaciones_mes?: number
  tf_max_faltas?: number
  tf_al_limite?: 'avisar' | 'dar_de_baja'
  tf_cambio_de_horario?: boolean
  tf_condiciones?: string | null
  horas_cancelacion: number
  horas_anticipacion: number
  minutos_para_pagar: number
}

export type CanchaPanel = {
  id: string
  nombre: string
  deporte: string
  deporte_nombre: string
  caracteristicas: string | null
  activo: boolean
  orden: number
  /** Canchas unidas: las que forman esta (dos de fútbol 5 forman una de fútbol 7). */
  partes: string[]
}

export type ReservaQueSePisa = { cancha: string; inicio: string; nombre: string | null }

export type DeportePanel = { codigo: string; nombre: string; duracion_sugerida_min: number }

export type Franja = {
  dias: number[]
  desde: string
  hasta: string
  duracion_turno_min: number
  precio: string
  precio_efectivo?: string | null
}

export type Integrante = { id: string; email: string; rol: Rol; activo: boolean; clave_definida: boolean; permisos: string[] }

export type GrupoDePermisos = { grupo: string; permisos: { clave: string; texto: string }[]; por_defecto: string[] }

export type ComplejoAdmin = {
  id: string
  slug: string
  nombre: string
  barrio: string | null
  estado_cuenta: 'al_dia' | 'atrasado' | 'suspendido'
  activo: boolean
  plan: string | null
  canchas: number
  dueno_email: string | null
  dueno_clave_definida: boolean
  creado_a: string
  /** Dado de baja (archivado): se puede recuperar. */
  archivado_a?: string | null
}

export type AltaDeComplejo = {
  nombre: string
  slug: string
  direccion?: string
  barrio?: string
  referencia?: string
  latitud?: number
  longitud?: number
  servicios: string[]
  dueno_email: string
  sena_tipo: 'fija' | 'porcentaje'
  sena_valor: string
  cargo_servicio_pct?: string
  horas_cancelacion: number
  minutos_para_pagar: number
  color_primario: string
}

// --- Sesión ---

export function useYo() {
  return useQuery({
    queryKey: ['yo'],
    queryFn: async () => {
      try {
        return await pedir<UsuarioSesion>('/auth/yo')
      } catch (error) {
        if (error instanceof ErrorApi && error.estado === 401) return null
        throw error
      }
    },
    staleTime: 60_000,
    retry: false,
  })
}

export function useIngresar() {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (datos: { email: string; clave: string }) => enviar<UsuarioSesion>('/auth/ingresar', 'POST', datos),
    onSuccess: (usuario) => cliente.setQueryData(['yo'], usuario),
  })
}

export function useSalir() {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: () => enviar<void>('/auth/salir', 'POST'),
    onSuccess: () => {
      cliente.clear()
      cliente.setQueryData(['yo'], null)
    },
  })
}

export function useInvitacion(token: string) {
  return useQuery({
    queryKey: ['invitacion', token],
    queryFn: () => pedir<{ email: string; negocio: string | null }>(`/auth/invitacion?token=${encodeURIComponent(token)}`),
    enabled: Boolean(token),
    retry: false,
  })
}

export function useDefinirClave() {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (datos: { token: string; clave: string }) => enviar<UsuarioSesion>('/auth/definir-clave', 'POST', datos),
    onSuccess: (usuario) => cliente.setQueryData(['yo'], usuario),
  })
}

/** A dónde va cada uno después de ingresar. */
export function inicioDe(usuario: UsuarioSesion): string {
  if (usuario.rol === 'superadmin') return '/admin'
  return usuario.negocio ? `/panel/${usuario.negocio.slug}` : '/'
}

// --- Panel ---

const base = (slug: string) => `/panel/${encodeURIComponent(slug)}`

export function usePanel(slug: string) {
  return useQuery({ queryKey: ['panel', slug], queryFn: () => pedir<PanelResumen>(base(slug)), retry: false })
}

export function useConfiguracion(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'configuracion'], queryFn: () => pedir<Configuracion>(`${base(slug)}/configuracion`) })
}

export function useGuardarConfiguracion(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (cambios: Partial<Configuracion>) => enviar<Configuracion>(`${base(slug)}/configuracion`, 'PATCH', cambios),
    onSuccess: (configuracion) => {
      cliente.setQueryData(['panel', slug, 'configuracion'], configuracion)
      cliente.invalidateQueries({ queryKey: ['panel', slug], exact: true })
    },
  })
}

export function useQuitarImagen(slug: string, tipo: 'logo' | 'portada') {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: () => pedir<Configuracion>(`${base(slug)}/marca/${tipo}`, { method: 'DELETE' }),
    onSuccess: (configuracion) => {
      cliente.setQueryData(['panel', slug, 'configuracion'], configuracion)
      cliente.invalidateQueries({ queryKey: ['panel', slug], exact: true })
    },
  })
}

export function useSubirImagen(slug: string, tipo: 'logo' | 'portada') {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: async (archivo: File) =>
      subirArchivo<Configuracion>(`${base(slug)}/marca/${tipo}`, await achicarImagen(archivo, tipo === 'logo' ? 600 : 1920)),
    onSuccess: (configuracion) => {
      cliente.setQueryData(['panel', slug, 'configuracion'], configuracion)
      cliente.invalidateQueries({ queryKey: ['panel', slug], exact: true })
    },
  })
}

export function useDeportes(slug: string) {
  return useQuery({
    queryKey: ['panel', slug, 'deportes'],
    queryFn: () => pedir<DeportePanel[]>(`${base(slug)}/deportes`),
    staleTime: Infinity,
  })
}

export function useCanchas(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'canchas'], queryFn: () => pedir<CanchaPanel[]>(`${base(slug)}/canchas`) })
}

export function useCrearCancha(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (datos: { nombre: string; deporte: string; caracteristicas?: string }) =>
      enviar<CanchaPanel>(`${base(slug)}/canchas`, 'POST', datos),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['panel', slug, 'canchas'] }),
  })
}

export function useCambiarPartes(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: ({ id, partes }: { id: string; partes: string[] }) =>
      enviar<{ canchas: CanchaPanel[]; reservas_que_se_pisan: ReservaQueSePisa[] }>(`${base(slug)}/canchas/${id}/partes`, 'PUT', { partes }),
    onSuccess: (r) => cliente.setQueryData(['panel', slug, 'canchas'], r.canchas),
  })
}

export function useCambiarCancha(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...cambios }: { id: string } & Partial<Pick<CanchaPanel, 'nombre' | 'caracteristicas' | 'activo'>>) =>
      enviar<CanchaPanel>(`${base(slug)}/canchas/${id}`, 'PATCH', cambios),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['panel', slug, 'canchas'] }),
  })
}

export function useHorarios(slug: string, canchaId: string | undefined) {
  return useQuery({
    queryKey: ['panel', slug, 'horarios', canchaId],
    queryFn: () => pedir<Franja[]>(`${base(slug)}/canchas/${canchaId}/horarios`),
    enabled: Boolean(canchaId),
  })
}

export function useGuardarHorarios(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (datos: { canchas: string[]; franjas: Franja[]; vigente_desde?: string }) =>
      enviar<{ canchas: number; franjas: number; vigente_desde: string; reservas_actualizadas: number }>(`${base(slug)}/horarios`, 'PUT', datos),
    onSuccess: () => {
      cliente.invalidateQueries({ queryKey: ['panel', slug, 'horarios'] })
      cliente.invalidateQueries({ queryKey: ['panel', slug, 'precios'] })
    },
  })
}

/** Cuántas reservas ya hechas hay desde esa fecha (las que toman el precio nuevo). */
export function useReservasDesde(slug: string, canchas: string[], desde: string) {
  const params = new URLSearchParams([['desde', desde], ...canchas.map((c) => ['canchas', c])])
  return useQuery({
    queryKey: ['panel', slug, 'reservas-desde', desde, canchas],
    queryFn: () => pedir<{ reservas: number }>(`${base(slug)}/horarios/reservas-desde?${params}`),
    enabled: canchas.length > 0 && Boolean(desde),
  })
}

export type VersionDePrecios = {
  desde: string | null
  hasta: string | null
  estado: 'programado' | 'vigente' | 'anterior'
  franjas: { dia: number; desde: string; hasta: string; precio: string; precio_efectivo: string | null }[]
}

export function useHistorialDePrecios(slug: string, canchaId: string | undefined) {
  return useQuery({
    queryKey: ['panel', slug, 'precios', canchaId],
    queryFn: () => pedir<VersionDePrecios[]>(`${base(slug)}/canchas/${canchaId}/precios`),
    enabled: Boolean(canchaId),
  })
}

export function useEquipo(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'equipo'], queryFn: () => pedir<Integrante[]>(`${base(slug)}/equipo`) })
}

export function useInvitarEmpleado(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (datos: { email: string; permisos: string[] }) => enviar<{ integrante: Integrante; link: string }>(`${base(slug)}/equipo`, 'POST', datos),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['panel', slug, 'equipo'] }),
  })
}

export function useNuevoLink(slug: string) {
  return useMutation({
    mutationFn: (usuarioId: string) => enviar<{ link: string }>(`${base(slug)}/equipo/${usuarioId}/invitacion`, 'POST'),
  })
}

export function useCambiarIntegrante(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...cambios }: { id: string; activo?: boolean; permisos?: string[] }) =>
      enviar<Integrante>(`${base(slug)}/equipo/${id}`, 'PATCH', cambios),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['panel', slug, 'equipo'] }),
  })
}

// --- Superadmin ---

export function useComplejosAdmin() {
  return useQuery({ queryKey: ['admin', 'complejos'], queryFn: () => pedir<ComplejoAdmin[]>('/admin/complejos') })
}

export function useAltaDeComplejo() {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (datos: AltaDeComplejo) => enviar<{ complejo: ComplejoAdmin; link_dueno: string }>('/admin/complejos', 'POST', datos),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['admin', 'complejos'] }),
  })
}

export function useCambiarComplejo() {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...cambios }: { id: string; estado_cuenta?: ComplejoAdmin['estado_cuenta']; activo?: boolean; plan?: string | null; archivado?: boolean }) =>
      enviar<ComplejoAdmin>(`/admin/complejos/${id}`, 'PATCH', cambios),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['admin', 'complejos'] }),
  })
}

export function useLinkDelDueno() {
  return useMutation({
    mutationFn: (negocioId: string) => enviar<{ link: string }>(`/admin/complejos/${negocioId}/invitacion`, 'POST'),
  })
}

// --- Galería de fotos ---

export const MAX_FOTOS = 12
export type FotoDelPanel = { id: string; url: string; texto: string | null }

export function useFotos(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'fotos'], queryFn: () => pedir<FotoDelPanel[]>(`${base(slug)}/fotos`) })
}

function useCambiarFotos<T>(slug: string, hacer: (valor: T) => Promise<FotoDelPanel[]>) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: hacer,
    onSuccess: (fotos) => cliente.setQueryData(['panel', slug, 'fotos'], fotos),
  })
}

export const useSubirFoto = (slug: string) => useCambiarFotos(slug, async (archivo: File) => subirArchivo<FotoDelPanel[]>(`${base(slug)}/fotos`, await achicarImagen(archivo, 1600)))
export const useQuitarFoto = (slug: string) => useCambiarFotos(slug, (id: string) => pedir<FotoDelPanel[]>(`${base(slug)}/fotos/${id}`, { method: 'DELETE' }))
export const useTextoDeFoto = (slug: string) =>
  useCambiarFotos(slug, ({ id, texto }: { id: string; texto: string }) => enviar<FotoDelPanel[]>(`${base(slug)}/fotos/${id}/texto`, 'PUT', { texto }))
export const useOrdenarFotos = (slug: string) => useCambiarFotos(slug, (ids: string[]) => enviar<FotoDelPanel[]>(`${base(slug)}/fotos/orden`, 'PUT', ids))

// --- Resultados del mes (Plan Pro) ---

export type NumerosDelMes = {
  reservas: number
  facturacion: string
  senas_online: string
  ocupacion: number
  sin_intervencion: number
  a_mano: number
  de_haycancha: number
  facturacion_haycancha: string
  faltas: number
}

export type Resultados = {
  mes: string
  actual: NumerosDelMes
  anterior: NumerosDelMes
  ocupacion_por_dia: number[]
  horarios_top: { hora: string; reservas: number }[]
}

export function useResultados(slug: string, mes: string) {
  return useQuery({
    queryKey: ['panel', slug, 'resultados', mes],
    queryFn: () => pedir<Resultados>(`${base(slug)}/resultados?mes=${mes}`),
    retry: false,
  })
}

// --- Interesados (dueños que dejaron su contacto) ---

export type Interesado = {
  id: string
  nombre: string
  complejo: string
  zona: string | null
  whatsapp: string
  canchas: string | null
  como_reserva: string | null
  estado: 'nuevo' | 'contactado' | 'se_sumo' | 'no_interesado'
  creado_a: string
}

export function useInteresados() {
  return useQuery({ queryKey: ['admin', 'interesados'], queryFn: () => pedir<Interesado[]>('/admin/interesados') })
}

export function useCambiarInteresado() {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: ({ id, estado }: { id: string; estado: Interesado['estado'] }) => enviar<Interesado>(`/admin/interesados/${id}`, 'PATCH', { estado }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['admin', 'interesados'] }),
  })
}

/** Lo que el complejo alquila aparte (paletas, pelotas, parrilla). */
/** Día y horario en que se festejan cumpleaños (hora local, "14:00"). */
export type FranjaCumpleanos = { dia_semana: number; desde: string; hasta: string }

export type CumpleanosPanel = {
  id: string
  nombre: string
  deporte: string
  duracion_min: number
  precio: string
  incluye: string | null
  condiciones: string | null
  franjas: FranjaCumpleanos[]
  activo: boolean
}

type DatosDeCumpleanos = Omit<CumpleanosPanel, 'id' | 'activo'>

export function useCumpleanos(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'cumpleanos'], queryFn: () => pedir<CumpleanosPanel[]>(`${base(slug)}/cumpleanos`) })
}

function useCambiarCumpleanosDelComplejo<T>(slug: string, hacer: (valor: T) => Promise<CumpleanosPanel[]>) {
  const cliente = useQueryClient()
  return useMutation({ mutationFn: hacer, onSuccess: (lista) => cliente.setQueryData(['panel', slug, 'cumpleanos'], lista) })
}

export const useCrearCumpleanos = (slug: string) =>
  useCambiarCumpleanosDelComplejo(slug, (datos: DatosDeCumpleanos) => enviar<CumpleanosPanel[]>(`${base(slug)}/cumpleanos`, 'POST', datos))
export const useCambiarCumpleanos = (slug: string) =>
  useCambiarCumpleanosDelComplejo(slug, ({ id, ...cambios }: { id: string } & Partial<DatosDeCumpleanos & { activo: boolean }>) =>
    enviar<CumpleanosPanel[]>(`${base(slug)}/cumpleanos/${id}`, 'PATCH', cambios),
  )
export const useQuitarCumpleanos = (slug: string) =>
  useCambiarCumpleanosDelComplejo(slug, (id: string) => pedir<CumpleanosPanel[]>(`${base(slug)}/cumpleanos/${id}`, { method: 'DELETE' }))

export type AdicionalPanel = { id: string; nombre: string; precio: string; deporte: string | null; activo: boolean }

export function useAdicionales(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'adicionales'], queryFn: () => pedir<AdicionalPanel[]>(`${base(slug)}/adicionales`) })
}

function useCambiarAdicionalesDelComplejo<T>(slug: string, hacer: (valor: T) => Promise<AdicionalPanel[]>) {
  const cliente = useQueryClient()
  return useMutation({ mutationFn: hacer, onSuccess: (lista) => cliente.setQueryData(['panel', slug, 'adicionales'], lista) })
}

export const useCrearAdicional = (slug: string) =>
  useCambiarAdicionalesDelComplejo(slug, (datos: { nombre: string; precio: string; deporte: string | null }) => enviar<AdicionalPanel[]>(`${base(slug)}/adicionales`, 'POST', datos))
export const useCambiarAdicional = (slug: string) =>
  useCambiarAdicionalesDelComplejo(slug, ({ id, ...cambios }: { id: string; precio?: string; activo?: boolean }) =>
    enviar<AdicionalPanel[]>(`${base(slug)}/adicionales/${id}`, 'PATCH', cambios),
  )
export const useQuitarAdicional = (slug: string) =>
  useCambiarAdicionalesDelComplejo(slug, (id: string) => pedir<AdicionalPanel[]>(`${base(slug)}/adicionales/${id}`, { method: 'DELETE' }))

// --- Historial de actividad ---

export type Movimiento = {
  id: string
  creado_a: string
  actor_tipo: 'dueno' | 'empleado' | 'superadmin' | 'jugador' | 'sistema'
  actor_nombre: string
  usuario_id: string | null
  categoria: string
  accion: string
  descripcion: string
  recurso_id: string | null
  antes: Record<string, unknown> | null
  despues: Record<string, unknown> | null
}

export type FiltrosDeActividad = { desde?: string; hasta?: string; usuario_id?: string; actor_tipo?: string; categoria?: string; recurso_id?: string }

/** De a 50, los más nuevos primero; `fetchNextPage` trae los anteriores. */
export function useActividad(slug: string, filtros: FiltrosDeActividad) {
  return useInfiniteQuery({
    queryKey: ['panel', slug, 'actividad', filtros],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams(Object.entries(filtros).filter(([, v]) => v) as [string, string][])
      if (pageParam) params.set('antes_de', pageParam)
      return pedir<{ movimientos: Movimiento[]; siguiente: string | null }>(`${base(slug)}/actividad?${params}`)
    },
    getNextPageParam: (ultima) => ultima.siguiente,
  })
}

// --- Análisis e informes (Plan Pro) ---

export type Recomendacion = { tipo: string; titulo: string; texto: string; datos?: Record<string, unknown> }

type TotalesDelPeriodo = {
  reservas: number
  facturacion: string
  cancelaciones: number
  faltas: number
  de_turnos_fijos: number
  sin_intervencion: number
  ocupacion: number
}

export type Analisis = {
  desde: string
  hasta: string
  dias: number
  actual: TotalesDelPeriodo
  anterior: TotalesDelPeriodo
  variacion: { reservas: number | null; facturacion: number | null; ocupacion_puntos: number }
  por_cancha: { cancha: string; deporte: string; ofrecidos: number; reservas: number; ocupacion: number }[]
  franjas: { dia: number; hora: string; ofrecidos: number; reservas: number; ocupacion: number }[]
  diario: { fecha: string; reservas: number; facturacion: string }[]
  turnos_fijos_activos: number
  clientes: { distintos: number; que_repiten: number }
  recomendaciones: Recomendacion[]
}

export function useAnalisis(slug: string, desde: string, hasta: string) {
  return useQuery({
    queryKey: ['panel', slug, 'analisis', desde, hasta],
    queryFn: () => pedir<Analisis>(`${base(slug)}/analisis?desde=${desde}&hasta=${hasta}`),
    retry: false,
  })
}

export type ResumenDeInforme = {
  id: string
  tipo: 'semanal' | 'mensual' | 'a_pedido'
  desde: string
  hasta: string
  creado_a: string
  con_ia: boolean
  resumen: string
  recomendaciones: number
}

export type Informe = ResumenDeInforme & {
  contenido: { resumen: string; positivos: string[]; oportunidades: string[]; recomendaciones: { titulo: string; texto: string }[] }
  datos: Analisis
}

export function useInformes(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'informes'], queryFn: () => pedir<ResumenDeInforme[]>(`${base(slug)}/informes`), retry: false })
}

export function useInforme(slug: string, id: string | null) {
  return useQuery({
    queryKey: ['panel', slug, 'informes', id],
    queryFn: () => pedir<Informe>(`${base(slug)}/informes/${id}`),
    enabled: Boolean(id),
  })
}

export function usePedirInforme(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (periodo: { desde: string; hasta: string }) => enviar<Informe>(`${base(slug)}/informes`, 'POST', periodo),
    onSuccess: (informe) => {
      cliente.setQueryData(['panel', slug, 'informes', informe.id], informe)
      cliente.invalidateQueries({ queryKey: ['panel', slug, 'informes'], exact: true })
    },
  })
}

// --- Feriados y días especiales ---

export type ConfiguracionDelDia = {
  nombre: string
  cerrado: boolean
  desde: string | null
  hasta: string | null
  precio_modo: 'normal' | 'fijo' | 'porcentaje'
  precio_valor: string | null
  adicionales_off: string[]
  cumpleanos: boolean
  nota: string | null
}

export type DiaDelCalendario = ConfiguracionDelDia & {
  fecha: string
  origen: 'nacional' | 'propio'
  tipo: 'inamovible' | 'trasladable' | 'no_laborable' | null
  configurado: boolean
  /** Reservas activas que ya hay ese día (no se tocan). */
  reservas: number
}

export function useFeriados(slug: string, anio: number) {
  return useQuery({ queryKey: ['panel', slug, 'feriados', anio], queryFn: () => pedir<DiaDelCalendario[]>(`${base(slug)}/feriados?anio=${anio}`) })
}

export function useConfigurarDia(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: ({ fecha, ...datos }: ConfiguracionDelDia & { fecha: string }) => enviar<DiaDelCalendario>(`${base(slug)}/feriados/${fecha}`, 'PUT', datos),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['panel', slug, 'feriados'] }),
  })
}

export function useQuitarDia(slug: string) {
  const cliente = useQueryClient()
  return useMutation({
    mutationFn: (fecha: string) => pedir<void>(`${base(slug)}/feriados/${fecha}`, { method: 'DELETE' }),
    onSuccess: () => cliente.invalidateQueries({ queryKey: ['panel', slug, 'feriados'] }),
  })
}

// --- Permisos, caja y clientes ---

/** `puede('caja.ver')`: si quien entró tiene ese permiso (el dueño, siempre). */
export function usePuede(slug: string): (clave: string) => boolean {
  const panel = usePanel(slug)
  return (clave) => Boolean(panel.data?.permisos?.includes(clave))
}

export function useCatalogoDePermisos(slug: string) {
  return useQuery({ queryKey: ['panel', slug, 'permisos'], queryFn: () => pedir<GrupoDePermisos[]>(`${base(slug)}/permisos`), staleTime: Infinity })
}

export type MovimientoDeCaja = {
  momento: string
  tipo: 'sena_online' | 'devolucion' | 'sena_efectivo' | 'saldo'
  medio: 'efectivo' | 'transferencia' | 'mercado_pago' | 'otro'
  monto: string
  descripcion: string
  reserva_id: string | null
}

export type Caja = {
  desde: string
  hasta: string
  totales: Record<MovimientoDeCaja['medio'], string>
  total: string
  por_dia: ({ fecha: string } & Record<MovimientoDeCaja['medio'], string>)[]
  movimientos: MovimientoDeCaja[]
}

export function useCaja(slug: string, desde: string, hasta: string) {
  return useQuery({ queryKey: ['panel', slug, 'caja', desde, hasta], queryFn: () => pedir<Caja>(`${base(slug)}/caja?desde=${desde}&hasta=${hasta}`) })
}

export type ClienteResumen = {
  id: string
  nombre: string
  telefono: string
  email: string | null
  reservas: number
  faltas: number
  cancelaciones: number
  ultima: string | null
  turno_fijo: boolean
}

export type ClienteDetalle = ClienteResumen & {
  historial: { id: string; inicio: string; cancha: string; estado: string; asistencia: string | null; cancelada_por: string | null; precio: string | null; turno_fijo: boolean }[]
}

export function useClientes(slug: string, buscar: string) {
  return useQuery({
    queryKey: ['panel', slug, 'clientes', buscar],
    queryFn: () => pedir<ClienteResumen[]>(`${base(slug)}/clientes${buscar ? `?buscar=${encodeURIComponent(buscar)}` : ''}`),
    placeholderData: (anterior) => anterior,
  })
}

export function useCliente(slug: string, id: string | null) {
  return useQuery({ queryKey: ['panel', slug, 'clientes', 'uno', id], queryFn: () => pedir<ClienteDetalle>(`${base(slug)}/clientes/${id}`), enabled: Boolean(id) })
}
