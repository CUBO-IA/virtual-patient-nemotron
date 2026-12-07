import { useCallback, useEffect, useState } from 'react'
import {
  archivarMiCaso,
  bibliotecaCasos,
  borrarMiCaso,
  copiarDeBiblioteca,
  crearMiCaso,
  guardarMiCaso,
  misCasos,
  probarDeteccion,
  validarMiCaso,
  verMiCaso,
} from '../api.js'
import { formatoFecha } from './MiCuenta.jsx'

const ITEM_VACIO = () => ({ texto: '', claves: '', pista: '' })

const VACIO = () => ({
  titulo: '',
  motivo_consulta: '',
  sintomas: ['', ''],
  antecedentes: [''],
  habitos: [''],
  datos_si_pregunta: [{ tema: '', respuesta: '' }],
  restricciones: { sexo: ['F', 'M'], edad_min: 18, edad_max: 70 },
  diagnostico: '',
  diagnostico_alias: '',
  lista_verificacion: [ITEM_VACIO(), ITEM_VACIO(), ITEM_VACIO()],
  banderas_rojas: [ITEM_VACIO()],
  dificultad: 1,
  diferenciales: [],
})

const comas = (texto) => texto.split(/[,;\n]/).map((x) => x.trim()).filter(Boolean)

/** Del caso que devuelve el servidor al estado del formulario (las claves y los alias van separados por comas). */
function aFormulario(c) {
  const conVacio = (xs, n) => (xs && xs.length ? xs : Array.from({ length: n }, () => ''))
  return {
    titulo: c.titulo || '',
    motivo_consulta: c.motivo_consulta || '',
    sintomas: conVacio(c.sintomas, 2),
    antecedentes: conVacio(c.antecedentes, 1),
    habitos: conVacio(c.habitos, 1),
    datos_si_pregunta: c.datos_si_pregunta?.length ? c.datos_si_pregunta : [{ tema: '', respuesta: '' }],
    restricciones: c.restricciones || VACIO().restricciones,
    diagnostico: c.diagnostico || '',
    diagnostico_alias: (c.diagnostico_alias || []).join(', '),
    lista_verificacion: (c.lista_verificacion || []).map((i) => ({ texto: i.texto, claves: (i.keywords || []).join(', '), pista: i.pista || '' })),
    banderas_rojas: (c.banderas_rojas || []).map((i) => ({ texto: i.texto, claves: (i.keywords || []).join(', '), pista: '' })),
    dificultad: c.dificultad || 1,
    diferenciales: (c.diferenciales || []).map((d) => ({ nombre: d.nombre, alias: (d.alias || []).join(', ') })),
  }
}

/** Del formulario a lo que acepta el servidor. */
function aPayload(f) {
  const item = (i) => ({ texto: i.texto, keywords: comas(i.claves), pista: i.pista || null })
  return {
    titulo: f.titulo,
    motivo_consulta: f.motivo_consulta,
    sintomas: f.sintomas,
    antecedentes: f.antecedentes,
    habitos: f.habitos,
    datos_si_pregunta: f.datos_si_pregunta,
    restricciones: { sexo: f.restricciones.sexo, edad_min: Number(f.restricciones.edad_min) || 0, edad_max: Number(f.restricciones.edad_max) || 0 },
    diagnostico: f.diagnostico,
    diagnostico_alias: comas(f.diagnostico_alias),
    lista_verificacion: f.lista_verificacion.map(item),
    banderas_rojas: f.banderas_rojas.map(item),
    dificultad: Number(f.dificultad) || 1,
    diferenciales: f.diferenciales.map((d) => ({ nombre: d.nombre, alias: comas(d.alias) })),
  }
}

