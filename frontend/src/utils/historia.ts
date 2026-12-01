/**
 * Historia de Instagram (1080×1920) con los horarios libres de un día, dibujada en el
 * navegador con Canvas 2D (sin dependencias). Tres plantillas con el logo y los colores
 * del complejo: Pizarra (oscura con líneas de cancha), Clara y Con foto.
 */

import { temaComplejo } from '../theme/paleta'

export const ANCHO = 1080
export const ALTO = 1920

export type Plantilla = 'pizarra' | 'clara' | 'foto'

export type DatosDeHistoria = {
  complejo: string
  slug: string
  fecha: string // YYYY-MM-DD
  color: string
  diaEspecial: string | null
  canchas: { nombre: string; deporte: string; libres: string[] }[]
}

const TITULO = "'Big Shoulders Display', 'Arial Narrow', Impact, sans-serif"
const TEXTO = "'Instrument Sans', system-ui, sans-serif"
const NUMEROS = "'Archivo', 'Arial Narrow', system-ui, sans-serif"

/** Espera las tipografías de la marca antes de dibujar (si no, el canvas usa otras). */
export async function cargarTipografias(): Promise<void> {
  if (!('fonts' in document)) return
  await Promise.allSettled([
    document.fonts.load(`800 120px ${TITULO}`),
    document.fonts.load(`600 40px ${TEXTO}`),
    document.fonts.load(`700 40px ${NUMEROS}`),
  ])
}

/** Una imagen que se puede dibujar sin "ensuciar" el canvas (CORS), o null si no carga. */
export function cargarImagen(src: string | null | undefined): Promise<HTMLImageElement | null> {
  if (!src) return Promise.resolve(null)
  return new Promise((resolver) => {
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.onload = () => resolver(img)
    img.onerror = () => resolver(null)
    img.src = src
  })
}

function fechaGrande(iso: string): string {
  const [a, m, d] = iso.split('-').map(Number)
  return new Date(a, m - 1, d).toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long' }).toUpperCase()
}

function cubrir(ctx: CanvasRenderingContext2D, img: HTMLImageElement) {
  const escala = Math.max(ANCHO / img.width, ALTO / img.height)
  const w = img.width * escala
  const h = img.height * escala
  ctx.drawImage(img, (ANCHO - w) / 2, (ALTO - h) / 2, w, h)
}

function redondeado(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath()
  ctx.roundRect(x, y, w, h, r)
}

/** Líneas de una cancha vista desde arriba, muy suaves, de fondo. */
function lineasDeCancha(ctx: CanvasRenderingContext2D, color: string) {
  ctx.save()
  ctx.strokeStyle = color
  ctx.globalAlpha = 0.14
  ctx.lineWidth = 6
  ctx.strokeRect(70, 70, ANCHO - 140, ALTO - 140)
  ctx.beginPath()
  ctx.moveTo(70, ALTO / 2)
  ctx.lineTo(ANCHO - 70, ALTO / 2)
  ctx.stroke()
  ctx.beginPath()
  ctx.arc(ANCHO / 2, ALTO / 2, 170, 0, Math.PI * 2)
  ctx.stroke()
  ctx.strokeRect(ANCHO / 2 - 240, 70, 480, 260)
  ctx.strokeRect(ANCHO / 2 - 240, ALTO - 330, 480, 260)
  ctx.restore()
}

/** Las canchas del mismo deporte con los mismos horarios van juntas: "Canchas 1, 2 y 3". */
function agrupar(canchas: DatosDeHistoria['canchas']): DatosDeHistoria['canchas'] {
  const grupos = new Map<string, DatosDeHistoria['canchas']>()
  for (const c of canchas) {
    const clave = `${c.deporte}|${c.libres.join(',')}`
    grupos.set(clave, [...(grupos.get(clave) ?? []), c])
  }
  return [...grupos.values()].map((grupo) => ({ ...grupo[0], nombre: nombres(grupo.map((c) => c.nombre)) }))
}

