import { useCallback, useEffect, useState } from 'react'
import {
  borrarAsignacion,
  cambiarAsignacion,
  casosDisponibles,
  cerrarAsignacion,
  crearAsignacion,
  listarAsignaciones,
  urlCsvAsignacion,
  verAsignacion,
} from '../api.js'
import { formatoFecha } from './MiCuenta.jsx'

const NIVELES = { 1: 'Básico', 2: 'Intermedio', 3: 'Avanzado' }
const ESTADOS = { proximamente: 'Aún no abre', abierta: 'Abierta', cerrada: 'Cerrada' }
const ESTADO_ESTUDIANTE = { entregado: 'Entregó', en_curso: 'En curso', sin_iniciar: 'Sin iniciar' }

/** `datetime-local` (hora local, sin zona) → segundos Unix; vacío → null. */
const aSegundos = (valor) => (valor ? Math.floor(new Date(valor).getTime() / 1000) : null)
/** Segundos Unix → valor de un `datetime-local`. */
const aCampo = (ts) => {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const dos = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}T${dos(d.getHours())}:${dos(d.getMinutes())}`
}

/** Pestaña «Tareas» de un grupo: crear tareas y exámenes, y seguir quién entregó. */
export default function Tareas({ grupoId }) {
  const [asignaciones, setAsignaciones] = useState(null)
  const [abierta, setAbierta] = useState(null)
  const [creando, setCreando] = useState(false)
  const [error, setError] = useState('')

  const cargar = useCallback(async () => {
    try {
      setAsignaciones((await listarAsignaciones(grupoId)).asignaciones)
    } catch (e) {
      setError(e.message)
    }
  }, [grupoId])

  useEffect(() => {
    cargar()
  }, [cargar])

  if (abierta) return <DetalleTarea id={abierta} onVolver={() => { setAbierta(null); cargar() }} />
  if (creando) return <FormularioTarea grupoId={grupoId} onListo={() => { setCreando(false); cargar() }} onCancelar={() => setCreando(false)} />

  return (
    <>
      {error && <div className="error" role="alert">{error}</div>}
      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        <button type="button" className="btn primary" onClick={() => setCreando(true)}>
          <i className="bi bi-plus-lg" /> Nueva tarea o examen
        </button>
      </div>
      {asignaciones === null ? (
        <p className="cuenta-ayuda">Cargando…</p>
      ) : asignaciones.length === 0 ? (
        <p className="cuenta-ayuda">Aún no hay tareas. Crea una: tus estudiantes la verán en «Mi cuenta».</p>
      ) : (
        <div className="docente-grupos">
          {asignaciones.map((a) => (
            <article key={a.id} className={`docente-grupo ${a.estado === 'cerrada' ? 'archivado' : ''}`}>
              <h3>{a.titulo}</h3>
              <p>
                <span className="chip">{a.modo === 'examen' ? 'Examen' : 'Práctica'}</span>{' '}
                <span className="chip">{ESTADOS[a.estado]}</span> <span className="chip">{a.tipo === 'urgencias' ? 'Urgencias' : NIVELES[a.nivel]}</span>
              </p>
              <p className="cuenta-ayuda">
                {a.cierra_en ? `${a.estado === 'cerrada' ? 'Cerró' : 'Cierra'} ${formatoFecha(a.cierra_en)}` : 'Sin fecha de cierre'}
              </p>
              <p className="cuenta-ayuda">Entregaron {a.entregaron} de {a.estudiantes}</p>
              <button type="button" className="btn" onClick={() => setAbierta(a.id)}>Abrir</button>
            </article>
          ))}
        </div>
      )}
    </>
  )
}

function FormularioTarea({ grupoId, onListo, onCancelar }) {
  const [casos, setCasos] = useState([])
  const [titulo, setTitulo] = useState('')
  const [modo, setModo] = useState('practica')
  const [nivel, setNivel] = useState(1)
  const [casoId, setCasoId] = useState('')
  const [abre, setAbre] = useState('')
  const [cierra, setCierra] = useState('')
  const [intentos, setIntentos] = useState(1)
  const [tiempo, setTiempo] = useState('')
  const [alCierre, setAlCierre] = useState(false)
  const [peso, setPeso] = useState(1)
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    casosDisponibles().then((r) => setCasos(r.casos)).catch((e) => setError(e.message))
  }, [])

  const examen = modo === 'examen'
  const casosDelNivel = casos.filter((c) => c.tipo !== 'urgencias' && c.dificultad <= nivel)
  const casosUrgencias = casos.filter((c) => c.tipo === 'urgencias')
  const esUrgencias = casos.find((c) => c.id === casoId)?.tipo === 'urgencias'

  function cambiarModo(nuevo) {
    setModo(nuevo)
    setAlCierre(nuevo === 'examen') // en un examen, lo normal es no adelantar resultados
    if (nuevo !== 'examen') setTiempo('')
  }

  function cambiarNivel(n) {
    setNivel(n)
    const caso = casos.find((c) => c.id === casoId)
    if (caso && caso.dificultad > n) setCasoId('')
  }

  async function enviar(e) {
    e.preventDefault()
    setError('')
    setEnviando(true)
    try {
      await crearAsignacion(grupoId, {
        titulo,
        modo,
        nivel: esUrgencias ? 1 : nivel,
        caso_id: casoId || null,
        abre_en: aSegundos(abre),
        cierra_en: aSegundos(cierra),
        intentos_max: Number(intentos),
        tiempo_limite_min: examen && !esUrgencias && tiempo ? Number(tiempo) : null,
        resultado_al_cierre: alCierre,
        peso: Number(peso) || 1,
      })
      onListo()
    } catch (err) {
      setError(err.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <form onSubmit={enviar} className="cuenta-form tarea-form" aria-label="Nueva tarea">
      <h3>Nueva tarea o examen</h3>
      <div className="form-group">
        <label htmlFor="t-titulo">Título</label>
        <input id="t-titulo" type="text" value={titulo} onChange={(e) => setTitulo(e.target.value)} maxLength={100} required minLength={2} placeholder="Ej.: Primer parcial de semiología" />
      </div>

      <fieldset className="tarea-opciones">
        <legend>Tipo</legend>
        <label><input type="radio" name="t-modo" checked={!examen} onChange={() => cambiarModo('practica')} /> Práctica (con guía y pistas del nivel)</label>
        <label><input type="radio" name="t-modo" checked={examen} onChange={() => cambiarModo('examen')} /> Examen (sin pistas ni guía, con tiempo y resultado al cierre)</label>
      </fieldset>

      <div className="tarea-fila">
        <div className="form-group">
          <label htmlFor="t-nivel">Nivel</label>
          <select id="t-nivel" value={nivel} disabled={esUrgencias} onChange={(e) => cambiarNivel(Number(e.target.value))}>
            {[1, 2, 3].map((n) => <option key={n} value={n}>{n} · {NIVELES[n]}</option>)}
          </select>
        </div>
        <div className="form-group">
          <label htmlFor="t-caso">Caso</label>
          <select id="t-caso" value={casoId} onChange={(e) => setCasoId(e.target.value)}>
            <option value="">Al azar (uno distinto para cada estudiante)</option>
            <optgroup label="Consulta">
              {casosDelNivel.map((c) => <option key={c.id} value={c.id}>{c.propio ? `${c.titulo} · mi caso` : c.nombre} (dificultad {c.dificultad})</option>)}
            </optgroup>
            {casosUrgencias.length > 0 && (
              <optgroup label="Urgencias (triaje con reloj)">
                {casosUrgencias.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
              </optgroup>
            )}
          </select>
        </div>
      </div>

      <div className="tarea-fila">
        <div className="form-group">
          <label htmlFor="t-abre">Abre (opcional)</label>
          <input id="t-abre" type="datetime-local" value={abre} onChange={(e) => setAbre(e.target.value)} />
        </div>
        <div className="form-group">
          <label htmlFor="t-cierra">Cierra (opcional)</label>
          <input id="t-cierra" type="datetime-local" value={cierra} onChange={(e) => setCierra(e.target.value)} />
        </div>
      </div>

      <div className="tarea-fila">
        <div className="form-group">
          <label htmlFor="t-intentos">Intentos</label>
          <input id="t-intentos" type="number" min={1} max={10} value={intentos} onChange={(e) => setIntentos(e.target.value)} required />
          <small className="cuenta-ayuda">Cuenta el mejor.</small>
        </div>
        <div className="form-group">
          <label htmlFor="t-peso">Peso en la nota final</label>
          <input id="t-peso" type="number" min={1} max={100} value={peso} onChange={(e) => setPeso(e.target.value)} required />
          <small className="cuenta-ayuda">Un examen de peso 3 vale el triple que una tarea de peso 1.</small>
        </div>
        {examen && !esUrgencias && (
          <div className="form-group">
            <label htmlFor="t-tiempo">Minutos para entrevistar (opcional)</label>
            <input id="t-tiempo" type="number" min={5} max={240} value={tiempo} onChange={(e) => setTiempo(e.target.value)} placeholder="Sin límite" />
            <small className="cuenta-ayuda">Al acabarse, el chat se cierra y solo pueden entregar.</small>
          </div>
        )}
      </div>

      {esUrgencias && (
        <p className="cuenta-ayuda">
          En urgencias el nivel, el reloj (unos minutos desde que el estudiante empieza), el límite de preguntas y la ausencia de pistas
          los fija el propio caso, y el servidor los aplica. El estudiante decide la prioridad y la acción.
        </p>
      )}

      <label className="cuenta-check">
        <input type="checkbox" checked={alCierre} onChange={(e) => setAlCierre(e.target.checked)} />
        El estudiante ve su resultado solo cuando cierre el plazo (cierra a mano con «Cerrar plazo ahora» si no pones fecha)
      </label>
      {examen && <p className="cuenta-ayuda">En un examen las explicaciones («¿Por qué?») también se publican al cierre.</p>}

      {error && <div className="error" role="alert">{error}</div>}
      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        <button className="btn primary" disabled={enviando || titulo.trim().length < 2}>{enviando ? 'Creando…' : 'Crear'}</button>
        <button type="button" className="btn" onClick={onCancelar}>Cancelar</button>
      </div>
    </form>
  )
}

function DetalleTarea({ id, onVolver }) {
  const [datos, setDatos] = useState(null)
  const [cierre, setCierre] = useState('')
  const [pesoNuevo, setPesoNuevo] = useState(1)
  const [error, setError] = useState('')
  const [aviso, setAviso] = useState('')

  const cargar = useCallback(async () => {
    try {
      const d = await verAsignacion(id)
      setDatos(d)
      setCierre(aCampo(d.asignacion.cierra_en))
      setPesoNuevo(d.asignacion.peso)
    } catch (e) {
      setError(e.message)
    }
  }, [id])

  useEffect(() => {
    cargar()
  }, [cargar])

  async function accion(fn, texto) {
    setError('')
    setAviso('')
    try {
      await fn()
      setAviso(texto)
      cargar()
    } catch (e) {
      setError(e.message)
    }
  }

  if (!datos) {
    return (
      <>
        <button type="button" className="btn" onClick={onVolver}>← Tareas</button>
        {error ? <div className="error" role="alert">{error}</div> : <p className="cuenta-ayuda">Cargando…</p>}
      </>
    )
  }
  const { asignacion: a, resumen, estudiantes } = datos

  return (
    <>
      <button type="button" className="btn" onClick={onVolver}>← Tareas</button>
      <h3 style={{ marginTop: 14 }}>{a.titulo}</h3>
      <p>
        <span className="chip">{a.modo === 'examen' ? 'Examen' : 'Práctica'}</span> <span className="chip">{ESTADOS[a.estado]}</span>{' '}
        <span className="chip">{a.tipo === 'urgencias' ? 'Urgencias' : `Nivel ${NIVELES[a.nivel]}`}</span> <span className="chip">{datos.caso ? `Caso: ${datos.caso}` : 'Caso al azar'}</span>
      </p>
      <p className="cuenta-ayuda">
        {a.abre_en ? `Abre ${formatoFecha(a.abre_en)} · ` : ''}{a.cierra_en ? `Cierra ${formatoFecha(a.cierra_en)}` : 'Sin fecha de cierre'} ·{' '}
        {a.intentos_max} intento{a.intentos_max === 1 ? '' : 's'}{a.tiempo_limite_min ? ` · ${a.tiempo_limite_min} min` : ''}
        {a.resultado_al_cierre ? ' · resultado al cierre' : ''} · peso {a.peso}
      </p>
      {error && <div className="error" role="alert">{error}</div>}
      {aviso && <div className="info-banner" role="status">{aviso}</div>}

      <div className="docente-stats">
        <div className="stat-card"><strong>{resumen.entregaron} / {resumen.estudiantes}</strong><span>entregaron</span></div>
        <div className="stat-card"><strong>{resumen.sin_iniciar}</strong><span>sin iniciar</span></div>
        <div className="stat-card"><strong>{resumen.promedio ?? '—'}</strong><span>promedio (mejor intento)</span></div>
      </div>

      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        <a className="btn" href={urlCsvAsignacion(id)} download><i className="bi bi-download" /> Exportar (CSV)</a>
        {a.estado !== 'cerrada' && (
          <button type="button" className="btn" onClick={() => window.confirm('¿Cerrar el plazo ahora? Nadie podrá empezar y se publican los resultados diferidos.') && accion(() => cerrarAsignacion(id), 'Plazo cerrado.')}>
            Cerrar plazo ahora
          </button>
        )}
        <button type="button" className="btn" onClick={() => window.confirm('¿Borrar esta tarea? Solo se puede si nadie la empezó.') && accion(async () => { await borrarAsignacion(id); onVolver() }, 'Tarea borrada.')}>
          Borrar
        </button>
      </div>

      <form className="cuenta-unirse" onSubmit={(e) => { e.preventDefault(); accion(() => cambiarAsignacion(id, { cierra_en: aSegundos(cierre) }), 'Fecha de cierre actualizada.') }}>
        <label htmlFor="t-nuevo-cierre">Cambiar la fecha de cierre (vacío = sin fecha)</label>
        <div className="cuenta-fila">
          <input id="t-nuevo-cierre" type="datetime-local" value={cierre} onChange={(e) => setCierre(e.target.value)} />
          <button className="btn">Guardar</button>
        </div>
      </form>

      <form className="cuenta-unirse" onSubmit={(e) => { e.preventDefault(); accion(() => cambiarAsignacion(id, { peso: Number(pesoNuevo) }), 'Peso actualizado.') }}>
        <label htmlFor="t-nuevo-peso">Peso en la nota final</label>
        <div className="cuenta-fila">
          <input id="t-nuevo-peso" type="number" min={1} max={100} value={pesoNuevo} onChange={(e) => setPesoNuevo(e.target.value)} required />
          <button className="btn">Guardar</button>
        </div>
      </form>

      {estudiantes.length === 0 ? (
        <p className="cuenta-ayuda">Este grupo no tiene estudiantes todavía.</p>
      ) : (
        <div className="tabla-envoltura">
          <table className="tabla">
            <thead><tr><th>Estudiante</th><th>Estado</th><th>Intentos</th><th>Mejor</th><th>Último</th><th>Entregó</th></tr></thead>
            <tbody>
              {estudiantes.map((e) => (
                <tr key={e.id}>
                  <td>{e.nombre}</td>
                  <td>
                    {ESTADO_ESTUDIANTE[e.estado]}
                    {e.tiempo_agotado && <span className="chip" title="Entregó después de acabarse el tiempo"> fuera de tiempo</span>}
                  </td>
                  <td>{e.intentos}</td><td>{e.mejor ?? '—'}</td><td>{e.ultimo ?? '—'}</td><td>{formatoFecha(e.entregado_en)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  )
}
