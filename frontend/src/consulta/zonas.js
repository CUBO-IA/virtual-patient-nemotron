/**
 * Zonas del cuerpo que el estudiante puede tocar. Siempre salen las mismas, sea cual sea el caso, para no dar pistas.
 * Tocar una solo deja escrito el inicio de la pregunta. Nombrar una parte del cuerpo puede bastar para cumplir un punto
 * de la lista de verificación, así que el inicio no se puede enviar solo: hay que completar la pregunta (`incompleta`).
 * `x`, `y`, `r`: posición y radio en el dibujo de PacienteSentado.
 */
export const ZONAS = [
  { id: 'cabeza', nombre: 'Cabeza', inicio: 'Sobre su cabeza, ', x: 512, y: 380, r: 200 },
  { id: 'cuello', nombre: 'Cuello', inicio: 'Sobre su cuello, ', x: 512, y: 690, r: 84 },
  { id: 'pecho', nombre: 'Pecho', inicio: 'Sobre su pecho, ', x: 512, y: 930, r: 140 },
  { id: 'abdomen', nombre: 'Abdomen', inicio: 'Sobre su abdomen, ', x: 512, y: 1250, r: 140 },
  { id: 'brazos', nombre: 'Brazos', inicio: 'Sobre sus brazos, ', x: 150, y: 1150, r: 110 },
  { id: 'piernas', nombre: 'Piernas', inicio: 'Sobre sus piernas, ', x: 366, y: 1640, r: 130 },
  { id: 'pies', nombre: 'Pies', inicio: 'Sobre sus pies, ', x: 632, y: 2010, r: 100 },
]

const sinInicio = (texto) => {
  const z = ZONAS.find((o) => texto.startsWith(o.inicio.trim()))
  return z ? texto.slice(z.inicio.trim().length).trimStart() : texto
}

/** Pone el inicio de la zona y conserva lo que el estudiante ya había escrito. */
export const empezarPregunta = (zona, texto) => zona.inicio + sinInicio(texto)

/** El inicio de una zona sin una pregunta detrás (al menos dos palabras). */
export function incompleta(texto) {
  const resto = sinInicio(texto)
  return resto !== texto && (resto.match(/[\p{L}\p{N}]+/gu) || []).length < 2
}

const POSTURAS = [
  ['pecho', /\bpecho\b|respirar|\btos\b/i],
  ['abdomen', /barriga|est[oó]mago|abdomen|c[oó]lico|retorti|v[oó]mit|diarrea/i],
]

/**
 * Dónde pone la mano el paciente, según lo último que dijo (o el motivo de consulta). Usa solo texto que el
 * estudiante ya puede leer, así que no revela nada del caso.
 */
export function posturaSegunTexto(texto) {
  // «En el pecho no siento nada» no debe llevar la mano al pecho: se descartan las frases con negación
  const frases = (texto || '').split(/[.,;:!?…]+|\s(?:y|pero)\s/i).filter((f) => !/(^|\s)(no|ni|nada|sin|tampoco|nunca)(\s|$)/i.test(f))
  return POSTURAS.find(([, patron]) => frases.some((f) => patron.test(f)))?.[0] || 'regazo'
}
