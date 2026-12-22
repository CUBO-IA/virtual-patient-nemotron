import { useEffect, useState } from 'react'
import { usePersonaje } from '../hooks/usePersonaje.js'
import { ROPA } from './ropa.js'

export const ANCHO = 1024
export const ALTO = 2100

/** Giro del antebrazo en el codo (grados) para cada postura. 0 = la mano cuelga recta hacia abajo. */
const GIRO = { regazo: 52, abdomen: 88, pecho: 118, explica: 160 }

/** Antebrazo y mano, dibujados hacia abajo desde el codo (0,0). `lado` 1 = izquierda de la pantalla, -1 = derecha. */
function Antebrazo({ ropa, ancho, largo, lado, giro }) {
  const a = ancho / 2
  const m = a * 0.72 // muñeca
  const tela = ropa.manga === 'larga'
  const mano = `M ${-m} ${largo - 6} C ${-m - 16} ${largo + 34} ${-m - 12} ${largo + 88} ${-m + 14} ${largo + 112}
    C ${-m + 34} ${largo + 128} ${m - 26} ${largo + 128} ${m - 8} ${largo + 108}
    C ${m + 12} ${largo + 84} ${m + 10} ${largo + 34} ${m} ${largo - 6} Z`
  return (
    <g className="ps-antebrazo" style={{ transform: `rotate(${-giro * lado}deg)` }}>
      <path d={mano} fill={ropa.piel} />
      <path d={`M ${lado * (m + 4)} ${largo + 14} c ${lado * 34} 10 ${lado * 40} 46 ${lado * 14} 60 c ${-lado * 14} 2 ${-lado * 20} -10 ${-lado * 22} -26`} fill={ropa.piel} />
      {[-0.42, 0.02, 0.44].map((k) => (
        <path key={k} d={`M ${m * k} ${largo + 72} L ${m * k * 0.9} ${largo + 114}`} fill="none" strokeWidth="5" />
      ))}
      <path
        d={`M ${-a} 0 C ${-a} ${-a * 1.25} ${a} ${-a * 1.25} ${a} 0 L ${m + (tela ? 6 : 0)} ${largo} L ${-m - (tela ? 6 : 0)} ${largo} Z`}
        fill={tela ? ropa.prenda : ropa.piel}
      />
      {tela && <path d={`M ${-m - 8} ${largo - 26} L ${m + 8} ${largo - 26}`} fill="none" strokeWidth="5" />}
    </g>
  )
}

/** Pedazo de brazo entre el borde de la ilustración y el codo. */
function Brazo({ ropa, fuera, dentro, lado, codoY, conManguito }) {
  const color = ropa.manga === 'piel' ? ropa.piel : ropa.prenda
  const corta = ropa.manga === 'corta'
  const f2 = fuera - 16 * lado
  const d2 = dentro - 10 * lado
  const mitad = 1120
  const contorno = `M ${fuera} 1006 L ${fuera - 2 * lado} 1020 C ${fuera - 10 * lado} 1090 ${f2} 1140 ${f2} ${codoY}`
  const interior = `M ${dentro} 1006 L ${dentro} 1020 C ${dentro} 1090 ${d2} 1140 ${d2} ${codoY}`
  const forma = `M ${fuera} 1010 L ${fuera} 1016 C ${fuera - 10 * lado} 1090 ${f2} 1140 ${f2} ${codoY} L ${d2} ${codoY} C ${d2} 1140 ${dentro} 1090 ${dentro} 1016 L ${dentro} 1010 Z`
  return (
    <g>
      <path d={forma} fill={color} stroke="none" />
      {corta && <path d={`M ${fuera - 8 * lado} 1070 L ${f2} ${codoY} L ${d2} ${codoY} L ${dentro} 1070 Z`} fill={ropa.piel} stroke="none" />}
      {ropa.axila && <path d={`M ${dentro} 1012 L ${dentro - 24 * lado} 1012 Q ${dentro - 16 * lado} 1090 ${dentro - 2 * lado} 1170 Z`} fill={ropa.sombra} stroke="none" />}
      <path d={contorno} fill="none" />
      <path d={interior} fill="none" />
      {corta && (
        <path d={`M ${fuera} 1012 C ${fuera - 8 * lado} 1060 ${f2 - 4 * lado} 1090 ${f2 - 6 * lado} ${mitad} L ${dentro + 4 * lado} ${mitad + 14} L ${dentro} 1012`} fill={ropa.prenda} />
      )}
      {conManguito && (
        <g className="ps-manguito">
          <path d={`M ${fuera - 20 * lado} 1068 L ${dentro + 10 * lado} 1068 L ${dentro + 4 * lado} 1196 L ${f2 - 12 * lado} 1196 Z`} fill="#2f5f8a" />
          <path d={`M ${fuera - 10 * lado} 1150 L ${dentro} 1150`} fill="none" stroke="#dfe9f2" strokeWidth="8" />
        </g>
      )}
    </g>
  )
}

