import { useState } from 'react'
import { iniciarSesionCuenta, pedirRecuperacion, registrarCuenta } from '../api.js'

/** Entrar o crear una cuenta. Con cuentas «opcionales» también se puede seguir como invitado. */
export default function Acceso({ modo, onEntrar, onInvitado, recuperacion = false }) {
  const [pestana, setPestana] = useState('entrar') // entrar | crear | recuperar
  const [enviado, setEnviado] = useState('')
  const [email, setEmail] = useState('')
  const [nombre, setNombre] = useState('')
  const [clave, setClave] = useState('')
  const [codigoGrupo, setCodigoGrupo] = useState('')
  const [codigoInvitacion, setCodigoInvitacion] = useState('')
  const [conInvitacion, setConInvitacion] = useState(false)
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  const crear = pestana === 'crear'
  const recuperar = pestana === 'recuperar'

  async function enviar(e) {
    e.preventDefault()
    setError('')
    setEnviando(true)
    try {
      if (recuperar) {
        const r = await pedirRecuperacion(email)
        setEnviado(r.mensaje)
        return
      }
      const res = crear
        ? await registrarCuenta({
            email,
            nombre,
            clave,
            codigo_grupo: codigoGrupo.trim() || null,
            codigo_invitacion: conInvitacion ? codigoInvitacion.trim() || null : null,
          })
        : await iniciarSesionCuenta(email, clave)
      setClave('')
      onEntrar(res.usuario)
    } catch (err) {
      setError(err.message)
    } finally {
      setEnviando(false)
    }
  }

  return (
    <section className="cuenta-tarjeta" aria-labelledby="acceso-titulo">
      <h2 id="acceso-titulo">{crear ? 'Crea tu cuenta' : recuperar ? 'Recupera tu contraseña' : 'Entra a tu cuenta'}</h2>
      <p className="cuenta-sub">
        {recuperar ? 'Escribe el correo de tu cuenta y te enviamos un enlace para elegir una contraseña nueva.' : modo === 'obligatoria'
          ? 'Para practicar necesitas una cuenta. Tu docente verá tus resultados, no tus conversaciones.'
          : 'Con una cuenta tu docente puede ver tus resultados. Sin cuenta puedes practicar como invitado.'}
      </p>

      <div className="tabs-consulta" role="tablist" aria-label="Acceso">
        <button type="button" role="tab" aria-selected={!crear} className={`tab ${!crear ? 'activa' : ''}`} onClick={() => { setPestana('entrar'); setEnviado(''); setError('') }}>
          Entrar
        </button>
        <button type="button" role="tab" aria-selected={crear} className={`tab ${crear ? 'activa' : ''}`} onClick={() => { setPestana('crear'); setEnviado(''); setError('') }}>
          Crear cuenta
        </button>
      </div>

      <form onSubmit={enviar} className="cuenta-form">
        {crear && (
          <div className="form-group">
            <label htmlFor="acc-nombre">Nombre</label>
            <input id="acc-nombre" type="text" autoComplete="name" value={nombre} onChange={(e) => setNombre(e.target.value)} maxLength={80} required />
          </div>
        )}
        <div className="form-group">
          <label htmlFor="acc-email">Correo</label>
          <input id="acc-email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} required />
        </div>
        {!recuperar && <div className="form-group">
          <label htmlFor="acc-clave">Contraseña</label>
          <input
            id="acc-clave"
            type="password"
            autoComplete={crear ? 'new-password' : 'current-password'}
            value={clave}
            onChange={(e) => setClave(e.target.value)}
            minLength={crear ? 8 : undefined}
            maxLength={128}
            required
          />
          {crear && <small className="cuenta-ayuda">Mínimo 8 caracteres.</small>}
          {!crear && recuperacion && (
            <button type="button" className="btn-enlace" onClick={() => { setPestana('recuperar'); setError('') }}>¿Olvidaste tu contraseña?</button>
          )}
        </div>}
        {crear && (
          <>
            <div className="form-group">
              <label htmlFor="acc-grupo">Código de tu grupo (opcional)</label>
              <input
                id="acc-grupo"
                type="text"
                autoComplete="off"
                value={codigoGrupo}
                onChange={(e) => setCodigoGrupo(e.target.value.toUpperCase())}
                maxLength={8}
                placeholder="Ej.: K7M3QX"
              />
              <small className="cuenta-ayuda">Te lo da tu docente. También puedes unirte después.</small>
            </div>
            <label className="cuenta-check">
              <input type="checkbox" checked={conInvitacion} onChange={(e) => setConInvitacion(e.target.checked)} />
              Soy docente y tengo un código de invitación
            </label>
            {conInvitacion && (
              <div className="form-group">
                <label htmlFor="acc-invitacion">Código de invitación</label>
                <input id="acc-invitacion" type="text" autoComplete="off" value={codigoInvitacion} onChange={(e) => setCodigoInvitacion(e.target.value)} maxLength={64} />
              </div>
            )}
          </>
        )}

        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        {recuperar && enviado && <div className="info-banner" role="status">{enviado}</div>}

        <div className="actions">
          {modo === 'opcional' && (
            <button type="button" className="btn" onClick={onInvitado} disabled={enviando}>
              Continuar como invitado
            </button>
          )}
          {recuperar && (
            <button type="button" className="btn" onClick={() => { setPestana('entrar'); setEnviado('') }} disabled={enviando}>
              Volver
            </button>
          )}
          <button className="btn primary" disabled={enviando}>
            {enviando ? 'Un momento…' : crear ? 'Crear cuenta' : recuperar ? 'Enviarme el enlace' : 'Entrar'}
          </button>
        </div>
      </form>
    </section>
  )
}
