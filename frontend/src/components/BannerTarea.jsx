import { useEffect, useRef, useState } from 'react'

const dos = (n) => String(n).padStart(2, '0')
const formato = (s) => `${dos(Math.floor(s / 60))}:${dos(s % 60)}`

/** Cinta de una tarea o examen: qué reglas rigen y, si hay límite, el tiempo que queda (el servidor lo hace cumplir). */
export default function BannerTarea({ asignacion, onAgotado }) {
  const fin = useRef(asignacion.restante_seg == null ? null : Date.now() + asignacion.restante_seg * 1000)
  const [restante, setRestante] = useState(asignacion.restante_seg)
  const avisado = useRef(false)

  useEffect(() => {
    if (fin.current === null) return undefined
    const tic = () => {
      const r = Math.max(0, Math.ceil((fin.current - Date.now()) / 1000))
      setRestante(r)
      if (r === 0 && !avisado.current) {
        avisado.current = true
        onAgotado?.()
      }
    }
    tic()
    const t = window.setInterval(tic, 500)
    return () => window.clearInterval(t)
  }, [onAgotado])

  const agotado = restante === 0
  return (
    <div className={`banner-tarea ${asignacion.examen ? 'examen' : ''} ${agotado ? 'agotado' : ''}`} role="note">
      <div>
        <strong>
          <i className={`bi ${asignacion.examen ? 'bi-journal-check' : 'bi-journal-text'}`} /> {asignacion.examen ? 'Examen' : 'Tarea'}: {asignacion.titulo}
        </strong>
        {asignacion.examen && (
          <p>Sin pistas ni guía. {asignacion.resultado_diferido ? 'Verás tu resultado cuando cierre el plazo.' : 'Las explicaciones se publican al cerrar el plazo.'}</p>
        )}
        {agotado && <p>Se acabó el tiempo para entrevistar: entrega tu diagnóstico.</p>}
      </div>
      {restante !== null && (
        <span className={`banner-tarea-reloj ${restante <= 60 ? 'rojo' : ''}`} role="timer" aria-label={`Tiempo restante ${formato(restante)}`}>
          <i className="bi bi-stopwatch" /> {formato(restante)}
        </span>
      )}
    </div>
  )
}
