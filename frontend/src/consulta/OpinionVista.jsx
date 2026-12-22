import { useState } from 'react'
import { anotarExperimento } from '../api.js'

const OPCIONES = ['Nada real', 'Poco real', 'Más o menos', 'Bastante real', 'Muy real']

/** Una sola pregunta al terminar, igual en las dos vistas de la prueba A/B. Es opcional. */
export default function OpinionVista({ sessionId }) {
  const [elegida, setElegida] = useState(null)
  const [error, setError] = useState('')

  async function elegir(n) {
    setError('')
    try {
      await anotarExperimento(sessionId, { opinion: n })
      setElegida(n)
    } catch {
      setError('No se pudo guardar tu respuesta. Inténtalo de nuevo.')
    }
  }

  return (
    <fieldset className="opinion-vista">
      <legend>¿Qué tan real se sintió la consulta con el paciente?</legend>
      <div className="opinion-opciones">
        {OPCIONES.map((texto, i) => (
          <button key={texto} type="button" className={`btn btn-mini ${elegida === i + 1 ? 'primary' : ''}`} aria-pressed={elegida === i + 1} onClick={() => elegir(i + 1)}>
            {texto}
          </button>
        ))}
      </div>
      <p role="status">{error || (elegida ? 'Gracias, respuesta guardada.' : '')}</p>
    </fieldset>
  )
}
