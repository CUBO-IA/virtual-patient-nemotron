"""Prueba A/B de la vista de consulta (backend/app/experimento.py y scripts/comparar_vistas.py). Sin modelo."""
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app import config, sessions
from app.main import app
from scripts import comparar_vistas

client = TestClient(app)
QUIEN = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def activa(monkeypatch):
    monkeypatch.setattr(config, "AB_VISTA", True)


def _crear(vista="escritorio", quien=QUIEN, **extra):
    return client.post("/api/sessions", json={"nivel": 1, "experimento": {"vista": vista, "participante": quien}, **extra})


def _terminar(sid):
    with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
        m.return_value = "Buen trabajo."
        return client.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": "Dengue"})


def _filas():
    ruta = config.AB_VISTA_ARCHIVO
    return [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()] if ruta.exists() else []


def test_apagada_no_guarda_nada_aunque_el_cliente_la_pida():
    sid = _crear().json()["session_id"]
    assert client.get("/api/health").json()["ab_vista"] is False
    assert client.post(f"/api/sessions/{sid}/experimento", json={"zona": True}).status_code == 409
    assert _terminar(sid).status_code == 200
    assert _filas() == []


def test_registra_inicio_resultado_y_opinion_una_sola_vez(activa):
    sid = _crear().json()["session_id"]
    url = f"/api/sessions/{sid}/experimento"
    assert client.post(url, json={"opinion": 5}).status_code == 409  # todavía no termina
    for datos in ({"zona": True}, {"zona": True}, {"cambio": True}):
        assert client.post(url, json=datos).status_code == 200
    sessions._store.clear()  # un reinicio del servidor no pierde los contadores
    res = _terminar(sid).json()
    _terminar(sid)
    assert client.post(url, json={"opinion": 4}).status_code == 200
    inicio, fin, opinion = _filas()
    assert (inicio["evento"], fin["evento"], opinion["evento"]) == ("inicio", "fin", "opinion")
    assert fin["vista"] == "escritorio" and fin["zonas"] == 2 and fin["cambios"] == 1
    assert fin["puntaje"] == res["puntaje"] and 0 <= fin["cobertura"] <= 1 and opinion["opinion"] == 4


def test_no_guarda_datos_personales_ni_texto(activa):
    r = _crear().json()
    _terminar(r["session_id"])
    crudo = config.AB_VISTA_ARCHIVO.read_text(encoding="utf-8")
    assert r["paciente"]["nombre"] not in crudo and "diagnostico_estudiante" not in crudo
    assert set(_filas()[1]) == {
        "t", "evento", "sesion", "participante", "vista", "caso", "nivel", "puntaje", "diagnostico_correcto", "cobertura",
        "preguntas", "pistas", "signos", "duracion_seg", "cambios", "zonas",
    }


def test_urgencias_queda_fuera(activa, monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)
    assert _crear(nivel=None, modo="urgencias").status_code == 200
    assert _filas() == []


@pytest.mark.parametrize("malo", [{"vista": "otra", "participante": QUIEN}, {"vista": "clasica", "participante": "Mario <x>"}])
def test_rechaza_datos_invalidos(activa, malo):
    assert client.post("/api/sessions", json={"nivel": 1, "experimento": malo}).status_code == 422


def test_un_fallo_al_escribir_no_rompe_la_consulta(activa, monkeypatch, tmp_path):
    (tmp_path / "ocupado").write_text("x")
    monkeypatch.setattr(config, "AB_VISTA_ARCHIVO", tmp_path / "ocupado" / "ab.jsonl")
    r = _crear()
    assert r.status_code == 200 and _terminar(r.json()["session_id"]).status_code == 200


# ---------------------------------------------------------------- resumen

def test_el_resumen_compara_a_cada_persona_consigo_misma(tmp_path):
    ruta = tmp_path / "ab.jsonl"
    filas = []
    for i in range(6):
        for vista, puntaje in (("clasica", 50), ("escritorio", 60)):
            base = {"sesion": f"{i}{vista}", "participante": f"p{i}", "vista": vista}
            filas += [{**base, "evento": "inicio"}, {**base, "evento": "fin", "puntaje": puntaje + i, "cambios": 0, "zonas": 1}]
    filas.append({"sesion": "sola", "participante": "p9", "vista": "clasica", "evento": "inicio"})
    ruta.write_text("\n".join(json.dumps(f) for f in filas) + "\n{dañada", encoding="utf-8")
    datos = comparar_vistas.leer(ruta)
    assert len(datos) == 13
    d = comparar_vistas.por_participante(datos, "puntaje", 1)
    assert all(d["escritorio"][p] - d["clasica"][p] == 10 for p in d["clasica"])
    texto = comparar_vistas.resumir(datos)
    assert "clasica: 7 consultas, 6 terminadas" in texto and "+10.0" in texto and "Aviso: 6 personas" in texto


def test_valor_p():
    assert comparar_vistas.valor_p([10] * 6) == pytest.approx(2 / 64)
    assert comparar_vistas.valor_p([5, -5]) == 1
    assert comparar_vistas.valor_p([3]) is None
    assert comparar_vistas.valor_p([1.0] * 20) < 0.001 < 0.3 < comparar_vistas.valor_p([1.0, -1.0] * 10)
