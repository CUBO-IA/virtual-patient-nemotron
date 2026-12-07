import { useCallback, useEffect, useState } from 'react'
import {
  archivarGrupo,
  crearGrupo,
  crearInvitacion,
  estadisticasGrupo,
  listarGrupos,
  quitarEstudiante,
  resultadosGrupo,
  urlCsvGrupo,
  verGrupo,
} from '../api.js'
import { formatoFecha } from './MiCuenta.jsx'
import Tareas from './Tareas.jsx'

async function copiar(texto, avisar) {
  try {
    await navigator.clipboard.writeText(texto)
    avisar('Copiado.')
  } catch {
    avisar('No se pudo copiar: selecciónalo y cópialo a mano.')
  }
}

const SIN_DATO = '—'

/** Panel del docente: sus grupos, y por grupo el resumen, los estudiantes y los resultados. */
export default function PanelDocente({ usuario }) {
  const [grupos, setGrupos] = useState(null)
  const [abierto, setAbierto] = useState(null)
  const [nombre, setNombre] = useState('')
  const [invitacion, setInvitacion] = useState(null)
  const [aviso, setAviso] = useState('')
  const [error, setError] = useState('')

  const cargar = useCallback(async () => {
    try {
      setGrupos((await listarGrupos()).grupos)
    } catch (e) {
      setError(e.message)
    }
  }, [])

  useEffect(() => {
    cargar()
  }, [cargar])

  async function crear(e) {
    e.preventDefault()
    setError('')
    try {
      await crearGrupo(nombre)
      setNombre('')
      cargar()
    } catch (err) {
      setError(err.message)
    }
  }

  async function invitar() {
    setError('')
    try {
      setInvitacion(await crearInvitacion('docente', 7))
    } catch (err) {
      setError(err.message)
    }
  }

  if (abierto) {
    return <DetalleGrupo id={abierto} onVolver={() => { setAbierto(null); cargar() }} />
  }

  return (
    <section className="docente" aria-labelledby="docente-titulo">
      <h2 id="docente-titulo">Panel docente</h2>
      <p className="cuenta-sub">
        {usuario.nombre} · {usuario.rol === 'admin' ? 'Administrador' : 'Docente'}. Ves los resultados de tus estudiantes (no sus conversaciones) desde que se unen a tu grupo.
      </p>
      {error && <div className="error" role="alert">{error}</div>}
      {aviso && <div className="info-banner" role="status">{aviso}</div>}

      <form onSubmit={crear} className="cuenta-unirse">
        <label htmlFor="docente-nuevo">Nuevo grupo</label>
        <div className="cuenta-fila">
          <input id="docente-nuevo" type="text" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={80} placeholder="Ej.: Semiología 2026, sección A" required minLength={2} />
          <button className="btn primary" disabled={nombre.trim().length < 2}>Crear grupo</button>
        </div>
      </form>

      {grupos === null ? (
        <p className="cuenta-ayuda">Cargando…</p>
      ) : grupos.length === 0 ? (
        <p className="cuenta-ayuda">Aún no tienes grupos. Crea uno y comparte su código con tus estudiantes.</p>
      ) : (
        <div className="docente-grupos">
          {grupos.map((g) => (
            <article key={g.id} className={`docente-grupo ${g.archivado ? 'archivado' : ''}`}>
              <h3>{g.nombre} {g.archivado && <span className="chip">archivado</span>}</h3>
              {usuario.rol === 'admin' && <p className="cuenta-ayuda">Docente: {g.docente}</p>}
              <p className="docente-codigo">
                Código: <strong>{g.codigo}</strong>{' '}
                <button type="button" className="btn btn-mini" onClick={() => copiar(g.codigo, setAviso)} aria-label={`Copiar el código ${g.codigo}`}>
                  <i className="bi bi-clipboard" /> Copiar
                </button>
              </p>
              <p className="cuenta-ayuda">{g.estudiantes} estudiantes · {g.consultas} consultas</p>
              <button type="button" className="btn" onClick={() => setAbierto(g.id)}>Abrir</button>
            </article>
          ))}
        </div>
      )}

      {usuario.rol === 'admin' && (
        <div className="docente-admin">
          <h3>Invitar a otro docente</h3>
          <p className="cuenta-ayuda">Genera un código de un solo uso (vale 7 días). La persona lo escribe al crear su cuenta.</p>
          <button type="button" className="btn" onClick={invitar}>Generar código de invitación</button>
          {invitacion && (
            <p className="docente-codigo">
              <strong>{invitacion.codigo}</strong>{' '}
              <button type="button" className="btn btn-mini" onClick={() => copiar(invitacion.codigo, setAviso)}>Copiar</button>{' '}
              <span className="cuenta-ayuda">vence {formatoFecha(invitacion.expira_en)}</span>
            </p>
          )}
        </div>
      )}
    </section>
  )
}

