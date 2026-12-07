"""Peso, estatura y signos vitales del paciente.

- Peso y estatura son de la PERSONA: se generan una vez (scripts/generar_antropometria.py) con una semilla
  derivada de su id, así que son estables. El dataset de personas no trae datos del cuerpo.
- Los signos vitales son del CASO: `casos.json` / `urgencias.json` traen un rango por signo y cada sesión toma un
  valor dentro del rango (semilla = id de la sesión), así que repetir la toma da lo mismo.

Nada de esto lo dice el modelo: el paciente solo da su peso y estatura si se le preguntan (prompts.py) y los
signos vitales salen únicamente por el endpoint `/signos`, cuando el estudiante los toma.

Todo es contenido redactado sin revisión clínica: igual que pruebas y plan, solo se ofrece con un caso `validado`
o con SEGUIMIENTO_DEMO=true.
"""
import math
import random
import zlib

from . import config

VERSION_ANTROPOMETRIA = 1

# Medias aproximadas de adultos. NO salen del dataset ni de una fuente citada: confirmarlas con una fuente
# (p. ej. NCD-RisC o la encuesta nacional de salud) antes de presentarlas como datos de población.
_ESTATURA_CM = {"M": (166.0, 6.5, 150, 186), "F": (153.0, 6.0, 138, 172)}  # media, desviación, mínimo, máximo
_SIGMA_IMC = 0.14  # dispersión (logarítmica) del IMC

CAMPOS_SIGNOS = ("temperatura_c", "pa_sistolica", "pa_diastolica", "fc_lpm", "fr_rpm", "spo2_pct")
# Límites de plausibilidad de un rango de caso (no son valores normales): sirven para validar los datos.
LIMITES_SIGNOS = {
    "temperatura_c": (34.0, 42.0),
    "pa_sistolica": (60, 260),
    "pa_diastolica": (30, 150),
    "fc_lpm": (30, 200),
    "fr_rpm": (6, 50),
    "spo2_pct": (60, 100),
}
PRESION_DE_PULSO_MIN = 15  # sistólica mínima − diastólica máxima


def _rng(*partes) -> random.Random:
    return random.Random(zlib.crc32("|".join(str(p) for p in partes).encode("utf-8")))


def _imc_medio(edad: int, sexo: str) -> float:
    base = 23.8 if edad < 30 else 26.0 if edad < 45 else 27.5 if edad < 60 else 26.5
    return base + (0.6 if sexo == "F" else 0.0)


def generar_antropometria(persona_id: str, sexo: str, edad: int) -> dict:
    """Peso (kg), estatura (cm) e IMC de una persona, deterministas para el mismo id."""
    rng = _rng("antropometria", VERSION_ANTROPOMETRIA, persona_id)
    media, sd, minimo, maximo = _ESTATURA_CM.get(sexo, _ESTATURA_CM["F"])
    estatura = rng.gauss(media, sd) - max(0, edad - 60) * 0.1  # se pierde algo de talla con los años
    estatura = int(round(min(max(estatura, minimo), maximo)))
    imc = _imc_medio(edad, sexo) * math.exp(rng.gauss(0, _SIGMA_IMC) - _SIGMA_IMC**2 / 2)
    imc = min(max(imc, 17.5), 42.0)
    peso = round(imc * (estatura / 100) ** 2, 1)
    return {"peso_kg": peso, "estatura_cm": estatura, "imc": round(peso / (estatura / 100) ** 2, 1)}


def antropometria(persona: dict, caso: dict | None = None) -> dict:
    """Peso, estatura e IMC que ve el cliente. Si el caso fija un rango de IMC, el peso se ajusta a ese rango
    (misma estatura): p. ej. un paciente con diabetes tipo 2 con sobrepeso."""
    peso, estatura = persona.get("peso_kg"), persona.get("estatura_cm")
    if not peso or not estatura:  # personas.json sin generar: se calcula al vuelo con la misma función
        base = generar_antropometria(str(persona.get("id") or persona.get("nombre", "")), persona.get("sexo", "F"), int(persona.get("edad", 30)))
        peso, estatura = base["peso_kg"], base["estatura_cm"]
    peso, talla = float(peso), int(estatura)
    rango = ((caso or {}).get("antropometria") or {}).get("imc")
    if rango:
        imc = peso / (talla / 100) ** 2
        peso = round(min(max(imc, rango[0]), rango[1]) * (talla / 100) ** 2, 1)
    return {
        "peso_kg": peso,
        "peso_lb": int(round(peso * 2.20462)),
        "estatura_cm": talla,
        "estatura_m": round(talla / 100, 2),
        "imc": round(peso / (talla / 100) ** 2, 1),
    }


def activo(caso: dict) -> bool:
    """¿Se ofrece «Tomar signos vitales» en este caso? Solo con datos y con el caso validado o en modo demostración."""
    rev = caso.get("revision_clinica") or {}
    validado = rev.get("estado") == "validado" and bool(rev.get("revisado_por"))
    return bool("signos_vitales" in caso and (validado or config.SEGUIMIENTO_DEMO))


def errores_rangos(rangos: dict | None) -> list[str]:
    """Problemas de los rangos de signos vitales de un caso (lista vacía si están bien)."""
    if not isinstance(rangos, dict):
        return ["signos_vitales debe ser un objeto con un rango por signo"]
    errores = []
    for campo in CAMPOS_SIGNOS:
        r = rangos.get(campo)
        if not (isinstance(r, list) and len(r) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in r)):
            errores.append(f"{campo}: debe ser [mínimo, máximo]")
            continue
        bajo, alto = LIMITES_SIGNOS[campo]
        if r[0] > r[1]:
            errores.append(f"{campo}: el mínimo es mayor que el máximo")
        if r[0] < bajo or r[1] > alto:
            errores.append(f"{campo}: fuera de lo plausible ({bajo}-{alto})")
    if not errores and rangos["pa_sistolica"][0] - rangos["pa_diastolica"][1] < PRESION_DE_PULSO_MIN:
        errores.append("pa_sistolica y pa_diastolica: la presión de pulso mínima es muy baja")
    return errores


def valores_signos(session_id: str, rangos: dict) -> dict:
    """Un valor por signo dentro del rango del caso; el mismo para la misma sesión."""
    rng = _rng("signos", session_id)
    temperatura = round(rng.uniform(*rangos["temperatura_c"]), 1)
    sistolica = int(round(rng.uniform(*rangos["pa_sistolica"])))
    diastolica = int(round(rng.uniform(*rangos["pa_diastolica"])))
    diastolica = min(diastolica, sistolica - PRESION_DE_PULSO_MIN)
    return {
        "temperatura_c": temperatura,
        "pa_sistolica": sistolica,
        "pa_diastolica": diastolica,
        "pa": f"{sistolica}/{diastolica}",
        "fc_lpm": int(round(rng.uniform(*rangos["fc_lpm"]))),
        "fr_rpm": int(round(rng.uniform(*rangos["fr_rpm"]))),
        "spo2_pct": int(round(rng.uniform(*rangos["spo2_pct"]))),
    }
