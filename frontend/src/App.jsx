import { useCallback, useEffect, useRef, useState } from 'react'
import {
  crearSesion,
  esSesionPerdida,
  enviarMensaje,
  obtenerCatalogoPruebas,
  obtenerFormulario,
  obtenerHealth,
  obtenerNiveles,
  pedirPista,
  pedirPruebas,
  terminarConsulta,
  tomarSignos,
  obtenerYo,
  cerrarSesionCuenta,
  misTareas,
  estadoPruebas,
  anotarExperimento,
} from './api.js'
import Chat from './components/Chat.jsx'
import PatientCard from './components/PatientCard.jsx'
import Results from './components/Results.jsx'
import Disclaimer from './components/Disclaimer.jsx'
import LevelSelect from './components/LevelSelect.jsx'
import Progress from './components/Progress.jsx'
import UrgenciasPanel from './components/UrgenciasPanel.jsx'
import Acceso from './components/Acceso.jsx'
import MiCuenta from './components/MiCuenta.jsx'
import PanelDocente from './components/PanelDocente.jsx'
import BannerTarea from './components/BannerTarea.jsx'
import Entrega from './components/Entrega.jsx'
import Intro from './intro/Intro.jsx'
import OpinionVista from './consulta/OpinionVista.jsx'
import { alternarVista, elegirVista, otraVista, vistaForzada } from './consulta/vista.js'
import PruebasPanel from './components/PruebasPanel.jsx'
import PlanForm, { PLAN_VACIO, planParaEnviar, validarPlan } from './components/PlanForm.jsx'
import {
  cargarProgreso,
  estaNivelDesbloqueado,
  registrarConsulta,
  setModoDemo,
} from './progress.js'

const CLAVE_INTRO = 'pv_intro_vista'
// Vista previa sin modelo: el estudiante saluda primero y el paciente contesta con su motivo de consulta
const SALUDO_EJEMPLO = 'Buenas tardes, ¿qué le trae por aquí?'
function respuestaEjemplo({ motivo_consulta: motivo, modo }) {
  if (modo === 'urgencias') return motivo
  const esFrase = !/^(dolor|fiebre|cansancio|much[oa])\s/i.test(motivo) // «Llevo dos días con…» ya es una frase completa
  return `Buenas tardes, doctor. ${esFrase ? motivo : `Vengo por ${motivo[0].toLowerCase()}${motivo.slice(1)}`}.`
}

// Pantallas que no son una consulta (aunque haya una sesión guardada en memoria)
const FASES_SIN_CONSULTA = ['inicio', 'progreso', 'acceso', 'cuenta', 'docente', 'entregado']

/** La introducción se muestra al abrir la app (una vez por sesión del navegador). ?intro=1 la fuerza y ?intro=0 la omite. */
function debeMostrarIntro() {
  try {
    const p = new URLSearchParams(window.location.search).get('intro')
    if (p === '1') return true
    if (p === '0') return false
    return sessionStorage.getItem(CLAVE_INTRO) !== '1'
  } catch {
    return true
  }
}

