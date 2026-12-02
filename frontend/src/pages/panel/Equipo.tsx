import { KeyRound } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { type GrupoDePermisos, type Integrante, useCambiarIntegrante, useCatalogoDePermisos, useEquipo, useInvitarEmpleado, useNuevoLink } from '../../api/panel'
import { Aviso, Boton, Campo, CopiarLink, Tarjeta } from '../../components/ui/Formulario'
import { EncabezadoSeccion } from './EncabezadoSeccion'

export default function Equipo() {
  const { slug = '' } = useParams()
  const equipo = useEquipo(slug)
  const catalogo = useCatalogoDePermisos(slug)
  const invitar = useInvitarEmpleado(slug)
  const [email, setEmail] = useState('')
  const [permisos, setPermisos] = useState<string[] | null>(null)
  const [link, setLink] = useState<{ email: string; link: string } | null>(null)
  // Arranca con los permisos de siempre (agenda y cobrar en la cancha).
  const elegidos = permisos ?? catalogo.data?.flatMap((g) => g.por_defecto) ?? []

  function enviar(e: FormEvent) {
    e.preventDefault()
    invitar.mutate(
      { email, permisos: elegidos },
      {
        onSuccess: (r) => {
          setLink({ email: r.integrante.email, link: r.link })
          setEmail('')
          setPermisos(null)
        },
      },
    )
  }

  return (
    <div className="grid gap-6">
      <EncabezadoSeccion
        titulo="Equipo"
        bajada="Las personas que te ayudan con el complejo. Elegí qué puede hacer cada una: ver la agenda, cobrar, ver la caja, cambiar precios… Tu página, el equipo y los cobros de Mercado Pago son solo tuyos."
      />
      <Tarjeta titulo="Sumar a alguien">
        <form onSubmit={enviar} className="grid gap-4">
          <Campo etiqueta="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          {catalogo.data && <ElegirPermisos catalogo={catalogo.data} elegidos={elegidos} onCambiar={setPermisos} />}
          <div>
            <Boton type="submit" cargando={invitar.isPending}>
              Invitar
            </Boton>
          </div>
        </form>
        {invitar.error && (
          <div className="mt-3">
            <Aviso>{mensaje(invitar.error)}</Aviso>
          </div>
        )}
        {link && (
          <div className="mt-4 grid gap-3 rounded-xl bg-superficie p-4 ring-1 ring-linea">
            <Aviso tipo="ok">
              Listo. Mandale este link a <b>{link.email}</b> para que elija su contraseña.
            </Aviso>
            <CopiarLink link={link.link} />
          </div>
        )}
      </Tarjeta>
      <Tarjeta titulo="Quiénes tienen acceso">
        {equipo.error && <Aviso>{mensaje(equipo.error)}</Aviso>}
        <ul className="divide-y divide-linea">
          {equipo.data?.map((persona) => (
            <FilaIntegrante key={persona.id} slug={slug} persona={persona} catalogo={catalogo.data} />
          ))}
        </ul>
      </Tarjeta>
    </div>
  )
}

/** Los permisos por grupo, con un tilde cada uno y "todo el grupo". */
function ElegirPermisos({ catalogo, elegidos, onCambiar }: { catalogo: GrupoDePermisos[]; elegidos: string[]; onCambiar: (p: string[]) => void }) {
  const alternar = (clave: string, si: boolean) => onCambiar(si ? [...new Set([...elegidos, clave])] : elegidos.filter((p) => p !== clave))
  return (
    <fieldset className="grid gap-3">
      <legend className="mb-1 text-[13px] font-semibold">Qué puede hacer</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        {catalogo.map((g) => {
          const claves = g.permisos.map((p) => p.clave)
          const todos = claves.every((c) => elegidos.includes(c))
          return (
            <div key={g.grupo} className="grid content-start gap-1.5 rounded-xl bg-superficie p-3 ring-1 ring-linea">
              <label className="flex items-center gap-2 text-sm font-bold">
                <input
                  type="checkbox"
                  checked={todos}
                  onChange={(e) => onCambiar(e.target.checked ? [...new Set([...elegidos, ...claves])] : elegidos.filter((p) => !claves.includes(p)))}
                  className="size-4 accent-[var(--complejo)]"
                />
                {g.grupo}
              </label>
              {g.permisos.map((p) => (
                <label key={p.clave} className="flex items-start gap-2 pl-6 text-[14px]">
                  <input
                    type="checkbox"
                    checked={elegidos.includes(p.clave)}
                    onChange={(e) => alternar(p.clave, e.target.checked)}
                    className="mt-0.5 size-4 flex-none accent-[var(--complejo)]"
                  />
                  {p.texto}
                </label>
              ))}
            </div>
          )
        })}
      </div>
    </fieldset>
  )
}

