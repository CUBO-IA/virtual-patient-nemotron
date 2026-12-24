"""Preparación de la demo local (scripts/preparar_local.py): qué se omite, qué se rehace y qué detiene el arranque."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import descargar_guias  # noqa: E402
import preparar_local as pl  # noqa: E402


@pytest.fixture
def guias(tmp_path, monkeypatch):
    carpeta = tmp_path / "guias"
    carpeta.mkdir()
    monkeypatch.setattr(pl.config, "GUIAS_DIR", carpeta)
    monkeypatch.setattr(pl, "INDICE", tmp_path / "indice.json")
    (carpeta / "dengue.md").write_text("texto", encoding="utf-8")
    return carpeta


def test_solo_reindexa_si_cambian_las_guias_o_el_indice(guias, monkeypatch):
    monkeypatch.setattr(pl, "_trozos_indexados", lambda: 7)
    assert not pl.indexado()
    pl.INDICE.write_text(json.dumps({"guias": pl._guias_en_disco(), "trozos": 7}), encoding="utf-8")
    assert pl.indexado()
    (guias / "erc.md").write_text("otra", encoding="utf-8")
    assert not pl.indexado()
    (guias / "erc.md").unlink()
    monkeypatch.setattr(pl, "_trozos_indexados", lambda: 0)  # se borró la base de Chroma
    assert not pl.indexado()


def test_una_ingesta_fallida_se_repite_y_devuelve_los_embeddings_a_la_cpu(guias, monkeypatch):
    monkeypatch.setattr(pl, "_trozos_indexados", lambda: 3)
    monkeypatch.setattr(pl.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(pl.config, "EMBED_EN_CPU", True)
    monkeypatch.setattr(pl.ingest_guias, "main", lambda: 1)
    assert not pl.indexar("ollama") and not pl.INDICE.exists() and pl.config.EMBED_EN_CPU
    monkeypatch.setattr(pl.ingest_guias, "main", lambda: 0)
    assert pl.indexar("ollama") and pl.indexado()


def test_sin_modelo_se_detiene_y_sin_citas_sigue(monkeypatch, capsys):
    monkeypatch.setattr(pl, "ollama", lambda: "ollama")
    monkeypatch.setattr(pl, "modelo", lambda exe, nombre: False)
    assert pl.main() == 1
    monkeypatch.setattr(pl, "modelo", lambda exe, nombre: nombre == pl.config.LLM_MODEL)
    monkeypatch.setattr(pl, "reordenador", lambda: False)
    monkeypatch.setattr(pl.descargar_guias, "main", lambda: 1)
    assert pl.main() == 0
    assert capsys.readouterr().out.count("[AVISO]") == 3


def test_no_descarga_una_guia_que_ya_esta(guias, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(descargar_guias, "FUENTE_DIR", tmp_path)
    monkeypatch.setattr(descargar_guias, "LIBRO_PDF", descargar_guias.ROOT / "no-existe.pdf")
    pedidas = []
    monkeypatch.setattr(descargar_guias, "bajar", lambda url, destino, sha: pedidas.append(destino.name) or True)
    monkeypatch.setattr(descargar_guias, "_a_mano", lambda url, destino, casos: print(*casos))
    assert descargar_guias.main() == 1
    assert pedidas == ["depresion.pdf"]
    assert capsys.readouterr().out.split() == ["erc", "hipertension", "neumonia", "dm2"]
