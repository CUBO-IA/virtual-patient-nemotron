import { etiquetaEstadoCivil, etiquetaEscolaridad, etiquetaHogar } from '../etiquetas.js'

const coma = (n) => String(n).replace('.', ',')

export default function DatosPersonales({ paciente }) {
  return (
    <dl>
      <dt>Nombre</dt><dd>{paciente.nombre}</dd>
      <dt>Edad</dt><dd>{paciente.edad} años</dd>
      <dt>Ocupación</dt><dd>{paciente.ocupacion}</dd>
      {etiquetaEstadoCivil(paciente.estado_civil, paciente.sexo) && <><dt>Estado civil</dt><dd>{etiquetaEstadoCivil(paciente.estado_civil, paciente.sexo)}</dd></>}
      {etiquetaEscolaridad(paciente.nivel_educativo) && <><dt>Escolaridad</dt><dd>{etiquetaEscolaridad(paciente.nivel_educativo)}</dd></>}
      {etiquetaHogar(paciente.hogar) && <><dt>Hogar</dt><dd>{etiquetaHogar(paciente.hogar)}</dd></>}
      <dt>Procedencia</dt><dd>{paciente.municipio}, {paciente.departamento}</dd>
      {paciente.antropometria && (
        <>
          <dt>Peso</dt><dd>{coma(paciente.antropometria.peso_kg)} kg ({paciente.antropometria.peso_lb} lb)</dd>
          <dt>Estatura</dt><dd>{coma(paciente.antropometria.estatura_m.toFixed(2))} m</dd>
          <dt>IMC</dt><dd>{coma(paciente.antropometria.imc)}</dd>
        </>
      )}
    </dl>
  )
}
