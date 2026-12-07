const FILAS = [
  { clave: 'temperatura_c', etiqueta: 'Temperatura', formato: (s) => `${s.temperatura_c.toFixed(1).replace('.', ',')} °C`, icono: 'bi-thermometer-half' },
  { clave: 'pa', etiqueta: 'Presión arterial', formato: (s) => `${s.pa} mmHg`, icono: 'bi-activity' },
  { clave: 'fc_lpm', etiqueta: 'Frecuencia cardíaca', formato: (s) => `${s.fc_lpm} lpm`, icono: 'bi-heart-pulse' },
  { clave: 'fr_rpm', etiqueta: 'Frecuencia respiratoria', formato: (s) => `${s.fr_rpm} rpm`, icono: 'bi-wind' },
  { clave: 'spo2_pct', etiqueta: 'Saturación de oxígeno', formato: (s) => `${s.spo2_pct} %`, icono: 'bi-droplet-half' },
]

/** «Tomar signos vitales»: los valores solo aparecen cuando el estudiante los pide. */
export default function SignosVitales({ signos, cargando, bloqueado, onTomar }) {
  return (
    <section className="signos-vitales" aria-label="Signos vitales">
      {!signos ? (
        <button type="button" className="btn signos-vitales-boton" onClick={onTomar} disabled={cargando || bloqueado}>
          <i className="bi bi-clipboard2-pulse" /> {cargando ? 'Tomando…' : 'Tomar signos vitales'}
        </button>
      ) : (
        <>
          <h3>Signos vitales</h3>
          <dl>
            {FILAS.map((f) => (
              <div key={f.clave} className="signo">
                <dt>
                  <i className={`bi ${f.icono}`} aria-hidden="true" /> {f.etiqueta}
                </dt>
                <dd>{f.formato(signos)}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </section>
  )
}
