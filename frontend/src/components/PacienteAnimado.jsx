import { useEffect, useState } from 'react'
import { usePersonaje } from '../hooks/usePersonaje.js'

export default function PacienteAnimado({ paciente, estado, expresion }) {
  const [fallaCapas, setFallaCapas] = useState(false)
  const [sinImagen, setSinImagen] = useState(false) // fallaron también las imágenes consolidadas
  const { patientId, esDolor, hablando, baseSrc, ojosSrc, bocaSrc } = usePersonaje({ paciente, estado, expresion })

  // Reset de fallback si cambia el paciente
  useEffect(() => {
    setFallaCapas(false)
    setSinImagen(false)
  }, [paciente?.nombre, paciente?.id])

  const imagenConsolidada = esDolor
    ? `/pacientes/${patientId}_dolor.png`
    : `/pacientes/${patientId}.png`

  // Si fallan las capas por cualquier motivo, imagen estática consolidada
  if (fallaCapas && !sinImagen) {
    return (
      <div className={`paciente-wrap ${esDolor ? 'con-dolor' : ''}`}>
        <img
          src={imagenConsolidada}
          alt={`Paciente ${paciente?.nombre || ''}`}
          className={`paciente paciente-standalone ${estado || 'reposo'}`}
          onError={() => setSinImagen(true)}
        />
      </div>
    )
  }

  // Último recurso: las iniciales del paciente
  if (sinImagen) {
    const iniciales = (paciente?.nombre || '?').trim().split(/\s+/).slice(0, 2).map((p) => p[0]?.toUpperCase()).join('')
    return (
      <div className="paciente-wrap" role="img" aria-label={`Paciente ${paciente?.nombre || ''}`}>
        <div className="paciente paciente-stage reposo">
          <span className="paciente-iniciales" aria-hidden="true">{iniciales}</span>
        </div>
      </div>
    )
  }

  return (
    <div className={`paciente-wrap ${esDolor ? 'con-dolor' : ''}`}>
      <div
        className={`paciente paciente-stage ${estado || 'reposo'} ${hablando ? 'hablando' : ''}`}
        title={`Paciente ${paciente?.nombre || ''}`}
      >
        {/* Capa Base: Cabeza, torso, cabello, ropa y accesorios */}
        <img
          src={baseSrc}
          alt={`Paciente ${paciente?.nombre || ''}`}
          className="paciente-layer layer-base"
          style={{ background: 'transparent', border: 'none', boxShadow: 'none' }}
          onError={() => setFallaCapas(true)}
        />
        {/* Capa Ojos: Abiertos, cerrados (parpadeo) o molestia */}
        <img
          src={ojosSrc}
          alt=""
          aria-hidden="true"
          className="paciente-layer layer-ojos"
          style={{ background: 'transparent', border: 'none', boxShadow: 'none' }}
          onError={() => setFallaCapas(true)}
        />
        {/* Capa Boca: Sincronizada con el audio mediante Web Audio API */}
        <img
          src={bocaSrc}
          alt=""
          aria-hidden="true"
          className="paciente-layer layer-boca"
          style={{ background: 'transparent', border: 'none', boxShadow: 'none' }}
          onError={() => setFallaCapas(true)}
        />
      </div>
    </div>
  )
}
