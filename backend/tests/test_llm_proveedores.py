"""Proveedor «openai» (API compatible con OpenAI: Gemini, vLLM…) de backend/app/llm.py, con un servidor simulado.

No necesitan Ollama ni red: `httpx.AsyncClient` se sustituye por uno con `MockTransport`.
"""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, llm
from app.main import app

CLAVE = "clave-secreta-de-prueba-123"
BASE = "https://api.ejemplo.test/v1beta/openai"


@pytest.fixture
def api(monkeypatch):
    """Configura el proveedor «openai» y devuelve una función para instalar el servidor simulado."""
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "LLM_BASE_URL", BASE)
    monkeypatch.setattr(config, "LLM_API_KEY", CLAVE)
    monkeypatch.setattr(config, "LLM_MODEL", "gemini-prueba")
    monkeypatch.setattr(config, "LLM_EXTRA_BODY", {})
    monkeypatch.setattr(config, "LLM_REINTENTOS", 2)
    llm._health_cache.update(valor=None, clave=None, hasta=0.0)

    async def sin_espera(*_a, **_k):
        return None

    monkeypatch.setattr(llm.asyncio, "sleep", sin_espera)
    real = httpx.AsyncClient

    def instalar(handler):
        llamadas = []

        def manejador(request: httpx.Request) -> httpx.Response:
            llamadas.append(request)
            return handler(request)

        def fabrica(*a, **kw):
            kw["transport"] = httpx.MockTransport(manejador)
            return real(*a, **kw)

        monkeypatch.setattr(llm.httpx, "AsyncClient", fabrica)
        return llamadas

    return instalar


def _sse(*trozos, final=True) -> bytes:
    lineas = [f"data: {json.dumps({'choices': [{'delta': {'content': t}}]})}\n\n" for t in trozos]
    if final:
        lineas.append("data: [DONE]\n\n")
    return "".join(lineas).encode("utf-8")


def _juntar(gen) -> str:
    async def todo():
        return "".join([t async for t in gen])

    return asyncio.run(todo())


MENSAJES = [
    {"role": "system", "content": "Eres un paciente."},
    {"role": "assistant", "content": "suelto al inicio"},
    {"role": "user", "content": "Hola"},
    {"role": "assistant", "content": "Buenas"},
    {"role": "system", "content": "Responde con el dato del hogar."},
    {"role": "user", "content": "¿Con quién vive?"},
]


# ---------------------------------------------------------------- forma de los mensajes y del cuerpo

def test_normalizar_mensajes_une_system_mueve_el_del_medio_y_quita_assistant_suelto():
    r = llm._normalizar_mensajes(MENSAJES)
    assert [m["role"] for m in r] == ["system", "user", "assistant", "user"]
    assert r[0]["content"] == "Eres un paciente."
    assert r[-1]["content"].startswith("(Instrucción para esta respuesta: Responde con el dato del hogar.)")
    assert r[-1]["content"].endswith("¿Con quién vive?")
    assert not any("suelto al inicio" in m["content"] for m in r)


def test_el_cuerpo_lleva_modelo_limites_y_campos_extra_pero_no_la_clave(monkeypatch, api):
    monkeypatch.setattr(config, "LLM_EXTRA_BODY", {"reasoning_effort": "none"})
    monkeypatch.setattr(config, "LLM_MAX_TOKENS_PARAM", "max_completion_tokens")
    cuerpo = llm._payload_openai(MENSAJES, True, 0.7, 180)
    assert cuerpo["model"] == "gemini-prueba" and cuerpo["stream"] is True and cuerpo["temperature"] == 0.7
    assert cuerpo["max_completion_tokens"] == 180 and "max_tokens" not in cuerpo
    assert cuerpo["reasoning_effort"] == "none"
    assert CLAVE not in json.dumps(cuerpo)


# ---------------------------------------------------------------- streaming y respuesta completa

def test_stream_chat_lee_el_sse_y_envia_la_clave_en_la_cabecera(api):
    llamadas = api(lambda r: httpx.Response(200, content=_sse("Hola, ", "tengo ", "dolor."), headers={"content-type": "text/event-stream"}))
    assert _juntar(llm.stream_chat(MENSAJES)) == "Hola, tengo dolor."
    peticion = llamadas[0]
    assert str(peticion.url) == f"{BASE}/chat/completions"
    assert peticion.headers["authorization"] == f"Bearer {CLAVE}"
    cuerpo = json.loads(peticion.content)
    assert cuerpo["stream"] is True and cuerpo["messages"][0]["role"] == "system"


