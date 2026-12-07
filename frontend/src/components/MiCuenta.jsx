import { useEffect, useState } from 'react'
import { borrarMiCuenta, misConsultas, misGrupos, unirseAGrupo } from '../api.js'
import MisTareas from './MisTareas.jsx'

const ROLES = { estudiante: 'Estudiante', docente: 'Docente', admin: 'Administrador' }

export const formatoFecha = (ts) =>
  ts ? new Date(ts * 1000).toLocaleString('es-SV', { dateStyle: 'short', timeStyle: 'short' }) : '—'

/** Perfil de la persona con sesión: sus grupos, su historial y el borrado de su cuenta. */
export default function MiCuenta({ usuario, onSalir, onBorrada, onIrDocente, onEmpezarTarea }) {
  const esEstudiante = usuario.rol === 'estudiante'
  const [grupos, setGrupos] = useState([])
  const [consultas, setConsultas] = useState([])
  const [codigo, setCodigo] = useState('')
  const [aviso, setAviso] = useState('')
  const [error, setError] = useState('')
  const [borrando, setBorrando] = useState(false)
  const [clave, setClave] = useState('')

  async function cargar() {
    try {
      const [g, c] = await Promise.all([misGrupos(), misConsultas()])
      setGrupos(g.grupos)
      setConsultas(c.consultas)
    } catch (e) {
      setError(e.message)
    }
  }

  useEffect(() => {
    if (esEstudiante) cargar()
  }, [esEstudiante])

  async function unirme(e) {
    e.preventDefault()
    setError('')
    setAviso('')
    try {
      const { grupo } = await unirseAGrupo(codigo)
      setAviso(`Te uniste a «${grupo.nombre}» (docente: ${grupo.docente}).`)
      setCodigo('')
      cargar()
    } catch (err) {
      setError(err.message)
    }
  }

  async function borrar(e) {
    e.preventDefault()
    setError('')
    try {
      await borrarMiCuenta(clave)
      onBorrada()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <section className="cuenta-tarjeta cuenta-ancha" aria-labelledby="cuenta-titulo">
      <h2 id="cuenta-titulo">Mi cuenta</h2>
      <p className="cuenta-sub">
        <strong>{usuario.nombre}</strong> · {usuario.email} · {ROLES[usuario.rol]}
      </p>

      {error && <div className="error" role="alert">{error}</div>}
      {aviso && <div className="info-banner" role="status">{aviso}</div>}

      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        {usuario.rol !== 'estudiante' && (
          <button type="button" className="btn primary" onClick={onIrDocente}>
            <i className="bi bi-mortarboard" /> Ir al panel docente
          </button>
        )}
        <button type="button" className="btn" onClick={onSalir}>
          Cerrar sesión
        </button>
      </div>

      {esEstudiante && (
        <>
          <h3>Mis grupos</h3>
          {grupos.length === 0 ? (
            <p className="cuenta-ayuda">Todavía no estás en ningún grupo.</p>
          ) : (
            <ul className="lista">
              {grupos.map((g) => (
                <li key={g.id}>
                  {g.nombre} <span className="chip">docente: {g.docente}</span>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={unirme} className="cuenta-unirse">
            <label htmlFor="cuenta-codigo">Unirme a un grupo con su código</label>
            <div className="cuenta-fila">
              <input id="cuenta-codigo" type="text" value={codigo} onChange={(e) => setCodigo(e.target.value.toUpperCase())} maxLength={8} placeholder="K7M3QX" autoComplete="off" />
              <button className="btn" disabled={!codigo.trim()}>Unirme</button>
            </div>
          </form>

          <MisTareas onEmpezar={onEmpezarTarea} />

          <h3>Mis últimas consultas</h3>
          {consultas.length === 0 ? (
            <p className="cuenta-ayuda">Aún no hay consultas terminadas con esta cuenta.</p>
          ) : (
            <div className="tabla-envoltura">
              <table className="tabla">
                <thead>
                  <tr><th>Fecha</th><th>Caso</th><th>Modo</th><th>Puntaje</th></tr>
                </thead>
                <tbody>
                  {consultas.slice(0, 15).map((c) => (
                    <tr key={c.id}>
                      <td>{formatoFecha(c.terminada_en)}</td>
                      <td>{c.caso}</td>
                      <td>{c.modo === 'urgencias' ? 'Urgencias' : `Nivel ${c.nivel}`}</td>
                      <td>{c.oculto ? <span className="cuenta-ayuda">Se publica al cerrar el plazo</span> : <><strong>{c.puntaje}</strong> / 100</>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h3>Privacidad</h3>
          <p className="cuenta-ayuda">
            Tu docente ve tus resultados (puntaje, qué preguntaste y qué no, el diagnóstico que escribiste), no tus conversaciones.
            Puedes borrar tu cuenta y todos tus resultados cuando quieras.
          </p>
          {!borrando ? (
            <button type="button" className="btn" onClick={() => setBorrando(true)}>
              Borrar mi cuenta y mis resultados
            </button>
          ) : (
            <form onSubmit={borrar} className="cuenta-unirse">
              <label htmlFor="cuenta-borrar">Escribe tu contraseña para confirmar</label>
              <div className="cuenta-fila">
                <input id="cuenta-borrar" type="password" value={clave} onChange={(e) => setClave(e.target.value)} autoComplete="current-password" required />
                <button className="btn danger" disabled={!clave}>Borrar definitivamente</button>
                <button type="button" className="btn" onClick={() => { setBorrando(false); setClave('') }}>Cancelar</button>
              </div>
            </form>
          )}
        </>
      )}
    </section>
  )
}
