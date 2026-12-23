/**
 * Dibuja los personajes 11 a 24 como capas SVG, con las mismas medidas y el mismo trazo que las ilustraciones 01 a 10.
 *
 *     node scripts/dibujar_personajes.mjs
 *
 * Escribe frontend/public/pacientes/capas/paciente_NN/*.svg (las 9 capas que usa la animación). Para cambiar o agregar
 * un personaje, edita PERSONAJES y vuelve a ejecutarlo; la ropa debe coincidir con frontend/src/consulta/ropa.js, que
 * dibuja el resto del cuerpo, y las reglas de asignación están en frontend/src/hooks/personajes.js.
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { ROPA } from '../frontend/src/consulta/ropa.js'

const DESTINO = join(dirname(fileURLToPath(import.meta.url)), '..', 'frontend', 'public', 'pacientes', 'capas')
const CX = 512

const PERSONAJES = {
  // Hombres
  paciente_11: { cara: 'redonda', piel2: '#b06a3f', pelo: '#1d1a19', peinado: 'corto', gorra: '#8d2f2f', bigote: true, edad: 1, cuello: 'polo' },
  paciente_12: { cara: 'redonda', piel2: '#a05c33', pelo: '#2a2422', peinado: 'corto', sombrero: ['#e5c98a', '#cda963', '#6d3b22'], bigote: true, edad: 1, cuello: 'camisa' },
  paciente_13: { cara: 'redonda', piel2: '#bf7d4d', pelo: '#1b1817', peinado: 'tupe', barba: true, cuello: 'redondo' },
  paciente_14: { cara: 'delgada', piel2: '#7c4a2c', pelo: '#171413', peinado: 'rizado', cuello: 'redondo' },
  paciente_15: { cara: 'redonda', piel2: '#bd7a50', pelo: '#b9b7b2', peinado: 'calvo', bigote: true, lentes: true, edad: 2, cuello: 'camisa' },
  paciente_16: { cara: 'delgada', piel2: '#8a4f2d', pelo: '#e4e1da', peinado: 'corto', sombrero: ['#f1e6c8', '#d8c799', '#2e2a28'], bigote: true, edad: 3, cuello: 'camisa' },
  paciente_17: { cara: 'cuadrada', piel2: '#94572f', pelo: '#1a1716', peinado: 'corto', gorra: '#d39a2d', sombraBarba: true, cuello: 'redondo' },
  // Mujeres
  paciente_18: { cara: 'redonda', piel2: '#b56e44', pelo: '#251c1a', peinado: 'mono', aretes: '#e0b23c', edad: 1, cuello: 'redondo', labios: '#a8493f' },
  paciente_19: { cara: 'redonda', piel2: '#c98a5a', pelo: '#33211b', peinado: 'cola', aretes: '#d9d9d9', cuello: 'v', labios: '#b4504a' },
  paciente_20: { cara: 'ovalada', piel2: '#cf9468', pelo: '#4a2e20', peinado: 'melena', lentes: true, cuello: 'camisa', labios: '#b2524c' },
  paciente_21: { cara: 'ovalada', piel2: '#8f5532', pelo: '#191514', peinado: 'afro', aretes: '#e0b23c', cuello: 'redondo', labios: '#8e3b38' },
  paciente_22: { cara: 'redonda', piel2: '#ab663c', pelo: '#a9a6a1', peinado: 'mono', aretes: '#e0b23c', edad: 2, cuello: 'redondo', labios: '#a05045' },
  paciente_23: { cara: 'delgada', piel2: '#8d5230', pelo: '#dcd9d2', peinado: 'trenza', edad: 3, cuello: 'chal', labios: '#8f4a3e' },
  paciente_24: { cara: 'redonda', piel2: '#c07b4c', pelo: '#201a19', peinado: 'suelto', diadema: '#d2557a', cuello: 'redondo', labios: '#b4504a' },
}

// sien, pómulo, mandíbula (medio ancho) y altura del mentón
const CARAS = {
  ovalada: [168, 168, 96, 658],
  delgada: [160, 160, 92, 668],
  cuadrada: [172, 172, 132, 662],
  redonda: [176, 194, 146, 668],
}

const oscurecer = (hex, k) => '#' + [1, 3, 5].map((i) => Math.round(parseInt(hex.slice(i, i + 2), 16) * k).toString(16).padStart(2, '0')).join('')
const p = (d, fill = 'none', extra = '') => `<path d="${d}" fill="${fill}" ${extra}/>`
const espejo = (s) => s + `<g transform="matrix(-1 0 0 1 1024 0)">${s}</g>`
const svg = (linea, s) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024"><g stroke="${linea}" stroke-width="8" stroke-linejoin="round" stroke-linecap="round">${s}</g></svg>\n`
const NADA = 'stroke="none"'

function siluetaCara([s, c, m, y]) {
  return `M ${CX - s} 300 C ${CX - s} 150 ${CX + s} 150 ${CX + s} 300 C ${CX + s} 390 ${CX + c} 430 ${CX + c} 490 C ${CX + c} 570 ${CX + m} ${y} ${CX} ${y} C ${CX - m} ${y} ${CX - c} 570 ${CX - c} 490 C ${CX - c} 430 ${CX - s} 390 ${CX - s} 300 Z`
}

/** Pelo por detrás de la cabeza y por delante de la frente. */
const PEINADOS = {
  corto: (t) => ['', p('M 338 372 C 316 250 352 128 512 124 C 672 128 708 250 686 372 L 668 372 C 668 320 662 286 640 262 C 560 240 464 240 384 262 C 362 286 356 320 356 372 Z', t.pelo)],
  tupe: (t) => ['', p('M 336 384 C 306 250 330 142 430 128 C 470 92 610 88 664 158 C 716 210 712 300 688 384 L 670 380 C 672 322 664 288 640 264 C 590 274 520 262 470 226 C 446 262 410 270 380 272 C 360 300 354 330 354 380 Z', t.pelo) + p('M 470 226 C 440 196 436 170 446 150 M 560 246 C 540 214 540 190 556 162', 'none', `stroke="${t.hebra}" stroke-width="6"`)],
  rizado: (t) => {
    const bolas = [[352, 330, 34], [340, 268, 42], [366, 204, 48], [424, 158, 52], [496, 138, 54], [572, 146, 54], [636, 186, 50], [676, 244, 44], [676, 310, 36]]
    return ['', bolas.map(([x, y, r]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${t.pelo}"/>`).join('') + p('M 356 320 C 366 270 420 246 512 246 C 604 246 660 270 668 320 C 690 200 620 150 512 150 C 404 150 334 200 356 320 Z', t.pelo, NADA) + p('M 400 200 q 20 -26 44 -6 M 480 188 q 22 -26 46 -4 M 570 196 q 22 -24 44 0 M 390 256 q 16 -18 34 -6 M 602 254 q 18 -18 34 4', 'none', `stroke="${t.hebra}" stroke-width="6"`)]
  },
  calvo: (t) => ['', espejo(p('M 344 408 C 312 372 308 300 338 252 C 352 268 356 330 356 400 Z', t.pelo) + p('M 334 300 C 336 330 340 356 346 380', 'none', `stroke="${t.hebra}" stroke-width="5"`)) + p('M 430 214 C 452 198 486 192 512 194', 'none', 'stroke="#fff" stroke-width="10" opacity=".28"')],
  mono: (t) => [`<circle cx="512" cy="112" r="74" fill="${t.pelo}"/>` + p('M 474 96 C 492 74 532 74 550 96', 'none', `stroke="${t.hebra}" stroke-width="6"`), p('M 334 396 C 300 240 360 134 512 132 C 664 134 724 240 690 396 C 674 340 660 292 624 262 C 584 232 548 220 512 218 C 476 220 440 232 400 262 C 364 292 350 340 334 396 Z', t.pelo) + p('M 512 218 C 506 190 506 164 512 136 M 440 240 C 428 208 432 180 452 152 M 584 240 C 596 208 592 180 572 152', 'none', `stroke="${t.hebra}" stroke-width="6"`)],
  cola: (t) => [p('M 640 170 C 760 130 816 250 788 372 C 770 460 800 540 764 640 C 716 610 690 520 694 420 Z', t.pelo) + p('M 716 230 C 752 300 742 420 752 560', 'none', `stroke="${t.hebra}" stroke-width="6"`), p('M 334 392 C 296 240 366 130 512 128 C 664 130 724 240 690 388 C 676 330 664 300 640 270 C 560 262 480 240 440 200 C 424 262 372 292 354 330 C 346 350 340 370 334 392 Z', t.pelo) + p('M 440 200 C 446 176 460 158 480 146 M 560 254 C 600 220 610 190 600 160', 'none', `stroke="${t.hebra}" stroke-width="6"`)],
  melena: (t) => [p('M 326 300 C 280 420 272 560 306 668 C 370 700 654 700 718 668 C 752 560 744 420 698 300 Z', t.pelo), p('M 344 470 C 300 400 290 250 350 184 C 420 104 616 108 676 186 C 734 252 724 400 680 470 C 684 380 672 310 634 262 C 590 262 500 248 440 214 C 420 270 356 320 344 470 Z', t.pelo) + p('M 440 214 C 450 184 470 160 500 146 M 318 330 C 312 380 316 420 326 450 M 706 330 C 712 380 708 420 698 450', 'none', `stroke="${t.hebra}" stroke-width="6"`)],
  suelto: (t) => [p('M 330 260 C 250 380 268 520 236 640 C 224 720 262 806 330 812 C 380 780 644 780 694 812 C 762 806 800 720 788 640 C 756 520 774 380 694 260 Z', t.pelo) + p('M 284 520 C 276 600 262 660 280 750 M 740 520 C 748 600 762 660 744 750', 'none', `stroke="${t.hebra}" stroke-width="6"`), p('M 336 440 C 290 270 352 130 512 128 C 672 130 734 270 688 440 C 690 340 664 270 512 222 C 360 270 334 340 336 440 Z', t.pelo) + p('M 512 222 C 508 190 508 160 512 132', 'none', `stroke="${t.hebra}" stroke-width="6"`)],
  afro: (t) => {
    const bolas = []
    for (let i = 0; i < 15; i++) {
      const a = Math.PI * (0.84 + (i / 14) * 1.32)
      bolas.push([Math.round(512 + Math.cos(a) * 218), Math.round(350 + Math.sin(a) * 206), 62])
    }
    return [bolas.map(([x, y, r]) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${t.pelo}"/>`).join('') + `<ellipse cx="512" cy="350" rx="222" ry="210" fill="${t.pelo}" stroke="none"/>` + p('M 330 230 q 20 -26 44 -8 M 430 150 q 22 -24 46 -4 M 560 146 q 22 -22 46 2 M 660 226 q 20 -18 38 6 M 300 340 q 14 -22 34 -8 M 694 336 q 18 -16 34 6', 'none', `stroke="${t.hebra}" stroke-width="6"`), p('M 342 340 C 350 250 420 214 512 214 C 604 214 674 250 682 340 C 710 220 640 150 512 150 C 384 150 314 220 342 340 Z', t.pelo, NADA) + p('M 344 330 C 356 256 424 216 512 216 C 600 216 668 256 680 330')]
  },
  trenza: (t) => {
    const nudos = [0, 1, 2, 3, 4, 5].map((i) => p(`M ${700 - i * 4} ${508 + i * 66} C ${660 - i * 4} ${524 + i * 66} ${664 - i * 4} ${576 + i * 66} ${700 - i * 4} ${590 + i * 66} C ${742 - i * 4} ${574 + i * 66} ${738 - i * 4} ${524 + i * 66} ${700 - i * 4} ${508 + i * 66} Z`, t.pelo) + p(`M ${676 - i * 4} ${536 + i * 66} L ${724 - i * 4} ${566 + i * 66}`, 'none', `stroke="${t.hebra}" stroke-width="5"`))
    return [nudos.slice(0, 2).join(''), p('M 338 420 C 292 260 352 132 512 130 C 672 132 732 260 686 420 C 684 330 648 262 512 220 C 376 262 340 330 338 420 Z', t.pelo) + p('M 512 220 C 508 190 508 160 512 134 M 420 262 C 404 220 414 186 440 160 M 604 262 C 620 220 610 186 584 160', 'none', `stroke="${t.hebra}" stroke-width="6"`), nudos.slice(2).join('') + p('M 662 912 L 700 912 L 706 956 L 660 956 Z', '#c0453f')]
  },
}

function sombrero([claro, medio, cinta]) {
  return p('M 372 250 C 380 130 420 66 470 74 C 496 84 528 84 554 74 C 604 66 644 130 652 250 Z', claro) +
    p('M 374 214 C 440 190 584 190 650 214 L 654 262 C 584 238 440 238 370 262 Z', cinta) +
    p('M 512 226 C 720 226 846 286 846 330 C 846 368 720 330 512 330 C 304 330 178 368 178 330 C 178 286 304 226 512 226 Z M 372 262 C 440 238 584 238 652 262', medio) +
    p('M 512 236 C 700 236 820 288 836 318 C 740 282 640 268 512 268 C 384 268 284 282 188 318 C 204 288 324 236 512 236 Z', claro, NADA) +
    p('M 372 258 C 440 234 584 234 652 258') + p('M 440 130 C 450 112 462 104 476 102 M 584 130 C 574 112 562 104 548 102 M 250 306 C 320 288 380 284 430 284 M 600 284 C 660 286 720 292 770 306', 'none', `stroke="${oscurecer(medio, 0.78)}" stroke-width="5"`)
}

function gorra(color) {
  const o = oscurecer(color, 0.75)
  return p('M 330 300 C 316 160 400 84 512 84 C 624 84 708 160 694 300 C 600 262 424 262 330 300 Z', color) +
    p('M 512 86 C 508 140 508 200 512 268 M 430 100 C 396 150 384 210 386 278 M 594 100 C 628 150 640 210 638 278', 'none', `stroke="${o}" stroke-width="5"`) +
    p('M 322 312 C 330 262 424 246 512 246 C 600 246 694 262 702 312 C 640 296 384 296 322 312 Z', o) + `<circle cx="512" cy="84" r="12" fill="${o}"/>`
}

function cuelloDeRopa(tipo, r, k) {
  const { prenda, sombra } = r
  const n = 84 * k
  if (tipo === 'camisa' || tipo === 'polo') {
    return p(`M ${CX - n} 716 L ${CX} 880 L ${CX + n} 716 Z`, r.piel, NADA) +
      (r.camiseta ? p(`M ${CX - 58} 772 C ${CX - 30} 800 ${CX + 30} 800 ${CX + 58} 772 L ${CX} 884 Z`, r.camiseta) : '') +
      espejo(p(`M ${CX - n - 2} 700 C ${CX - n - 40} 730 ${CX - n - 56} 770 ${CX - n - 62} 812 L ${CX - n + 8} 864 L ${CX} 884 C ${CX - 50} 830 ${CX - n + 6} 780 ${CX - n - 2} 700 Z`, prenda)) +
      p(`M ${CX} 884 L ${CX} ${tipo === 'polo' ? 960 : 1024}`) + (tipo === 'camisa' ? `<circle cx="534" cy="960" r="8" fill="${r.linea}" stroke="none"/>` : '')
  }
  if (tipo === 'v') return p(`M ${CX - n - 14} 734 L ${CX} 900 L ${CX + n + 14} 734 Z`, r.piel, NADA) + p(`M ${CX - n - 14} 734 L ${CX} 900 L ${CX + n + 14} 734`) + p(`M ${CX - n - 36} 744 L ${CX} 930 L ${CX + n + 36} 744`, 'none', `stroke="${oscurecer(sombra, 0.8)}" stroke-width="5"`)
  return p(`M ${CX - n - 18} 732 C ${CX - 70} 830 ${CX + 70} 830 ${CX + n + 18} 732 Z`, r.piel, NADA) + p(`M ${CX - n - 18} 732 C ${CX - 70} 830 ${CX + 70} 830 ${CX + n + 18} 732`) + p(`M ${CX - n - 42} 742 C ${CX - 84} 862 ${CX + 84} 862 ${CX + n + 42} 742`, 'none', `stroke="${oscurecer(sombra, 0.8)}" stroke-width="5"`)
}

function dibujar(id, c) {
  const r = ROPA[id]
  const t = { ...c, piel: r.piel, hebra: c.edad >= 2 ? oscurecer(c.pelo, 0.72) : '#4d4644' }
  const medidas = CARAS[c.cara]
  const [, pomulo, , menton] = medidas
  const k = c.cara === 'redonda' ? 1.22 : c.cara === 'delgada' ? 0.94 : 1
  const n = 84 * k
  const [f1, d1, d2, f2] = r.x
  const [atras, frente, encima = ''] = PEINADOS[c.peinado](t)
  const surco = `stroke="${c.piel2}" stroke-width="5"`

  let base = atras
  // Hombros y pecho
  base += p(`M ${CX - n - 10} 722 C ${CX - n - 80} 770 ${f1 + 60} 780 ${f1 + 38} 880 C ${f1 + 20} 930 ${f1 + 8} 980 ${f1} 1030 L ${f2} 1030 C ${f2 - 8} 980 ${f2 - 20} 930 ${f2 - 38} 880 C ${f2 - 60} 780 ${CX + n + 80} 770 ${CX + n + 10} 722 Z`, r.prenda)
  if (r.manga === 'piel') {
    // Manga corta: termina en y = 960 y sigue el brazo
    base += p(`M ${f1 + 14} 950 L ${f1} 1030 L ${d1} 1030 L ${d1 + 2} 966 Z`, r.piel, NADA) + p(`M ${f1 + 14} 950 L ${f1} 1030`) + p(`M ${f1 + 6} 944 C ${f1 + 50} 962 ${d1 - 40} 972 ${d1 + 2} 970`)
    base += p(`M ${f2 - 14} 950 L ${f2} 1030 L ${d2} 1030 L ${d2 - 2} 966 Z`, r.piel, NADA) + p(`M ${f2 - 14} 950 L ${f2} 1030`) + p(`M ${f2 - 6} 944 C ${f2 - 50} 962 ${d2 + 40} 972 ${d2 - 2} 970`)
  }
  base += p(`M ${d1 + 10} 900 C ${d1 + 2} 940 ${d1} 980 ${d1} 1030 M ${d2 - 10} 900 C ${d2 - 2} 940 ${d2} 980 ${d2} 1030`)
  // Cuello
  base += p(`M ${CX - n} 590 L ${CX - n} 700 C ${CX - n - 4} 720 ${CX - n - 14} 730 ${CX - n - 18} 736 C ${CX - 60} 820 ${CX + 60} 820 ${CX + n + 18} 736 C ${CX + n + 14} 730 ${CX + n + 4} 720 ${CX + n} 700 L ${CX + n} 590 Z`, r.piel)
  base += p(`M ${CX - n + 4} 610 L ${CX - n + 4} 676 C ${CX - 40} 740 ${CX + 40} 740 ${CX + n - 4} 676 L ${CX + n - 4} 610 Z`, c.piel2, `${NADA} opacity=".55"`)
  base += cuelloDeRopa(c.cuello === 'chal' ? 'redondo' : c.cuello, r, k)
  if (c.cuello === 'chal') {
    base += espejo(p(`M ${CX - n - 6} 712 C ${CX - n - 90} 760 ${f1 + 40} 780 ${f1 + 22} 900 C ${f1 + 90} 960 ${d1 + 40} 960 ${CX - 130} 940 C ${CX - 90} 960 ${CX - 44} 966 ${CX} 992 C ${CX - 10} 920 ${CX - 60} 820 ${CX - n - 6} 712 Z`, r.chal) + p(`M ${CX - n - 40} 770 C ${CX - 130} 830 ${CX - 90} 890 ${CX - 60} 940 M ${f1 + 90} 850 C ${f1 + 140} 890 ${d1 + 60} 900 ${CX - 160} 890`, 'none', `stroke="${oscurecer(r.chal, 0.74)}" stroke-width="5"`))
  }
  if (r.delantal) {
    base += p(`M 392 1030 L 392 900 C 440 916 584 916 632 900 L 632 1030`, r.delantal) + p(`M 392 900 L ${CX - n - 24} 742 M 632 900 L ${CX + n + 24} 742`, 'none', `stroke="${r.linea}" stroke-width="24"`) + p(`M 392 900 L ${CX - n - 24} 742 M 632 900 L ${CX + n + 24} 742`, 'none', `stroke="${r.delantal}" stroke-width="12"`)
  }
  // Orejas
  const oreja = CX - pomulo
  base += espejo(p(`M ${oreja + 12} 398 C ${oreja - 40} 372 ${oreja - 56} 420 ${oreja - 44} 470 C ${oreja - 34} 516 ${oreja - 4} 528 ${oreja + 16} 512 Z`, r.piel) + p(`M ${oreja - 4} 424 C ${oreja - 32} 420 ${oreja - 28} 460 ${oreja - 14} 482`, 'none', `stroke="${c.piel2}" stroke-width="6"`) + (c.aretes ? `<circle cx="${oreja - 14}" cy="516" r="11" fill="${c.aretes}" stroke-width="5"/>` : ''))
  // Cara, con sombra en el borde y bajo el pelo
  const cara = siluetaCara(medidas)
  base += p(cara, r.piel)
  base += `<clipPath id="c"><path d="${cara}"/></clipPath><g clip-path="url(#c)">` +
    p(`M ${CX + pomulo + 8} 300 C ${CX + pomulo - 16} 460 ${CX + pomulo - 16} 560 ${CX + 40} ${menton + 4} L ${CX + pomulo + 40} ${menton + 10} Z`, c.piel2, `${NADA} opacity=".38"`) +
    (c.peinado === 'calvo' ? '' : p('M 320 330 C 350 270 420 258 512 246 C 604 258 674 270 704 330 L 704 200 L 320 200 Z', c.piel2, `${NADA} opacity=".5"`)) +
    ((c.sombrero || c.gorra) ? p('M 320 344 C 400 318 624 318 704 344 L 704 200 L 320 200 Z', c.piel2, `${NADA} opacity=".6"`) : '') +
    (c.sombraBarba ? p('M 310 440 C 350 500 380 590 430 552 C 470 520 554 520 594 552 C 644 590 674 500 714 440 L 714 700 L 310 700 Z', '#2c1c16', `${NADA} opacity=".16"`) : '') +
    (c.barba ? p(`M 310 430 C 344 470 352 540 400 536 C 440 508 470 512 512 516 C 554 512 584 508 624 536 C 672 540 680 470 714 430 L 720 700 L 304 700 Z M 430 556 C 420 610 460 606 512 606 C 564 606 604 610 594 556 C 570 540 454 540 430 556 Z`, c.pelo, 'fill-rule="evenodd"') : '') +
    '</g>' + p(cara)
  if (c.cara === 'redonda' && !c.barba) base += p(`M ${CX - 74} ${menton + 18} C ${CX - 30} ${menton + 38} ${CX + 30} ${menton + 38} ${CX + 74} ${menton + 18}`, 'none', surco)
  // Nariz
  base += p('M 488 372 C 500 410 490 440 474 466 C 462 490 480 500 494 494 C 504 506 524 506 532 494 C 552 500 562 484 550 468', 'none', 'stroke-width="7"')
  // Edad
  if (c.edad >= 1) base += espejo(p('M 432 506 C 416 520 408 536 410 556', 'none', surco))
  if (c.edad >= 2) base += espejo(p('M 398 446 C 414 460 440 460 456 450 M 376 398 L 360 392 M 376 412 L 358 414', 'none', surco)) + (c.sombrero ? '' : p('M 446 290 C 480 282 544 282 578 290 M 462 314 C 490 308 534 308 562 314', 'none', surco))
  if (c.edad >= 3) base += espejo(p('M 384 520 C 374 540 374 560 382 580 M 452 612 C 460 622 474 626 484 624', 'none', surco))
  if (c.bigote) base += p('M 512 512 C 480 498 440 514 418 550 C 452 552 484 542 512 536 C 540 542 572 552 606 550 C 584 514 544 498 512 512 Z', c.pelo, 'stroke-width="6"')
  base += p('M 484 592 C 500 598 524 598 540 592', 'none', surco)
  if (c.sombrero || c.gorra) {
    base += espejo(p(`M 338 400 C 326 360 328 320 334 290 L 366 290 C 358 330 356 360 354 392 Z`, c.pelo)) + (c.sombrero ? sombrero(c.sombrero) : gorra(c.gorra))
  } else base += frente
  if (c.diadema) base += p('M 330 300 C 340 190 420 158 512 158 C 604 158 684 190 694 300 L 676 292 C 664 212 600 184 512 184 C 424 184 360 212 348 292 Z', c.diadema, 'stroke-width="6"')
  base += encima

  // Ojos y cejas
  const mujer = Boolean(c.labios)
  const ceja = c.edad >= 2 ? oscurecer(c.pelo, 0.86) : c.pelo
  const cejas = (baja) => espejo(`<g transform="rotate(${baja ? -13 : 0} 428 346)">${p(mujer ? 'M 376 358 C 396 336 440 332 474 342 C 476 350 474 354 470 356 C 440 348 404 350 376 358 Z' : 'M 372 362 C 380 334 440 326 474 336 C 480 346 478 358 470 360 C 440 354 404 354 372 362 Z', ceja, 'stroke-width="5"')}</g>`)
  const lentes = c.lentes ? espejo('<circle cx="428" cy="410" r="60" fill="#fff" fill-opacity=".12" stroke-width="7"/>' + p(`M 370 398 L ${CX - pomulo + 4} 390`, 'none', 'stroke-width="7"')) + p('M 488 402 C 500 392 524 392 536 402', 'none', 'stroke-width="7"') : ''
  const ojo = (x) => `<path d="M ${x - 42} 412 C ${x - 26} 376 ${x + 26} 376 ${x + 42} 412 C ${x + 26} 442 ${x - 26} 442 ${x - 42} 412 Z" fill="#fff" stroke="none"/><circle cx="${x}" cy="409" r="25" fill="#2a1712" stroke="none"/><circle cx="${x + 9}" cy="400" r="7" fill="#fff" stroke="none"/>` + p(`M ${x - 44} 412 C ${x - 26} 374 ${x + 26} 374 ${x + 44} 412`)
  const pestanas = mujer ? espejo(p('M 384 410 L 370 400 M 392 396 L 380 384', 'none', 'stroke-width="6"')) : ''
  const cerrado = espejo(p('M 386 412 C 404 428 452 428 470 412', 'none', 'stroke-width="7"'))
  const parpado = espejo(p('M 384 398 C 404 372 452 372 472 398 L 474 390 C 452 364 404 364 382 390 Z', r.piel, NADA))

  // Bocas (con bigote, un poco más abajo)
  const y = c.bigote ? 566 : 552
  const labio = mujer ? `stroke="${c.labios}"` : ''
  const capas = {
    base,
    ojos: ojo(428) + ojo(596) + pestanas + cejas(false) + lentes,
    ojos_cerrados: cerrado + cejas(false) + lentes,
    ojos_dolor: ojo(428) + ojo(596) + parpado + pestanas + cejas(true) + p('M 500 340 L 498 358 M 524 340 L 526 358', 'none', surco) + lentes,
    boca_cerrada: p(`M 446 ${y} C 476 ${y + 18} 548 ${y + 18} 578 ${y}`, 'none', labio),
    boca_entreabierta: p(`M 452 ${y} C 480 ${y - 4} 544 ${y - 4} 572 ${y} C 548 ${y + 24} 476 ${y + 24} 452 ${y} Z`, '#5a1a1c', labio) + p(`M 470 ${y + 2} L 554 ${y + 2} L 546 ${y + 9} L 478 ${y + 9} Z`, '#fff', NADA),
    boca_abierta: p(`M 448 ${y - 4} C 480 ${y - 8} 544 ${y - 8} 576 ${y - 4} C 566 ${y + 42} 458 ${y + 42} 448 ${y - 4} Z`, '#5a1a1c', labio) + p(`M 464 ${y} L 560 ${y} L 552 ${y + 10} L 472 ${y + 10} Z`, '#fff', NADA) + `<ellipse cx="512" cy="${y + 24}" rx="26" ry="8" fill="#d9707a" stroke="none"/>`,
    boca_o: `<ellipse cx="512" cy="${y + 10}" rx="30" ry="22" fill="#5a1a1c" ${labio}/><ellipse cx="512" cy="${y + 20}" rx="16" ry="7" fill="#d9707a" stroke="none"/>`,
    boca_dolor: p(`M 456 ${y + 12} C 480 ${y - 2} 544 ${y - 2} 568 ${y + 12}`, 'none', labio),
  }
  mkdirSync(join(DESTINO, id), { recursive: true })
  for (const [nombre, contenido] of Object.entries(capas)) writeFileSync(join(DESTINO, id, `${nombre}.svg`), svg(r.linea, contenido))
}

for (const [id, c] of Object.entries(PERSONAJES)) dibujar(id, c)
console.log(`${Object.keys(PERSONAJES).length} personajes dibujados en ${DESTINO}`)