function Zapato({ x, lado, color }) {
  return (
    <g>
      <path d={`M ${x - 58} 1960 L ${x + 58} 1960 C ${x + 76} 1995 ${x + 84} 2030 ${x + 80} 2056 C ${x + 76} 2076 ${x - 76} 2076 ${x - 80} 2056 C ${x - 84} 2030 ${x - 76} 1995 ${x - 58} 1960 Z`} fill={color} />
      <path d={`M ${x - 79} 2046 C ${x - 40} 2060 ${x + 40} 2060 ${x + 79} 2046`} fill="none" strokeWidth="6" />
      <path d={`M ${x - 30} 1996 L ${x + 30} 1996`} fill="none" strokeWidth="5" opacity=".55" transform={`rotate(${lado * 4} ${x} 1996)`} />
    </g>
  )
}

function Piernas({ ropa }) {
  const { tela, telaSombra, piel, zapato } = ropa
  if (ropa.abajo === 'falda') {
    return (
      <g>
        <path d="M 338 1780 L 350 1970 L 452 1970 L 462 1780 Z" fill={piel} />
        <path d="M 562 1780 L 572 1970 L 674 1970 L 686 1780 Z" fill={piel} />
        <Zapato x={400} lado={1} color={zapato} />
        <Zapato x={624} lado={-1} color={zapato} />
        <path d="M 262 1396 C 214 1470 212 1580 246 1650 L 262 1842 C 420 1872 604 1872 762 1842 L 778 1650 C 812 1580 810 1470 762 1396 Z" fill={tela} />
        <path d="M 246 1650 C 330 1600 430 1604 512 1640 C 594 1604 694 1600 778 1650 L 772 1712 C 690 1650 594 1650 512 1690 C 430 1650 334 1650 252 1712 Z" fill={telaSombra} stroke="none" />
        <path d="M 512 1650 L 512 1800 M 372 1690 L 362 1846 M 652 1690 L 662 1846" fill="none" strokeWidth="5" opacity=".6" />
      </g>
    )
  }
  const pierna = (e) => {
    const p = (x) => 512 + (x - 512) * e // refleja la pierna para el otro lado
    return (
      <g>
        <Zapato x={p(382)} lado={e} color={zapato} />
        <path
          d={`M ${p(252)} 1396 C ${p(206)} 1470 ${p(212)} 1590 ${p(262)} 1668 L ${p(302)} 1986 C ${p(340)} 1998 ${p(420)} 1998 ${p(460)} 1986 L ${p(482)} 1668 C ${p(512)} 1590 ${p(518)} 1480 ${p(510)} 1396 Z`}
          fill={tela}
        />
        <path d={`M ${p(258)} 1652 C ${p(320)} 1712 ${p(430)} 1712 ${p(484)} 1652 L ${p(478)} 1720 C ${p(430)} 1752 ${p(320)} 1752 ${p(270)} 1722 Z`} fill={telaSombra} stroke="none" />
        <path d={`M ${p(270)} 1636 C ${p(320)} 1690 ${p(420)} 1692 ${p(470)} 1640`} fill="none" strokeWidth="5" />
        <path d={`M ${p(306)} 1950 C ${p(350)} 1962 ${p(410)} 1962 ${p(462)} 1950`} fill="none" strokeWidth="5" />
      </g>
    )
  }
  return (
    <g>
      {pierna(1)}
      {pierna(-1)}
    </g>
  )
}

