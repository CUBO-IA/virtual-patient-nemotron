"""Peso, estatura y signos vitales (backend/app/signos.py). No necesitan Ollama."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app import assign, config, evaluate, prompts, sessions, signos
from app.main import app

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]
CASOS = json.loads((ROOT / "data" / "casos.json").read_text(encoding="utf-8"))
URGENCIAS = json.loads((ROOT / "data" / "urgencias.json").read_text(encoding="utf-8"))
PERSONAS = json.loads((ROOT / "data" / "personas.json").read_text(encoding="utf-8"))
VALORES = ("temperatura_c", "pa_sistolica", "pa_diastolica", "fc_lpm", "fr_rpm", "spo2_pct")


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)


# ---------------------------------------------------------------- peso y estatura

def test_antropometria_es_determinista_y_plausible():
    a = signos.generar_antropometria("p_001", "F", 40)
    assert a == signos.generar_antropometria("p_001", "F", 40)
    assert a != signos.generar_antropometria("p_002", "F", 40) or a != signos.generar_antropometria("p_003", "F", 40)
    for sexo, (lo, hi) in {"M": (150, 186), "F": (138, 172)}.items():
        for i in range(300):
            r = signos.generar_antropometria(f"x{i}", sexo, 20 + i % 70)
            assert lo <= r["estatura_cm"] <= hi and 17.5 <= r["imc"] <= 42.0
            assert abs(r["peso_kg"] / (r["estatura_cm"] / 100) ** 2 - r["imc"]) < 0.1


def test_todas_las_personas_tienen_peso_y_estatura_coherentes():
    for p in PERSONAS:
        assert p.get("antropometria_version") == signos.VERSION_ANTROPOMETRIA, p["id"]
        assert 30 < p["peso_kg"] < 160 and 135 < p["estatura_cm"] < 190, p["id"]
        assert abs(p["peso_kg"] / (p["estatura_cm"] / 100) ** 2 - p["imc"]) < 0.15, p["id"]
    hombres = [p["estatura_cm"] for p in PERSONAS if p["sexo"] == "M"]
    mujeres = [p["estatura_cm"] for p in PERSONAS if p["sexo"] == "F"]
    assert sum(hombres) / len(hombres) > sum(mujeres) / len(mujeres) + 8


def test_el_caso_puede_fijar_el_rango_de_imc_y_la_estatura_no_cambia():
    dm2 = next(c for c in CASOS if c["id"] == "c_dm2_01")
    assert dm2["antropometria"]["imc"] == [27.0, 35.0]
    for p in PERSONAS[:40]:
        a = signos.antropometria(p, dm2)
        assert 26.9 <= a["imc"] <= 35.1 and a["estatura_cm"] == p["estatura_cm"]
        assert signos.antropometria(p)["peso_kg"] == p["peso_kg"]  # sin rango, el de la persona


def test_persona_sin_datos_se_calcula_al_vuelo_igual_que_el_script():
    p = {"id": "p_999", "sexo": "M", "edad": 50}
    a = signos.antropometria(p)
    base = signos.generar_antropometria("p_999", "M", 50)
    assert (a["peso_kg"], a["estatura_cm"]) == (base["peso_kg"], base["estatura_cm"])
    assert a["peso_lb"] == round(base["peso_kg"] * 2.20462)


# ---------------------------------------------------------------- rangos de signos vitales

@pytest.mark.parametrize("caso", CASOS + URGENCIAS, ids=lambda c: c["id"])
def test_todos_los_casos_tienen_signos_vitales_validos(caso):
    assert signos.errores_rangos(caso.get("signos_vitales")) == []


def test_errores_rangos_detecta_datos_malos():
    bueno = {c: list(r) for c, r in zip(signos.CAMPOS_SIGNOS, ([37, 38], [110, 120], [70, 80], [70, 90], [14, 18], [96, 99]))}
    assert signos.errores_rangos(bueno) == []
    assert signos.errores_rangos(None)
    assert any("temperatura_c" in e for e in signos.errores_rangos({**bueno, "temperatura_c": [38, 37]}))
    assert any("fuera de lo plausible" in e for e in signos.errores_rangos({**bueno, "spo2_pct": [90, 110]}))
    assert any("temperatura_c" in e for e in signos.errores_rangos({k: v for k, v in bueno.items() if k != "temperatura_c"}))
    assert any("presión de pulso" in e for e in signos.errores_rangos({**bueno, "pa_sistolica": [90, 95], "pa_diastolica": [85, 90]}))


def test_valores_dentro_del_rango_y_repetibles():
    caso = CASOS[0]
    r = caso["signos_vitales"]
    for i in range(100):
        v = signos.valores_signos(f"sesion{i}", r)
        assert v == signos.valores_signos(f"sesion{i}", r)
        for campo in VALORES:
            if campo != "pa_diastolica":  # la diastólica se acota para dejar presión de pulso
                assert r[campo][0] - 0.06 <= v[campo] <= r[campo][1] + 0.06, campo
        assert v["pa_sistolica"] - v["pa_diastolica"] >= signos.PRESION_DE_PULSO_MIN
        assert v["pa"] == f"{v['pa_sistolica']}/{v['pa_diastolica']}"


# ---------------------------------------------------------------- API: sin fugas y solo al tomarlos

def _crear(**cuerpo):
    r = client.post("/api/sessions", json=cuerpo)
    assert r.status_code == 200, r.text
    return r.json()


def test_creacion_no_expone_valores_de_signos_vitales(demo):
    for cuerpo in ({"nivel": 1}, {"modo": "urgencias"}):
        s = _crear(**cuerpo)
        texto = json.dumps(s)
        assert s["signos_vitales"] is True
        for clave in ("temperatura_c", "pa_sistolica", "fc_lpm", "spo2_pct", "rangos"):
            assert clave not in texto
        assert set(s["paciente"]["antropometria"]) >= {"peso_kg", "peso_lb", "estatura_cm", "estatura_m", "imc"}


def test_signos_solo_con_caso_validado_o_demo(monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", False)
    s = _crear(nivel=1)
    assert s["signos_vitales"] is False
    assert client.post(f"/api/sessions/{s['session_id']}/signos").status_code == 404
    caso_validado = {"signos_vitales": CASOS[0]["signos_vitales"], "revision_clinica": {"estado": "validado", "revisado_por": "Dra. Prueba"}}
    assert signos.activo(caso_validado) is True
    assert signos.activo({"revision_clinica": {"estado": "validado", "revisado_por": "x"}}) is False  # sin datos
    assert signos.activo({**caso_validado, "revision_clinica": {"estado": "validado"}}) is False  # sin revisor


def _sin_plan(sid):
    """En modo demostración el plan es obligatorio al terminar; estas pruebas no lo necesitan."""
    s = sessions.get(sid)
    s.modulos_activos = {"pruebas": False, "plan": False, "seguimiento": False}
    sessions.guardar(s)


def test_tomar_signos_es_repetible_se_guarda_y_aparece_en_la_evaluacion(demo):
    s = _crear(nivel=1)
    sid = s["session_id"]
    a = client.post(f"/api/sessions/{sid}/signos")
    assert a.status_code == 200 and set(a.json()) >= set(VALORES) | {"pa"}
    assert client.post(f"/api/sessions/{sid}/signos").json() == a.json()
    assert sessions.get(sid).signos_tomados is True
    # sobrevive a un reinicio del servidor
    sessions._store.pop(sid)
    assert sessions.get(sid).signos_tomados is True
    _sin_plan(sid)
    with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
        m.return_value = "Feedback"
        r = client.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": "algo"})
    assert r.status_code == 200, r.text
    assert r.json()["examen_fisico"] == {"signos_vitales_tomados": True}
    assert client.post(f"/api/sessions/{sid}/signos").status_code == 409  # consulta terminada


def test_la_evaluacion_avisa_si_no_se_tomaron(demo):
    sid = _crear(nivel=1)["session_id"]
    _sin_plan(sid)
    with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
        m.return_value = "Feedback"
        r = client.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": "algo"})
    assert r.status_code == 200, r.text
    assert r.json()["examen_fisico"] == {"signos_vitales_tomados": False}


def test_los_signos_funcionan_tambien_en_urgencias(demo):
    sid = _crear(modo="urgencias", caso_id="u_infarto_01")["session_id"]
    r = client.post(f"/api/sessions/{sid}/signos")
    assert r.status_code == 200 and r.json()["spo2_pct"] <= 96


def test_el_puntaje_no_cambia_por_tomar_los_signos(demo):
    caso = next(c for c in CASOS if c["id"] == "c_dengue_01")
    persona = PERSONAS[0]
    nivel = {"id": 2, "nombre": "Intermedio"}
    puntajes = []
    for tomados in (False, True):
        s = sessions.Session(id=f"x{tomados}", caso=caso, persona=persona, nivel=nivel,
                             mensajes=[{"role": "user", "content": "¿Tiene fiebre?"}, {"role": "assistant", "content": "sí"}],
                             signos_tomados=tomados)
        with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
            m.return_value = "Feedback"
            import asyncio
            puntajes.append(asyncio.run(evaluate.evaluar(s, "dengue"))["puntaje"])
    assert puntajes[0] == puntajes[1]


# ---------------------------------------------------------------- prompt: peso y estatura solo si preguntan

def _mensajes(pregunta, caso=None):
    caso = caso or next(c for c in CASOS if c["id"] == "c_hta_01")
    persona = next(p for p in PERSONAS if assign._compatible(p, caso))
    return persona, caso, prompts.mensajes_paciente(persona, caso, [{"role": "user", "content": pregunta}])


def test_el_prompt_da_peso_y_estatura_solo_si_se_preguntan():
    persona, caso, msgs = _mensajes("¿Cuánto pesa y cuánto mide?")
    extra = " ".join(m["content"] for m in msgs[1:-1] if m["role"] == "system")
    a = signos.antropometria(persona, caso)
    assert f"{a['peso_lb']} libras" in extra and f"{a['estatura_m']:.2f} m" in extra
    assert len(prompts._instruccion_cuerpo("¿Cuánto pesa?", persona, caso)) < 260
    for otra in ("¿Desde cuándo tiene el dolor?", "¿Cuánto dinero gana al mes? Pesos o dólares", "¿Tiene pesadillas?"):
        _, _, sin = _mensajes(otra)
        assert not any("libras" in m["content"] and "estatura" in m["content"] for m in sin[1:])


def test_ningun_prompt_incluye_signos_vitales():
    for caso in CASOS + URGENCIAS:
        persona = next(p for p in PERSONAS if assign._compatible(p, caso))
        for pregunta in ("¿Cuánto pesa?", "¿Cómo tiene la presión y la temperatura?"):
            texto = json.dumps(prompts.mensajes_paciente(persona, caso, [{"role": "user", "content": pregunta}]), ensure_ascii=False)
            for campo in ("pa_sistolica", "temperatura_c", "spo2_pct", "signos_vitales"):
                assert campo not in texto, (caso["id"], campo)
