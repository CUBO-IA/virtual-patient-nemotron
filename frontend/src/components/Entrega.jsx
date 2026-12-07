/** Confirmación cuando el docente publica los resultados al cierre: no se muestra nada del resultado. */
export default function Entrega({ entrega, onVerTareas, onInicio }) {
  return (
    <section className="cuenta-tarjeta" aria-labelledby="entrega-titulo">
      <h2 id="entrega-titulo">
        <i className="bi bi-check-circle-fill" style={{ color: 'var(--ok)' }} /> Entregado
      </h2>
      <p className="cuenta-sub">
        {entrega.titulo ? <strong>{entrega.titulo}. </strong> : null}
        {entrega.mensaje}
      </p>
      <div className="actions" style={{ justifyContent: 'flex-start' }}>
        <button type="button" className="btn primary" onClick={onVerTareas}>Ver mis tareas</button>
        <button type="button" className="btn" onClick={onInicio}>Ir al inicio</button>
      </div>
    </section>
  )
}