def test_stream_chat_ignora_lineas_raras_y_se_corta_en_done(api):
    contenido = b": comentario\n\ndata: {no es json}\n\n" + _sse("uno") + b"data: " + json.dumps({"choices": [{"delta": {"content": "NO"}}]}).encode() + b"\n\n"
    api(lambda r: httpx.Response(200, content=contenido))
    assert _juntar(llm.stream_chat(MENSAJES)) == "uno"


def test_chat_once_devuelve_el_texto_y_tolera_contenido_nulo(api):
    api(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "  Muy bien.  "}, "finish_reason": "stop"}]}))
    assert asyncio.run(llm.chat_once(MENSAJES)) == "Muy bien."
    api(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": None}, "finish_reason": "length"}]}))
    assert asyncio.run(llm.chat_once(MENSAJES)) == ""


def test_respuesta_con_formato_inesperado_es_un_error_claro(api):
    api(lambda r: httpx.Response(200, json={"algo": "distinto"}))
    with pytest.raises(llm.LLMError, match="formato inesperado"):
        asyncio.run(llm.chat_once(MENSAJES))


# ---------------------------------------------------------------- errores y reintentos

@pytest.mark.parametrize("estado,texto", [(401, "LLM_API_KEY"), (403, "LLM_API_KEY"), (404, "LLM_MODEL"), (400, "400")])
def test_errores_http_tienen_mensaje_claro_y_nunca_incluyen_la_clave(api, estado, texto):
    api(lambda r: httpx.Response(estado, json={"error": {"message": "algo falló"}}))
    for operacion in (lambda: asyncio.run(llm.chat_once(MENSAJES)), lambda: _juntar(llm.stream_chat(MENSAJES))):
        with pytest.raises(llm.LLMError) as e:
            operacion()
        assert texto in str(e.value) and CLAVE not in str(e.value)


def test_429_se_reintenta_y_luego_funciona(api):
    estados = iter([429, 503, 200])

    def manejador(r):
        e = next(estados)
        return httpx.Response(200, content=_sse("ok")) if e == 200 else httpx.Response(e, json={"error": {"message": "ocupado"}})

    llamadas = api(manejador)
    assert _juntar(llm.stream_chat(MENSAJES)) == "ok"
    assert len(llamadas) == 3


def test_429_persistente_da_un_error_de_cuota_tras_los_reintentos(api):
    llamadas = api(lambda r: httpx.Response(429, json={"error": {"message": "quota"}}))
    with pytest.raises(llm.LLMError, match="límite de uso"):
        asyncio.run(llm.chat_once(MENSAJES))
    assert len(llamadas) == 3  # 1 + 2 reintentos


def test_sin_conexion_es_un_error_claro(api):
    def caido(r):
        raise httpx.ConnectError("sin red")

    api(caido)
    with pytest.raises(llm.LLMError, match="No se pudo conectar con la API"):
        asyncio.run(llm.chat_once(MENSAJES))


def test_configuracion_incompleta_o_invalida(monkeypatch, api):
    monkeypatch.setattr(config, "LLM_API_KEY", "")
    with pytest.raises(llm.LLMError, match="LLM_API_KEY"):
        asyncio.run(llm.chat_once(MENSAJES))
    monkeypatch.setattr(config, "LLM_API_KEY", CLAVE)
    monkeypatch.setattr(config, "LLM_BASE_URL", "")
    with pytest.raises(llm.LLMError, match="LLM_BASE_URL"):
        _juntar(llm.stream_chat(MENSAJES))
    monkeypatch.setattr(config, "LLM_PROVIDER", "otro")
    with pytest.raises(llm.LLMError, match="LLM_PROVIDER"):
        asyncio.run(llm.chat_once(MENSAJES))
    assert asyncio.run(llm.health())["llm"] is False


# ---------------------------------------------------------------- health y calentamiento

def test_health_comprueba_el_modelo_y_recuerda_el_resultado(api):
    llamadas = api(lambda r: httpx.Response(200, json={"data": [{"id": "models/gemini-prueba"}, {"id": "models/otro"}]}))
    h = asyncio.run(llm.health())
    assert h["proveedor"] == "openai" and h["llm"] and h["ollama"] and h["modelo_disponible"] and h["modelo"] == "gemini-prueba"
    assert CLAVE not in json.dumps(h)
    asyncio.run(llm.health())
    assert len(llamadas) == 1  # el segundo se sirvió de la memoria: no gasta cuota


def test_health_modelo_ausente_clave_mala_y_api_sin_lista_de_modelos(api, monkeypatch):
    api(lambda r: httpx.Response(200, json={"data": [{"id": "otro"}]}))
    assert asyncio.run(llm.health())["modelo_disponible"] is False

    llm._health_cache.update(valor=None)
    api(lambda r: httpx.Response(401, json={"error": {"message": "API key not valid"}}))
    h = asyncio.run(llm.health())
    assert h["llm"] is False and "LLM_API_KEY" in h["error"] and CLAVE not in json.dumps(h)

    llm._health_cache.update(valor=None)
    api(lambda r: httpx.Response(404))
    h = asyncio.run(llm.health())
    assert h["llm"] is True and h["modelo_disponible"] is True  # no se puede comprobar: se asume que existe

    llm._health_cache.update(valor=None)
    api(lambda r: (_ for _ in ()).throw(httpx.ConnectError("sin red")))
    assert asyncio.run(llm.health())["llm"] is False


def test_calentar_no_hace_nada_con_una_api(api):
    llamadas = api(lambda r: httpx.Response(500))
    assert asyncio.run(llm.calentar()) is True
    assert llamadas == []  # una API no se calienta: cada petición cuesta


def test_api_health_del_servidor_con_proveedor_openai(api):
    api(lambda r: httpx.Response(200, json={"data": [{"id": "models/gemini-prueba"}]}))
    j = TestClient(app).get("/api/health").json()
    assert j["proveedor"] == "openai" and j["ollama"] is True and j["modelo_disponible"] is True
    assert CLAVE not in json.dumps(j)


# ---------------------------------------------------------------- de punta a punta por /chat

def test_el_chat_funciona_de_punta_a_punta_con_una_api(api):
    llamadas = api(lambda r: httpx.Response(200, content=_sse("Vengo por ", "una tos.")))
    cliente = TestClient(app)
    sid = cliente.post("/api/sessions", json={"nivel": 1}).json()["session_id"]
    r = cliente.post(f"/api/sessions/{sid}/chat", json={"message": "¿Cuánto pesa?"})
    assert r.status_code == 200 and "una tos." in r.text and '"done"' in r.text
    cuerpo = json.loads(llamadas[0].content)
    roles = [m["role"] for m in cuerpo["messages"]]
    assert roles[0] == "system" and roles.count("system") == 1  # un solo system, aunque el prompt traiga uno por turno
    assert "libras" in json.dumps(cuerpo["messages"], ensure_ascii=False)  # la instrucción del turno llegó
    assert CLAVE not in r.text


def test_un_error_de_la_api_llega_al_estudiante_como_evento_de_error(api):
    api(lambda r: httpx.Response(401, json={"error": {"message": "key"}}))
    cliente = TestClient(app)
    sid = cliente.post("/api/sessions", json={"nivel": 1}).json()["session_id"]
    r = cliente.post(f"/api/sessions/{sid}/chat", json={"message": "Hola"})
    assert "event: error" in r.text and "LLM_API_KEY" in r.text and CLAVE not in r.text


# ---------------------------------------------------------------- configuración

def test_json_env_invalido_se_ignora(monkeypatch, capsys):
    monkeypatch.setenv("LLM_EXTRA_BODY_PRUEBA", "{no es json")
    assert config._json_env("LLM_EXTRA_BODY_PRUEBA") == {}
    monkeypatch.setenv("LLM_EXTRA_BODY_PRUEBA", "[1, 2]")
    assert config._json_env("LLM_EXTRA_BODY_PRUEBA") == {}
    monkeypatch.setenv("LLM_EXTRA_BODY_PRUEBA", '{"reasoning_effort": "none"}')
    assert config._json_env("LLM_EXTRA_BODY_PRUEBA") == {"reasoning_effort": "none"}
