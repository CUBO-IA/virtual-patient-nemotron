/** Fondo de la escena: consultorio con ventana al volcán, camilla y piso. Es decorativo. */
export default function Consultorio() {
  return (
    <svg className="esc-fondo" viewBox="0 0 1600 900" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <rect width="1600" height="600" fill="#f4e8d2" />
      <rect y="360" width="1600" height="240" fill="#dfe9e2" />
      <rect y="352" width="1600" height="10" fill="#c5d5cb" />
      <rect y="586" width="1600" height="18" fill="#b7a486" />

      {/* Piso */}
      <rect y="604" width="1600" height="296" fill="#d9c5a4" />
      <g stroke="#c9b28d" strokeWidth="3">
        <path d="M0 660 H1600 M0 740 H1600 M0 850 H1600" />
        {[-900, -600, -300, 0, 300, 600, 900].map((d) => <path key={d} d={`M ${800 + d * 0.62} 604 L ${800 + d * 1.5} 900`} />)}
      </g>

      {/* Ventana */}
      <g>
        <rect x="170" y="70" width="330" height="260" rx="6" fill="#fffaf0" stroke="#a8906c" strokeWidth="6" />
        <clipPath id="esc-vidrio"><rect x="186" y="86" width="298" height="228" /></clipPath>
        <g clipPath="url(#esc-vidrio)">
          <rect x="186" y="86" width="298" height="228" fill="#a9d6ea" />
          <circle cx="430" cy="132" r="24" fill="#ffe08a" />
          <path d="M186 262 L268 196 L318 150 Q334 142 352 152 L372 174 L402 164 L484 250 V314 H186 Z" fill="#5d8a76" />
          <path d="M186 282 Q250 252 330 276 T484 268 V314 H186 Z" fill="#7fae7c" />
          <path d="M220 128 q14 -18 32 -6 q20 -12 32 8 h-70 z" fill="#fff" opacity=".85" />
        </g>
        <path d="M335 86 V314 M186 200 H484" stroke="#fffaf0" strokeWidth="9" />
        <rect x="156" y="328" width="358" height="14" rx="4" fill="#c9ad82" />
      </g>

      {/* Lámina de anatomía y diploma */}
      <g>
        <rect x="1080" y="66" width="150" height="206" rx="4" fill="#fffdf6" stroke="#8a7a62" strokeWidth="5" />
        <path d="M1155 206 C1096 160 1108 112 1136 114 C1150 115 1155 130 1155 130 C1155 130 1160 115 1174 114 C1202 112 1214 160 1155 206 Z" fill="#d9695f" />
        <path d="M1104 226 H1206 M1118 244 H1192" stroke="#c9bfae" strokeWidth="6" />
        <rect x="1270" y="96" width="170" height="122" rx="4" fill="#fffdf6" stroke="#b08b4f" strokeWidth="8" />
        <path d="M1310 132 H1400 M1296 154 H1414 M1322 174 H1388" stroke="#cfc4b0" strokeWidth="6" />
        <circle cx="1355" cy="194" r="9" fill="#c9a04e" />
      </g>

      {/* Camilla */}
      <g stroke="#6d7c80" strokeWidth="5">
        <path d="M1130 500 V640 M1520 500 V640 M1130 596 H1520" fill="none" strokeWidth="12" />
        <rect x="1100" y="446" width="450" height="58" rx="16" fill="#6fa3a8" />
        <path d="M1110 446 L1080 380 Q1078 366 1096 366 L1240 440 V450 Z" fill="#7fb2b6" />
        <rect x="1260" y="440" width="290" height="14" rx="6" fill="#fffdf6" stroke="#d5d0c2" />
      </g>

      {/* Planta */}
      <g>
        <g fill="#5b9465" stroke="#3f7049" strokeWidth="3">
          <path d="M120 560 C60 500 50 430 70 400 C110 430 130 490 126 560 Z" />
          <path d="M124 560 C110 470 130 390 156 370 C176 420 164 500 134 560 Z" />
          <path d="M130 560 C160 490 200 460 226 460 C220 510 180 550 136 566 Z" />
        </g>
        <path d="M78 552 H178 L164 650 H92 Z" fill="#c9764f" stroke="#9b5637" strokeWidth="4" />
      </g>
    </svg>
  )
}
