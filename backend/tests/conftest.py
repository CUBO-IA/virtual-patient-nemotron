"""Aislamiento de las pruebas: no deben depender del .env de quien las corre.

`app.config` lee el `.env` de la raíz. Si alguien activa SEGUIMIENTO_DEMO=true para una demostración,
las pruebas que asumen «módulos apagados por defecto» fallarían. Aquí se fija el valor por defecto;
las pruebas que necesitan el modo demostración lo activan con su propia fixture.
"""
import pytest

from app import config, crag, rag


@pytest.fixture(autouse=True)
def _config_aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", False)
    monkeypatch.setattr(config, "RAG_ENABLED", False)
    monkeypatch.setattr(config, "CRAG_ENABLED", True)
    monkeypatch.setattr(config, "REORDENADOR_DIR", tmp_path / "reordenador")  # vacío: califica el juez
    monkeypatch.setattr(config, "EMBED_PROVIDER", "ollama")
    monkeypatch.setattr(config, "LLM_PROVIDER", "ollama")
    monkeypatch.setattr(config, "LLM_MARGEN_TOKENS", 0)
    crag._cache.clear()
    rag._guias.clear()
    monkeypatch.setattr(config, "AUTH_MODE", "off")
    monkeypatch.setattr(config, "ADMIN_EMAIL", "")
    monkeypatch.setattr(config, "AB_VISTA", False)


@pytest.fixture(autouse=True)
def _sesiones_en_carpeta_temporal(monkeypatch, tmp_path):
    """Las sesiones se guardan en disco; en las pruebas, en una carpeta temporal y no en `.sesiones/`."""
    from app import sessions

    monkeypatch.setattr(sessions, "DIR", tmp_path / "sesiones")


@pytest.fixture(autouse=True)
def _base_de_datos_temporal(monkeypatch, tmp_path):
    """Cuentas y resultados van a una base SQLite temporal, nunca a `.datos/`; y se vacían los límites de intentos."""
    from app import auth

    monkeypatch.setattr(config, "DB_PATH", tmp_path / "datos" / "app.db")
    monkeypatch.setattr(config, "AB_VISTA_ARCHIVO", tmp_path / "datos" / "ab_vista.jsonl")
    auth._fallos.clear()