/** Lista de textos cortos: una fila por elemento, con quitar y agregar. */
function ListaTextos({ id, etiqueta, ayuda, valores, onChange, maximo }) {
  const cambiar = (i, v) => onChange(valores.map((x, j) => (j === i ? v : x)))
  return (
    <fieldset className="caso-grupo">
      <legend>{etiqueta}</legend>
      {ayuda && <p className="cuenta-ayuda">{ayuda}</p>}
      {valores.map((v, i) => (
        <div className="cuenta-fila" key={i}>
          <input id={`${id}-${i}`} type="text" value={v} maxLength={160} onChange={(e) => cambiar(i, e.target.value)} aria-label={`${etiqueta} ${i + 1}`} />
          <button type="button" className="btn btn-mini" onClick={() => onChange(valores.filter((_, j) => j !== i))} aria-label={`Quitar ${etiqueta.toLowerCase()} ${i + 1}`}>Quitar</button>
        </div>
      ))}
      <button type="button" className="btn btn-mini" disabled={valores.length >= maximo} onClick={() => onChange([...valores, ''])}>+ Agregar</button>
    </fieldset>
  )
}

/** Preguntas esenciales o señales de alarma: texto + palabras clave (+ pista opcional). */
function ListaItems({ id, etiqueta, ayuda, items, onChange, maximo, conPista }) {
  const cambiar = (i, campo, v) => onChange(items.map((x, j) => (j === i ? { ...x, [campo]: v } : x)))
  return (
    <fieldset className="caso-grupo">
      <legend>{etiqueta}</legend>
      {ayuda && <p className="cuenta-ayuda">{ayuda}</p>}
      {items.map((it, i) => (
        <div className="caso-item" key={i}>
          <label htmlFor={`${id}-t-${i}`}>Texto {i + 1}</label>
          <input id={`${id}-t-${i}`} type="text" value={it.texto} maxLength={100} onChange={(e) => cambiar(i, 'texto', e.target.value)} placeholder="Ej.: Duración de la fiebre" />
          <label htmlFor={`${id}-c-${i}`}>Palabras clave (separadas por comas)</label>
          <input id={`${id}-c-${i}`} type="text" value={it.claves} onChange={(e) => cambiar(i, 'claves', e.target.value)} placeholder="Ej.: cuantos dias, desde cuando, hace cuanto" />
          {conPista && (
            <>
              <label htmlFor={`${id}-p-${i}`}>Pista para el estudiante (opcional)</label>
              <input id={`${id}-p-${i}`} type="text" value={it.pista} maxLength={200} onChange={(e) => cambiar(i, 'pista', e.target.value)} />
            </>
          )}
          <button type="button" className="btn btn-mini" onClick={() => onChange(items.filter((_, j) => j !== i))}>Quitar {etiqueta.toLowerCase()} {i + 1}</button>
        </div>
      ))}
      <button type="button" className="btn btn-mini" disabled={items.length >= maximo} onClick={() => onChange([...items, ITEM_VACIO()])}>+ Agregar</button>
    </fieldset>
  )
}

