"""Pruebas para evaluate.evaluar y cálculo de puntajes."""

import asyncio
import pytest
from unittest.mock import AsyncMock, patch

from app.evaluate import evaluar, _diagnostico_correcto
from app.sessions import Session


@pytest.fixture
def dummy_caso():
    return {
        "id": "c_test_01",
        "diagnostico": "Enfermedad renal crónica",
        "diagnostico_alias": ["erc", "insuficiencia renal"],
        "lista_verificacion": [
            {"id": "item1", "texto": "Cambios de orina", "keywords": ["orina", "espuma"]},
            {"id": "item2", "texto": "Hinchazón", "keywords": ["hinch", "pies"]},
            {"id": "item3", "texto": "Agroquímicos", "keywords": ["fumiga", "quimico"]},
            {"id": "item4", "texto": "Presión arterial", "keywords": ["presion"]},
        ],
        "banderas_rojas": [
            {"id": "b1", "texto": "AINE", "keywords": ["diclofenaco", "ibuprofeno"]},
            {"id": "b2", "texto": "Diuresis baja", "keywords": ["orina poco", "orina menos"]},
        ],
    }


def test_diagnostico_alias_palabra_completa(dummy_caso):
    # 'erc' no debe coincidir dentro de 'ejercicio'
    assert not _diagnostico_correcto(dummy_caso, "El paciente necesita hacer ejercicio")
    assert not _diagnostico_correcto(dummy_caso, "acercamiento")
    assert not _diagnostico_correcto(dummy_caso, "tercer")

    # Debe coincidir como palabra completa (mayúsculas, minúsculas, puntuación)
    assert _diagnostico_correcto(dummy_caso, "El diagnóstico es erc.")
    assert _diagnostico_correcto(dummy_caso, "ERC")
    assert _diagnostico_correcto(dummy_caso, "Sospecho insuficiencia renal")
    assert _diagnostico_correcto(dummy_caso, "Enfermedad Renal Crónica")


