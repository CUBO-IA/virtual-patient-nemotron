/** Fila de lista con barra de porcentaje (en qué se falla más). Se usa en el panel del docente y en Mi progreso. */
export default function Barra({ texto, porcentaje, detalle }) {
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
