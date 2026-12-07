import { useState } from 'react'
import { restablecerClave } from '../api.js'

/** Pantalla a la que llega el enlace del correo: elegir una contraseña nueva. */
export default function Restablecer({ token, onListo }) {
  const [clave, setClave] = useState('')
  const [repetida, setRepetida] = useState('')
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)
  const [hecho, setHecho] = useState(false)

  async function enviar(e) {
    e.preventDefault()
    setError('')
    if (clave !== repetida) {
      setError('Las dos contraseñas no coinciden.')
      return
    }
    setEnviando(true)
    try {
      await restablecerClave(token, clave)
      setClave('')
      setRepetida('')
      setHecho(true)
    } catch (err) {
      setError(err.message)
    } finally {
      setEnviando(false)
    }
  }

  if (hecho) {
    return (
      <section className="cuenta-tarjeta" aria-labelledby="rest-titulo">
        <h2 id="rest-titulo">Contraseña cambiada</h2>
        <p className="cuenta-sub">Ya puedes entrar con tu contraseña nueva. Si tenías la cuenta abierta en otro equipo, se cerró.</p>
        <div className="actions">
          <button type="button" className="btn primary" onClick={onListo}>Entrar</button>
        </div>
      </section>
    )
  }

  return (
    <section className="cuenta-tarjeta" aria-labelledby="rest-titulo">
      <h2 id="rest-titulo">Elige una contraseña nueva</h2>
      <p className="cuenta-sub">El enlace del correo se puede usar una sola vez.</p>
      <form onSubmit={enviar} className="cuenta-form">
        <div className="form-group">
          <label htmlFor="rest-clave">Contraseña nueva</label>
          <input id="rest-clave" type="password" autoComplete="new-password" value={clave} onChange={(e) => setClave(e.target.value)} minLength={8} maxLength={128} required />
          <small className="cuenta-ayuda">Mínimo 8 caracteres.</small>
        </div>
        <div className="form-group">
          <label htmlFor="rest-repetida">Repite la contraseña</label>
          <input id="rest-repetida" type="password" autoComplete="new-password" value={repetida} onChange={(e) => setRepetida(e.target.value)} maxLength={128} required />
        </div>
        {error && <div className="error" role="alert">{error}</div>}
        <div className="actions">
          <button type="button" className="btn" onClick={onListo} disabled={enviando}>Cancelar</button>
          <button className="btn primary" disabled={enviando}>{enviando ? 'Un momento…' : 'Cambiar contraseña'}</button>
        </div>
      </form>
    </section>
  )
}
