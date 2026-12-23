import { useState } from 'react'
import GlossaryTip from './GlossaryTip.jsx'
import PacienteAnimado from './PacienteAnimado.jsx'
import SignosVitales from './SignosVitales.jsx'
import DatosPersonales from './DatosPersonales.jsx'

export default function PatientCard({
  paciente,
  motivo,
  ver,
  onToggle,
  estado,
  expresion,
  signosActivo = false,
  signos = null,
  cargandoSignos = false,
  signosBloqueado = false,
  onTomarSignos,
}) {
  const [perfilVisible, setPerfilVisible] = useState(false)
  return (
    <aside className="panel card">
      <h2>Paciente</h2>
      <p className="motivo">
        <span className="label">
          Motivo de consulta <GlossaryTip term="motivo_de_consulta" />
        </span>
        {motivo}
      </p>

      <label className="switch">
        <input type="checkbox" checked={ver} onChange={onToggle} />
        <span>Ver paciente</span>
      </label>

      <button
        type="button"
        className="btn perfil-paciente-toggle"
        aria-expanded={perfilVisible}
        aria-controls="perfil-sociodemografico"
        onClick={() => setPerfilVisible((visible) => !visible)}
      >
        <i className={`bi ${perfilVisible ? 'bi-person-vcard-fill' : 'bi-person-vcard'}`} />
        {perfilVisible ? 'Ocultar datos personales' : 'Ver datos personales'}
      </button>

      {ver && (
        <div className="datos">
          <PacienteAnimado paciente={paciente} estado={estado} expresion={expresion} />
        </div>
      )}

      {perfilVisible && (
        <div className="perfil-paciente" id="perfil-sociodemografico">
          <DatosPersonales paciente={paciente} />
        </div>
      )}

      {signosActivo && <SignosVitales signos={signos} cargando={cargandoSignos} bloqueado={signosBloqueado} onTomar={onTomarSignos} />}
    </aside>
  )
}