function Barra({ texto, porcentaje, detalle }) {
  return (
    <li className="docente-barra">
      <span>{texto}</span>
      <span className="docente-barra-pista" aria-hidden="true">
        <span style={{ width: `${Math.min(100, porcentaje)}%` }} />
      </span>
      <span className="docente-barra-valor">{porcentaje} % <small>({detalle})</small></span>
    </li>
  )
}

function DetalleGrupo({ id, onVolver }) {
  const [pestana, setPestana] = useState('resumen')
  const [grupo, setGrupo] = useState(null)
  const [estudiantes, setEstudiantes] = useState([])
  const [stats, setStats] = useState(null)
  const [resultados, setResultados] = useState(null)
  const [expandido, setExpandido] = useState(null)
  const [aviso, setAviso] = useState('')
  const [error, setError] = useState('')

  const cargarGrupo = useCallback(async () => {
    try {
      const [g, s] = await Promise.all([verGrupo(id), estadisticasGrupo(id)])
      setGrupo(g.grupo)
      setEstudiantes(g.estudiantes)
      setStats(s)
    } catch (e) {
      setError(e.message)
    }
  }, [id])

  useEffect(() => {
    cargarGrupo()
  }, [cargarGrupo])

  useEffect(() => {
    if (pestana === 'resultados' && resultados === null) {
      resultadosGrupo(id).then((r) => setResultados(r.resultados)).catch((e) => setError(e.message))
    }
  }, [pestana, resultados, id])

  async function archivar() {
    try {
      await archivarGrupo(id, !grupo.archivado)
      cargarGrupo()
    } catch (e) {
      setError(e.message)
    }
  }

  async function quitar(est) {
    if (!window.confirm(`¿Quitar a ${est.nombre} del grupo? Dejarás de ver sus resultados nuevos.`)) return
    try {
      await quitarEstudiante(id, est.id)
      setResultados(null)
      cargarGrupo()
    } catch (e) {
      setError(e.message)
    }
  }

  if (!grupo) {
    return (
      <section className="docente">
        <button type="button" className="btn" onClick={onVolver}>← Mis grupos</button>
        {error ? <div className="error" role="alert">{error}</div> : <p className="cuenta-ayuda">Cargando…</p>}
      </section>
    )
  }

  return (
    <section className="docente" aria-labelledby="grupo-titulo">
      <button type="button" className="btn" onClick={onVolver}>← Mis grupos</button>
      <h2 id="grupo-titulo">{grupo.nombre} {grupo.archivado && <span className="chip">archivado</span>}</h2>
      <p className="docente-codigo">
        Código para unirse: <strong>{grupo.codigo}</strong>{' '}
        <button type="button" className="btn btn-mini" onClick={() => copiar(grupo.codigo, setAviso)}>Copiar</button>
      </p>
      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        <a className="btn" href={urlCsvGrupo(id)} download>
          <i className="bi bi-download" /> Exportar resultados (CSV)
        </a>
        <button type="button" className="btn" onClick={archivar}>{grupo.archivado ? 'Reactivar grupo' : 'Archivar grupo'}</button>
      </div>
      {error && <div className="error" role="alert">{error}</div>}
      {aviso && <div className="info-banner" role="status">{aviso}</div>}

      <div className="tabs-consulta" role="tablist" aria-label="Secciones del grupo">
        {[['resumen', 'Resumen'], ['estudiantes', `Estudiantes (${estudiantes.length})`], ['tareas', 'Tareas'], ['resultados', 'Resultados']].map(([k, t]) => (
          <button key={k} type="button" role="tab" aria-selected={pestana === k} className={`tab ${pestana === k ? 'activa' : ''}`} onClick={() => setPestana(k)}>
            {t}
          </button>
        ))}
      </div>

      {pestana === 'resumen' && stats && (
        <>
          <div className="docente-stats">
            <Dato valor={`${stats.estudiantes_activos} / ${stats.estudiantes}`} etiqueta="estudiantes activos" />
            <Dato valor={stats.consultas} etiqueta="consultas terminadas" />
            <Dato valor={stats.promedio ?? SIN_DATO} etiqueta="puntaje promedio" />
            <Dato valor={stats.aprobacion_pct === null ? SIN_DATO : `${stats.aprobacion_pct} %`} etiqueta="aprobación" />
            <Dato valor={stats.pistas_promedio ?? SIN_DATO} etiqueta="pistas por consulta" />
            <Dato valor={stats.signos_vitales_pct === null ? SIN_DATO : `${stats.signos_vitales_pct} %`} etiqueta="tomó signos vitales" />
          </div>
          {stats.consultas === 0 ? (
            <p className="cuenta-ayuda">Cuando tus estudiantes terminen consultas, aquí verás en qué se equivocan más.</p>
          ) : (
            <>
              <h3>Preguntas que más se omiten</h3>
              <ul className="docente-barras">
                {stats.items_mas_omitidos.map((i) => <Barra key={i.texto} texto={i.texto} porcentaje={i.porcentaje} detalle={`${i.veces} de ${stats.consultas}`} />)}
              </ul>
              {stats.banderas_mas_omitidas.length > 0 && (
                <>
                  <h3>Señales de alarma que más se pasan por alto</h3>
                  <ul className="docente-barras">
                    {stats.banderas_mas_omitidas.map((i) => <Barra key={i.texto} texto={i.texto} porcentaje={i.porcentaje} detalle={`${i.veces} de ${stats.consultas}`} />)}
                  </ul>
                </>
              )}
              <h3>Por caso</h3>
              <div className="tabla-envoltura">
                <table className="tabla">
                  <thead><tr><th>Caso</th><th>Consultas</th><th>Promedio</th><th>Diagnóstico correcto</th></tr></thead>
                  <tbody>
                    {stats.por_caso.map((c) => (
                      <tr key={c.caso_id}>
                        <td>{c.caso}</td><td>{c.consultas}</td><td>{c.promedio}</td>
                        <td>{c.diagnostico_correcto_pct === null ? SIN_DATO : `${c.diagnostico_correcto_pct} %`}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}

      {pestana === 'estudiantes' && (
        estudiantes.length === 0 ? (
          <p className="cuenta-ayuda">Nadie se ha unido todavía. Comparte el código <strong>{grupo.codigo}</strong>.</p>
        ) : (
          <div className="tabla-envoltura">
            <table className="tabla">
              <thead><tr><th>Estudiante</th><th>Correo</th><th>Consultas</th><th>Promedio</th><th>Última</th><th><span className="solo-lectores">Acciones</span></th></tr></thead>
              <tbody>
                {estudiantes.map((e) => (
                  <tr key={e.id}>
                    <td>{e.nombre}</td><td>{e.correo}</td><td>{e.consultas}</td><td>{e.promedio ?? SIN_DATO}</td><td>{formatoFecha(e.ultima)}</td>
                    <td><button type="button" className="btn btn-mini" onClick={() => quitar(e)} aria-label={`Quitar a ${e.nombre} del grupo`}>Quitar</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {pestana === 'tareas' && <Tareas grupoId={id} />}

      {pestana === 'resultados' && (
        resultados === null ? <p className="cuenta-ayuda">Cargando…</p>
        : resultados.length === 0 ? <p className="cuenta-ayuda">Aún no hay consultas terminadas en este grupo.</p>
        : (
          <div className="tabla-envoltura">
            <table className="tabla">
              <thead><tr><th>Fecha</th><th>Estudiante</th><th>Caso</th><th>Modo</th><th>Puntaje</th><th>Dx</th><th>Pistas</th><th><span className="solo-lectores">Detalle</span></th></tr></thead>
              <tbody>
                {resultados.map((r) => (
                  <FilaResultado key={r.id} r={r} abierto={expandido === r.id} onAlternar={() => setExpandido(expandido === r.id ? null : r.id)} />
                ))}
              </tbody>
            </table>
          </div>
        )
      )}
    </section>
  )
}

function Dato({ valor, etiqueta }) {
  return (
    <div className="stat-card">
      <strong>{valor}</strong>
      <span>{etiqueta}</span>
    </div>
  )
}

function FilaResultado({ r, abierto, onAlternar }) {
  return (
    <>
      <tr>
        <td>{formatoFecha(r.terminada_en)}</td>
        <td>{r.estudiante}</td>
        <td>{r.caso}{r.tarea && <small className="cuenta-ayuda"> · {r.tarea}</small>}</td>
        <td>{r.modo === 'urgencias' ? 'Urgencias' : `Nivel ${r.nivel}`}</td>
        <td><strong>{r.puntaje}</strong>{r.alertas_seguridad.length > 0 && <span className="chip" title={r.alertas_seguridad.join(' ')}> alerta</span>}</td>
        <td>{r.diagnostico_correcto === null ? SIN_DATO : r.diagnostico_correcto ? <i className="bi bi-check-lg ok" aria-label="Correcto" /> : <i className="bi bi-x-lg mal" aria-label="Incorrecto" />}</td>
        <td>{r.pistas}</td>
        <td><button type="button" className="btn btn-mini" aria-expanded={abierto} onClick={onAlternar}>{abierto ? 'Ocultar' : 'Ver'}</button></td>
      </tr>
      {abierto && (
        <tr className="tabla-detalle">
          <td colSpan={8}>
            {r.diagnostico_estudiante && <p><strong>Escribió:</strong> {r.diagnostico_estudiante}</p>}
            <p><strong>Preguntas omitidas:</strong> {r.faltantes.length ? r.faltantes.join('; ') : 'ninguna'}</p>
            {r.banderas_faltantes.length > 0 && <p><strong>Señales de alarma omitidas:</strong> {r.banderas_faltantes.join('; ')}</p>}
            <p className="cuenta-ayuda">{r.preguntas} pregunta{r.preguntas === 1 ? '' : 's'} · {Math.round((r.duracion_seg || 0) / 60)} min · signos vitales {r.signos_tomados ? 'tomados' : 'no tomados'}</p>
          </td>
        </tr>
      )}
    </>
  )
}
