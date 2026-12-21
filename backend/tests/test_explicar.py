"""«¿Por qué?»: explicación de decisiones apoyada en guías (RAG). No necesita Ollama ni Chroma."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app import config, explicar
from app.main import app

client = TestClient(app)

PLAN = {
    "disposicion": "ambulatorio",
    "medicamentos": [{"id": "sales_rehidratacion"}, {"id": "ibuprofeno"}],
    "indicaciones": ["hidratacion"],
    "control_dias": 3,
}


@pytest.fixture
def terminada(monkeypatch):
    """Consulta de gastroenteritis ya terminada (módulos activos en modo demostración)."""
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)
    sid = client.post("/api/sessions", json={"nivel": 1, "caso_id": "c_gea_01"}).json()["session_id"]
    return sid


def _finish(sid):
    with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
        m.return_value = "Bien."
        r = client.post(f"/api/sessions/{sid}/finish",
                        json={"diagnostico_estudiante": "gastroenteritis aguda", "plan": PLAN})
    assert r.status_code == 200, r.text
    return r.json()


def _pedir(sid, tipo, id_):
    return client.post(f"/api/sessions/{sid}/explicar", json={"tipo": tipo, "id": id_})


def test_no_se_puede_explicar_antes_de_terminar(terminada):
    r = _pedir(terminada, "medicamento", "sales_rehidratacion")
    assert r.status_code == 409


def test_tipo_invalido_y_decision_inexistente(terminada):
    _finish(terminada)
    assert _pedir(terminada, "nada", "x").status_code == 422
    assert _pedir(terminada, "medicamento", "no_existe").status_code == 404
    assert client.post("/api/sessions/" + "0" * 32 + "/explicar", json={"tipo": "prueba", "id": "x"}).status_code == 404


def test_sin_rag_el_modelo_explica_con_razonamiento_general_y_no_repite_la_nota(terminada, monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", False)
    _finish(terminada)
    with patch("app.llm.chat_once", new_callable=AsyncMock, return_value="Las SRO reponen líquidos y sales perdidos.") as llm:
        d = _pedir(terminada, "medicamento", "sales_rehidratacion").json()
    assert d["origen"] == "ia" and d["explicacion"] == "Las SRO reponen líquidos y sales perdidos."
    assert d["fuentes"] == [] and d["modelo_no_disponible"] is False
    sistema, usuario = (m["content"] for m in llm.await_args.args[0])
    assert "no la repitas" in sistema and "no menciones dosis" in sistema
    assert "gastroenteritis" in usuario.lower() and "Valoración en este caso" in usuario


def test_sin_rag_y_sin_modelo_se_avisa_y_queda_la_nota(terminada, monkeypatch):
    from app import llm as llm_mod
    monkeypatch.setattr(config, "RAG_ENABLED", False)
    _finish(terminada)
    with patch("app.llm.chat_once", new_callable=AsyncMock, side_effect=llm_mod.LLMError("caído")):
        d = _pedir(terminada, "medicamento", "sales_rehidratacion").json()
    assert d["origen"] == "caso" and d["explicacion"] is None and d["modelo_no_disponible"] is True and d["nota"]


def test_con_guia_el_modelo_recibe_solo_los_fragmentos(terminada, monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    _finish(terminada)
    frags = [{"fuente": "gastroenteritis.pdf", "fragmento": "Las SRO previenen la deshidratación."}]
    with patch("app.rag.consultar", new_callable=AsyncMock, return_value=frags) as consulta, \
            patch("app.llm.chat_once", new_callable=AsyncMock, side_effect=['{"1": 2}', "Esta decisión se apoya en la guía [1]."]) as llm:
        d = _pedir(terminada, "medicamento", "sales_rehidratacion").json()
    assert d["origen"] == "guia" and d["explicacion"] == "Esta decisión se apoya en la guía [1]."
    assert d["fuentes"][0]["fuente"] == "gastroenteritis.pdf"
    # se buscó en la guía del caso, también con los sinónimos
    assert "rehidratación oral" in consulta.await_args.args[1]
    assert consulta.await_args.args[0] == "gastroenteritis"
    prompt = llm.await_args.args[0][1]["content"]
    assert "[1] Las SRO previenen la deshidratación." in prompt


def test_sin_sustento_en_la_guia_pasa_al_razonamiento_general_sin_citas(terminada, monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    _finish(terminada)
    frags = [{"fuente": "gastroenteritis.pdf", "fragmento": "Texto que solo menciona los AINE."}]
    with patch("app.rag.consultar", new_callable=AsyncMock, return_value=frags),             patch("app.llm.chat_once", new_callable=AsyncMock, side_effect=['{"1": 2}', "SIN_SUSTENTO", "Explicación general."]):
        d = _pedir(terminada, "medicamento", "ibuprofeno").json()
    assert d["origen"] == "ia" and d["explicacion"] == "Explicación general." and d["fuentes"] == []


def test_fragmentos_de_bibliografia_se_descartan(terminada, monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    _finish(terminada)
    frags = [{"fuente": "x.pdf", "fragmento": "Lecturas recomendadas 1. Políticas de tratamiento..."},
             {"fuente": "x.pdf", "fragmento": "Goicoechea M, et al. Aspirin. Available from: http://x"}]
    with patch("app.rag.consultar", new_callable=AsyncMock, return_value=frags),             patch("app.llm.chat_once", new_callable=AsyncMock, return_value="Explicación general sobre esta decisión.") as llm:
        d = _pedir(terminada, "indicacion", "hidratacion").json()
    assert d["origen"] == "ia" and d["fuentes"] == []
    assert llm.await_count == 2  # otros términos para buscar y la explicación general: nada que citar
    assert "Fragmentos de guías" not in llm.await_args.args[0][1]["content"]


def test_si_el_modelo_falla_se_devuelven_las_fuentes(terminada, monkeypatch):
    from app import llm as llm_mod
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    _finish(terminada)
    frags = [{"fuente": "gastroenteritis.pdf", "fragmento": "Las SRO previenen la deshidratación."}]
    with patch("app.rag.consultar", new_callable=AsyncMock, return_value=frags), \
            patch("app.llm.chat_once", new_callable=AsyncMock, side_effect=llm_mod.LLMError("caído")):
        d = _pedir(terminada, "medicamento", "sales_rehidratacion").json()
    assert d["origen"] == "guia" and d["explicacion"] is None and len(d["fuentes"]) == 1


def test_finish_expone_ids_de_lo_que_falto(terminada):
    r = _finish(terminada)
    assert "faltantes_ids" in r["plan"]["indicaciones"]
    assert "medicamentos_faltantes_ids" in r["plan"]
    assert len(r["plan"]["indicaciones"]["faltantes"]) == len(r["plan"]["indicaciones"]["faltantes_ids"])


def test_el_modelo_no_ve_las_dosis_del_nombre():
    assert explicar.sin_dosis("Enalapril 20 mg") == "Enalapril"
    assert explicar.sin_dosis("Amlodipino 5 mg / 10 mg") == "Amlodipino"
    assert explicar.sin_dosis("Amoxicilina + Ácido clavulánico 875/125 mg") == "Amoxicilina + Ácido clavulánico"
    assert explicar.sin_dosis("Acetaminofén (paracetamol) 500 mg") == "Acetaminofén (paracetamol)"
    assert explicar.sin_dosis("Radiografía de tórax (PA)") == "Radiografía de tórax (PA)"
    assert explicar.sin_dosis("Hidratación oral abundante con suero o agua") == "Hidratación oral abundante con suero o agua"
