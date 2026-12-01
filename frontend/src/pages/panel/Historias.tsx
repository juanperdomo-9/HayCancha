import { useQuery } from '@tanstack/react-query'
import { Download, ImageUp, RefreshCw, Share2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router'

import { mensaje, pedir } from '../../api/client'
import { Aviso, Boton, Tarjeta } from '../../components/ui/Formulario'
import { ALTO, ANCHO, cargarImagen, cargarTipografias, dibujarHistoria, type Plantilla } from '../../utils/historia'
import { EncabezadoSeccion } from './EncabezadoSeccion'

type ParaHistoria = {
  fecha: string
  complejo: string
  slug: string
  logo_url: string | null
  portada_url: string | null
  color_primario: string
  dia_especial: string | null
  canchas: { id: string; nombre: string; deporte: string; libres: string[] }[]
}

const PLANTILLAS: [Plantilla, string][] = [
  ['pizarra', 'Pizarra'],
  ['clara', 'Clara'],
  ['foto', 'Con foto'],
]

function proximosDias(): { iso: string; texto: string }[] {
  const hoy = new Date()
  return Array.from({ length: 8 }, (_, i) => {
    const d = new Date(hoy.getFullYear(), hoy.getMonth(), hoy.getDate() + i)
    const texto = i === 0 ? 'Hoy' : i === 1 ? 'Mañana' : d.toLocaleDateString('es-AR', { weekday: 'short', day: 'numeric' })
    return { iso: d.toLocaleDateString('sv-SE'), texto }
  })
}

/** Una historia de Instagram o WhatsApp con los horarios libres reales, lista en segundos. */
export default function Historias() {
  const { slug = '' } = useParams()
  const [dias] = useState(proximosDias)
  const [fecha, setFecha] = useState(dias[0].iso)
  const [plantilla, setPlantilla] = useState<Plantilla>('pizarra')
  const [ocultas, setOcultas] = useState<string[]>([])
  const [fondoPropio, setFondoPropio] = useState<string | null>(null)
  const [aviso, setAviso] = useState<string | null>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const datos = useQuery({
    queryKey: ['panel', slug, 'historia', fecha],
    queryFn: () => pedir<ParaHistoria>(`/panel/${slug}/historia?fecha=${fecha}`),
    refetchOnWindowFocus: true,
  })

  // Se redibuja cada vez que cambian los datos o las opciones.
  useEffect(() => {
    const d = datos.data
    if (!d || !canvas.current) return
    let vigente = true
    ;(async () => {
      await cargarTipografias()
      const [logo, fondo] = await Promise.all([cargarImagen(d.logo_url), cargarImagen(fondoPropio ?? d.portada_url)])
      if (!vigente || !canvas.current) return
      dibujarHistoria(
        canvas.current,
        {
          complejo: d.complejo,
          slug: d.slug,
          fecha: d.fecha,
          color: d.color_primario,
          diaEspecial: d.dia_especial,
          canchas: d.canchas.filter((c) => !ocultas.includes(c.id)),
        },
        plantilla,
        { logo, fondo },
      )
    })()
    return () => {
      vigente = false
    }
  }, [datos.data, plantilla, ocultas, fondoPropio])

  function archivo(): Promise<File | null> {
    return new Promise((resolver) => {
      if (!canvas.current) return resolver(null)
      try {
        canvas.current.toBlob((blob) => resolver(blob ? new File([blob], `turnos-libres-${fecha}.png`, { type: 'image/png' }) : null), 'image/png')
      } catch {
        // Una imagen de otro sitio sin permiso (CORS) bloquea la exportación.
        resolver(null)
      }
    })
  }

  async function descargar() {
    const png = await archivo()
    if (!png) return setAviso('No se pudo armar la imagen. Probá con otra plantilla o sin foto de fondo.')
    const url = URL.createObjectURL(png)
    const a = document.createElement('a')
    a.href = url
    a.download = png.name
    a.click()
    URL.revokeObjectURL(url)
  }

  async function compartir() {
    const png = await archivo()
    if (!png) return setAviso('No se pudo armar la imagen. Probá con otra plantilla o sin foto de fondo.')
    if (navigator.canShare?.({ files: [png] })) {
      try {
        await navigator.share({ files: [png], title: 'Turnos libres' })
      } catch {
        // Cerró el menú de compartir: no pasa nada.
      }
    } else {
      setAviso('Este navegador no comparte imágenes: descargala y subila a tu historia.')
      await descargar()
    }
  }

  const sinLibres = datos.data?.canchas.every((c) => c.libres.length === 0)

  return (
    <div className="grid gap-6">
      <EncabezadoSeccion
        titulo="Historias"
        bajada="Una imagen para tu historia de Instagram o WhatsApp con los horarios libres de verdad: los reservados, bloqueados o cerrados no aparecen."
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_auto] lg:items-start">
        <div className="grid gap-4">
          <Tarjeta titulo="Día">
            <div className="mt-2 flex flex-wrap gap-2">
              {dias.map((d) => (
                <button
                  key={d.iso}
                  type="button"
                  aria-pressed={fecha === d.iso}
                  onClick={() => setFecha(d.iso)}
                  className="rounded-full bg-superficie px-3.5 py-2 text-sm font-semibold ring-1 ring-linea aria-pressed:bg-noche aria-pressed:text-crema aria-pressed:ring-noche"
                >
                  {d.texto}
                </button>
              ))}
            </div>
          </Tarjeta>
          <Tarjeta titulo="Canchas">
            <div className="mt-2 grid gap-1.5">
              {datos.data?.canchas.map((c) => (
                <label key={c.id} className="flex items-center gap-2 text-[15px]">
                  <input
                    type="checkbox"
                    checked={!ocultas.includes(c.id)}
                    onChange={(e) => setOcultas(e.target.checked ? ocultas.filter((i) => i !== c.id) : [...ocultas, c.id])}
                    className="size-4 accent-[var(--complejo)]"
                  />
                  {c.nombre} <span className="text-gris">· {c.libres.length ? `${c.libres.length} libres` : 'completa'}</span>
                </label>
              ))}
            </div>
          </Tarjeta>
          <Tarjeta titulo="Plantilla">
            <div className="mt-2 flex flex-wrap gap-2">
              {PLANTILLAS.map(([valor, texto]) => (
                <button
                  key={valor}
                  type="button"
                  aria-pressed={plantilla === valor}
                  onClick={() => setPlantilla(valor)}
                  className="rounded-xl bg-superficie px-4 py-2.5 text-sm font-semibold ring-1 ring-linea aria-pressed:ring-2 aria-pressed:ring-complejo"
                >
                  {texto}
                </button>
              ))}
            </div>
            {plantilla === 'foto' && (
              <label className="mt-3 inline-flex cursor-pointer items-center gap-2 text-sm font-semibold text-cesped">
                <ImageUp className="size-4" aria-hidden="true" />
                {fondoPropio ? 'Cambiar la foto de fondo' : 'Usar otra foto de fondo (si no, va la portada)'}
                <input
                  type="file"
                  accept="image/*"
                  className="sr-only"
                  onChange={(e) => {
                    const f = e.target.files?.[0]
                    if (f) setFondoPropio(URL.createObjectURL(f))
                  }}
                />
              </label>
            )}
          </Tarjeta>
          {datos.error && <Aviso>{mensaje(datos.error)}</Aviso>}
          {sinLibres && <Aviso tipo="info">Ese día no quedan horarios libres: la imagen lo dice.</Aviso>}
          {aviso && <Aviso tipo="info">{aviso}</Aviso>}
        </div>

        <div className="grid justify-items-center gap-3">
          <canvas
            ref={canvas}
            width={ANCHO}
            height={ALTO}
            aria-label="Vista previa de la historia"
            className="w-full max-w-[340px] rounded-2xl shadow-[0_30px_60px_-30px_rgba(0,0,0,.45)] ring-1 ring-linea"
          />
          <div className="flex flex-wrap justify-center gap-2">
            <Boton onClick={compartir}>
              <Share2 className="size-4" aria-hidden="true" />
              Compartir
            </Boton>
            <Boton variante="secundario" onClick={descargar}>
              <Download className="size-4" aria-hidden="true" />
              Descargar
            </Boton>
            <Boton variante="suave" cargando={datos.isFetching} onClick={() => datos.refetch()}>
              <RefreshCw className="size-4" aria-hidden="true" />
              Actualizar
            </Boton>
          </div>
        </div>
      </div>
    </div>
  )
}
