import { useEffect, useRef, useState } from 'react'
import { getPatientId, rutaCapa } from './personajes.js'

/**
 * Cara del personaje: parpadeo y boca sincronizada con la voz. Lo comparten la ficha (`PacienteAnimado`) y la vista
 * de escritorio (`consulta/PacienteSentado`), así que los dos se comportan igual.
 */
export function usePersonaje({ paciente, estado, expresion }) {
  const [parpadeando, setParpadeando] = useState(false)
  const [formaBoca, setFormaBoca] = useState('cerrada') // 'cerrada' | 'entreabierta' | 'abierta' | 'o' | 'dolor'
  const audioContextRef = useRef(null)
  const analyserRef = useRef(null)
  const sourceRef = useRef(null)
  const currentAudioRef = useRef(null)
  const animFrameRef = useRef(null)
  const lastMouthChangeRef = useRef(0)
  const contadorAlternanciaRef = useRef(0)
  const blinkTimerRef = useRef(null)

  const patientId = getPatientId(paciente)
  const esDolor = expresion === 'dolor'
  const hablando = estado === 'hablando'

  // Precarga todas las capas del personaje: sin esto, la primera vez que la boca cambia de forma la imagen
  // se descarga en ese momento y se ve un parpadeo en blanco.
  useEffect(() => {
    const nombres = ['base', 'ojos', 'ojos_cerrados', 'ojos_dolor', 'boca_cerrada', 'boca_entreabierta', 'boca_abierta', 'boca_o', 'boca_dolor']
    nombres.forEach((n) => {
      const img = new Image()
      img.src = rutaCapa(patientId, n)
    })
  }, [patientId])

  // =========================================================================
  // 1. PARPADEO NATURAL (Cada 3 a 6 segundos, duración 120-180 ms)
  // =========================================================================
  useEffect(() => {
    let activo = true

    function programarSiguienteParpadeo() {
      const espera = 3000 + Math.random() * 3000 // 3 a 6 segundos
      blinkTimerRef.current = setTimeout(() => {
        if (!activo) return
        setParpadeando(true)
        const duracion = 120 + Math.random() * 60 // 120 a 180 ms
        setTimeout(() => {
          if (!activo) return
          setParpadeando(false)
          programarSiguienteParpadeo()
        }, duracion)
      }, espera)
    }

    programarSiguienteParpadeo()

    return () => {
      activo = false
      if (blinkTimerRef.current) clearTimeout(blinkTimerRef.current)
    }
  }, [patientId])

  // =========================================================================
  // 2. SINCRONIZACIÓN CON AUDIO (Web Audio API AnalyserNode + Fallback suave)
  // =========================================================================
  useEffect(() => {
    function conectarAudio(audioEl) {
      if (!audioEl) return
      try {
        if (!audioContextRef.current) {
          const AudioCtx = window.AudioContext || window.webkitAudioContext
          if (AudioCtx) {
            audioContextRef.current = new AudioCtx()
          }
        }
        const ctx = audioContextRef.current
        if (!ctx) return

        if (ctx.state === 'suspended') {
          ctx.resume().catch(() => {})
        }

        if (currentAudioRef.current !== audioEl) {
          currentAudioRef.current = audioEl
          if (sourceRef.current) {
            try { sourceRef.current.disconnect() } catch (_) {}
          }
          const analyser = ctx.createAnalyser()
          analyser.fftSize = 256
          analyser.smoothingTimeConstant = 0.5
          analyserRef.current = analyser

          const source = ctx.createMediaElementSource(audioEl)
          source.connect(analyser)
          analyser.connect(ctx.destination)
          sourceRef.current = source
        }
      } catch (err) {
        // En caso de restricción CORS en source o error de nodo, queda activo el analizador fallback
        analyserRef.current = null
      }
    }

    function iniciarLoopAnalisis() {
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current)

      function loop() {
        const now = performance.now()
        const dt = now - lastMouthChangeRef.current

        if (analyserRef.current && currentAudioRef.current && !currentAudioRef.current.paused) {
          const dataArray = new Uint8Array(analyserRef.current.frequencyBinCount)
          analyserRef.current.getByteFrequencyData(dataArray)

          let sum = 0
          for (let i = 0; i < dataArray.length; i++) {
            sum += dataArray[i]
          }
          const promedio = sum / dataArray.length

          // Suavizado: cambiar como máximo cada 85-100 ms
          if (dt >= 90) {
            lastMouthChangeRef.current = now
            if (promedio < 12) {
              setFormaBoca(esDolor ? 'dolor' : 'cerrada')
            } else if (promedio < 40) {
              setFormaBoca('entreabierta')
            } else {
              contadorAlternanciaRef.current++
              // Variar entre abierta y redonda ('o')
              if (contadorAlternanciaRef.current % 4 === 0) {
                setFormaBoca('o')
              } else {
                setFormaBoca('abierta')
              }
            }
          }
        } else if (hablando) {
          // Fallback con cadencia fonética realista si el nodo directo no está disponible
          if (dt >= 90) {
            lastMouthChangeRef.current = now
            contadorAlternanciaRef.current++
            const ciclo = contadorAlternanciaRef.current % 6
            if (ciclo === 0) setFormaBoca(esDolor ? 'dolor' : 'cerrada')
            else if (ciclo === 1 || ciclo === 4) setFormaBoca('entreabierta')
            else if (ciclo === 2 || ciclo === 5) setFormaBoca('abierta')
            else setFormaBoca('o')
          }
        } else {
          setFormaBoca(esDolor ? 'dolor' : 'cerrada')
        }

        animFrameRef.current = requestAnimationFrame(loop)
      }

      loop()
    }

    function detenerAnalisis() {
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current)
      setFormaBoca(esDolor ? 'dolor' : 'cerrada')
    }

    const handlePlay = (e) => {
      conectarAudio(e.detail || window.__pvCurrentAudio)
      iniciarLoopAnalisis()
    }

    const handleStop = () => {
      detenerAnalisis()
    }

    window.addEventListener('pv-audio-play', handlePlay)
    window.addEventListener('pv-audio-stop', handleStop)

    if (hablando) {
      if (window.__pvCurrentAudio) {
        conectarAudio(window.__pvCurrentAudio)
      }
      iniciarLoopAnalisis()
    } else {
      detenerAnalisis()
    }

    return () => {
      window.removeEventListener('pv-audio-play', handlePlay)
      window.removeEventListener('pv-audio-stop', handleStop)
      if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current)
    }
  }, [hablando, esDolor])

  // Rutas de las capas
  const baseSrc = rutaCapa(patientId, 'base')
  const ojosSrc = parpadeando
    ? rutaCapa(patientId, 'ojos_cerrados')
    : esDolor
      ? rutaCapa(patientId, 'ojos_dolor')
      : rutaCapa(patientId, 'ojos')

  let bocaSrc = rutaCapa(patientId, 'boca_cerrada')
  if (formaBoca === 'entreabierta') bocaSrc = rutaCapa(patientId, 'boca_entreabierta')
  else if (formaBoca === 'abierta') bocaSrc = rutaCapa(patientId, 'boca_abierta')
  else if (formaBoca === 'o') bocaSrc = rutaCapa(patientId, 'boca_o')
  else if (formaBoca === 'dolor') bocaSrc = rutaCapa(patientId, 'boca_dolor')

  return { patientId, esDolor, hablando, baseSrc, ojosSrc, bocaSrc }
}