export default function App() {
  const [intro, setIntro] = useState(debeMostrarIntro)
  const cerrarIntro = () => {
    try {
      sessionStorage.setItem(CLAVE_INTRO, '1')
    } catch {
      /* sin almacenamiento: se mostrará de nuevo la próxima vez */
    }
    setIntro(false)
  }
  const [sesion, setSesion] = useState(null)
  const [mensajes, setMensajes] = useState([])
  const [fase, setFase] = useState('inicio') // inicio | chat | diagnostico | resultados | progreso | acceso | cuenta | docente
  // Cuentas (AGENTS.md §23): «off» = anónimo como siempre; «opcional» y «obligatoria» muestran el acceso
  const [cuentas, setCuentas] = useState('off')
  const [usuario, setUsuario] = useState(null)
  // Tareas y exámenes del docente (AGENTS.md §24)
  const [tareasPendientes, setTareasPendientes] = useState(0)
  const [tiempoAgotado, setTiempoAgotado] = useState(false)
  const [entrega, setEntrega] = useState(null)
  const [verPaciente, setVerPaciente] = useState(false)
  // Vista de la consulta y prueba A/B (AGENTS.md §25)
  const [vista, setVista] = useState('clasica')
  const [enPrueba, setEnPrueba] = useState(false)
  const [enviando, setEnviando] = useState(false)
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState('')

  // Diagnósticos
  const [diagnostico, setDiagnostico] = useState('')
  const [diferencial1, setDiferencial1] = useState('')
  const [diferencial2, setDiferencial2] = useState('')
  const [resultado, setResultado] = useState(null)
  const [desbloqueoNuevo, setDesbloqueoNuevo] = useState(null)

  // Pistas y guía
  const [pista, setPista] = useState(null)
  const [cargandoPista, setCargandoPista] = useState(false)
  const [guiaCubierta, setGuiaCubierta] = useState([])

  // Animación del paciente y voz (ANIMACIONES.md)
  const [audioSonando, setAudioSonando] = useState(false)
  const [escuchando, setEscuchando] = useState(false)
  const [entrando, setEntrando] = useState(false)

  // Pruebas y plan de tratamiento (SEGUIMIENTO.md)
  const [tabConsulta, setTabConsulta] = useState('entrevista') // entrevista | pruebas
  const [catalogoPruebas, setCatalogoPruebas] = useState(null)
  const [formulario, setFormulario] = useState(null)
  const [pruebasEstado, setPruebasEstado] = useState(null)
  const [pidiendoPruebas, setPidiendoPruebas] = useState(false)
  const [pasoCierre, setPasoCierre] = useState(1) // 1 = diagnóstico, 2 = plan
  const [plan, setPlan] = useState(PLAN_VACIO)
  const [signos, setSignos] = useState(null) // signos vitales: solo existen después de tomarlos
  const [cargandoSignos, setCargandoSignos] = useState(false)

  // Niveles y estado
  const [configNiveles, setConfigNiveles] = useState({ niveles: [], desbloqueo: {} })
  const [nivelSeleccionado, setNivelSeleccionado] = useState(1)
  const [modoDemo, setModoDemoState] = useState(false)

  // Health
  const [healthInfo, setHealthInfo] = useState(null)
  const [healthWarning, setHealthWarning] = useState('')
  // Vista previa: se fuerza con ?vista_previa=1 o se activa sola cuando no hay modelo de lenguaje
  const [vistaPreviaForzada] = useState(
    () => new URLSearchParams(window.location.search).get('vista_previa') === '1',
  )
  const sesionActual = useRef(null)

  useEffect(() => {
    // Cargar progreso inicial
    const prog = cargarProgreso()
    setModoDemoState(prog.modo_demo)

    // Consultar health
    comprobarHealth()

    // Cuentas: modo del servidor y sesión actual (si falla, la app sigue anónima)
    obtenerYo()
      .then(({ modo, usuario: u }) => {
        setCuentas(modo)
        setUsuario(u)
        if (modo === 'obligatoria' && !u) setFase('acceso')
      })
      .catch(() => {})

    // Cargar configuración de niveles
    obtenerNiveles()
      .then((data) => {
        setConfigNiveles(data)
        if (data.nivel_por_defecto && !data.niveles.some((n) => n.id === nivelSeleccionado)) {
          setNivelSeleccionado(data.nivel_por_defecto)
        }
      })
      .catch((e) => {
        console.warn('No se pudieron cargar los niveles:', e)
      })
  }, [])

  useEffect(() => {
    if (!usuario || usuario.rol !== 'estudiante' || (fase !== 'inicio' && fase !== 'cuenta')) return
    misTareas()
      .then(({ tareas }) => setTareasPendientes(tareas.filter((t) => t.puede_empezar && !t.entregada).length))
      .catch(() => setTareasPendientes(0))
  }, [usuario, fase])

  const marcarTiempoAgotado = useCallback(() => setTiempoAgotado(true), [])

  /** Consulta /api/health. Se usa al abrir la app y en «Reintentar conexión» del modo vista previa. */
  function comprobarHealth() {
    setHealthWarning('')
    return obtenerHealth()
      .then((data) => {
        setHealthInfo(data)
        const porApi = Boolean(data.proveedor) && data.proveedor !== 'ollama'
        if (!data.ollama) {
          setHealthWarning(
            porApi
              ? `La API del modelo no está disponible. ${data.error || ''}`.trim()
              : 'Ollama no está disponible (puerto 11434).',
          )
        } else if (!data.modelo_disponible) {
          setHealthWarning(
            porApi
              ? `El modelo «${data.modelo}» no aparece en la API (revisa el modelo en el .env del servidor).`
              : `El modelo «${data.modelo}» no está descargado en Ollama (ollama pull ${data.modelo}).`,
          )
        } else if (!data.datos) {
          setHealthWarning('Faltan archivos de datos de pacientes o casos en el servidor.')
        } else if (!data.niveles) {
          setHealthWarning('Falta archivo data/niveles.json en el servidor.')
        }
      })
      .catch(() => {
        setHealthInfo(null)
        setHealthWarning('No se pudo conectar con el servidor backend (FastAPI :8000).')
      })
  }

  function manejarToggleDemo(val) {
    setModoDemoState(val)
    setModoDemo(val)
  }

  async function iniciarConsulta(nivelId = null, casoId = null, modo = 'consulta', asignacionId = null) {
    const nivelTarget = nivelId || nivelSeleccionado || 1
    setCargando(true)
    setError('')
    try {
      // Una tarea o examen lo decide todo el servidor (caso, nivel y reglas): el cliente solo dice cuál.
      const opciones = asignacionId ? { asignacion_id: asignacionId } : { nivel: nivelTarget, modo }
      if (casoId && !asignacionId) opciones.caso_id = casoId

      // Las tareas, los exámenes y las urgencias usan siempre la vista clásica
      const elegida =
        asignacionId || modo !== 'consulta'
          ? { vista: 'clasica', participante: null }
          : elegirVista(healthInfo?.ab_vista && !vistaPrevia)
      if (elegida.participante) opciones.experimento = elegida

      const s = await crearSesion(opciones)
      if (elegida.participante) alternarVista(elegida)
      setVista(elegida.vista)
      setEnPrueba(Boolean(elegida.participante))
      sesionActual.current = s.session_id
      setSesion(s)
      setMensajes(s.mensajes || []) // el paciente espera a que le hablen; al retomar una tarea, la conversación sigue donde iba
      setTiempoAgotado(false)
      setEntrega(null)
      setVerPaciente(false)
      setDiagnostico('')
      setDiferencial1('')
      setDiferencial2('')
      setResultado(null)
      setPista(null)
      setGuiaCubierta([])
      setDesbloqueoNuevo(null)
      setEnviando(false)
      setTabConsulta('entrevista')
      setPasoCierre(1)
      setPlan(PLAN_VACIO)
      setSignos(null)
      setEntrando(true)
      setTimeout(() => setEntrando(false), 1000)

      // Módulos de pruebas y plan: solo si el caso los activa (validado, o modo demostración del servidor)
      const cfgPruebas = s.modulos?.pruebas
      setPruebasEstado(
        cfgPruebas
          ? {
              resultados: [],
              pruebas_usadas: 0,
              limite: cfgPruebas.max ?? null,
              costo_total: 0,
              presupuesto: cfgPruebas.presupuesto ?? null,
              presupuesto_restante: cfgPruebas.presupuesto ?? null,
              mostrar_costo: Boolean(cfgPruebas.mostrar_costo),
            }
          : null,
      )
      if (s.reanudada) {
        // Retomó una consulta: se recuperan lo que ya había pedido
        if (s.signos_tomados) tomarSignos(s.session_id).then((v) => sesionActual.current === s.session_id && setSignos(v)).catch(() => {})
        if (cfgPruebas) estadoPruebas(s.session_id).then((p) => sesionActual.current === s.session_id && setPruebasEstado(p)).catch(() => {})
      }
      if (cfgPruebas && !catalogoPruebas) {
        obtenerCatalogoPruebas().then(setCatalogoPruebas).catch((e) => setError(e.message))
      }
      if (s.modulos?.plan && !formulario) {
        obtenerFormulario().then(setFormulario).catch((e) => setError(e.message))
      }
      setFase('chat')
    } catch (e) {
      if (e.status === 401) {
        setFase('acceso') // las cuentas son obligatorias y la sesión no existe o venció
        setUsuario(null)
      } else {
        setError(e.message)
      }
    } finally {
      setCargando(false)
    }
  }

  /** Ir a otra pantalla pidiendo confirmación si hay una consulta a medias. */
  function irA(destino) {
    const enCurso = Boolean(sesion) && (fase === 'chat' || fase === 'diagnostico')
    if (enCurso && !window.confirm('¿Salir de la consulta? Se descartará la consulta actual.')) return
    setError('')
    setFase(destino)
  }

  function alEntrar(u) {
    setUsuario(u)
    setError('')
    setFase('inicio')
  }

  async function salirDeCuenta() {
    try {
      await cerrarSesionCuenta()
    } catch {
      /* si el servidor no responde, igual se cierra aquí */
    }
    setUsuario(null)
    setFase(cuentas === 'obligatoria' ? 'acceso' : 'inicio')
  }

  /** «Nuevo paciente» de la cabecera: pide confirmación si hay una consulta a medias y conserva el modo (Urgencias). */
  function nuevoPaciente() {
    const enCurso = Boolean(sesion) && (fase === 'chat' || fase === 'diagnostico')
    if (enCurso && !window.confirm('¿Empezar con un paciente nuevo? Se descartará la consulta actual.')) return
    iniciarConsulta(nivelSeleccionado, null, enCurso && sesion.modo === 'urgencias' ? 'urgencias' : 'consulta')
  }

  function cambiarVista() {
    setVista(otraVista)
    if (enPrueba) anotarExperimento(sesion.session_id, { cambio: true }).catch(() => {})
  }

  async function solicitarPista() {
    if (!sesion || enviando) return
    setCargandoPista(true)
    try {
      const res = await pedirPista(sesion.session_id)
      setPista({ texto: res.pista, nivel: res.nivel, disponible: res.disponible })
    } catch (e) {
      if (esSesionPerdida(e)) {
        setError('La consulta ya no está disponible en el servidor (se reinició o caducó). Tu progreso anterior sigue guardado.')
        setFase('inicio')
        setSesion(null)
      } else {
        setError(e.message)
      }
    } finally {
      setCargandoPista(false)
    }
  }

  async function tomarSignosVitales() {
    if (!sesion || cargandoSignos) return
    const id = sesion.session_id
    setCargandoSignos(true)
    setError('')
    try {
      const res = await tomarSignos(id)
      if (sesionActual.current === id) setSignos(res)
    } catch (e) {
      if (sesionActual.current === id) {
        if (esSesionPerdida(e)) {
          setError('La consulta ya no está disponible en el servidor (se reinició o caducó). Tu progreso anterior sigue guardado.')
          setFase('inicio')
          setSesion(null)
        } else {
          setError(e.message)
        }
      }
    } finally {
      setCargandoSignos(false)
    }
  }

  async function solicitarPrueba(pruebaId) {
    if (!sesion || pidiendoPruebas) return
    const id = sesion.session_id
    setPidiendoPruebas(true)
    setError('')
    try {
      const res = await pedirPruebas(id, [pruebaId])
      if (sesionActual.current !== id) return
      setPruebasEstado((prev) => {
        const nuevos = res.resultados
        const resto = (prev?.resultados || []).filter((r) => !nuevos.some((n) => n.id === r.id))
        return { ...res, resultados: [...nuevos, ...resto] }
      })
    } catch (e) {
      if (sesionActual.current === id) {
        if (esSesionPerdida(e)) {
          setError('La consulta ya no está disponible en el servidor (se reinició o caducó). Tu progreso anterior sigue guardado.')
          setFase('inicio')
          setSesion(null)
        } else {
          setError(e.message)
        }
      }
    } finally {
      setPidiendoPruebas(false)
    }
  }

  /** Vista previa (sin modelo): el saludo de ejemplo y la respuesta del paciente son locales, no se envían. */
  function saludarEjemplo() {
    if (enviando || mensajes.length) return
    const id = sesion.session_id
    setEnviando(true)
    setMensajes([{ role: 'user', content: SALUDO_EJEMPLO, ejemplo: true }, { role: 'assistant', content: '', ejemplo: true }])
    setTimeout(() => {
      if (sesionActual.current !== id) return
      setMensajes((m) => m.map((x, i) => (i === 1 ? { ...x, content: respuestaEjemplo(sesion) } : x)))
      setEnviando(false)
    }, 900)
  }

  async function enviar(texto) {
    if (vistaPrevia) return saludarEjemplo() // sin modelo de lenguaje no se envían mensajes
    const id = sesion.session_id
    setError('')
    setEnviando(true)
    setMensajes((m) => [...m, { role: 'user', content: texto }, { role: 'assistant', content: '' }])
    try {
      await enviarMensaje(
        id,
        texto,
        (tok) => {
          if (sesionActual.current !== id) return
          setMensajes((m) => m.map((x, i) => (i === m.length - 1 ? { ...x, content: x.content + tok } : x)))
        },
        (donePayload) => {
          if (sesionActual.current !== id) return
          if (donePayload.guia_cubierta) {
            setGuiaCubierta(donePayload.guia_cubierta)
          }
          if (donePayload.texto_voz) {
            // La voz pronuncia con la aspiración aunque en pantalla (nivel 1) el texto vaya con ortografía normal
            setMensajes((m) => m.map((x, i) => (i === m.length - 1 ? { ...x, voz: donePayload.texto_voz } : x)))
          }
        }
      )
    } catch (e) {
      if (sesionActual.current === id) {
        if (esSesionPerdida(e)) {
          setError('La consulta ya no está disponible en el servidor (se reinició o caducó). Tu progreso anterior sigue guardado.')
          setFase('inicio')
          setSesion(null)
        } else {
          setError(e.message)
          setMensajes((m) => (m.length && m[m.length - 1].content === '' ? m.slice(0, -2) : m))
        }
      }
    } finally {
      if (sesionActual.current === id) setEnviando(false)
    }
  }

  const necesitaPlan = Boolean(sesion?.modulos?.plan)

  /** Valida diagnóstico y diferenciales en el cliente. Devuelve la lista de diferenciales (o null) o undefined si hay error. */
  function validarDiagnostico() {
    if (!diagnostico.trim()) return undefined
    const reqDiferenciales = sesion?.nivel?.diferenciales_requeridos || 0
    if (reqDiferenciales === 0) return null

    const d1 = diferencial1.trim()
    const d2 = diferencial2.trim()
    if (!d1 || !d2) {
      setError('En nivel Avanzado debes ingresar ambos diagnósticos diferenciales.')
      return undefined
    }
    if (d1.toLowerCase() === d2.toLowerCase()) {
      setError('Los diagnósticos diferenciales no pueden ser repetidos.')
      return undefined
    }
    if (d1.toLowerCase() === diagnostico.trim().toLowerCase() || d2.toLowerCase() === diagnostico.trim().toLowerCase()) {
      setError('Los diagnósticos diferenciales no pueden ser idénticos al diagnóstico principal.')
      return undefined
    }
    return [d1, d2]
  }

  async function terminar(e) {
    e.preventDefault()
    const difs = validarDiagnostico()
    if (difs === undefined) return

    // Con el módulo de plan activo, el cierre tiene dos pasos: diagnóstico y luego plan.
    if (necesitaPlan && pasoCierre === 1) {
      setError('')
      setPasoCierre(2)
      return
    }
    if (necesitaPlan) {
      const msg = validarPlan(plan)
      if (msg) {
        setError(msg)
        return
      }
    }

    setCargando(true)
    setError('')

    // Verificar estado de desbloqueo previo para detectar nuevos logros (§7.2)
    const n2Antes = estaNivelDesbloqueado(2, configNiveles.desbloqueo).desbloqueado
    const n3Antes = estaNivelDesbloqueado(3, configNiveles.desbloqueo).desbloqueado

    try {
      const res = await terminarConsulta(
        sesion.session_id,
        diagnostico.trim(),
        difs,
        necesitaPlan ? planParaEnviar(plan) : null,
      )
      if (res.enviado) {
        // El docente publica los resultados al cierre: aquí no hay nada que mostrar todavía
        setEntrega(res)
        setFase('entregado')
        return
      }
      setResultado(res)

      // Guardar consulta en progreso local (las tareas del docente no cuentan para «Mi progreso»)
      const d = res.desglose || {}
      if (!sesion?.asignacion) registrarConsulta({
        nivel: res.nivel?.id || sesion?.nivel?.id || 1,
        caso_id: res.caso_id,
        diagnostico_real: res.diagnostico_real,
        puntaje: res.puntaje,
        diagnostico_correcto: res.diagnostico_correcto,
        pistas_usadas: res.pistas_usadas,
        preguntas_usadas: res.preguntas_usadas,
        pruebas_puntaje: d.pruebas?.maximo > 0 ? d.pruebas.obtenido : null,
        plan_puntaje: d.plan?.maximo > 0 ? d.plan.obtenido : null,
        alertas_seguridad: res.plan ? (res.alertas_seguridad || []).length : null,
      })

      // Verificar si se desbloqueó un nivel nuevo
      const n2Despues = estaNivelDesbloqueado(2, configNiveles.desbloqueo).desbloqueado
      const n3Despues = estaNivelDesbloqueado(3, configNiveles.desbloqueo).desbloqueado

      if (!n2Antes && n2Despues) {
        setDesbloqueoNuevo('¡Has desbloqueado el nivel Intermedio («Autónomo»)!')
      } else if (!n3Antes && n3Despues) {
        setDesbloqueoNuevo('¡Has desbloqueado el nivel Avanzado («Consulta real»)!')
      }

      setFase('resultados')
    } catch (err) {
      if (esSesionPerdida(err)) {
        setError('La consulta ya no está disponible en el servidor (se reinició o caducó). Tu progreso anterior sigue guardado.')
        setFase('inicio')
        setSesion(null)
      } else {
        setError(err.message)
      }
    } finally {
      setCargando(false)
    }
  }

  // Sin Ollama (o sin el modelo) la app sigue siendo navegable: solo se bloquea el envío de mensajes.
  const sinLLM = Boolean(healthInfo && (!healthInfo.ollama || !healthInfo.modelo_disponible))
  const vistaPrevia = vistaPreviaForzada || sinLLM

  const rev = sesion?.revision_clinica
  const hayModulos = Boolean(sesion?.modulos?.pruebas || sesion?.modulos?.plan || sesion?.signos_vitales)

  // Estado del paciente derivado (ANIMACIONES.md §3)
  const ultimo = mensajes[mensajes.length - 1]
  const hayTokens = ultimo?.role === 'assistant' && ((ultimo.content && ultimo.content.length > 0) || (ultimo.voz && ultimo.voz.length > 0))
  const estadoPaciente =
    entrando ? 'entrando'
    : fase === 'resultados' ? 'despedida'
    : audioSonando ? 'hablando'
    : enviando ? (hayTokens ? 'hablando' : 'pensando')
    : escuchando ? 'escuchando'
    : 'reposo'

  const expresion = /dolor|duele|c[oó]lico|molest/i.test(sesion?.motivo_consulta || '') ? 'dolor' : 'neutral'

  const enEscritorio = vista === 'escritorio' && fase === 'chat' && sesion?.modo !== 'urgencias'

  return (
    <>
      {intro && <Intro onTerminar={cerrarIntro} />}
      {/* inert: con la introducción abierta, el resto de la app no recibe foco ni lo leen los lectores de pantalla */}
      <div className={`app ${enEscritorio ? 'app-escritorio' : ''}`} inert={intro ? '' : undefined}>
        <header className="topbar">
          <div className="brand">
            <div className="brand-icon">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M12 2v20M2 12h20" />
              </svg>
            </div>
            <h1>Paciente <span className="brand-accent">Virtual</span></h1>
            {healthInfo && (
              <span
                className={`status-badge ${healthInfo.ok && !vistaPrevia ? 'ok' : 'warn'}`}
                title={
                  vistaPrevia
                    ? 'Modo vista previa: el paciente no responde'
                    : healthInfo.ok
                      ? `${healthInfo.proveedor === 'ollama' ? 'Ollama conectado' : 'API conectada'} (${healthInfo.modelo})`
                      : healthWarning || 'Problema de conexión con el modelo de lenguaje'
                }
              >
                <i className="bi bi-circle-fill status-dot" /> {vistaPrevia ? 'Vista previa' : healthInfo.ok ? 'En línea' : 'Sin LLM'}
              </span>
            )}
          </div>

          <div className="topbar-actions">
            <button type="button" className="btn" onClick={() => setIntro(true)} title="Ver la introducción">
              <i className="bi bi-film" /> Intro
            </button>
            {fase !== 'inicio' && (
              <button
                type="button"
                className="btn"
                onClick={() => {
                  if (fase === 'chat' && !window.confirm('¿Deseas salir al menú de niveles? Se descartará la consulta actual.')) {
                    return
                  }
                  setFase('inicio')
                }}
                disabled={cargando || enviando}
              >
                Niveles
              </button>
            )}

            {fase === 'inicio' && (
              <button
                type="button"
                className="btn"
                onClick={() => setFase('progreso')}
              >
                <i className="bi bi-bar-chart-line" /> Mi progreso
              </button>
            )}

            {cuentas !== 'off' &&
              (usuario ? (
                <>
                  {usuario.rol !== 'estudiante' && (
                    <button type="button" className="btn" onClick={() => irA('docente')}>
                      <i className="bi bi-mortarboard" /> Panel docente
                    </button>
                  )}
                  <button type="button" className="btn" onClick={() => irA('cuenta')} title="Mi cuenta">
                    <i className="bi bi-person-circle" /> {usuario.nombre.split(' ')[0]}
                  </button>
                </>
              ) : (
                <button type="button" className="btn" onClick={() => irA('acceso')}>
                  <i className="bi bi-box-arrow-in-right" /> Entrar
                </button>
              ))}

            <button
              type="button"
              className="btn primary"
              onClick={nuevoPaciente}
              disabled={cargando || enviando}
            >
              Nuevo paciente
            </button>
          </div>
        </header>
        <Disclaimer />

        {vistaPrevia && (
          <div className="vista-previa-banner" role="status">
            <div>
              <strong>Modo vista previa.</strong>{' '}
              {sinLLM
                ? `${healthWarning || 'No hay modelo de lenguaje disponible.'} `
                : 'Activado con ?vista_previa=1. '}
              Puedes recorrer toda la interfaz (niveles, pruebas, plan y resultados), pero el paciente no responde y no se envían mensajes.
            </div>
            {sinLLM && (
              <button type="button" className="btn" onClick={comprobarHealth}>
                Reintentar conexión
              </button>
            )}
          </div>
        )}
        {/* Sin modelo, el aviso ya es el banner de vista previa; los demás problemas se siguen mostrando como error */}
        {healthWarning && !sinLLM && <div className="error" role="alert">{healthWarning}</div>}
        {error && <div className="error" role="alert">{error}</div>}

        {fase === 'inicio' && tareasPendientes > 0 && (
          <div className="info-banner" role="status">
            <i className="bi bi-journal-text" /> Tienes {tareasPendientes} tarea{tareasPendientes === 1 ? '' : 's'} pendiente{tareasPendientes === 1 ? '' : 's'}.{' '}
            <button type="button" className="btn btn-mini" onClick={() => setFase('cuenta')}>Ver mis tareas</button>
          </div>
        )}

        {/* Pantalla 1: Selector de niveles (§6.2) */}
        {fase === 'inicio' && healthInfo?.urgencias && (
          <div className="urgencias-inicio">
            <div>
              <strong><i className="bi bi-heart-pulse" /> Modo Urgencias</strong>
              <p>Práctica aparte: reconoce señales de alarma y decide la prioridad en poco tiempo.</p>
            </div>
            <button type="button" className="btn" disabled={cargando} onClick={() => iniciarConsulta(1, null, 'urgencias')}>
              Empezar
            </button>
          </div>
        )}
        {fase === 'inicio' && (
          <LevelSelect
            niveles={configNiveles.niveles}
            nivelSeleccionado={nivelSeleccionado}
            onSelectNivel={(nid) => setNivelSeleccionado(nid)}
            configDesbloqueo={configNiveles.desbloqueo}
            onIniciar={(nid, cid) => iniciarConsulta(nid, cid)}
            onVerProgreso={() => setFase('progreso')}
            modoDemo={modoDemo}
            onToggleModoDemo={manejarToggleDemo}
            cargando={cargando}
          />
        )}

        {/* Pantalla: Mi progreso (§6.2) */}
        {fase === 'progreso' && (
          <Progress
            onVolver={() => setFase('inicio')}
            niveles={configNiveles.niveles}
          />
        )}

        {fase === 'acceso' && <Acceso modo={cuentas} onEntrar={alEntrar} onInvitado={() => setFase('inicio')} />}
        {fase === 'cuenta' && usuario && (
          <MiCuenta
            usuario={usuario}
            onSalir={salirDeCuenta}
            onBorrada={() => {
              setUsuario(null)
              setFase(cuentas === 'obligatoria' ? 'acceso' : 'inicio')
            }}
            onIrDocente={() => setFase('docente')}
            onEmpezarTarea={(t) => iniciarConsulta(null, null, 'consulta', t.id)}
          />
        )}
        {fase === 'docente' && usuario && usuario.rol !== 'estudiante' && <PanelDocente usuario={usuario} />}
        {fase === 'entregado' && entrega && <Entrega entrega={entrega} onVerTareas={() => setFase('cuenta')} onInicio={() => setFase('inicio')} />}

        {/* Pantallas de consulta activa */}
        {sesion && !FASES_SIN_CONSULTA.includes(fase) && (
          <main className={`layout ${enEscritorio ? 'layout-escritorio' : ''}`}>
            {!enEscritorio && <PatientCard
              paciente={sesion.paciente}
              motivo={sesion.motivo_consulta}
              ver={verPaciente}
              onToggle={() => setVerPaciente((v) => !v)}
              estado={estadoPaciente}
              expresion={expresion}
              signosActivo={Boolean(sesion.signos_vitales)}
              signos={signos}
              cargandoSignos={cargandoSignos}
              signosBloqueado={fase === 'resultados'}
              onTomarSignos={tomarSignosVitales}
            />}

            <section className="panel main">
              {sesion.modo === 'urgencias' ? (
                <UrgenciasPanel
                  key={sesion.session_id}
                  sesion={sesion}
                  mensajes={mensajes}
                  enviando={enviando}
                  onSend={enviar}
                  onVozEstado={setAudioSonando}
                  onEscuchando={setEscuchando}
                  vistaPrevia={vistaPrevia}
                  saludoEjemplo={vistaPrevia && !mensajes.length ? SALUDO_EJEMPLO : ''}
                  onNueva={() => iniciarConsulta(1, null, 'urgencias')}
                  onSalir={() => setFase('inicio')}
                />
              ) : <>
              {hayModulos && rev && (
                <p className={`revision-aviso ${rev.contenido_sin_validar ? 'sin-validar' : 'validado'}`} role="note">
                  {rev.contenido_sin_validar
                    ? 'Contenido de signos vitales, pruebas y plan sin validar clínicamente (modo demostración).'
                    : `Caso validado por ${rev.revisado_por}.`}
                </p>
              )}

              {fase === 'chat' && (
                <>
                  {(enPrueba || vistaForzada()) && (
                    <button type="button" className="btn btn-mini btn-cambiar-vista" onClick={cambiarVista}>
                      <i className={`bi ${enEscritorio ? 'bi-chat-left-text' : 'bi-person-workspace'}`} />{' '}
                      {enEscritorio ? 'Ver como chat' : 'Ver al paciente en el consultorio'}
                    </button>
                  )}
                  {sesion.modulos?.pruebas && (
                    <div className="tabs-consulta" role="tablist" aria-label="Secciones de la consulta">
                      <button
                        type="button"
                        role="tab"
                        aria-selected={tabConsulta === 'entrevista'}
                        className={`tab ${tabConsulta === 'entrevista' ? 'activa' : ''}`}
                        onClick={() => setTabConsulta('entrevista')}
                      >
                        Entrevista
                      </button>
                      <button
                        type="button"
                        role="tab"
                        aria-selected={tabConsulta === 'pruebas'}
                        className={`tab ${tabConsulta === 'pruebas' ? 'activa' : ''}`}
                        onClick={() => setTabConsulta('pruebas')}
                      >
                        Pruebas{pruebasEstado?.pruebas_usadas ? ` (${pruebasEstado.pruebas_usadas})` : ''}
                      </button>
                    </div>
                  )}

                  {sesion.asignacion && <BannerTarea key={sesion.session_id} asignacion={sesion.asignacion} onAgotado={marcarTiempoAgotado} />}

                  {/* El chat se mantiene montado (solo oculto) para no perder el audio ni el desplazamiento */}
                  <div hidden={tabConsulta !== 'entrevista'}>
                    <Chat
                      sessionId={sesion.session_id}
                      mensajes={mensajes}
                      enviando={enviando}
                      onSend={enviar}
                      sinEnvio={vistaPrevia}
                      saludoEjemplo={vistaPrevia && !mensajes.length ? SALUDO_EJEMPLO : ''}
                      mensajeBloqueo={tiempoAgotado ? 'Se acabó el tiempo: pulsa «Terminar y diagnosticar».' : null}
                      nombre={sesion.paciente.nombre}
                      nivel={sesion.nivel}
                      guiaCubierta={guiaCubierta}
                      pista={pista}
                      onPedirPista={solicitarPista}
                      onCerrarPista={() => setPista(null)}
                      cargandoPista={cargandoPista}
                      onVozEstado={setAudioSonando}
                      onEscuchando={setEscuchando}
                      escena={
                        enEscritorio
                          ? {
                              paciente: sesion.paciente,
                              motivo: sesion.motivo_consulta,
                              estado: estadoPaciente,
                              expresion,
                              signosActivo: Boolean(sesion.signos_vitales),
                              signos,
                              cargandoSignos,
                              onTomarSignos: tomarSignosVitales,
                              onPruebas: sesion.modulos?.pruebas ? () => setTabConsulta('pruebas') : null,
                              onZona: () => enPrueba && anotarExperimento(sesion.session_id, { zona: true }).catch(() => {}),
                            }
                          : null
                      }
                    />
                  </div>

                  {tabConsulta === 'pruebas' && sesion.modulos?.pruebas && pruebasEstado && (
                    <PruebasPanel
                      catalogo={catalogoPruebas}
                      estado={pruebasEstado}
                      nivelId={sesion.nivel?.id}
                      onPedir={solicitarPrueba}
                      pidiendo={pidiendoPruebas}
                    />
                  )}

                  <div className="actions">
                    <button
                      className="btn primary btn-terminar-consulta"
                      onClick={() => setFase('diagnostico')}
                      disabled={enviando || mensajes.length === 0}
                    >
                      Terminar y diagnosticar →
                    </button>
                  </div>
                </>
              )}

              {fase === 'diagnostico' && (
                <form onSubmit={terminar} className="diag">
                  {necesitaPlan && (
                    <p className="paso-cierre" aria-live="polite">
                      Paso {pasoCierre} de 2 · {pasoCierre === 1 ? 'Diagnóstico' : 'Plan de tratamiento'}
                    </p>
                  )}

                  {pasoCierre === 1 && (
                    <>
                      <h2>Conclusión diagnóstica</h2>
                      <p className="diag-sub">
                        {sesion?.nivel?.id === 3
                          ? 'Nivel Avanzado: ingresa el diagnóstico de mayor sospecha y dos alternativas clínicas para tu diagnóstico diferencial.'
                          : 'Ingresa el diagnóstico médico que sospechas tras la entrevista clínica.'}
                      </p>

                      <div className="form-group">
                        <label htmlFor="dx-principal">
                          <strong>Diagnóstico principal:</strong>
                        </label>
                        <input
                          id="dx-principal"
                          type="text"
                          value={diagnostico}
                          onChange={(e) => setDiagnostico(e.target.value)}
                          maxLength={500}
                          placeholder="Escribe el diagnóstico que sospechas…"
                          autoFocus
                          required
                        />
                      </div>

                      {sesion?.nivel?.diferenciales_requeridos > 0 && (
                        <div className="diferenciales-inputs-group">
                          <h3>Diagnósticos diferenciales (obligatorios en Nivel Avanzado)</h3>
                          <div className="form-group">
                            <label htmlFor="dx-dif1">Diferencial 1:</label>
                            <input
                              id="dx-dif1"
                              type="text"
                              value={diferencial1}
                              onChange={(e) => setDiferencial1(e.target.value)}
                              maxLength={500}
                              placeholder="Primer diagnóstico diferencial…"
                              required
                            />
                          </div>
                          <div className="form-group">
                            <label htmlFor="dx-dif2">Diferencial 2:</label>
                            <input
                              id="dx-dif2"
                              type="text"
                              value={diferencial2}
                              onChange={(e) => setDiferencial2(e.target.value)}
                              maxLength={500}
                              placeholder="Segundo diagnóstico diferencial…"
                              required
                            />
                          </div>
                        </div>
                      )}

                      <div className="actions">
                        <button type="button" className="btn" onClick={() => setFase('chat')} disabled={cargando}>
                          Volver al chat
                        </button>
                        <button
                          className="btn primary"
                          disabled={
                            cargando ||
                            !diagnostico.trim() ||
                            (sesion?.nivel?.diferenciales_requeridos > 0 && (!diferencial1.trim() || !diferencial2.trim()))
                          }
                        >
                          {necesitaPlan
                            ? 'Continuar al plan de tratamiento →'
                            : cargando
                              ? 'Evaluando desempeño…'
                              : 'Entregar diagnóstico y ver evaluación'}
                        </button>
                      </div>
                    </>
                  )}

                  {pasoCierre === 2 && (
                    <>
                      <h2>Plan de tratamiento</h2>
                      <p className="diag-sub">
                        Indica qué harías con el paciente: disposición, medicamentos e indicaciones.
                      </p>
                      <PlanForm formulario={formulario} plan={plan} onChange={setPlan} />
                      <div className="actions">
                        <button type="button" className="btn" onClick={() => setPasoCierre(1)} disabled={cargando}>
                          ← Volver al diagnóstico
                        </button>
                        <button className="btn primary" disabled={cargando || !formulario}>
                          {cargando ? 'Evaluando desempeño…' : 'Entregar y ver evaluación'}
                        </button>
                      </div>
                    </>
                  )}
                </form>
              )}
              </>}

              {fase === 'resultados' && enPrueba && <OpinionVista key={sesion.session_id} sessionId={sesion.session_id} />}
              {fase === 'resultados' && resultado && (
                <Results
                  r={resultado}
                  sessionId={sesion?.session_id}
                  diagnosticoEstudiante={diagnostico}
                  diferencialesEstudiante={diferencial1 && diferencial2 ? [diferencial1, diferencial2] : []}
                  desbloqueoNuevo={desbloqueoNuevo}
                  onNuevoMismoNivel={() => iniciarConsulta(sesion.nivel?.id)}
                  onCambiarNivel={() => setFase('inicio')}
                  onVerProgreso={() => setFase('progreso')}
                  sinPorQue={Boolean(sesion?.asignacion?.examen)}
                />
              )}
            </section>
          </main>
        )}
      </div>
    </>
  )
}
