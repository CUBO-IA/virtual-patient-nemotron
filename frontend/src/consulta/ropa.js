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
  // Dibujados con scripts/dibujar_personajes.mjs. `panza`: cuánto se ensancha el torso; `delantal` y `chal`: su color.
  paciente_11: { x: [40, 196, 828, 984], prenda: '#4d7fa8', sombra: '#3f6b90', piel: '#cf8a58', linea: '#2a1610', manga: 'corta', panza: 52, abajo: 'pantalon', tela: '#4a4d57', telaSombra: '#3a3d46', zapato: '#3a2a22' },
  paciente_12: { x: [40, 196, 828, 984], prenda: '#e8e2d2', sombra: '#cfc7b2', piel: '#bd7447', linea: '#2a1610', manga: 'larga', centro: 'botones', camiseta: '#ffffff', panza: 52, abajo: 'pantalon', tela: '#5a7196', telaSombra: '#495e80', zapato: '#5b3a24' },
  paciente_13: { x: [44, 198, 826, 980], prenda: '#5d8a6b', sombra: '#4d755a', piel: '#dd9a65', linea: '#2a1610', manga: 'corta', panza: 40, abajo: 'pantalon', tela: '#43618c', telaSombra: '#365073', zapato: '#e4e0d8' },
  paciente_14: { x: [88, 222, 802, 936], prenda: '#d9653b', sombra: '#bd5530', piel: '#9c6340', linea: '#24120c', manga: 'corta', abajo: 'pantalon', tela: '#33405e', telaSombra: '#28334c', zapato: '#e9e6df' },
  paciente_15: { x: [46, 200, 824, 978], prenda: '#f2efe6', sombra: '#d8d3c5', piel: '#d99767', linea: '#2a1610', manga: 'larga', centro: 'botones', panza: 48, abajo: 'pantalon', tela: '#6b5c4c', telaSombra: '#584b3d', zapato: '#40281b' },
  paciente_16: { x: [100, 226, 798, 924], prenda: '#8fb0c4', sombra: '#7798ac', piel: '#a9663c', linea: '#24120c', manga: 'larga', centro: 'botones', camiseta: '#f4efe2', abajo: 'pantalon', tela: '#5e574b', telaSombra: '#4c463c', zapato: '#3d271a' },
  paciente_17: { x: [72, 214, 810, 952], prenda: '#7b8794', sombra: '#67727e', piel: '#b16f40', linea: '#24120c', manga: 'corta', abajo: 'pantalon', tela: '#4a6488', telaSombra: '#3b5170', zapato: '#8a5a30' },
  paciente_18: { x: [104, 236, 788, 920], prenda: '#c65a72', sombra: '#ab4a61', piel: '#d28d5e', linea: '#2e1613', manga: 'piel', delantal: '#f1e3c4', panza: 46, abajo: 'falda', tela: '#4e6a7c', telaSombra: '#405868', zapato: '#4b3a3a' },
  paciente_19: { x: [108, 238, 786, 916], prenda: '#3f8f8b', sombra: '#337874', piel: '#e2a873', linea: '#2e1613', manga: 'piel', panza: 38, abajo: 'pantalon', tela: '#2f3850', telaSombra: '#252c40', zapato: '#7a3e3a' },
  paciente_20: { x: [122, 240, 784, 902], prenda: '#e9dfe8', sombra: '#cdbfcd', piel: '#eab58b', linea: '#2e1613', manga: 'larga', centro: 'botones', abajo: 'pantalon', tela: '#4a4560', telaSombra: '#3b374e', zapato: '#2f2a2c' },
  paciente_21: { x: [140, 256, 768, 884], prenda: '#e3b23f', sombra: '#c79a32', piel: '#ad6f46', linea: '#24120c', manga: 'piel', abajo: 'pantalon', tela: '#4c6fa0', telaSombra: '#3e5c86', zapato: '#f0ece4' },
  paciente_22: { x: [104, 236, 788, 920], prenda: '#7c6bb0', sombra: '#69599a', piel: '#c98556', linea: '#2e1613', manga: 'piel', delantal: '#cfe3d6', panza: 48, abajo: 'falda', tela: '#5f4d4a', telaSombra: '#4e3f3c', zapato: '#3b2b2b' },
  paciente_23: { x: [136, 250, 774, 888], prenda: '#e8dcc6', sombra: '#cdbfa6', piel: '#ae6b42', linea: '#24120c', manga: 'larga', chal: '#4c6f9a', abajo: 'falda', tela: '#8a3f45', telaSombra: '#743339', zapato: '#3b2b2b' },
  paciente_24: { x: [106, 238, 786, 918], prenda: '#8d79c9', sombra: '#7665b0', piel: '#dd9863', linea: '#2e1613', manga: 'piel', panza: 40, abajo: 'pantalon', tela: '#4a6a99', telaSombra: '#3c5881', zapato: '#e9e6df' },
}