function Torso({ ropa }) {
  const [, l, r] = ropa.x
  const b = ropa.panza || 0 // el torso se ensancha hacia el vientre
  const ruedo = 1486 + b * 0.5
  const [ci, cd, colorInterior] = ropa.interior || []
  const lado = `M ${l} 1012 C ${l + 6 - b * 0.5} 1130 ${l + 4 - b * 1.3} 1300 ${l - 14 - b * 0.4} 1440`
  return (
    <g>
      <path d={`M ${l} 1008 C ${l + 6 - b * 0.5} 1130 ${l + 4 - b * 1.3} 1300 ${l - 14 - b * 0.4} 1440 C ${l + 120} ${ruedo} ${r - 120} ${ruedo} ${r + 14 + b * 0.4} 1440 C ${r - 4 + b * 1.3} 1300 ${r - 6 + b * 0.5} 1130 ${r} 1008 Z`} fill={ropa.prenda} stroke="none" />
      {!b && <path d={`M ${l + 2} 1060 C ${l + 40} 1180 ${l + 40} 1310 ${l + 26} 1440 L ${l - 14} 1440 C ${l + 4} 1300 ${l + 6} 1150 ${l} 1060 Z`} fill={ropa.sombra} stroke="none" />}
      {!b && <path d={`M ${r - 2} 1060 C ${r - 40} 1180 ${r - 40} 1310 ${r - 26} 1440 L ${r + 14} 1440 C ${r - 4} 1300 ${r - 6} 1150 ${r} 1060 Z`} fill={ropa.sombra} stroke="none" />}
      {b > 0 && <path d={`M ${l + 70} 1392 C ${l + 180} 1446 ${r - 180} 1446 ${r - 70} 1392 C ${r - 160} 1476 ${l + 160} 1476 ${l + 70} 1392 Z`} fill={ropa.sombra} stroke="none" />}
      {ropa.axila && <path d={`M ${l} 1010 L ${l + 24} 1010 Q ${l + 30} 1090 ${l + 34} 1160 L ${l + 4} 1160 Z M ${r} 1010 L ${r - 24} 1010 Q ${r - 30} 1090 ${r - 34} 1160 L ${r - 4} 1160 Z`} fill={ropa.sombra} stroke="none" />}
      {ropa.interior && (
        <>
          <path d={`M ${ci} 1008 L ${ci - 22} 1470 L ${cd + 22} 1470 L ${cd} 1008 Z`} fill={colorInterior} stroke="none" />
          <path d={`M ${ci} 1012 L ${ci - 22} 1470 M ${cd} 1012 L ${cd + 22} 1470`} fill="none" />
        </>
      )}
      {ropa.centro === 'botones' && (
        <>
          <path d="M 512 1012 L 512 1470" fill="none" />
          {[1090, 1220, 1350].map((y) => <circle key={y} cx="534" cy={y} r="8" fill={ropa.linea} stroke="none" />)}
        </>
      )}
      <path d={`${lado} M ${r} 1012 C ${r - 6 + b * 0.5} 1130 ${r - 4 + b * 1.3} 1300 ${r + 14 + b * 0.4} 1440 C ${r - 120} ${ruedo} ${l + 120} ${ruedo} ${l - 14 - b * 0.4} 1440`} fill="none" />
      {ropa.delantal && (
        <>
          <path d="M 392 1000 L 392 1150 C 330 1170 300 1230 292 1300 L 286 1640 C 420 1676 604 1676 738 1640 L 732 1300 C 724 1230 694 1170 632 1150 L 632 1000" fill={ropa.delantal} />
          <path d="M 412 1330 L 612 1330 L 604 1450 C 560 1466 464 1466 420 1450 Z M 512 1330 L 512 1460" fill="none" strokeWidth="5" />
        </>
      )}
    </g>
  )
}

