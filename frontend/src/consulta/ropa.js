/**
 * Medidas y colores del cuerpo de cada personaje.
 *
 * Las ilustraciones (`/pacientes/capas/paciente_NN`) terminan en el pecho, en y = 1024. El resto del cuerpo se dibuja
 * en SVG a partir de ahí, así que `x` son las posiciones donde el borde inferior de la ilustración corta los contornos:
 * [brazo izquierdo por fuera, axila izquierda, axila derecha, brazo derecho por fuera]. Los colores se tomaron de la
 * misma fila de píxeles. Si se cambia una ilustración, hay que volver a medir.
 */
export const ROPA = {
  paciente_01: { x: [76, 214, 812, 946], prenda: '#d5a049', sombra: '#bd8a38', piel: '#e39b6b', linea: '#5b2f12', manga: 'corta', abajo: 'pantalon', tela: '#3f5f8f', telaSombra: '#334e78', zapato: '#e9e6df' },
  paciente_02: { x: [172, 291, 733, 851], prenda: '#cd8e3e', sombra: '#b67a30', piel: '#e39b69', linea: '#4a2211', manga: 'piel', abajo: 'pantalon', tela: '#4a6a99', telaSombra: '#3c5881', zapato: '#b8433f' },
  paciente_03: { x: [79, 231, 791, 944], prenda: '#6a917c', sombra: '#587c69', piel: '#df9f55', linea: '#1f1009', manga: 'corta', abajo: 'pantalon', tela: '#4b4a52', telaSombra: '#3b3a42', zapato: '#6b4429' },
  paciente_04: { x: [111, 232, 790, 912], prenda: '#8ca494', sombra: '#778f80', piel: '#e49f66', linea: '#22120f', manga: 'larga', centro: 'botones', abajo: 'pantalon', tela: '#3a3f57', telaSombra: '#2d3147', zapato: '#2f2a2c' },
  paciente_05: { x: [55, 199, 824, 968], prenda: '#b35839', sombra: '#99482d', piel: '#cf8757', linea: '#3e1a11', manga: 'larga', axila: true, interior: [453, 570, '#3c3c3c'], abajo: 'pantalon', tela: '#46618a', telaSombra: '#395072', zapato: '#7a4d2c' },
  paciente_06: { x: [179, 288, 746, 872], prenda: '#93402e', sombra: '#7c3424', piel: '#da9666', linea: '#35140b', manga: 'piel', abajo: 'pantalon', tela: '#38415e', telaSombra: '#2b334c', zapato: '#4a2b22' },
  paciente_07: { x: [111, 233, 790, 912], prenda: '#a6d5ed', sombra: '#8bbfd9', piel: '#d68d60', linea: '#2a1610', manga: 'larga', centro: 'botones', abajo: 'pantalon', tela: '#6a5a48', telaSombra: '#574937', zapato: '#40281b' },
  paciente_08: { x: [156, 260, 766, 867], prenda: '#d56851', sombra: '#bb5540', piel: '#d79061', linea: '#2e1613', manga: 'piel', abajo: 'falda', tela: '#5a6283', telaSombra: '#4a516e', zapato: '#4b3a3a' },
  paciente_09: { x: [49, 193, 830, 976], prenda: '#d4b78b', sombra: '#bb9d70', piel: '#c17448', linea: '#260f0a', manga: 'larga', axila: true, interior: [439, 586, '#f4ead3'], abajo: 'pantalon', tela: '#5b5a52', telaSombra: '#4a4942', zapato: '#3d271a' },
  paciente_10: { x: [46, 183, 841, 977], prenda: '#ab5e6a', sombra: '#934d59', piel: '#d08659', linea: '#3a160d', manga: 'larga', centro: 'botones', abajo: 'falda', tela: '#54506e', telaSombra: '#45415c', zapato: '#3b2b2b' },
}
