"""El paciente no debe recibir instrucciones que lo hagan contradecirse con su ficha, con el caso o consigo mismo."""

import json
import re
from pathlib import Path

import pytest

from app import assign, config, niveles, prompts, sessions

DATA = Path(__file__).resolve().parents[2] / "data"
PERSONAS = json.loads((DATA / "personas.json").read_text(encoding="utf-8"))
CASOS = {c["id"]: c for c in json.loads((DATA / "casos.json").read_text(encoding="utf-8"))}
SOCIALES = {
    "vive_con": "¿Con quién vive?", "dieta": "¿Qué come normalmente?",
    "actividad_fisica": "¿Hace ejercicio?", "trabajo": "¿A qué se dedica?",
}


def _persona(pid):
    return next(p for p in PERSONAS if p["id"] == pid)


def _preguntas(dato):
    if isinstance(dato, str):
        return [dato] if "?" in dato else []
    valores = dato.values() if isinstance(dato, dict) else dato if isinstance(dato, list) else []
    return [q for v in valores for q in _preguntas(v)]


def _instruccion(persona, caso, pregunta):
    return prompts._instruccion_perfil_social(pregunta, assign.persona_para_caso(persona, caso), caso)


@pytest.mark.parametrize("pregunta", [
    "¿Cuándo comenzó a sentirse mal?", "¿Alguien en su familia ha sufrido derrames cerebrales?",
    "¿Hay antecedentes de azúcar alta en su familia?", "¿Le duele el pecho cuando camina o sube gradas?",
    "¿Con alguna comida o bebida siente alivio?", "¿Le cuesta concentrarse en su trabajo o lecturas?",
    "¿Es alérgico a algún medicamento o alimento?", "¿Usted fuma o toma bebidas alcohólicas?",
    "¿Empeora cuando hace ejercicio?", "¿Le duele después de comer?",
])
def test_pregunta_clinica_no_recibe_datos_sociales(pregunta):
    assert prompts._campos_perfil_preguntados(pregunta) == ()


@pytest.mark.parametrize("pregunta, campos", [
    ("¿Con quién vive en su casa?", ("vive_con",)), ("¿Vive solo?", ("vive_con",)), ("¿Es casada?", ("vive_con",)),
    ("Cuénteme de su familia", ("vive_con",)), ("¿Qué come normalmente?", ("dieta",)),
    ("¿Hace ejercicio?", ("actividad_fisica",)), ("¿En qué trabaja?", ("trabajo",)),
    ("¿Cómo es su rutina de ejercicio?", ("actividad_fisica",)), ("¿Cuál es su rutina?", ("trabajo",)),
    ("¿Con quién vive y a qué se dedica?", ("vive_con", "trabajo")),
])
def test_pregunta_social_se_reconoce(pregunta, campos):
    assert prompts._campos_perfil_preguntados(pregunta) == campos


def test_preguntas_de_ejemplo_no_confunden_sintomas_con_vida_social():
    ejemplos = set(_preguntas(json.loads((DATA / "preguntas_ejemplo.json").read_text(encoding="utf-8"))))
    assert len(ejemplos) > 500
    clinico = re.compile(r"comenz|antecedentes|diabetes|riñon|presión|duele|dolor|ahoga|vómit|alivi|síntomas", re.IGNORECASE)
    confundidas = [q for q in ejemplos if clinico.search(q) and prompts._campos_perfil_preguntados(q)]
    assert confundidas == []


def test_ningun_paciente_dice_que_no_sabe_de_su_propia_vida():
    for caso in CASOS.values():
        for persona in (p for p in PERSONAS if assign._compatible(p, caso)):
            for campo, pregunta in SOCIALES.items():
                texto = _instruccion(persona, caso, pregunta)
                assert texto, (caso["id"], persona["id"], campo)
                assert "di que no lo sabes" not in texto and "No le sabría decir" not in texto


def test_sin_dato_de_hogar_responde_segun_la_ficha():
    dengue = CASOS["c_dengue_01"]
    assert "vives solo" in _instruccion(_persona("p_037"), dengue, SOCIALES["vive_con"])
    assert "vives sola" in _instruccion(_persona("p_075"), dengue, SOCIALES["vive_con"])
    assert "vives con tu pareja y tus hijos" in _instruccion(_persona("p_045"), dengue, SOCIALES["vive_con"])
    assert "vives con tu familia" in _instruccion(_persona("p_005"), dengue, SOCIALES["vive_con"])


