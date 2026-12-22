/**
 * Qué personaje le toca a cada persona, según sexo, edad, peso (IMC) y ocupación. Son datos que el estudiante ya ve en
 * la ficha, así que el dibujo no revela nada del caso.
 *
 * `edad` e `imc` son rangos [mínimo, máximo). `trabajo`: ocupaciones a las que representa mejor (se prefiere a los
 * demás); con `soloTrabajo` no se usa para nadie más (p. ej. el delantal de quien vende comida).
 * 01 a 10 son ilustraciones PNG; 11 a 24 son SVG de scripts/dibujar_personajes.mjs.
 */
const CAMPO = /cultivo|agropecuari|ganad|cr[ií]a de/i
const COMIDA = /restaurante|comida|alimentos|panader/i
const OFICIOS = /construcci|transporte|veh[ií]culo|muebles|manufactura/i

export const PERSONAJES = [
  { id: 'paciente_01', sexo: 'M', edad: [0, 25], imc: [0, 27] },
  { id: 'paciente_14', sexo: 'M', edad: [0, 32], imc: [0, 27] },
  { id: 'paciente_03', sexo: 'M', edad: [25, 45], imc: [0, 27] },
  { id: 'paciente_17', sexo: 'M', edad: [25, 55], imc: [0, 28], trabajo: OFICIOS },
  { id: 'paciente_05', sexo: 'M', edad: [32, 60], imc: [0, 27] },
  { id: 'paciente_13', sexo: 'M', edad: [0, 45], imc: [27, 99] },
  { id: 'paciente_11', sexo: 'M', edad: [35, 60], imc: [27, 99], trabajo: OFICIOS },
  { id: 'paciente_12', sexo: 'M', edad: [35, 70], imc: [25, 99], trabajo: CAMPO, soloTrabajo: true },
  { id: 'paciente_07', sexo: 'M', edad: [60, 75], imc: [0, 28] },
  { id: 'paciente_15', sexo: 'M', edad: [60, 120], imc: [26, 99] },
  { id: 'paciente_09', sexo: 'M', edad: [65, 120], imc: [0, 32], trabajo: CAMPO },
  { id: 'paciente_16', sexo: 'M', edad: [60, 120], imc: [0, 27], trabajo: CAMPO },

  { id: 'paciente_02', sexo: 'F', edad: [0, 25], imc: [0, 27] },
  { id: 'paciente_21', sexo: 'F', edad: [0, 40], imc: [0, 27] },
  { id: 'paciente_24', sexo: 'F', edad: [0, 35], imc: [27, 99] },
  { id: 'paciente_04', sexo: 'F', edad: [25, 45], imc: [0, 27] },
  { id: 'paciente_20', sexo: 'F', edad: [22, 50], imc: [0, 26], trabajo: /ense[ñn]anza|financier|administraci/i },
  { id: 'paciente_06', sexo: 'F', edad: [35, 60], imc: [0, 27] },
  { id: 'paciente_19', sexo: 'F', edad: [28, 60], imc: [27, 99] },
  { id: 'paciente_18', sexo: 'F', edad: [35, 62], imc: [26, 99], trabajo: COMIDA, soloTrabajo: true },
  { id: 'paciente_08', sexo: 'F', edad: [60, 75], imc: [0, 28] },
  { id: 'paciente_22', sexo: 'F', edad: [60, 120], imc: [26, 99] },
  { id: 'paciente_10', sexo: 'F', edad: [65, 120], imc: [0, 32], trabajo: CAMPO },
  { id: 'paciente_23', sexo: 'F', edad: [60, 120], imc: [0, 30], trabajo: CAMPO },
]

const dentro = (n, [min, max]) => n >= min && n < max

function hash(texto) {
  let h = 0
  for (let i = 0; i < texto.length; i++) h = ((h << 5) - h + texto.charCodeAt(i)) | 0
  return Math.abs(h)
}

/** Siempre el mismo personaje para la misma persona. */
export function getPatientId(paciente) {
  if (!paciente) return 'paciente_03'
  const sexo = (paciente.sexo || 'M').toUpperCase() === 'F' ? 'F' : 'M'
  const edad = Number(paciente.edad) || 30
  const imc = Number(paciente.antropometria?.imc) || 24
  const ocupacion = paciente.ocupacion || ''

  const posibles = PERSONAJES.filter(
    (p) => p.sexo === sexo && dentro(edad, p.edad) && dentro(imc, p.imc) && (!p.soloTrabajo || p.trabajo.test(ocupacion)),
  )
  const delOficio = posibles.filter((p) => p.trabajo?.test(ocupacion))
  const lista = delOficio.length ? delOficio : posibles
  return lista[hash(`${paciente.nombre || ''}_${edad}_${paciente.municipio || ''}`) % lista.length].id
}

export const rutaCapa = (id, capa) => `/pacientes/capas/${id}/${capa}.${Number(id.slice(-2)) > 10 ? 'svg' : 'png'}`