function nombres(lista: string[]): string {
  if (lista.length === 1) return lista[0]
  const y = (partes: string[]) => `${partes.slice(0, -1).join(', ')} y ${partes[partes.length - 1]}`
  // "Cancha 1", "Cancha 2" -> "Canchas 1 y 2".
  const numeradas = lista.map((n) => /^(.*\S)\s+(\d+)$/.exec(n))
  const prefijo = numeradas[0]?.[1]
  if (prefijo && numeradas.every((m) => m && m[1] === prefijo)) {
    return `${prefijo}s ${y(numeradas.map((m) => m![2]))}`
  }
  return y(lista)
}

type Colores = { fondo: string; texto: string; tenue: string; acento: string; sobreAcento: string; chip: string; chipTexto: string }

function colores(plantilla: Plantilla, color: string): Colores {
  const tema = temaComplejo(color)
  if (plantilla === 'clara') {
    return { fondo: '#F6F1E6', texto: '#14231A', tenue: '#5D6660', acento: tema.texto, sobreAcento: tema.sobre, chip: tema.complejo, chipTexto: tema.sobre }
  }
  return { fondo: '#14231A', texto: '#F6F1E6', tenue: 'rgba(246,241,230,.72)', acento: tema.textoOscuro, sobreAcento: tema.sobre, chip: tema.complejo, chipTexto: tema.sobre }
}

