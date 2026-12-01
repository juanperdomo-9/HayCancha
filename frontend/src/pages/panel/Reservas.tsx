import { Plus, X } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useParams } from 'react-router'

import { mensaje } from '../../api/client'
import { type Configuracion, useConfiguracion, useGuardarConfiguracion } from '../../api/panel'
import { Aviso, Boton, Campo, Tarjeta } from '../../components/ui/Formulario'
import { plata } from '../../utils/formato'
import { EncabezadoSeccion } from './EncabezadoSeccion'

const TURNO_DE_EJEMPLO = 85000

// Las más comunes, para cargarlas con un toque.
const REGLAS_SUGERIDAS = [
  'No se permiten bebidas alcohólicas',
  'Prohibido jugar con botines de fútbol 11 (tapones) en el sintético',
  'El saldo se paga solo en efectivo',
  'Llegá 10 minutos antes: el turno termina a horario',
  'Prohibido fumar dentro de las canchas',
  'No se permiten mascotas',
]
const MAX_REGLAS = 12

export default function Reservas() {
  const { slug = '' } = useParams()
  const configuracion = useConfiguracion(slug)
  if (configuracion.error) return <Aviso>{mensaje(configuracion.error)}</Aviso>
  if (!configuracion.data) return <p className="text-gris">Cargando…</p>
  return <FormularioReservas slug={slug} configuracion={configuracion.data} />
}