def test_evaluar_tres_escenarios(dummy_caso):
    persona = {"nombre": "Juan", "edad": 40, "sexo": "M"}

    # Mock de LLM para no llamar a Ollama
    with patch("app.llm.chat_once", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = "Feedback del LLM"

        # Escenario 1: Todo cumplido y diagnóstico correcto = 100
        # 4 items cumplidos + 2 banderas cumplidas + dx correcto
        # puntaje = round(60 * 1.0 + 30 * 1 + 10 * 1.0) = 100
        s1 = Session(id="s1", caso=dummy_caso, persona=persona)
        s1.mensajes = [
            {"role": "user", "content": "¿Cómo está su orina y tiene espuma en los pies o hinchazón?"},
            {"role": "user", "content": "¿Usa químicos al fumigar y se ha tomado la presión?"},
            {"role": "user", "content": "¿Ha tomado diclofenaco y orina poco últimamente?"},
        ]
        res1 = asyncio.run(evaluar(s1, "Tiene ERC"))
        assert res1["diagnostico_correcto"] is True
        assert len(res1["cumplidos"]) == 4
        assert len(res1["faltantes"]) == 0
        assert all(b["cumplida"] for b in res1["banderas"])
        assert res1["puntaje"] == 100

        # Escenario 2: Nada cumplido y diagnóstico incorrecto = 0
        # 0 items + 0 banderas + dx incorrecto
        # puntaje = round(60 * 0 + 30 * 0 + 10 * 0) = 0
        s2 = Session(id="s2", caso=dummy_caso, persona=persona)
        s2.mensajes = [
            {"role": "user", "content": "Hola buenos días, ¿cómo se llama?"},
            {"role": "user", "content": "¿Qué comió hoy por la mañana?"},
        ]
        res2 = asyncio.run(evaluar(s2, "Gripe común"))
        assert res2["diagnostico_correcto"] is False
        assert len(res2["cumplidos"]) == 0
        assert len(res2["faltantes"]) == 4
        assert not any(b["cumplida"] for b in res2["banderas"])
        assert res2["puntaje"] == 0

        # Escenario 3: Mixto
        # Cumple 2 de 4 items (50% de 60 = 30)
        # Cumple 1 de 2 banderas (50% de 10 = 5)
        # Diagnóstico correcto (30)
        # puntaje = round(30 + 30 + 5) = 65
        s3 = Session(id="s3", caso=dummy_caso, persona=persona)
        s3.mensajes = [
            {"role": "user", "content": "¿Ha notado espuma en la orina?"},  # item1
            {"role": "user", "content": "¿Se le hinchan los pies?"},  # item2
            {"role": "user", "content": "¿Ha tomado diclofenaco?"},  # bandera1
        ]
        res3 = asyncio.run(evaluar(s3, "Insuficiencia renal"))
        assert res3["diagnostico_correcto"] is True
        assert len(res3["cumplidos"]) == 2
        assert len(res3["faltantes"]) == 2
        assert sum(b["cumplida"] for b in res3["banderas"]) == 1
        assert res3["puntaje"] == 65


# ---------------------------------------------------------------- diagnóstico: negación y listas de diagnósticos

def _caso_real(caso_id):
    from app import assign

    return assign.obtener_caso(caso_id)


def test_diagnostico_negado_no_cuenta():
    dengue = _caso_real("c_dengue_01")
    assert _diagnostico_correcto(dengue, "dengue")
    assert not _diagnostico_correcto(dengue, "no creo que sea dengue")
    assert not _diagnostico_correcto(dengue, "descarto dengue")
    # una negación de otra cosa no invalida el diagnóstico
    assert _diagnostico_correcto(dengue, "no es gripe, es dengue")


def test_lista_de_todos_los_diagnosticos_no_cuenta_como_acierto():
    from app import assign

    _, casos = assign._load()
    todos = " ".join(c["diagnostico"] for c in casos)
    for c in casos:
        assert not _diagnostico_correcto(c, todos), c["id"]
    # un diagnóstico, o dos como duda razonable, siguen valiendo
    dengue = _caso_real("c_dengue_01")
    assert _diagnostico_correcto(dengue, dengue["diagnostico"])
    assert _diagnostico_correcto(dengue, f"{dengue['diagnostico']}, aunque podría ser neumonía")


def test_cada_caso_acepta_su_propio_diagnostico_oficial():
    from app import assign

    _, casos = assign._load()
    for c in casos:
        assert _diagnostico_correcto(c, c["diagnostico"]), c["id"]


# ---------------------------------------------------------------- pistas: redondeo; entradas inválidas

def test_redondeo_escolar_y_descuento_de_pistas_exacto():
    from app import niveles
    from app.evaluate import _redondear

    assert [_redondear(x) for x in (0.4, 0.5, 1.5, 2.5)] == [0, 1, 2, 3]  # round() de Python daría 0, 0, 2, 2

    caso = _caso_real("c_dengue_01")
    msgs = [{"role": "user", "content": "fiebre y dolor retroocular"}, {"role": "assistant", "content": "sí"}]

    def evaluar_con(pistas):
        s = Session(id=f"s{pistas}", caso=caso, persona={"nombre": "T", "edad": 25, "sexo": "M"},
                    nivel=niveles.obtener_nivel(2), mensajes=list(msgs), pistas_usadas=pistas)
        with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
            m.return_value = "Feedback"
            return asyncio.run(evaluar(s, "Dengue"))

    sin, una, dos = evaluar_con(0), evaluar_con(1), evaluar_con(2)
    assert una["descuento_pistas"] == 0.5 and dos["descuento_pistas"] == 1
    assert una["puntaje"] <= sin["puntaje"] and dos["puntaje"] < sin["puntaje"]
    assert sin["puntaje"] - evaluar_con(5)["puntaje"] in (2, 3)  # 2,5 pts: nunca 2 «fijo» por redondeo al par


def test_finish_rechaza_diagnostico_en_blanco_y_tts_texto_no_cadena():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    sid = client.post("/api/sessions", json={"nivel": 1}).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": "     "}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/tts", json={"texto": 123}).status_code == 422
    from app import sessions

    assert sessions.get(sid).finished is False  # el diagnóstico en blanco no gasta la consulta