function FormularioCaso({ id, inicial, onTerminar, onProbar }) {
  const [f, setF] = useState(inicial)
  const [id_, setId] = useState(id)
  const [errores, setErrores] = useState([])
  const [avisos, setAvisos] = useState([])
  const [mensaje, setMensaje] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [pregunta, setPregunta] = useState('')
  const [detectadas, setDetectadas] = useState(null)

  const poner = (campo, valor) => setF((x) => ({ ...x, [campo]: valor }))
  const ponerRestriccion = (campo, valor) => setF((x) => ({ ...x, restricciones: { ...x.restricciones, [campo]: valor } }))
  const alternarSexo = (s) => {
    const hay = f.restricciones.sexo.includes(s)
    ponerRestriccion('sexo', hay ? f.restricciones.sexo.filter((x) => x !== s) : [...f.restricciones.sexo, s])
  }

  async function revisar() {
    setMensaje('')
    try {
      const r = await validarMiCaso(aPayload(f))
      setErrores(r.errores)
      setAvisos(r.advertencias)
      if (r.valido && r.advertencias.length === 0) setMensaje('Todo en orden.')
    } catch (e) {
      setErrores([e.message])
    }
  }

  async function guardar(e) {
    e.preventDefault()
    setGuardando(true)
    setMensaje('')
    setErrores([])
    try {
      const r = id_ ? await guardarMiCaso(id_, aPayload(f)) : await crearMiCaso(aPayload(f))
      setId(r.id)
      setAvisos(r.advertencias || [])
      setMensaje('Caso guardado.')
    } catch (err) {
      setErrores(err.errores || [err.message])
    } finally {
      setGuardando(false)
    }
  }

  async function probar() {
    setDetectadas(null)
    try {
      const r = await probarDeteccion(f.lista_verificacion.map((i) => ({ texto: i.texto, keywords: comas(i.claves) })), pregunta)
      setDetectadas(r.detectadas)
    } catch (e) {
      setErrores([e.message])
    }
  }

  return (
    <form className="caso-form" onSubmit={guardar} noValidate>
      <div className="docente-cabecera">
        <button type="button" className="btn btn-mini" onClick={onTerminar}>← Mis casos</button>
        <h3>{id_ ? 'Editar caso' : 'Nuevo caso'}</h3>
      </div>
      <p className="cuenta-ayuda">
        Lo que escribes no pasa por la revisión clínica de la plataforma: tus estudiantes verán un aviso de que es un caso escrito por su docente. El paciente
        nunca debe nombrar su enfermedad, y el estudiante no verá el diagnóstico hasta terminar la consulta.
      </p>

      <label htmlFor="caso-titulo">Título (solo lo ves tú)</label>
      <input id="caso-titulo" type="text" value={f.titulo} maxLength={80} onChange={(e) => poner('titulo', e.target.value)} placeholder="Ej.: Infección urinaria en mujer joven" />

      <label htmlFor="caso-motivo">Motivo de consulta (lo primero que dice el paciente)</label>
      <input id="caso-motivo" type="text" value={f.motivo_consulta} maxLength={200} onChange={(e) => poner('motivo_consulta', e.target.value)} placeholder="Ej.: Me arde mucho al orinar desde hace dos días" />

      <ListaTextos id="caso-sint" etiqueta="Síntomas" ayuda="En lenguaje llano, como los diría el paciente. Los va contando poco a poco." valores={f.sintomas} onChange={(v) => poner('sintomas', v)} maximo={12} />
      <ListaTextos id="caso-ant" etiqueta="Antecedentes" valores={f.antecedentes} onChange={(v) => poner('antecedentes', v)} maximo={10} />
      <ListaTextos id="caso-hab" etiqueta="Hábitos" valores={f.habitos} onChange={(v) => poner('habitos', v)} maximo={10} />

      <fieldset className="caso-grupo">
        <legend>Datos que solo da si le preguntan</legend>
        <p className="cuenta-ayuda">Ejemplo: tema «viajes», respuesta «no ha salido de su municipio». Salen únicamente si el estudiante pregunta por el tema.</p>
        {f.datos_si_pregunta.map((d, i) => (
          <div className="cuenta-fila" key={i}>
            <input type="text" value={d.tema} maxLength={60} aria-label={`Tema ${i + 1}`} placeholder="Tema" onChange={(e) => poner('datos_si_pregunta', f.datos_si_pregunta.map((x, j) => (j === i ? { ...x, tema: e.target.value } : x)))} />
            <input type="text" value={d.respuesta} maxLength={240} aria-label={`Respuesta ${i + 1}`} placeholder="Respuesta" onChange={(e) => poner('datos_si_pregunta', f.datos_si_pregunta.map((x, j) => (j === i ? { ...x, respuesta: e.target.value } : x)))} />
            <button type="button" className="btn btn-mini" onClick={() => poner('datos_si_pregunta', f.datos_si_pregunta.filter((_, j) => j !== i))} aria-label={`Quitar dato ${i + 1}`}>Quitar</button>
          </div>
        ))}
        <button type="button" className="btn btn-mini" disabled={f.datos_si_pregunta.length >= 15} onClick={() => poner('datos_si_pregunta', [...f.datos_si_pregunta, { tema: '', respuesta: '' }])}>+ Agregar</button>
      </fieldset>

      <fieldset className="caso-grupo">
        <legend>Quién puede ser el paciente</legend>
        <div className="cuenta-fila">
          {[['F', 'Mujer'], ['M', 'Hombre']].map(([s, t]) => (
            <label key={s} className="caso-check"><input type="checkbox" checked={f.restricciones.sexo.includes(s)} onChange={() => alternarSexo(s)} /> {t}</label>
          ))}
          <label htmlFor="caso-emin">Edad desde</label>
          <input id="caso-emin" type="number" min={18} max={100} value={f.restricciones.edad_min} onChange={(e) => ponerRestriccion('edad_min', e.target.value)} />
          <label htmlFor="caso-emax">hasta</label>
          <input id="caso-emax" type="number" min={18} max={100} value={f.restricciones.edad_max} onChange={(e) => ponerRestriccion('edad_max', e.target.value)} />
        </div>
        <label htmlFor="caso-dif">Dificultad</label>
        <select id="caso-dif" value={f.dificultad} onChange={(e) => poner('dificultad', Number(e.target.value))}>
          <option value={1}>1 · Básica (disponible en todos los niveles)</option>
          <option value={2}>2 · Intermedia (niveles 2 y 3)</option>
          <option value={3}>3 · Avanzada (nivel 3)</option>
        </select>
      </fieldset>

      <fieldset className="caso-grupo">
        <legend>Diagnóstico (solo se muestra al terminar)</legend>
        <label htmlFor="caso-dx">Diagnóstico</label>
        <input id="caso-dx" type="text" value={f.diagnostico} maxLength={100} onChange={(e) => poner('diagnostico', e.target.value)} placeholder="Ej.: Infección de vías urinarias" />
        <label htmlFor="caso-alias">Otros nombres que también cuentan como acierto (separados por comas)</label>
        <input id="caso-alias" type="text" value={f.diagnostico_alias} onChange={(e) => poner('diagnostico_alias', e.target.value)} placeholder="Ej.: cistitis, infección urinaria, ITU" />
      </fieldset>

      <ListaItems
        id="caso-ver" etiqueta="Preguntas esenciales"
        ayuda="Lo que el estudiante debería preguntar. Se marcan como hechas cuando sus preguntas contienen alguna de las palabras clave (en minúsculas y sin tildes; sirven las raíces: «orin» detecta «orina» y «orinar»). No pongas el diagnóstico como clave."
        items={f.lista_verificacion} onChange={(v) => poner('lista_verificacion', v)} maximo={15} conPista
      />

      <div className="caso-probar">
        <label htmlFor="caso-pregunta">Probar las palabras clave: escribe una pregunta de estudiante</label>
        <div className="cuenta-fila">
          <input id="caso-pregunta" type="text" value={pregunta} onChange={(e) => setPregunta(e.target.value)} placeholder="Ej.: ¿Desde cuándo tiene fiebre?" />
          <button type="button" className="btn" onClick={probar} disabled={!pregunta.trim()}>Probar</button>
        </div>
        {detectadas !== null && (
          <p className="cuenta-ayuda" role="status">
            {detectadas.length ? `Cuenta como: ${detectadas.join('; ')}.` : 'No activa ninguna pregunta esencial.'}
          </p>
        )}
      </div>

      <ListaItems
        id="caso-ban" etiqueta="Señales de alarma"
        ayuda="Datos graves que el estudiante no debe pasar por alto. Opcional, pero valen el 10 % del puntaje."
        items={f.banderas_rojas} onChange={(v) => poner('banderas_rojas', v)} maximo={8}
      />

      <fieldset className="caso-grupo">
        <legend>Otros diagnósticos posibles (opcional)</legend>
        <p className="cuenta-ayuda">Los niveles avanzados piden diagnósticos diferenciales; con esta lista se comparan.</p>
        {f.diferenciales.map((d, i) => (
          <div className="cuenta-fila" key={i}>
            <input type="text" value={d.nombre} maxLength={80} aria-label={`Diferencial ${i + 1}`} placeholder="Nombre" onChange={(e) => poner('diferenciales', f.diferenciales.map((x, j) => (j === i ? { ...x, nombre: e.target.value } : x)))} />
            <input type="text" value={d.alias} aria-label={`Alias del diferencial ${i + 1}`} placeholder="Otros nombres, separados por comas" onChange={(e) => poner('diferenciales', f.diferenciales.map((x, j) => (j === i ? { ...x, alias: e.target.value } : x)))} />
            <button type="button" className="btn btn-mini" onClick={() => poner('diferenciales', f.diferenciales.filter((_, j) => j !== i))} aria-label={`Quitar diferencial ${i + 1}`}>Quitar</button>
          </div>
        ))}
        <button type="button" className="btn btn-mini" disabled={f.diferenciales.length >= 6} onClick={() => poner('diferenciales', [...f.diferenciales, { nombre: '', alias: '' }])}>+ Agregar</button>
      </fieldset>

      {errores.length > 0 && (
        <div className="error" role="alert">
          <strong>{errores.length === 1 ? 'Hay algo por corregir:' : `Hay ${errores.length} cosas por corregir:`}</strong>
          <ul>{errores.map((e) => <li key={e}>{e}</li>)}</ul>
        </div>
      )}
      {avisos.length > 0 && (
        <div className="info-banner" role="status">
          <div><strong>Para mejorar el caso:</strong><ul>{avisos.map((a) => <li key={a}>{a}</li>)}</ul></div>
        </div>
      )}
      {mensaje && <div className="info-banner" role="status">{mensaje}</div>}

      <div className="cuenta-fila">
        <button type="button" className="btn" onClick={revisar}>Revisar</button>
        <button type="submit" className="btn primary" disabled={guardando}>{guardando ? 'Guardando…' : 'Guardar caso'}</button>
        {id_ && <button type="button" className="btn" onClick={() => onProbar(id_, f.dificultad)}>Probar este caso</button>}
      </div>
      {id_ && <p className="cuenta-ayuda">«Probar este caso» abre una consulta con la última versión guardada: guarda antes de probar.</p>}
    </form>
  )
}

