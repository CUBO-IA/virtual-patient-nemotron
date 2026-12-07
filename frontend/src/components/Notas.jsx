import { useEffect, useState } from 'react'
import { notasGrupo, urlCsvNotas } from '../api.js'

const SIN_DATO = '—'

/** Una celda del libro de notas: la nota, o por qué no hay (y si cuenta o no para la final). */
function Celda({ c }) {
  if (c.estado === 'entregada') {
    return (
      <span title={`${c.intentos} intento${c.intentos === 1 ? '' : 's'} (cuenta el mejor)`}>
        <strong>{c.nota}</strong>
        {c.fuera_de_tiempo && <span className="chip" title="Entregó después de acabarse el tiempo"> fuera de tiempo</span>}
      </span>
    )
  }
  if (c.estado === 'sin_entregar') return <span className="notas-cero" title="El plazo cerró sin entrega: cuenta como 0">{c.nota} <small>sin entregar</small></span>
  if (c.estado === 'pendiente') return <span className="notas-apagada" title="Todavía abierta: no cuenta en la nota final">pendiente</span>
  return <span className="notas-apagada" title="Se creó antes de que se uniera al grupo: no cuenta">n/a</span>
}

/** Libro de notas del grupo: una fila por estudiante, una columna por tarea y la nota final ponderada. */
export default function Notas({ grupoId, nombreGrupo }) {
  const [escala, setEscala] = useState(100)
  const [libro, setLibro] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let vigente = true
    setLibro(null)
    notasGrupo(grupoId, escala)
      .then((d) => vigente && setLibro(d))
      .catch((e) => vigente && setError(e.message))
    return () => { vigente = false }
  }, [grupoId, escala])

  if (error) return <div className="error" role="alert">{error}</div>
  if (!libro) return <p className="cuenta-ayuda">Cargando…</p>

  const hoy = new Date().toLocaleDateString()
  return (
    <section className="notas-reporte" aria-label="Libro de notas">
      <div className="notas-acciones">
        <label htmlFor="notas-escala">Escala</label>
        <select id="notas-escala" value={escala} onChange={(e) => setEscala(Number(e.target.value))}>
          <option value={100}>Sobre 100</option>
          <option value={10}>Sobre 10</option>
        </select>
        <a className="btn" href={urlCsvNotas(grupoId, escala)} download><i className="bi bi-download" /> Descargar (CSV)</a>
        <button type="button" className="btn" onClick={() => window.print()}><i className="bi bi-printer" /> Imprimir o guardar como PDF</button>
      </div>

      <h3 className="notas-titulo-impreso">{nombreGrupo} · libro de notas · {hoy}</h3>
      <p className="cuenta-ayuda">
        La nota de cada tarea es el mejor intento. La final es el promedio de las tareas que cuentan, ponderado por su peso: las que el
        estudiante entregó y las que ya cerraron sin entrega (valen 0). Una tarea abierta sin entregar, o creada antes de que se uniera, no cuenta.
      </p>

      {libro.tareas.length === 0 ? (
        <p className="cuenta-ayuda">Este grupo no tiene tareas todavía. Crea una en la pestaña «Tareas».</p>
      ) : libro.estudiantes.length === 0 ? (
        <p className="cuenta-ayuda">Nadie se ha unido todavía.</p>
      ) : (
        <div className="tabla-envoltura">
          <table className="tabla notas-tabla">
            <caption className="solo-lectores">Notas del grupo {nombreGrupo}, sobre {escala}</caption>
            <thead>
              <tr>
                <th scope="col">Estudiante</th>
                {libro.tareas.map((t) => (
                  <th scope="col" key={t.id}>
                    {t.titulo}
                    <small className="notas-peso">peso {t.peso}{t.estado !== 'cerrada' ? ' · abierta' : ''}{t.tipo === 'urgencias' ? ' · urgencias' : ''}</small>
                  </th>
                ))}
                <th scope="col">Nota final</th>
              </tr>
            </thead>
            <tbody>
              {libro.estudiantes.map((e) => (
                <tr key={e.id}>
                  <th scope="row">{e.nombre}<small className="notas-peso">{e.correo}</small></th>
                  {libro.tareas.map((t) => <td key={t.id}><Celda c={e.celdas[t.id]} /></td>)}
                  <td title={`${e.contadas} tarea${e.contadas === 1 ? '' : 's'} contada${e.contadas === 1 ? '' : 's'}`}><strong>{e.final ?? SIN_DATO}</strong></td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row">Promedio</th>
                {libro.tareas.map((t) => <td key={t.id}>{t.promedio ?? SIN_DATO}<small className="notas-peso">{t.entregaron} de {libro.estudiantes.length} entregaron</small></td>)}
                <td><strong>{libro.promedio_final ?? SIN_DATO}</strong></td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </section>
  )
}
