import { useEffect, useRef, useState } from 'react'
import DatosPersonales from '../components/DatosPersonales.jsx'
import SignosVitales from '../components/SignosVitales.jsx'
import { renderWithGlossaryTips } from '../components/GlossaryTip.jsx'
import Consultorio from './Consultorio.jsx'
import PacienteSentado, { ALTO, ANCHO } from './PacienteSentado.jsx'
import { ZONAS, posturaSegunTexto } from './zonas.js'

const pct = (n, total) => `${(n / total) * 100}%`

/** Objeto del escritorio: un botón con su dibujo y su nombre. */
function Objeto({ nombre, dibujo, activo, onClick, aviso }) {
  return (
    <button type="button" className={`esc-objeto ${activo ? 'activo' : ''}`} aria-pressed={activo} onClick={onClick}>
      <svg viewBox="0 0 100 80" aria-hidden="true">{dibujo}</svg>
      <span>{nombre}{aviso ? ` (${aviso})` : ''}</span>
    </button>
  )
}

const DIBUJOS = {
  expediente: (
    <g stroke="#6b4a2c" strokeWidth="3" strokeLinejoin="round">
      <path d="M14 18 H40 L46 26 H86 V72 H14 Z" fill="#e0b56a" />
      <path d="M22 12 H78 V60 H22 Z" fill="#fffdf6" />
      <path d="M30 24 H70 M30 34 H70 M30 44 H56" fill="none" stroke="#9aa7b5" />
      <path d="M10 34 H82 L90 72 H18 Z" fill="#efc97f" />
    </g>
  ),
  signos: (
    <g stroke="#1f3b57" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round">
      <rect x="8" y="30" width="46" height="38" rx="6" fill="#3f78a8" />
      <path d="M16 58 H46" stroke="#dfe9f2" fill="none" />
      <path d="M54 50 C66 52 58 26 70 28" fill="none" />
      <circle cx="78" cy="26" r="17" fill="#fffdf6" />
      <path d="M78 26 L87 17" stroke="#c2453d" fill="none" />
    </g>
  ),
  pruebas: (
    <g stroke="#3b4a4f" strokeWidth="3" strokeLinejoin="round">
      <path d="M24 12 H38 V60 Q31 70 24 60 Z" fill="#fffdf6" />
      <path d="M24 36 H38 V60 Q31 70 24 60 Z" fill="#c2453d" />
      <path d="M44 12 H58 V60 Q51 70 44 60 Z" fill="#fffdf6" />
      <path d="M44 30 H58 V60 Q51 70 44 60 Z" fill="#e6c35c" />
      <path d="M64 12 H78 V60 Q71 70 64 60 Z" fill="#fffdf6" />
      <path d="M64 42 H78 V60 Q71 70 64 60 Z" fill="#6aa6c9" />
      <path d="M14 46 H88 V54 H14 Z" fill="#b98a55" />
    </g>
  ),
  notas: (
    <g stroke="#3b4a6b" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round">
      <path d="M20 14 H74 V72 H20 Z" fill="#fffdf6" />
      <path d="M20 14 H30 V72 H20 Z" fill="#7a86b8" />
      <path d="M40 28 H66 M40 40 H66 M40 52 H58" fill="none" stroke="#9aa7b5" />
      <path d="M66 66 L88 30 L94 34 L72 70 L64 73 Z" fill="#e6c35c" />
    </g>
  ),
}

const TITULOS = { expediente: 'Expediente', signos: 'Signos vitales', notas: 'Conversación' }

/**
 * El consultorio visto desde la silla del médico: el paciente de cuerpo completo al otro lado del escritorio.
 * Se toca su cuerpo para empezar una pregunta y los objetos del escritorio para ver el expediente, tomar los signos
 * vitales, pedir pruebas o releer la conversación.
 */