/** «Mis casos»: lista, copia de la biblioteca y editor de los casos clínicos del docente. */
export default function CasosDocente({ onProbar }) {
  const [casos, setCasos] = useState(null)
  const [maximo, setMaximo] = useState(100)
  const [editando, setEditando] = useState(null) // {id, inicial} | null
  const [biblioteca, setBiblioteca] = useState([])
  const [base, setBase] = useState('')
  const [error, setError] = useState('')
  const [aviso, setAviso] = useState('')

  const cargar = useCallback(async () => {
    try {
      const r = await misCasos()
      setCasos(r.casos)
      setMaximo(r.maximo)
    } catch (e) {
      setError(e.message)
    }
  }, [])

  useEffect(() => {
    cargar()
    bibliotecaCasos().then((r) => setBiblioteca(r.casos)).catch(() => {})
  }, [cargar])

  async function editar(c) {
    setError('')
    try {
      const r = await verMiCaso(c.id)
      setEditando({ id: c.id, inicial: aFormulario(r.caso) })
    } catch (e) {
      setError(e.message)
    }
  }

  async function copiar() {
    setError('')
    try {
      const r = await copiarDeBiblioteca(base)
      setEditando({ id: null, inicial: aFormulario(r.caso) })
      setBase('')
    } catch (e) {
      setError(e.message)
    }
  }

  async function archivar(c) {
    setError('')
    try {
      await archivarMiCaso(c.id, !c.archivado)
      cargar()
    } catch (e) {
      setError(e.message)
    }
  }

  async function borrar(c) {
    if (!window.confirm(`¿Eliminar «${c.titulo}»? No se puede deshacer.`)) return
    setError('')
    try {
      await borrarMiCaso(c.id)
      setAviso('Caso eliminado.')
      cargar()
    } catch (e) {
      setError(e.message)
    }
  }

  if (editando) {
    return (
      <FormularioCaso
        key={editando.id || 'nuevo'}
        id={editando.id}
        inicial={editando.inicial}
        onProbar={onProbar}
        onTerminar={() => { setEditando(null); cargar() }}
      />
    )
  }

  return (
    <div className="casos-docente">
      <p className="cuenta-ayuda">
        Crea tus propios casos y úsalos en tareas y exámenes de tus grupos. Solo tú (y tus estudiantes, desde una tarea) los ven;
        no aparecen en la práctica libre. Los casos de la plataforma y los tuyos tienen el mismo formato.
      </p>
      {error && <div className="error" role="alert">{error}</div>}
      {aviso && <div className="info-banner" role="status">{aviso}</div>}

      <div className="cuenta-fila">
        <button type="button" className="btn primary" onClick={() => setEditando({ id: null, inicial: VACIO() })}>Nuevo caso</button>
        <label htmlFor="caso-base">o copia uno de la plataforma</label>
        <select id="caso-base" value={base} onChange={(e) => setBase(e.target.value)}>
          <option value="">Elige un caso…</option>
          {biblioteca.map((c) => <option key={c.id} value={c.id}>{c.nombre}</option>)}
        </select>
        <button type="button" className="btn" disabled={!base} onClick={copiar}>Copiar y editar</button>
      </div>

      {casos === null ? (
        <p className="cuenta-ayuda">Cargando…</p>
      ) : casos.length === 0 ? (
        <p className="cuenta-ayuda">Aún no tienes casos propios.</p>
      ) : (
        <div className="tabla-envoltura">
          <table className="tabla">
            <caption className="solo-lectores">Mis casos ({casos.length} de {maximo})</caption>
            <thead><tr><th>Título</th><th>Diagnóstico</th><th>Dificultad</th><th>Estado</th><th>Cambiado</th><th><span className="solo-lectores">Acciones</span></th></tr></thead>
            <tbody>
              {casos.map((c) => (
                <tr key={c.id} className={c.archivado ? 'archivado' : ''}>
                  <td>{c.titulo}</td>
                  <td>{c.diagnostico}</td>
                  <td>{c.dificultad}</td>
                  <td>{c.archivado ? 'Archivado' : c.en_uso ? `En ${c.en_uso} tarea${c.en_uso === 1 ? '' : 's'}` : 'Borrador libre'}</td>
                  <td>{formatoFecha(c.actualizado_en)}</td>
                  <td className="caso-acciones">
                    <button type="button" className="btn btn-mini" onClick={() => editar(c)} aria-label={`Editar ${c.titulo}`}>Editar</button>{' '}
                    <button type="button" className="btn btn-mini" onClick={() => onProbar(c.id, c.dificultad)} aria-label={`Probar ${c.titulo}`}>Probar</button>{' '}
                    <button type="button" className="btn btn-mini" onClick={() => archivar(c)} aria-label={`${c.archivado ? 'Restaurar' : 'Archivar'} ${c.titulo}`}>{c.archivado ? 'Restaurar' : 'Archivar'}</button>{' '}
                    <button type="button" className="btn btn-mini" onClick={() => borrar(c)} aria-label={`Eliminar ${c.titulo}`}>Eliminar</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
