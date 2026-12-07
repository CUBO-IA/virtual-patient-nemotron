/** Puntajes de las últimas consultas (de la más antigua a la más reciente) como barras pequeñas. */
export default function Tendencia({ puntajes, etiqueta = 'Puntaje de las últimas consultas' }) {
  if (!puntajes || puntajes.length === 0) return null
  const lista = puntajes.join(', ')
  return (
    <figure className="tendencia">
      <div className="tendencia-barras" role="img" aria-label={`${etiqueta}: ${lista}`}>
        {puntajes.map((p, i) => (
          <span key={i} className="tendencia-barra" style={{ height: `${Math.max(4, Math.min(100, p))}%` }} title={`${p} pts`} />
        ))}
      </div>
      <figcaption className="cuenta-ayuda">{etiqueta} (más reciente a la derecha)</figcaption>
    </figure>
  )
}