export default function EscenaConsulta({
  paciente,
  motivo,
  estado,
  expresion,
  mensajes,
  enviando,
  escribiendo,
  bloqueado,
  soloSaludo,
  onTocar,
  sonando,
  onEscuchar,
  conversacion,
  signosActivo,
  signos,
  cargandoSignos,
  onTomarSignos,
  onPruebas,
}) {
  const [hoja, setHoja] = useState(mensajes.length ? null : 'expediente') // al empezar, el expediente está abierto con el motivo de consulta
  const globo = useRef(null)
  const papel = useRef(null)
  const raiz = useRef(null)
  const ultimo = mensajes[mensajes.length - 1]
  const dicho = ultimo?.role === 'assistant' ? ultimo : null

  // Al entrar al consultorio, la escena y la caja de texto quedan a la vista
  useEffect(() => {
    raiz.current?.closest('.main')?.scrollIntoView({ block: 'start' })
  }, [])

  // La primera pregunta cierra el expediente para dejar ver al paciente
  useEffect(() => {
    if (enviando) setHoja((h) => (h === 'expediente' ? null : h))
  }, [enviando])

  useEffect(() => {
    if (globo.current) globo.current.scrollTop = globo.current.scrollHeight
  }, [dicho?.content])

  // La conversación se abre por el final, donde está lo último que se dijo
  useEffect(() => {
    const lista = hoja === 'notas' && papel.current?.querySelector('.mensajes')
    if (lista) lista.scrollTop = lista.scrollHeight
  }, [hoja])

  const abrir = (cual) => setHoja((h) => (h === cual ? null : cual))
  function usarTensiometro() {
    abrir('signos')
    if (!signos && !cargandoSignos) onTomarSignos()
  }

  // El paciente se inclina a escuchar mientras el estudiante escribe
  const animo = estado === 'reposo' && escribiendo ? 'escuchando' : estado
  const mano = posturaSegunTexto(dicho?.content || (mensajes.length ? '' : motivo))
  const postura = mano === 'regazo' && estado === 'hablando' ? 'explica' : mano

  return (
    <div className="esc" ref={raiz} onKeyDown={(e) => e.key === 'Escape' && setHoja(null)}>
      <Consultorio />

      <div className="esc-figura" style={{ aspectRatio: `${ANCHO} / ${ALTO}` }}>
        <PacienteSentado paciente={paciente} estado={animo} expresion={expresion} postura={postura} conManguito={Boolean(signos)} />
        {ZONAS.map((z) => (
          <button
            key={z.id}
            type="button"
            className="esc-zona"
            style={{ left: pct(z.x, ANCHO), top: pct(z.y, ALTO), width: pct(z.r * 2, ANCHO) }}
            disabled={bloqueado}
            onClick={() => onTocar(z)}
            aria-label={`Preguntar por: ${z.nombre.toLowerCase()}`}
          >
            <span>{z.nombre}</span>
          </button>
        ))}
      </div>

      <div className="esc-globo-zona" aria-live="polite">
        {dicho ? (
          <div className="esc-globo">
            <div className="esc-globo-texto" ref={globo}>
              {dicho.content ? (
                renderWithGlossaryTips(dicho.content)
              ) : (
                <span className="escribiendo" aria-label="El paciente está pensando"><span>•</span><span>•</span><span>•</span></span>
              )}
            </div>
            {dicho.content && !enviando && (
              <button type="button" className="esc-escuchar" onClick={onEscuchar} aria-label={sonando ? 'Pausar la voz' : 'Escuchar de nuevo'}>
                <i className={`bi ${sonando ? 'bi-pause-fill' : 'bi-volume-up-fill'}`} />
              </button>
            )}
          </div>
        ) : (
          <p className="esc-ayuda">
            {soloSaludo ? 'El paciente espera. Pulsa «Enviar» para saludarlo.' : 'Saluda y haz tu primera pregunta. También puedes tocar una parte del cuerpo del paciente.'}
          </p>
        )}
      </div>

      {hoja && (
        <section ref={papel} className={`esc-hoja esc-hoja-${hoja}`} aria-label={TITULOS[hoja]}>
          <header>
            <h2>{TITULOS[hoja]}</h2>
            <button type="button" onClick={() => setHoja(null)} aria-label="Cerrar">×</button>
          </header>
          {hoja === 'expediente' && (
            <div className="perfil-paciente">
              <p className="esc-motivo"><strong>Motivo de consulta</strong>{motivo}</p>
              <DatosPersonales paciente={paciente} />
            </div>
          )}
          {hoja === 'signos' && <SignosVitales signos={signos} cargando={cargandoSignos} onTomar={onTomarSignos} />}
          {hoja === 'notas' && conversacion}
        </section>
      )}

      <div className="esc-escritorio">
        <Objeto nombre="Expediente" dibujo={DIBUJOS.expediente} activo={hoja === 'expediente'} onClick={() => abrir('expediente')} />
        {signosActivo && <Objeto nombre="Signos" dibujo={DIBUJOS.signos} activo={hoja === 'signos'} onClick={usarTensiometro} />}
        {onPruebas && <Objeto nombre="Pruebas" dibujo={DIBUJOS.pruebas} onClick={onPruebas} />}
        <Objeto nombre="Conversación" dibujo={DIBUJOS.notas} activo={hoja === 'notas'} onClick={() => abrir('notas')} aviso={mensajes.filter((m) => m.role === 'user').length || null} />
      </div>
    </div>
  )
}
