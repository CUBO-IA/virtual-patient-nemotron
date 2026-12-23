"""Selección de voz del paciente. No llama al servicio de Microsoft."""

import asyncio
import json
from pathlib import Path

import pytest

from app.tts_service import VOCES_POR_GRUPO, limpiar_texto_para_tts, resolver_voz, sintetizar_bytes, voz_y_perfil_persona

RAIZ = Path(__file__).resolve().parents[2]


def test_voz_por_sexo_y_edad():
    casos = [
        ({"sexo": "F", "edad": 22}, "F", "joven"),
        ({"sexo": "m", "edad": 45}, "M", "adulto"),
        ({"sexo": "F", "edad": "68"}, "F", "adulto_mayor"),
        ({"sexo": "M", "edad": 60}, "M", "adulto_mayor"),
        ({"sexo": "F", "edad": None}, "F", "adulto"),
        ({}, "M", "adulto"),
    ]
    for persona, sexo, grupo in casos:
        voz, perfil = voz_y_perfil_persona(persona)
        assert perfil == grupo and voz in VOCES_POR_GRUPO[(sexo, grupo)]


def test_ninguna_voz_se_repite_entre_grupos_y_todas_se_reconocen():
    voces = [v for grupo in VOCES_POR_GRUPO.values() for v in grupo]
    assert len(voces) == len(set(voces))
    assert all(resolver_voz(v) == v for v in voces)  # si no, sonaría Rodrigo


def test_cada_paciente_conserva_su_voz_y_se_usan_todas():
    # Valor fijo: si cambia, los pacientes cambiarían de voz entre versiones o arranques.
    assert voz_y_perfil_persona({"id": "p_001", "sexo": "F", "edad": 67}) == ("es-CO-SalomeNeural", "adulto_mayor")
    personas = json.loads((RAIZ / "data" / "personas.json").read_text(encoding="utf-8"))
    usadas = {voz_y_perfil_persona(p)[0] for p in personas}
    assert usadas == {v for grupo in VOCES_POR_GRUPO.values() for v in grupo}


def test_resolver_voz_ignora_mayusculas():
    assert resolver_voz("es-sv-lorenaneural") == "es-SV-LorenaNeural"
    assert resolver_voz("LORENA") == "es-SV-LorenaNeural"
    assert resolver_voz("desconocida") == "es-SV-RodrigoNeural"


def test_texto_vacio_no_llama_al_servicio():
    with pytest.raises(ValueError):
        asyncio.run(sintetizar_bytes("   ", "es-SV-LorenaNeural", "adulto"))


def test_limpiar_texto_para_tts():
    assert limpiar_texto_para_tts("*suspira* Hola doctor") == "Hola doctor"
    assert limpiar_texto_para_tts("[tose] Me duele mucho *se toca el pecho*") == "Me duele mucho"
    assert limpiar_texto_para_tts("**Fuerte dolor** en *la cabeza*") == "Fuerte dolor en la cabeza"


# ---------------------------------------------------------------- streaming y caché (sin llamar a Microsoft)

from fastapi.testclient import TestClient

from app import tts_service
from app.main import app

_client = TestClient(app)


@pytest.fixture
def voz_falsa(monkeypatch):
    """Sustituye a Edge TTS por trozos conocidos y cuenta las síntesis."""
    tts_service._cache.clear()
    estado = {"llamadas": 0, "fallos_iniciales": 0, "cortar_en": None}

    async def falsa(texto, voz, perfil):
        estado["llamadas"] += 1
        if estado["fallos_iniciales"] > 0:
            estado["fallos_iniciales"] -= 1
            raise ConnectionError("sin servicio")
        for i, trozo in enumerate((b"AAA", b"BBB", b"CCC")):
            if estado["cortar_en"] == i:
                raise ConnectionError("se cayó")
            yield trozo

    async def sin_espera(_s):
        return None

    monkeypatch.setattr(tts_service, "_stream_una_vez", falsa)
    monkeypatch.setattr(tts_service.asyncio, "sleep", sin_espera)
    yield estado
    tts_service._cache.clear()


def _sesion():
    return _client.post("/api/sessions", json={"nivel": 1}).json()["session_id"]


def test_la_voz_se_reenvia_por_trozos_y_la_segunda_vez_sale_de_la_cache(voz_falsa):
    sid = _sesion()
    r = _client.get(f"/api/sessions/{sid}/tts", params={"texto": "Hola doctor"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"AAABBBCCC"
    assert voz_falsa["llamadas"] == 1
    r2 = _client.get(f"/api/sessions/{sid}/tts", params={"texto": "Hola doctor"})
    assert r2.content == b"AAABBBCCC" and voz_falsa["llamadas"] == 1  # sin volver a sintetizar
    assert r2.headers["content-length"] == "9"  # la caché responde completo
    # otro texto sí se sintetiza
    _client.get(f"/api/sessions/{sid}/tts", params={"texto": "Otra cosa"})
    assert voz_falsa["llamadas"] == 2


def test_un_fallo_antes_del_primer_trozo_se_reintenta(voz_falsa):
    voz_falsa["fallos_iniciales"] = 2
    r = _client.get(f"/api/sessions/{_sesion()}/tts", params={"texto": "Hola"})
    assert r.status_code == 200 and r.content == b"AAABBBCCC" and voz_falsa["llamadas"] == 3


def test_si_el_servicio_no_responde_da_503_y_no_se_guarda_nada(voz_falsa):
    voz_falsa["fallos_iniciales"] = 99
    r = _client.get(f"/api/sessions/{_sesion()}/tts", params={"texto": "Hola"})
    assert r.status_code == 503 and "No se pudo generar la voz" in r.json()["detail"]
    assert len(tts_service._cache) == 0


def test_un_corte_a_mitad_no_se_reintenta_ni_se_guarda(voz_falsa):
    """Si ya salió audio, repetir la síntesis duplicaría el inicio: se corta y no se recuerda un audio incompleto."""
    voz_falsa["cortar_en"] = 2
    sid = _sesion()

    async def consumir():
        return [t async for t in tts_service.stream_audio("Hola", "lorena", "adulto")]

    with pytest.raises(RuntimeError, match="se cortó"):
        asyncio.run(consumir())
    assert voz_falsa["llamadas"] == 1 and len(tts_service._cache) == 0


def test_la_cache_distingue_voz_y_perfil_y_tiene_limite(voz_falsa, monkeypatch):
    async def todo(voz, perfil, texto="Hola"):
        return b"".join([t async for t in tts_service.stream_audio(texto, voz, perfil)])

    asyncio.run(todo("lorena", "adulto"))
    asyncio.run(todo("rodrigo", "adulto"))
    asyncio.run(todo("lorena", "joven"))
    assert voz_falsa["llamadas"] == 3 and len(tts_service._cache) == 3
    assert tts_service.desde_cache("Hola", "es-SV-LorenaNeural", "adulto") == b"AAABBBCCC"
    monkeypatch.setattr(tts_service, "_CACHE_MAX", 2)
    asyncio.run(todo("lorena", "adulto", "Otro texto"))
    assert len(tts_service._cache) == 2
    assert tts_service.desde_cache("Hola", "rodrigo", "adulto") is None  # el más antiguo se descartó


def test_texto_vacio_o_enorme_se_rechaza_sin_sintetizar(voz_falsa):
    sid = _sesion()
    assert _client.get(f"/api/sessions/{sid}/tts", params={"texto": "   "}).status_code == 422
    assert _client.get(f"/api/sessions/{sid}/tts", params={"texto": "a" * 4001}).status_code == 422
    assert voz_falsa["llamadas"] == 0
