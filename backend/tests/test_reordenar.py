"""Citas elegidas por el reordenador en el modo local. No necesita el modelo descargado."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app import config, crag, reordenar


def _trozo(texto, pagina):
    return {"fuente": "dengue.pdf", "pagina": pagina, "seccion": "Manejo", "fragmento": texto}


TROZOS = [_trozo("El zancudo se reproduce en agua estancada.", 3), _trozo("Uso de AINE en el dolor.", 7),
          _trozo("Evite los AINE en el dengue.", 12), _trozo("Los AINE aumentan el sangrado.", 15), _trozo("Tabla de AINE.", 20)]


@pytest.fixture(autouse=True)
def _reordenador_listo(monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(config, "REORDENADOR_ENABLED", True)
    monkeypatch.setattr(reordenar, "_roto", False)
    monkeypatch.setattr(reordenar, "disponible", lambda: True)


def _recuperar(puntajes, notas=()):
    with patch("app.rag.consultar", new_callable=AsyncMock, return_value=TROZOS), \
            patch("app.reordenar.puntuar", return_value=puntajes) as puntuar, \
            patch("app.llm.chat_once", new_callable=AsyncMock, side_effect=list(notas)) as modelo:
        r = asyncio.run(crag.recuperar("dengue", "Dengue", "ibuprofeno", "Ibuprofeno"))
    return r, puntuar, modelo


def test_cita_los_dos_mejores_sin_llamar_al_modelo():
    r, puntuar, modelo = _recuperar([-1.0, 3.0, 2.0, 0.5])
    assert r["estado"] == "correcto" and [f["pagina"] for f in r["fragmentos"]] == [12, 15]
    assert modelo.await_count == 0
    consulta, textos = puntuar.call_args.args
    assert "Ibuprofeno" in consulta and "AINE" in consulta
    assert len(textos) == 4 and not any("zancudo" in t for t in textos)  # lo que no nombra la decisión no se puntúa


def test_sin_relacion_no_cita_nada():
    r, _, modelo = _recuperar([-9.0] * 4)
    assert r == {"estado": "incorrecto", "fragmentos": []} and modelo.await_count == 0


def test_si_el_reordenador_falla_califica_el_modelo():
    r, _, modelo = _recuperar(None, ['{"1": 0, "2": 2, "3": 0, "4": 0}'])
    assert [f["pagina"] for f in r["fragmentos"]] == [12] and modelo.await_count == 1


@pytest.mark.parametrize("cambio", [("LLM_PROVIDER", "gemini"), ("REORDENADOR_ENABLED", False)])
def test_con_api_o_apagado_sigue_el_juez(monkeypatch, cambio):
    monkeypatch.setattr(config, *cambio)
    _, puntuar, modelo = _recuperar([1.0] * 4, ['{"1": 2}'])
    assert puntuar.call_count == 0 and modelo.await_count == 1


def test_con_crag_apagado_no_se_usa(monkeypatch):
    monkeypatch.setattr(config, "CRAG_ENABLED", False)
    r, puntuar, modelo = _recuperar([1.0] * 4)
    assert puntuar.call_count == 0 and modelo.await_count == 0 and len(r["fragmentos"]) == 3


def test_un_modelo_danado_no_rompe_la_consulta_ni_se_reintenta(monkeypatch, tmp_path):
    monkeypatch.undo()
    monkeypatch.setattr(config, "REORDENADOR_DIR", tmp_path)
    monkeypatch.setattr(reordenar, "_modelo", None)
    monkeypatch.setattr(reordenar, "_roto", False)
    monkeypatch.setattr(reordenar, "find_spec", lambda _: True)
    assert not reordenar.disponible()
    for archivo in reordenar.ARCHIVOS:
        (tmp_path / archivo).write_text("no es un modelo")
    assert reordenar.disponible()
    assert reordenar.puntuar("consulta", ["texto"]) is None
    assert not reordenar.disponible()