function Silla() {
  return (
    <g stroke="#3b2a20">
      <path d="M 196 1500 L 168 2040 M 828 1500 L 856 2040" fill="none" strokeWidth="34" />
      <path d="M 196 1500 L 168 2040 M 828 1500 L 856 2040" fill="none" stroke="#8d99a6" strokeWidth="20" />
      <path d="M 150 900 C 150 850 180 830 230 830 L 794 830 C 844 830 874 850 874 900 L 846 1470 L 178 1470 Z" fill="#4f7f86" />
      <path d="M 190 1440 C 160 1440 150 1470 156 1510 C 160 1545 180 1556 210 1556 L 814 1556 C 844 1556 864 1545 868 1510 C 874 1470 864 1440 834 1440 Z" fill="#5d9199" />
    </g>
  )
}

/**
 * Paciente de cuerpo completo, sentado. La cabeza y los hombros son las ilustraciones de siempre (con su parpadeo y su
 * boca sincronizada); el resto se dibuja en SVG con los colores de su ropa.
 */
export default function PacienteSentado({ paciente, estado, expresion, postura = 'regazo', conManguito = false }) {
  const { patientId, hablando, baseSrc, ojosSrc, bocaSrc } = usePersonaje({ paciente, estado, expresion })
  const [falla, setFalla] = useState(false)
  useEffect(() => setFalla(false), [patientId])

  const ropa = ROPA[patientId]
  const [f1, d1, d2, f2] = ropa.x
  const codoY = 1262
  const anchoIzq = d1 - f1 + 4
  const anchoDer = f2 - d2 + 4
  const codoIzq = (f1 + d1) / 2 - 13
  const codoDer = (f2 + d2) / 2 + 13
  const largo = 168
  const iniciales = (paciente?.nombre || '?').trim().split(/\s+/).slice(0, 2).map((p) => p[0]?.toUpperCase()).join('')

  return (
    <svg
      className={`ps ${estado || 'reposo'}`}
      viewBox={`0 0 ${ANCHO} ${ALTO}`}
      role="img"
      aria-label={`${paciente?.nombre || 'Paciente'}, sentado frente a tu escritorio`}
    >
      <ellipse cx="512" cy="2056" rx="430" ry="34" fill="#000" opacity=".16" />
      <Silla />
      <g stroke={ropa.linea} strokeWidth="8" strokeLinejoin="round" strokeLinecap="round">
        <g className="ps-tronco">
          {falla ? (
            <g>
              <path d={`M ${f1} 1024 C ${f1 + 20} 780 330 720 512 720 C 694 720 ${f2 - 20} 780 ${f2} 1024 Z`} fill={ropa.prenda} />
              <circle cx="512" cy="430" r="270" fill={ropa.piel} />
              <text x="512" y="430" className="ps-iniciales" fill={ropa.linea} stroke="none">{iniciales}</text>
            </g>
          ) : (
            <g>
              {ropa.interior && <rect x={ropa.interior[0] - 40} y="780" width={ropa.interior[1] - ropa.interior[0] + 80} height="244" fill={ropa.interior[2]} stroke="none" />}
              {[baseSrc, ojosSrc, bocaSrc].map((src, i) => (
                <image key={i} href={src} width="1024" height="1024" onError={() => setFalla(true)} />
              ))}
            </g>
          )}
        </g>
        <Piernas ropa={ropa} />
        <g className="ps-tronco">
          <Torso ropa={ropa} />
          <Brazo ropa={ropa} fuera={f1} dentro={d1} lado={1} codoY={codoY} />
          <g transform={`translate(${codoIzq} ${codoY})`}>
            <Antebrazo ropa={ropa} ancho={anchoIzq} largo={largo} lado={1} giro={GIRO[postura] ?? GIRO.regazo} />
          </g>
          <Brazo ropa={ropa} fuera={f2} dentro={d2} lado={-1} codoY={codoY} conManguito={conManguito} />
          <g transform={`translate(${codoDer} ${codoY})`} className={hablando ? 'ps-gesto' : ''}>
            <Antebrazo ropa={ropa} ancho={anchoDer} largo={largo} lado={-1} giro={GIRO.regazo} />
          </g>
        </g>
      </g>
    </svg>
  )
}
