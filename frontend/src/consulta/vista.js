/**
 * Qué vista de consulta toca: «clasica» (ficha y chat) o «escritorio» (paciente de cuerpo completo).
 *
 * - `?vista=escritorio` o `?vista=clasica` en la dirección la fija y deja la consulta fuera de la prueba A/B.
 * - Con AB_VISTA=true en el servidor, cada navegador empieza por una al azar y alterna en cada consulta.
 * - Si no, la de siempre.
 */
const CLAVE = 'pv_ab_vista'
const VISTAS = ['clasica', 'escritorio']
export const otraVista = (v) => (v === 'escritorio' ? 'clasica' : 'escritorio')

export function vistaForzada() {
  const v = new URLSearchParams(window.location.search).get('vista')
  return VISTAS.includes(v) ? v : null
}

function codigoAlAzar() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')
}

function leer() {
  try {
    const d = JSON.parse(localStorage.getItem(CLAVE))
    if (d?.participante && VISTAS.includes(d.siguiente)) return d
  } catch {
    /* sin almacenamiento o dato dañado: se empieza de nuevo */
  }
  return { participante: codigoAlAzar(), siguiente: VISTAS[Math.random() < 0.5 ? 0 : 1] }
}

/** {vista, participante}. `participante` es null si la consulta no entra en la prueba. */
export function elegirVista(pruebaActiva) {
  const fija = vistaForzada()
  if (fija) return { vista: fija, participante: null }
  if (!pruebaActiva) return { vista: 'clasica', participante: null }
  const { participante, siguiente } = leer()
  return { vista: siguiente, participante }
}

/** Se llama cuando la consulta ya empezó: la próxima usará la otra vista. */
export function alternarVista({ vista, participante }) {
  try {
    localStorage.setItem(CLAVE, JSON.stringify({ participante, siguiente: otraVista(vista) }))
  } catch {
    /* sin almacenamiento: la próxima vez se sortea */
  }
}