function FormularioReservas({ slug, configuracion: c }: { slug: string; configuracion: Configuracion }) {
  const guardar = useGuardarConfiguracion(slug)
  const [datos, setDatos] = useState({
    sena_tipo: c.sena_tipo,
    sena_valor: String(Number(c.sena_valor)),
    cargo_servicio_pct: String(Number(c.cargo_servicio_pct ?? 0)),
    cargo_dentro_de_sena: Boolean(c.cargo_dentro_de_sena),
    sin_sena: Boolean(c.sin_sena),
    tf_horas_para_liberar: String(c.tf_horas_para_liberar ?? 12),
    tf_max_liberaciones_mes: String(c.tf_max_liberaciones_mes ?? 2),
    tf_max_faltas: String(c.tf_max_faltas ?? 0),
    tf_al_limite: c.tf_al_limite ?? 'avisar',
    tf_cambio_de_horario: c.tf_cambio_de_horario ?? true,
    tf_condiciones: c.tf_condiciones ?? '',
    horas_cancelacion: String(c.horas_cancelacion),
    horas_anticipacion: String(c.horas_anticipacion ?? 0),
    minutos_para_pagar: String(c.minutos_para_pagar),
  })
  const [reglas, setReglas] = useState<string[]>(c.reglas ?? [])
  const [otraRegla, setOtraRegla] = useState('')
  const [ok, setOk] = useState(false)

  function alternarRegla(regla: string) {
    setOk(false)
    setReglas((actuales) => (actuales.includes(regla) ? actuales.filter((r) => r !== regla) : [...actuales, regla].slice(0, MAX_REGLAS)))
  }

  function enviar(e: FormEvent) {
    e.preventDefault()
    setOk(false)
    guardar.mutate(
      {
        sena_tipo: datos.sena_tipo,
        sena_valor: datos.sena_valor || '0',
        cargo_servicio_pct: datos.cargo_servicio_pct || '0',
        cargo_dentro_de_sena: datos.cargo_dentro_de_sena,
        sin_sena: datos.sin_sena,
        tf_horas_para_liberar: Number(datos.tf_horas_para_liberar || 0),
        tf_max_liberaciones_mes: Number(datos.tf_max_liberaciones_mes || 0),
        tf_max_faltas: Number(datos.tf_max_faltas || 0),
        tf_al_limite: datos.tf_al_limite,
        tf_cambio_de_horario: datos.tf_cambio_de_horario,
        tf_condiciones: datos.tf_condiciones.trim() || null,
        horas_cancelacion: Number(datos.horas_cancelacion),
        horas_anticipacion: Number(datos.horas_anticipacion || 0),
        minutos_para_pagar: Number(datos.minutos_para_pagar),
        reglas,
      },
      { onSuccess: () => setOk(true) },
    )
  }

  const valor = Number(datos.sena_valor) || 0
  const senaEjemplo = datos.sena_tipo === 'porcentaje' ? (TURNO_DE_EJEMPLO * valor) / 100 : Math.min(valor, TURNO_DE_EJEMPLO)
  // Igual que en el backend: la comisión se cobra sobre el total, que se redondea a $100.
  const pct = Number(datos.cargo_servicio_pct) || 0
  const cargoEjemplo = pct > 0 && pct < 100 && senaEjemplo > 0 ? Math.ceil(senaEjemplo / (1 - pct / 100) / 100) * 100 - senaEjemplo : 0

  return (
    <form onSubmit={enviar} className="grid gap-6">
      <EncabezadoSeccion titulo="Seña y cancelación" bajada="Cuánto paga el jugador para reservar, hasta cuándo puede cancelar sin perderla y las reglas del predio." />
      <Tarjeta titulo="Seña" descripcion="Lo habitual es un 20% del turno.">
        <label className="mb-4 flex cursor-pointer items-start gap-2.5 rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
          <input
            type="checkbox"
            checked={datos.sin_sena}
            onChange={(e) => setDatos({ ...datos, sin_sena: e.target.checked })}
            className="mt-1 size-4 accent-[var(--complejo)]"
          />
          <span>
            <b className="block">No cobro seña</b>
            <span className="text-sm text-gris">
              El turno queda reservado al instante y el jugador paga todo en la cancha. Cada teléfono puede tener hasta 2 reservas por venir; al que no viene marcalo "No vino" en la agenda.
            </span>
          </span>
        </label>
        {!datos.sin_sena && (
        <div className="grid gap-4 sm:grid-cols-2">
          <fieldset className="grid gap-2">
            <legend className="mb-1.5 text-[13px] font-semibold">Tipo de seña</legend>
            {(
              [
                ['porcentaje', 'Un porcentaje del turno'],
                ['fija', 'Un monto fijo'],
              ] as const
            ).map(([tipo, texto]) => (
              <label key={tipo} className="flex cursor-pointer items-center gap-2.5 rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
                <input
                  type="radio"
                  name="sena_tipo"
                  checked={datos.sena_tipo === tipo}
                  onChange={() => setDatos({ ...datos, sena_tipo: tipo })}
                  className="accent-[var(--complejo)]"
                />
                {texto}
              </label>
            ))}
          </fieldset>
          <div className="grid content-start gap-3">
            <Campo
              etiqueta={datos.sena_tipo === 'porcentaje' ? 'Porcentaje' : 'Monto'}
              prefijo={datos.sena_tipo === 'porcentaje' ? '%' : '$'}
              type="number"
              min={0}
              max={datos.sena_tipo === 'porcentaje' ? 100 : undefined}
              inputMode="numeric"
              required
              value={datos.sena_valor}
              onChange={(e) => setDatos({ ...datos, sena_valor: e.target.value })}
            />
            <p className="rounded-xl bg-complejo-suave px-3.5 py-2.5 text-sm">
              Con un turno de {plata(TURNO_DE_EJEMPLO)}, la seña es <b className="text-complejo-texto">{plata(senaEjemplo)}</b> y el resto se paga en la cancha.
            </p>
          </div>
        </div>
        )}
      </Tarjeta>
      {!datos.sin_sena && (
      <Tarjeta
        titulo="Cargo de servicio"
        descripcion="El jugador paga la comisión de Mercado Pago encima de la seña, así te llega la seña entera. Si cancela, se le devuelve la seña pero no el cargo."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="grid content-start gap-2">
            <Campo
              etiqueta="Comisión que te cobra Mercado Pago"
              prefijo="%"
              type="number"
              min={0}
              max={30}
              step="0.01"
              inputMode="decimal"
              value={datos.cargo_servicio_pct}
              onChange={(e) => setDatos({ ...datos, cargo_servicio_pct: e.target.value })}
            />
            <p className="text-sm text-gris">7,61% es cobrando al instante (6,29% + IVA). Si en Mercado Pago elegiste otro plazo, poné tu comisión con IVA. 0: sin cargo.</p>
          </div>
          <p className="self-start rounded-xl bg-complejo-suave px-3.5 py-2.5 text-sm">
            {cargoEjemplo > 0 ? (
              <>
                Con una seña de {plata(senaEjemplo)}, el jugador paga <b className="text-complejo-texto">{plata(senaEjemplo + cargoEjemplo)}</b> ({plata(cargoEjemplo)} de cargo) y a vos te queda la seña entera.
              </>
            ) : (
              'Sin cargo: la comisión de Mercado Pago se descuenta de tu seña.'
            )}
          </p>
        </div>
        {cargoEjemplo > 0 && (
          <fieldset className="mt-4 grid gap-2">
            <legend className="mb-1.5 text-[13px] font-semibold">Cómo lo ve el jugador</legend>
            {(
              [
                [false, 'Separado', `Seña ${plata(senaEjemplo)} + cargo de servicio ${plata(cargoEjemplo)}`],
                [true, 'Dentro de la seña', `Seña ${plata(senaEjemplo + cargoEjemplo)}. En la cancha paga el turno menos ${plata(senaEjemplo)}, y si cancela a tiempo se le devuelven ${plata(senaEjemplo)}.`],
              ] as const
            ).map(([valor, titulo, texto]) => (
              <label key={titulo} className="flex cursor-pointer items-start gap-2.5 rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
                <input
                  type="radio"
                  name="cargo_dentro_de_sena"
                  checked={datos.cargo_dentro_de_sena === valor}
                  onChange={() => setDatos({ ...datos, cargo_dentro_de_sena: valor })}
                  className="mt-1 accent-[var(--complejo)]"
                />
                <span>
                  <b className="block">{titulo}</b>
                  <span className="text-sm text-gris">{texto}</span>
                </span>
              </label>
            ))}
          </fieldset>
        )}
      </Tarjeta>
      )}
      <Tarjeta
        titulo="Turnos fijos"
        descripcion="Los jugadores con turno fijo liberan una fecha o lo dejan solos desde tu página. Acá ponés las reglas."
      >
        <div className="grid gap-4 sm:grid-cols-3">
          <Campo
            etiqueta="Horas de anticipación para liberar una fecha"
            type="number"
            min={0}
            inputMode="numeric"
            value={datos.tf_horas_para_liberar}
            onChange={(e) => setDatos({ ...datos, tf_horas_para_liberar: e.target.value })}
          />
          <Campo
            etiqueta="Fechas que puede liberar por mes"
            ayuda="0: sin límite"
            type="number"
            min={0}
            inputMode="numeric"
            value={datos.tf_max_liberaciones_mes}
            onChange={(e) => setDatos({ ...datos, tf_max_liberaciones_mes: e.target.value })}
          />
          <Campo
            etiqueta="Faltas sin aviso permitidas"
            ayuda="0: sin límite"
            type="number"
            min={0}
            inputMode="numeric"
            value={datos.tf_max_faltas}
            onChange={(e) => setDatos({ ...datos, tf_max_faltas: e.target.value })}
          />
        </div>
        {Number(datos.tf_max_faltas) > 0 && (
          <fieldset className="mt-4 grid gap-2">
            <legend className="mb-1.5 text-[13px] font-semibold">Si llega a {datos.tf_max_faltas} {Number(datos.tf_max_faltas) === 1 ? 'falta' : 'faltas'}</legend>
            {(
              [
                ['avisar', 'Avisarme por email', 'El turno fijo sigue activo y vos decidís.'],
                ['dar_de_baja', 'Darle de baja el turno fijo', 'Se liberan las fechas que vienen. Lo podés reactivar desde Agenda → Fijos.'],
              ] as const
            ).map(([valor, titulo, texto]) => (
              <label key={valor} className="flex cursor-pointer items-start gap-2.5 rounded-xl bg-superficie px-3.5 py-2.5 ring-1 ring-linea has-checked:ring-2 has-checked:ring-complejo">
                <input
                  type="radio"
                  name="tf_al_limite"
                  checked={datos.tf_al_limite === valor}
                  onChange={() => setDatos({ ...datos, tf_al_limite: valor })}
                  className="mt-1 accent-[var(--complejo)]"
                />
                <span>
                  <b className="block">{titulo}</b>
                  <span className="text-sm text-gris">{texto}</span>
                </span>
              </label>
            ))}
          </fieldset>
        )}
        <label className="mt-4 flex cursor-pointer items-start gap-2.5">
          <input
            type="checkbox"
            checked={datos.tf_cambio_de_horario}
            onChange={(e) => setDatos({ ...datos, tf_cambio_de_horario: e.target.checked })}
            className="mt-1 size-4 accent-[var(--complejo)]"
          />
          <span>
            <b className="block">El jugador puede pedir un cambio de día u horario</b>
            <span className="text-sm text-gris">Te llega por email y vos decidís si lo cambiás.</span>
          </span>
        </label>
        <div className="mt-4">
          <Campo
            etiqueta="Condiciones para recuperar un turno fijo (opcional)"
            ayuda="Lo ve el jugador antes de dejarlo. Por ejemplo: «Si lo dejás, queda para el primero que lo pida»."
            maxLength={200}
            value={datos.tf_condiciones}
            onChange={(e) => setDatos({ ...datos, tf_condiciones: e.target.value })}
          />
        </div>
      </Tarjeta>
      <Tarjeta titulo="Cancelación y pago">
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo
            etiqueta="Horas de anticipación para cancelar"
            type="number"
            min={0}
            inputMode="numeric"
            required
            value={datos.horas_cancelacion}
            onChange={(e) => setDatos({ ...datos, horas_cancelacion: e.target.value })}
            ayuda={`Si cancela con más de ${datos.horas_cancelacion || '…'} horas, se le devuelve la seña. Con menos, la pierde.`}
          />
          <Campo
            etiqueta="Minutos para pagar la seña"
            type="number"
            min={1}
            max={120}
            inputMode="numeric"
            required
            value={datos.minutos_para_pagar}
            onChange={(e) => setDatos({ ...datos, minutos_para_pagar: e.target.value })}
            ayuda="Si no paga en ese tiempo, el turno se libera. Recomendamos 10."
          />
        </div>
      </Tarjeta>
      <Tarjeta titulo="Reservas de último momento">
        <Campo
          etiqueta="No aceptar reservas online con menos de estas horas de anticipación"
          type="number"
          min={0}
          max={72}
          inputMode="numeric"
          value={datos.horas_anticipacion}
          onChange={(e) => setDatos({ ...datos, horas_anticipacion: e.target.value })}
          ayuda={
            Number(datos.horas_anticipacion) > 0
              ? `Ejemplo: si son las 13:20, desde la página se puede reservar recién el turno que empieza después de las ${String((13 + Number(datos.horas_anticipacion)) % 24).padStart(2, '0')}:20. Vos igual podés cargar a mano un turno de último momento desde la agenda.`
              : 'Con 0, se puede reservar online hasta el último momento.'
          }
        />
      </Tarjeta>
      <Tarjeta titulo="Reglas del predio" descripcion="El jugador las ve en un recuadro antes de pagar la seña. Tocá las que valen en tu complejo o escribí las tuyas.">
        <div className="flex flex-wrap gap-2">
          {[...REGLAS_SUGERIDAS, ...reglas.filter((r) => !REGLAS_SUGERIDAS.includes(r))].map((regla) => (
            <button
              key={regla}
              type="button"
              aria-pressed={reglas.includes(regla)}
              onClick={() => alternarRegla(regla)}
              className="inline-flex items-center gap-1.5 rounded-full bg-superficie px-3.5 py-1.5 text-left text-sm ring-1 ring-linea aria-pressed:bg-complejo aria-pressed:text-complejo-sobre aria-pressed:ring-complejo"
            >
              {regla}
              {reglas.includes(regla) && !REGLAS_SUGERIDAS.includes(regla) && <X className="size-3.5" aria-hidden="true" />}
            </button>
          ))}
        </div>
        <div className="mt-3 flex gap-2">
          <input
            value={otraRegla}
            onChange={(e) => setOtraRegla(e.target.value)}
            maxLength={140}
            placeholder="Otra regla: Las pelotas las trae cada equipo"
            aria-label="Otra regla"
            className="w-full max-w-md rounded-[10px] border-[1.5px] border-linea bg-superficie px-3 py-2 text-[16px]"
          />
          <Boton
            variante="suave"
            disabled={!otraRegla.trim() || reglas.length >= MAX_REGLAS}
            onClick={() => {
              alternarRegla(otraRegla.trim())
              setOtraRegla('')
            }}
          >
            <Plus className="size-4" aria-hidden="true" />
            Sumar
          </Boton>
        </div>
      </Tarjeta>
      <div className="grid gap-3">
        {guardar.error && <Aviso>{mensaje(guardar.error)}</Aviso>}
        {ok && <Aviso tipo="ok">Guardado.</Aviso>}
        <Boton type="submit" cargando={guardar.isPending} className="justify-self-start px-6 py-3 text-base">
          Guardar
        </Boton>
      </div>
    </form>
  )
}