/** Dibuja la historia completa en `canvas` (que tiene que medir 1080×1920). */
export function dibujarHistoria(
  canvas: HTMLCanvasElement,
  datos: DatosDeHistoria,
  plantilla: Plantilla,
  imagenes: { logo: HTMLImageElement | null; fondo: HTMLImageElement | null },
) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const c = colores(plantilla, datos.color)

  // Fondo.
  ctx.fillStyle = c.fondo
  ctx.fillRect(0, 0, ANCHO, ALTO)
  if (plantilla === 'foto' && imagenes.fondo) {
    cubrir(ctx, imagenes.fondo)
    const sombra = ctx.createLinearGradient(0, 0, 0, ALTO)
    sombra.addColorStop(0, 'rgba(10,16,12,.55)')
    sombra.addColorStop(0.35, 'rgba(10,16,12,.78)')
    sombra.addColorStop(1, 'rgba(10,16,12,.92)')
    ctx.fillStyle = sombra
    ctx.fillRect(0, 0, ANCHO, ALTO)
  } else {
    lineasDeCancha(ctx, plantilla === 'clara' ? '#14231A' : datos.color)
  }

  // Encabezado: logo y nombre.
  let y = 150
  const xTexto = imagenes.logo ? 250 : 90
  if (imagenes.logo) {
    ctx.save()
    redondeado(ctx, 90, y - 70, 140, 140, 34)
    ctx.clip()
    ctx.fillStyle = '#fff'
    ctx.fillRect(90, y - 70, 140, 140)
    const escala = Math.min(140 / imagenes.logo.width, 140 / imagenes.logo.height)
    const w = imagenes.logo.width * escala
    const h = imagenes.logo.height * escala
    ctx.drawImage(imagenes.logo, 90 + (140 - w) / 2, y - 70 + (140 - h) / 2, w, h)
    ctx.restore()
  }
  ctx.fillStyle = c.texto
  ctx.textBaseline = 'middle'
  ctx.font = `700 52px ${TEXTO}`
  ctx.fillText(datos.complejo, xTexto, y, ANCHO - xTexto - 80)

  // Título y fecha.
  y = 400
  ctx.textBaseline = 'alphabetic'
  ctx.fillStyle = c.texto
  ctx.font = `800 170px ${TITULO}`
  ctx.fillText('TURNOS', 84, y)
  ctx.fillStyle = c.acento
  ctx.fillText('LIBRES', 84, y + 150)
  ctx.fillStyle = c.texto
  ctx.font = `700 46px ${NUMEROS}`
  ctx.fillText(fechaGrande(datos.fecha), 90, y + 230, ANCHO - 180)
  if (datos.diaEspecial) {
    ctx.fillStyle = c.tenue
    ctx.font = `600 36px ${TEXTO}`
    ctx.fillText(datos.diaEspecial, 90, y + 285, ANCHO - 180)
  }

  // Canchas con sus horarios: se achica todo hasta que entre.
  const inicio = datos.diaEspecial ? y + 345 : y + 300
  const fin = ALTO - 230
  const canchas = agrupar(datos.canchas.filter((k) => k.libres.length > 0))
  const escalas = [
    { titulo: 46, chip: 92, fuente: 44, gap: 18, separacion: 56, porFila: 5 },
    { titulo: 40, chip: 78, fuente: 38, gap: 14, separacion: 42, porFila: 6 },
    { titulo: 34, chip: 64, fuente: 32, gap: 12, separacion: 30, porFila: 7 },
    { titulo: 30, chip: 54, fuente: 27, gap: 10, separacion: 22, porFila: 8 },
  ]
  const alto = (e: (typeof escalas)[number], filasPorCancha: number[]) =>
    filasPorCancha.reduce((total, filas) => total + e.titulo + 22 + filas * (e.chip + e.gap) + e.separacion, 0)
  let escala = escalas[escalas.length - 1]
  let maxFilas = Infinity
  for (const e of escalas) {
    if (alto(e, canchas.map((k) => Math.ceil(k.libres.length / e.porFila))) <= fin - inicio) {
      escala = e
      break
    }
  }
  // Si ni la más chica entra, se limita la cantidad de filas por cancha.
  while (alto(escala, canchas.map((k) => Math.min(maxFilas === Infinity ? 99 : maxFilas, Math.ceil(k.libres.length / escala.porFila)))) > fin - inicio && maxFilas > 1) {
    maxFilas = maxFilas === Infinity ? 4 : maxFilas - 1
  }

  y = inicio
  if (canchas.length === 0) {
    ctx.fillStyle = c.texto
    ctx.font = `700 64px ${TEXTO}`
    ctx.fillText('¡Está todo reservado!', 90, y + 80)
    ctx.fillStyle = c.tenue
    ctx.font = `500 40px ${TEXTO}`
    ctx.fillText('Mirá otros días en nuestra página.', 90, y + 150)
  }
  const anchoChip = (ANCHO - 180 - escala.gap * (escala.porFila - 1)) / escala.porFila
  for (const cancha of canchas) {
    ctx.fillStyle = c.texto
    ctx.font = `700 ${escala.titulo}px ${TEXTO}`
    ctx.fillText(`${cancha.nombre} · ${cancha.deporte}`, 90, y + escala.titulo, ANCHO - 180)
    y += escala.titulo + 22
    const filas = Math.ceil(cancha.libres.length / escala.porFila)
    const visibles = maxFilas === Infinity || filas <= maxFilas ? cancha.libres : cancha.libres.slice(0, maxFilas * escala.porFila - 1)
    const sobran = cancha.libres.length - visibles.length
    const chips = sobran > 0 ? [...visibles, `+${sobran}`] : visibles
    chips.forEach((hora, i) => {
      const x = 90 + (i % escala.porFila) * (anchoChip + escala.gap)
      const yChip = y + Math.floor(i / escala.porFila) * (escala.chip + escala.gap)
      redondeado(ctx, x, yChip, anchoChip, escala.chip, escala.chip / 2.6)
      ctx.fillStyle = c.chip
      ctx.fill()
      ctx.fillStyle = c.chipTexto
      ctx.font = `700 ${escala.fuente}px ${NUMEROS}`
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'
      ctx.fillText(hora, x + anchoChip / 2, yChip + escala.chip / 2 + 2)
      ctx.textAlign = 'left'
      ctx.textBaseline = 'alphabetic'
    })
    y += Math.ceil(chips.length / escala.porFila) * (escala.chip + escala.gap) + escala.separacion
  }

  // Pie: dónde reservar.
  redondeado(ctx, 90, ALTO - 200, ANCHO - 180, 120, 60)
  ctx.fillStyle = plantilla === 'clara' ? '#14231A' : '#F6F1E6'
  ctx.fill()
  ctx.fillStyle = plantilla === 'clara' ? '#F6F1E6' : '#14231A'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.font = `700 40px ${TEXTO}`
  ctx.fillText(`Reservá en haycanchas.com.ar/${datos.slug}`, ANCHO / 2, ALTO - 140, ANCHO - 240)
  ctx.textAlign = 'left'
  ctx.textBaseline = 'alphabetic'
}