def test_la_ficha_coincide_con_la_historia_del_caso():
    viuda = assign.persona_para_caso(_persona("p_001"), CASOS["c_depresion_01"])  # casada y con su esposo en el dataset
    assert (viuda["estado_civil"], viuda["hogar"], viuda["perfil"]["vive_con"]) == ("viudo", "unipersonal", None)
    assert _persona("p_001")["estado_civil"] == "casado"  # la original no cambia
    assert "moto" in assign.persona_para_caso(_persona("p_102"), CASOS["c_trauma_01"])["ocupacion"]


def test_no_vive_con_el_padre_que_el_caso_da_por_muerto():
    for cid in ("c_erc_01", "c_hta_01"):
        for persona in PERSONAS:
            vive = (assign.persona_para_caso(persona, CASOS[cid]).get("perfil") or {}).get("vive_con") or ""
            assert not re.search(r"\b(papá|padre|padres|papás)\b", vive), (cid, persona["id"], vive)
    assert assign.persona_para_caso(_persona("p_102"), CASOS["c_erc_01"])["perfil"]["vive_con"] == "mamá, abuela, dos primitos"
    assert "papá" in assign.persona_para_caso(_persona("p_102"), CASOS["c_dengue_01"])["perfil"]["vive_con"]


def test_la_sesion_recuperada_conserva_la_ficha_ajustada():
    s = sessions.create(CASOS["c_depresion_01"], _persona("p_001"), nivel=niveles.obtener_nivel(2))
    sessions._store.clear()
    assert sessions._cargar(s.id).persona == s.persona
    assert s.persona["estado_civil"] == "viudo"


def test_con_api_el_paciente_recuerda_toda_la_consulta(monkeypatch):
    historial = [{"role": r, "content": f"m{i}"} for i in range(15) for r in ("user", "assistant")] + [{"role": "user", "content": "¿Algo más?"}]
    armar = lambda: prompts.mensajes_paciente(_persona("p_102"), CASOS["c_dengue_01"], historial)
    assert len(armar()) == 1 + config.MAX_HISTORY
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    assert len(armar()) == 1 + len(historial)


@pytest.mark.parametrize("cid, tiempo", [
    ("c_dengue_01", "«Hace 3 días, doctor»"), ("c_erc_01", "«Hace unos meses, doctor»"), ("c_hta_01", "«Esta mañana, doctor»"),
    ("c_trauma_01", "«Hace dos horas, doctor»"), ("c_gea_01", "«Hace dos días, doctor»"), ("c_nac_01", "«Hace cuatro días, doctor»"),
    ("c_depresion_01", "«Hace un mes, doctor»"),
])
def test_el_inicio_coincide_con_el_motivo_de_consulta(cid, tiempo):
    for pregunta in ("¿Cuándo comenzó a sentirse mal?", "¿Desde cuándo tiene eso?", "¿Hace cuánto tiempo le empezaron las molestias?"):
        assert tiempo in prompts._instruccion_inicio(pregunta, CASOS[cid])
    assert prompts._instruccion_inicio("¿Le duele la cabeza?", CASOS[cid]) == ""


def test_el_inicio_de_un_sintoma_con_fecha_propia_usa_su_dato():
    dengue = CASOS["c_dengue_01"]
    ultimo = prompts.mensajes_paciente(_persona("p_102"), dengue, [{"role": "user", "content": "¿Desde cuándo le duele la barriga?"}])[-2]
    assert "desde ayer le duele la barriga" in ultimo["content"]
    assert "Empieza tu respuesta con «Hace" not in ultimo["content"]


@pytest.mark.parametrize("cid, pregunta, dato", [
    ("c_dengue_01", "¿Ha tenido vómitos?", "ha vomitado dos veces hoy"), ("c_dengue_01", "¿Ha vomitado?", "ha vomitado dos veces hoy"),
    ("c_dengue_01", "¿Le han sangrado las encías?", "sangraron las encías"), ("c_dm2_01", "¿Tiene alguna herida?", "herida en el pie"),
    ("c_erc_01", "¿Alguien en su familia padece de los riñones?", "su papá y un tío"),
])
def test_el_dato_preguntado_va_junto_a_la_pregunta(cid, pregunta, dato):
    assert dato in prompts._instruccion_dato(pregunta, CASOS[cid])


def test_el_dato_del_caso_no_se_adelanta():
    assert prompts._instruccion_dato("¿Alguien en su familia tiene azúcar o presión alta?", CASOS["c_dengue_01"]) == ""
    for pregunta in ("Buenos días", "¿Qué lo trae por aquí?", "¿Algo más?", "¿Le duele la garganta?", "¿Con quién vive?"):
        for caso in CASOS.values():
            assert prompts._instruccion_dato(pregunta, caso) == "", (caso["id"], pregunta)
