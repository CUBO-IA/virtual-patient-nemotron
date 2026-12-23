"""Elección del proveedor según las claves, y Claude con su SDK (servidor simulado, sin red)."""
import asyncio
import json
import re

import pytest

from app import config, llm

MENSAJES = [{"role": "system", "content": "Eres un paciente."}, {"role": "user", "content": "Hola"}]


@pytest.mark.parametrize("env,esperado", [
    ({}, "ollama"),
    ({"LLM_PROVIDER": "auto", "GEMINI_API_KEY": ""}, "ollama"),
    ({"OPENROUTER_API_KEY": "k"}, "openrouter"),
    ({"ANTHROPIC_API_KEY": "k", "GEMINI_API_KEY": "g"}, "gemini"),
    ({"LLM_PROVIDER": "ollama", "GEMINI_API_KEY": "g"}, "ollama"),
    ({"LLM_PROVIDER": "openai"}, "openai"),
])
def test_proveedor_segun_las_claves(env, esperado):
    assert config.resolver_llm(env)["proveedor"] == esperado


def test_el_modelo_local_del_env_no_se_envia_a_una_api():
    r = config.resolver_llm({"GEMINI_API_KEY": "g", "LLM_MODEL": "qwen2.5:7b"})
    assert r["modelo"].startswith("gemini") and r["clave"] == "g" and r["margen"] > 0
    assert config.resolver_llm({"LLM_MODEL": "qwen2.5:3b"})["modelo"] == "qwen2.5:3b"


def test_iniciar_bat_no_fija_variables_que_tapan_el_env():
    """El backend hereda el entorno de iniciar.bat y lo heredado gana al .env: fijar LLM_PROVIDER ahí anulaba las claves."""
    bat = (config.ROOT / "iniciar.bat").read_text(encoding="utf-8")
    fijadas = {v.upper() for v in re.findall(r'\bset\s+"?(\w+)=', bat, re.IGNORECASE)}
    assert not {v for v in fijadas if v == "LLM_PROVIDER" or v.endswith(("_API_KEY", "_MODEL")) and v != "LLM_MODEL"}


@pytest.fixture
def claude(monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    monkeypatch.setattr(config, "LLM_PROVIDER", "anthropic")
    monkeypatch.setattr(config, "LLM_API_KEY", "clave-secreta")
    monkeypatch.setattr(config, "LLM_MODEL", "claude-opus-5-6")
    monkeypatch.setattr(config, "LLM_MARGEN_TOKENS", 1000)
    http = anthropic.DefaultAsyncHttpxClient.__mro__
    httpx = __import__(next(c.__module__ for c in http if c.__name__ == "AsyncClient").split(".")[0])
    peticiones = []

    def instalar(estado, cuerpo, tipo="application/json"):
        def manejar(req):
            peticiones.append(json.loads(req.content))
            return httpx.Response(estado, content=cuerpo, headers={"content-type": tipo})

        monkeypatch.setattr(llm, "_cliente_anthropic", lambda: anthropic.AsyncAnthropic(
            api_key="clave-secreta", max_retries=0, http_client=httpx.AsyncClient(transport=httpx.MockTransport(manejar))))
        return peticiones

    return instalar


def _mensaje(texto, fin="end_turn"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": fin, "stop_sequence": None,
            "content": [{"type": "text", "text": texto}] if texto else [], "usage": {"input_tokens": 1, "output_tokens": 1}}


def test_claude_responde_sin_temperatura_y_con_margen_para_pensar(claude):
    pedidos = claude(200, json.dumps(_mensaje(" Buenas. ")))
    assert asyncio.run(llm.chat_once(MENSAJES, temperature=0.3, num_predict=60)) == "Buenas."
    cuerpo = pedidos[0]
    assert "temperature" not in cuerpo and cuerpo["max_tokens"] == 1060
    assert cuerpo["system"] == "Eres un paciente." and [m["role"] for m in cuerpo["messages"]] == ["user"]


def test_claude_en_streaming(claude):
    inicio = {**_mensaje(""), "stop_reason": None}
    eventos = [
        {"type": "message_start", "message": inicio},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Me duele "}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "aquí."}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 4}},
        {"type": "message_stop"},
    ]
    claude(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in eventos), "text/event-stream")

    async def todo():
        return [t async for t in llm.stream_chat(MENSAJES)]

    assert "".join(asyncio.run(todo())) == "Me duele aquí."


def test_claude_errores_y_rechazos_sin_mostrar_la_clave(claude):
    claude(401, json.dumps({"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}))
    with pytest.raises(llm.LLMError, match="ANTHROPIC_API_KEY") as e:
        asyncio.run(llm.chat_once(MENSAJES))
    assert "clave-secreta" not in str(e.value)
    claude(200, json.dumps(_mensaje("", "refusal")))
    with pytest.raises(llm.LLMError, match="rechazó"):
        asyncio.run(llm.chat_once(MENSAJES))
