import { useCallback, useEffect, useState } from 'react'
import { miConsulta, misTareas } from '../api.js'
import { formatoFecha } from './MiCuenta.jsx'

const NIVELES = { 1: 'Básico', 2: 'Intermedio', 3: 'Avanzado' }
const ESTADOS = { proximamente: 'Aún no abre', abierta: 'Abierta', cerrada: 'Cerrada' }

/** Tareas y exámenes que el docente asignó a mis grupos. */
export default function MisTareas({ onEmpezar }) {
  const [tareas, setTareas] = useState(null)
  const [detalle, setDetalle] = useState({})
  const [error, setError] = useState('')

  const cargar = useCallback(async () => {
    try {
      setTareas((await misTareas()).tareas)
    } catch (e) {
      setError(e.message)
    }
  }, [])

  useEffect(() => {
    cargar()
  }, [cargar])

  async function verDetalle(t) {
    if (detalle[t.id]) {
      setDetalle((d) => {
        const resto = { ...d }
        delete resto[t.id]
        return resto
      })
      return
    }
    try {
      const c = await miConsulta(t.resultado.consulta_id)
      setDetalle((d) => ({ ...d, [t.id]: c }))
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <>
      <h3>Mis tareas</h3>
      {error && <div className="error" role="alert">{error}</div>}
      {tareas === null ? (
        <p className="cuenta-ayuda">Cargando…</p>
      ) : tareas.length === 0 ? (
        <p className="cuenta-ayuda">Tus docentes no te han asignado tareas.</p>
      ) : (
        <ul className="tareas-lista">
          {tareas.map((t) => (
            <li key={t.id} className={`tarea ${t.modo === 'examen' ? 'examen' : ''}`}>
              <div className="tarea-cabecera">
                <strong>{t.titulo}</strong>
                <span className="chip">{t.modo === 'examen' ? 'Examen' : 'Práctica'}</span>
                <span className="chip">{ESTADOS[t.estado]}</span>
                {t.entregada && <span className="chip chip-ok">Entregada</span>}
              </div>
              <p className="cuenta-ayuda">
                {t.grupo} · docente {t.docente} · {t.tipo === 'urgencias' ? 'urgencias (triaje con reloj)' : `nivel ${NIVELES[t.nivel]}`}
                {t.tiempo_limite_min ? ` · ${t.tiempo_limite_min} min para entrevistar` : ''}
                {t.abre_en && t.estado === 'proximamente' ? ` · abre ${formatoFecha(t.abre_en)}` : ''}
                {t.cierra_en ? ` · ${t.estado === 'cerrada' ? 'cerró' : 'cierra'} ${formatoFecha(t.cierra_en)}` : ''}
                {` · intentos ${t.intentos_usados} de ${t.intentos_max}`}
              </p>
              {t.puede_empezar && (
                <button type="button" className="btn primary btn-mini" onClick={() => onEmpezar(t)}>
                  {t.en_curso ? 'Continuar' : t.intentos_usados > 0 ? 'Intentar de nuevo' : 'Empezar'}
                </button>
              )}
              {t.resultado_oculto && <p className="cuenta-ayuda">Tu resultado se publicará cuando cierre el plazo.</p>}
              {t.resultado && (
                <p>
                  Resultado: <strong>{t.resultado.puntaje}</strong> / 100{' '}
                  <button type="button" className="btn btn-mini" onClick={() => verDetalle(t)} aria-expanded={Boolean(detalle[t.id])}>
                    {detalle[t.id] ? 'Ocultar detalle' : 'Ver detalle'}
                  </button>
                </p>
              )}
              {detalle[t.id] && (
                <div className="tarea-detalle">
                  <p><strong>Diagnóstico real:</strong> {detalle[t.id].diagnostico_real} · <strong>escribiste:</strong> {detalle[t.id].diagnostico_estudiante}</p>
                  <p><strong>Preguntas que omitiste:</strong> {detalle[t.id].faltantes.length ? detalle[t.id].faltantes.join('; ') : 'ninguna'}</p>
                  {detalle[t.id].banderas_faltantes.length > 0 && (
                    <p><strong>Señales de alarma que no preguntaste:</strong> {detalle[t.id].banderas_faltantes.join('; ')}</p>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
