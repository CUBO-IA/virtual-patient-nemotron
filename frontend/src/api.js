async function apiError(r) {
  let detalle = `Error ${r.status}`
  let errores
  try {
    const j = await r.json()
    if (typeof j.detail === 'string') detalle = j.detail
    else if (j.detail && typeof j.detail === 'object' && !Array.isArray(j.detail)) {
      // El editor de casos devuelve {mensaje, errores[]}: la lista completa va en `err.errores`
      detalle = j.detail.mensaje || detalle
      errores = j.detail.errores
    } else if (Array.isArray(j.detail)) detalle = j.detail.map((d) => d.msg).filter(Boolean).join(' ') || detalle
  } catch {
    /* sin cuerpo JSON */
  }
  const err = new Error(detalle)
  err.status = r.status // el código HTTP, para decidir sin depender del texto del mensaje
  if (errores) err.errores = errores
  return err
}

/** 404 «Sesión no encontrada»: el servidor ya no conoce la consulta (se borró o caducó). */
export function esSesionPerdida(e) {
  return e?.status === 404 && /sesi[oó]n/i.test(e.message || '')
}

export async function obtenerHealth() {
  const r = await fetch('/api/health')
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function obtenerNiveles() {
  const r = await fetch('/api/niveles')
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function crearSesion(opciones = {}) {
  const r = await fetch('/api/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(opciones),
  })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

// Envía un mensaje y llama onToken(texto) por cada fragmento, y onDone(payload) al terminar (SSE sobre fetch).
export async function enviarMensaje(sessionId, message, onToken, onDone) {
  const r = await fetch(`/api/sessions/${sessionId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })
  if (!r.ok) throw await apiError(r)

  const reader = r.body.getReader()
  const decoder = new TextDecoder()
  let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const eventos = buf.split('\n\n')
    buf = eventos.pop()
    for (const ev of eventos) {
      let nombre = 'message'
      let datos = ''
      for (const linea of ev.split('\n')) {
        if (linea.startsWith('event:')) nombre = linea.slice(6).trim()
        else if (linea.startsWith('data:')) datos += linea.slice(5).trim()
      }
      if (!datos) continue
      const payload = JSON.parse(datos)
      if (nombre === 'error') throw new Error(payload.error)
      if (payload.token) onToken(payload.token)
      if (payload.done && onDone) onDone(payload)
    }
  }
}

export async function obtenerCatalogoPruebas() {
  const r = await fetch('/api/catalogo/pruebas')
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function obtenerFormulario() {
  const r = await fetch('/api/catalogo/formulario')
  if (!r.ok) throw await apiError(r)
  return r.json()
}

/** Solicita pruebas (tanda «todo o nada»). Una prueba repetida no cuesta ni cuenta de nuevo. */
export async function pedirPruebas(sessionId, ids) {
  const r = await fetch(`/api/sessions/${sessionId}/pruebas`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids }),
  })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function terminarConsulta(sessionId, diagnostico, diferenciales = null, plan = null) {
  const body = { diagnostico_estudiante: diagnostico }
  if (diferenciales) {
    body.diferenciales = diferenciales
  }
  if (plan) {
    body.plan = plan
  }
  const r = await fetch(`/api/sessions/${sessionId}/finish`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

/** Toma los signos vitales (es la única vía por la que salen). Repetir la toma da los mismos valores. */
export async function tomarSignos(sessionId) {
  const r = await fetch(`/api/sessions/${sessionId}/signos`, { method: 'POST' })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function enviarTriaje(sessionId, prioridad, accion) {
  const r = await fetch(`/api/sessions/${sessionId}/triaje`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prioridad, accion }) })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function pedirPista(sessionId) {
  const r = await fetch(`/api/sessions/${sessionId}/pista`, { method: 'POST' })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

export async function obtenerGlosario() {
  const r = await fetch('/api/glosario')
  if (!r.ok) throw await apiError(r)
  return r.json()
}

/** URL que el elemento <audio> puede cargar solo. play() tiene que llamarse en el clic, sin un fetch previo. */
export function urlAudioPaciente(sessionId, texto) {
  return `/api/sessions/${encodeURIComponent(sessionId)}/tts?texto=${encodeURIComponent(texto)}`
}

// «¿Por qué?»: explicación de una decisión (solo tras terminar la consulta)
export async function explicarDecision(sessionId, tipo, id) {
  const r = await fetch(`/api/sessions/${sessionId}/explicar`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tipo, id }),
  })
  if (!r.ok) throw await apiError(r)
  return r.json()
}

// ---------------------------------------------------------------- cuentas y panel del docente

async function json(url, metodo = 'GET', cuerpo) {
  const opciones = { method: metodo }
  if (cuerpo !== undefined) {
    opciones.headers = { 'Content-Type': 'application/json' }
    opciones.body = JSON.stringify(cuerpo)
  }
  const r = await fetch(url, opciones)
  if (!r.ok) throw await apiError(r)
  return r.json()
}

/** Modo de cuentas del servidor («off», «opcional» u «obligatoria») y el usuario con sesión, si lo hay. */
export const obtenerYo = () => json('/api/auth/yo')
export const registrarCuenta = (datos) => json('/api/auth/registro', 'POST', datos)
export const iniciarSesionCuenta = (email, clave) => json('/api/auth/login', 'POST', { email, clave })
export const cerrarSesionCuenta = () => json('/api/auth/logout', 'POST')
export const borrarMiCuenta = (clave) => json('/api/auth/cuenta', 'DELETE', { clave })
export const unirseAGrupo = (codigo) => json('/api/grupos/unirse', 'POST', { codigo })
export const misGrupos = () => json('/api/mis-grupos')
export const misConsultas = () => json('/api/mis-consultas')

export const listarGrupos = () => json('/api/docente/grupos')
export const crearGrupo = (nombre) => json('/api/docente/grupos', 'POST', { nombre })
export const verGrupo = (id) => json(`/api/docente/grupos/${id}`)
export const estadisticasGrupo = (id) => json(`/api/docente/grupos/${id}/estadisticas`)
export const resultadosGrupo = (id) => json(`/api/docente/grupos/${id}/resultados`)
export const archivarGrupo = (id, archivar) => json(`/api/docente/grupos/${id}/archivar`, 'POST', { archivar })
export const quitarEstudiante = (grupoId, estudianteId) => json(`/api/docente/grupos/${grupoId}/estudiantes/${estudianteId}`, 'DELETE')
export const urlCsvGrupo = (id) => `/api/docente/grupos/${id}/resultados.csv`
export const crearInvitacion = (rol = 'docente', dias = 7) => json('/api/admin/invitaciones', 'POST', { rol, dias })

// ---------------------------------------------------------------- tareas y exámenes
export const misTareas = () => json('/api/mis-tareas')
export const miConsulta = (id) => json(`/api/mis-consultas/${id}`)
export const estadoPruebas = (sessionId) => json(`/api/sessions/${sessionId}/pruebas`)

export const casosDisponibles = () => json('/api/docente/casos')
export const listarAsignaciones = (grupoId) => json(`/api/docente/grupos/${grupoId}/asignaciones`)
export const crearAsignacion = (grupoId, datos) => json(`/api/docente/grupos/${grupoId}/asignaciones`, 'POST', datos)
export const verAsignacion = (id) => json(`/api/docente/asignaciones/${id}`)
export const cambiarAsignacion = (id, cambios) => json(`/api/docente/asignaciones/${id}`, 'PATCH', cambios)
export const cerrarAsignacion = (id) => json(`/api/docente/asignaciones/${id}/cerrar`, 'POST')
export const borrarAsignacion = (id) => json(`/api/docente/asignaciones/${id}`, 'DELETE')
export const urlCsvAsignacion = (id) => `/api/docente/asignaciones/${id}/resultados.csv`

// ---------------------------------------------------------------- progreso en la cuenta
export const miProgreso = () => json('/api/mi-progreso')
export const importarProgreso = (historial) => json('/api/mi-progreso/importar', 'POST', { historial })
export const verEstudiante = (grupoId, estudianteId) => json(`/api/docente/grupos/${grupoId}/estudiantes/${estudianteId}`)

// ---------------------------------------------------------------- casos del docente
export const misCasos = () => json('/api/docente/mis-casos')
export const verMiCaso = (id) => json(`/api/docente/mis-casos/${id}`)
export const crearMiCaso = (caso) => json('/api/docente/mis-casos', 'POST', caso)
export const guardarMiCaso = (id, caso) => json(`/api/docente/mis-casos/${id}`, 'PUT', caso)
export const archivarMiCaso = (id, archivar) => json(`/api/docente/mis-casos/${id}/archivar`, 'POST', { archivar })
export const borrarMiCaso = (id) => json(`/api/docente/mis-casos/${id}`, 'DELETE')
export const validarMiCaso = (caso) => json('/api/docente/mis-casos/validar', 'POST', caso)
export const probarDeteccion = (items, pregunta) => json('/api/docente/mis-casos/probar-deteccion', 'POST', { items, pregunta })
export const copiarDeBiblioteca = (id) => json(`/api/docente/mis-casos/desde/${id}`, 'POST')
export const bibliotecaCasos = () => json('/api/docente/biblioteca')

// ---------------------------------------------------------------- libro de notas
export const notasGrupo = (grupoId, escala = 100) => json(`/api/docente/grupos/${grupoId}/notas?escala=${escala}`)
export const urlCsvNotas = (grupoId, escala = 100) => `/api/docente/grupos/${grupoId}/notas.csv?escala=${escala}`

// ---------------------------------------------------------------- recuperar y cambiar la contraseña
export const pedirRecuperacion = (email) => json('/api/auth/recuperar', 'POST', { email })
export const restablecerClave = (token, clave) => json('/api/auth/restablecer', 'POST', { token, clave })
export const cambiarClave = (claveActual, claveNueva) => json('/api/auth/cambiar-clave', 'POST', { clave_actual: claveActual, clave_nueva: claveNueva })