function FilaIntegrante({ slug, persona, catalogo }: { slug: string; persona: Integrante; catalogo: GrupoDePermisos[] | undefined }) {
  const cambiar = useCambiarIntegrante(slug)
  const nuevoLink = useNuevoLink(slug)
  const [editando, setEditando] = useState(false)
  const [permisos, setPermisos] = useState(persona.permisos)
  const [ok, setOk] = useState(false)
  const total = catalogo?.reduce((n, g) => n + g.permisos.length, 0) ?? 0
  return (
    <li className="grid gap-3 py-3">
      <div className="flex flex-wrap items-center gap-2.5">
        <b className={persona.activo ? '' : 'text-gris line-through'}>{persona.email}</b>
        <span className="rounded-md bg-crema-oscuro px-2 py-0.5 text-xs font-semibold">{persona.rol === 'dueno' ? 'Dueño' : 'Empleado'}</span>
        {!persona.clave_definida && <span className="rounded-md bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">Invitación pendiente</span>}
        {persona.rol === 'empleado' && (
          <span className="text-sm text-gris">
            {persona.permisos.length} de {total} permisos
          </span>
        )}
        <span className="ml-auto flex flex-wrap gap-2">
          {!persona.clave_definida && (
            <Boton variante="suave" cargando={nuevoLink.isPending} onClick={() => nuevoLink.mutate(persona.id)}>
              Nuevo link
            </Boton>
          )}
          {persona.rol === 'empleado' && (
            <>
              <Boton variante="secundario" onClick={() => (setEditando(!editando), setPermisos(persona.permisos), setOk(false))}>
                <KeyRound className="size-4" aria-hidden="true" />
                Permisos
              </Boton>
              <Boton
                variante={persona.activo ? 'peligro' : 'secundario'}
                cargando={cambiar.isPending}
                onClick={() => cambiar.mutate({ id: persona.id, activo: !persona.activo })}
              >
                {persona.activo ? 'Quitar acceso' : 'Devolver acceso'}
              </Boton>
            </>
          )}
        </span>
      </div>
      {editando && catalogo && (
        <div className="grid gap-3 rounded-xl bg-crema p-3.5 ring-1 ring-linea">
          <ElegirPermisos catalogo={catalogo} elegidos={permisos} onCambiar={setPermisos} />
          <div className="flex flex-wrap items-center gap-2">
            <Boton cargando={cambiar.isPending} onClick={() => cambiar.mutate({ id: persona.id, permisos }, { onSuccess: () => (setOk(true), setEditando(false)) })}>
              Guardar permisos
            </Boton>
            <Boton variante="suave" onClick={() => setEditando(false)}>
              Cancelar
            </Boton>
          </div>
        </div>
      )}
      {ok && <Aviso tipo="ok">Listo: ya tiene los permisos nuevos (los ve al recargar el panel).</Aviso>}
      {nuevoLink.data && <CopiarLink link={nuevoLink.data.link} />}
      {(cambiar.error || nuevoLink.error) && <Aviso>{mensaje(cambiar.error ?? nuevoLink.error)}</Aviso>}
    </li>
  )
}
