"""Cliente del modelo de lenguaje. Proveedores, elegidos con LLM_PROVIDER (ver config.resolver_llm):

- «ollama»: Ollama local, `/api/chat`.
- «gemini», «openrouter» y «openai» (cualquier otra URL): APIs con el formato de OpenAI (`/chat/completions`).
- «anthropic»: Claude, con su SDK oficial.

El resto de la app solo usa `stream_chat`, `chat_once`, `health`, `calentar` y `LLMError`. La clave nunca se
devuelve ni se escribe en los mensajes de error.
"""
import asyncio
import json
import logging
import time
from typing import AsyncIterator

import httpx

from . import config

log = logging.getLogger(__name__)

_FORMATO_OPENAI = ("openai", "gemini", "openrouter")
PROVEEDORES = ("ollama", "anthropic", *_FORMATO_OPENAI)
_REINTENTABLES = {429, 500, 502, 503, 504}
_HEALTH_TTL = 60.0  # segundos que se recuerda el estado de una API (consultarlo en cada carga gasta cuota)
_ESPERA_CON_RESPALDO = {"stream": 15.0, "completa": 40.0}  # segundos sin respuesta antes de pasar al otro modelo
_PAUSA_PRINCIPAL = 300.0  # tras un fallo, segundos en que se pregunta primero al respaldo
_principal_en_pausa: dict = {"modelo": None, "hasta": 0.0}
_health_cache: dict = {"hasta": 0.0, "valor": None, "clave": None}


class LLMError(Exception):
    pasajero = False  # True si otro modelo de la misma API podría contestar (saturación, cuota o demora)


def _es_openai() -> bool:
    return config.LLM_PROVIDER in _FORMATO_OPENAI


def _es_anthropic() -> bool:
    return config.LLM_PROVIDER == "anthropic"


def _variable_clave() -> str:
    return "LLM_API_KEY" if config.LLM_PROVIDER == "openai" else f"{config.LLM_PROVIDER.upper()}_API_KEY"


def _error_proveedor() -> str:
    return f"LLM_PROVIDER debe ser auto, {', '.join(PROVEEDORES)} (no «{config.LLM_PROVIDER}»)."


def _verificar_configuracion() -> None:
    """Lanza LLMError con un mensaje claro si la configuración del proveedor no sirve."""
    if config.LLM_PROVIDER not in PROVEEDORES:
        raise LLMError(_error_proveedor())
    if _es_openai() and not config.LLM_BASE_URL:
        raise LLMError("Falta LLM_BASE_URL en el .env (p. ej. la URL de la API compatible con OpenAI).")
    if config.LLM_PROVIDER != "ollama" and not config.LLM_API_KEY:
        raise LLMError(f"Falta {_variable_clave()} en el .env.")


# --------------------------------------------------------------------------- Ollama

def _payload(messages: list[dict], stream: bool, temperature: float, num_predict: int) -> dict:
    return {
        "model": config.LLM_MODEL,
        "messages": messages,
        "stream": stream,
        "keep_alive": config.OLLAMA_KEEP_ALIVE,
        "options": {"temperature": temperature, "num_predict": num_predict, "num_ctx": config.NUM_CTX},
    }


def _conn_error(e: Exception) -> LLMError:
    return LLMError(f"No se pudo conectar con Ollama en {config.OLLAMA_URL}. ¿Está corriendo? ({type(e).__name__})")


# --------------------------------------------------------------------------- API compatible con OpenAI

def _normalizar_mensajes(messages: list[dict]) -> list[dict]:
    """Deja los mensajes en una forma que aceptan casi todas las APIs (Gemini incluido).

    - Los mensajes `system` del principio se unen en uno solo.
    - Un `system` a mitad de la conversación (la instrucción junto a la última pregunta) pasa a encabezar el
      siguiente mensaje del usuario: algunas APIs solo admiten `system` al inicio.
    - Se descartan los mensajes del asistente anteriores al primero del usuario (el recorte del historial puede
      dejar uno suelto al principio).
    """
    sistema, cuerpo, pendiente = [], [], []
    for m in messages:
        rol, texto = m.get("role"), m.get("content", "")
        if rol == "system":
            (pendiente if cuerpo else sistema).append(texto)
            continue
        if rol == "user" and pendiente:
            texto = "(Instrucción para esta respuesta: " + " ".join(pendiente) + ")\n\n" + texto
            pendiente = []
        cuerpo.append({"role": rol, "content": texto})
    while cuerpo and cuerpo[0]["role"] != "user":
        cuerpo.pop(0)
    salida = [{"role": "system", "content": "\n\n".join(sistema)}] if sistema else []
    return salida + cuerpo


def _payload_openai(messages: list[dict], stream: bool, temperature: float, num_predict: int, modelo: str | None = None) -> dict:
    cuerpo = {
        "model": modelo or config.LLM_MODEL,
        "messages": _normalizar_mensajes(messages),
        "stream": stream,
        "temperature": temperature,
        config.LLM_MAX_TOKENS_PARAM: num_predict + config.LLM_MARGEN_TOKENS,
    }
    cuerpo.update(config.LLM_EXTRA_BODY)  # el operador puede ajustar o añadir campos (p. ej. reasoning_effort)
    return cuerpo


def _cabeceras() -> dict:
    return {"Authorization": f"Bearer {config.LLM_API_KEY}", "Content-Type": "application/json"}


def _detalle_error(texto: str) -> str:
    """Mensaje del proveedor, sin ecos largos ni datos de la petición."""
    try:
        j = json.loads(texto)
        if isinstance(j, list) and j:
            j = j[0]
        err = j.get("error", j) if isinstance(j, dict) else {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except ValueError:
        msg = texto
    return " ".join(str(msg or "").split())[:200]


def _error_http(status: int, cuerpo: str) -> LLMError:
    error = _mensaje_http(status, cuerpo)
    error.pasajero = status in _REINTENTABLES
    return error


def _mensaje_http(status: int, cuerpo: str) -> LLMError:
    detalle = _detalle_error(cuerpo)
    if status in (401, 403):
        return LLMError(f"La API rechazó la clave ({status}). Revisa {_variable_clave()} y los permisos de la cuenta. {detalle}".strip())
    if status == 404:
        return LLMError(f"La API no encontró el modelo o la ruta ({status}). Revisa LLM_MODEL y LLM_BASE_URL. {detalle}".strip())
    if status == 429:
        return LLMError("La API alcanzó el límite de uso o la cuota (429). Espera un momento o revisa la cuenta del proveedor.")
    return LLMError(f"La API respondió {status}. {detalle}".strip())


def _error_conexion_api(e: Exception) -> LLMError:
    if isinstance(e, httpx.ReadTimeout):
        error = LLMError("La API del modelo tardó demasiado en responder. Espera un momento e inténtalo de nuevo.")
        error.pasajero = True
        return error
    return LLMError(f"No se pudo conectar con la API del modelo ({type(e).__name__}). Revisa la conexión a internet y LLM_BASE_URL.")


def _modelos_a_probar() -> list[str]:
    """El modelo principal y su respaldo; si el principal falló hace poco, al revés, para no esperar en cada mensaje."""
    principal, respaldo = config.LLM_MODEL, config.LLM_RESPALDO
    if config.LLM_PROVIDER != "gemini" or not respaldo or respaldo == principal:
        return [principal]
    en_pausa = _principal_en_pausa["modelo"] == principal and time.monotonic() < _principal_en_pausa["hasta"]
    return [respaldo, principal] if en_pausa else [principal, respaldo]


def _anotar_fallo(modelo: str, error: LLMError) -> None:
    log.warning("El modelo %s no respondió (%s); se prueba con el otro.", modelo, error)
    if modelo == config.LLM_MODEL:
        _principal_en_pausa.update(modelo=modelo, hasta=time.monotonic() + _PAUSA_PRINCIPAL)


async def _espera(intento: int, respuesta: httpx.Response | None = None) -> None:
    pausa = 1.5 * (intento + 1)
    if respuesta is not None:
        try:
            pausa = min(max(float(respuesta.headers.get("retry-after", pausa)), 0.5), 10.0)
        except ValueError:
            pass
    await asyncio.sleep(pausa)


async def _stream_openai(messages: list[dict], temperature: float, num_predict: int) -> AsyncIterator[str]:
    modelos = _modelos_a_probar()
    for i, modelo in enumerate(modelos):
        queda_otro = i < len(modelos) - 1
        empezo = False
        try:
            async for pieza in _stream_modelo(modelo, queda_otro, messages, temperature, num_predict):
                empezo = True
                yield pieza
            return
        except LLMError as e:
            # Con texto ya en pantalla no se cambia de modelo: repetiría o contradiría lo dicho.
            if empezo or not queda_otro or not e.pasajero:
                raise
            _anotar_fallo(modelo, e)


async def _stream_modelo(modelo: str, queda_otro: bool, messages: list[dict], temperature: float, num_predict: int) -> AsyncIterator[str]:
    url = f"{config.LLM_BASE_URL}/chat/completions"
    cuerpo = _payload_openai(messages, True, temperature, num_predict, modelo)
    timeout, reintentos = _limites("stream", queda_otro)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for intento in range(reintentos + 1):
                async with client.stream("POST", url, json=cuerpo, headers=_cabeceras()) as r:
                    if r.status_code in _REINTENTABLES and intento < reintentos:
                        await r.aread()
                        await _espera(intento, r)
                        continue
                    if r.status_code != 200:
                        raise _error_http(r.status_code, (await r.aread()).decode(errors="ignore"))
                    async for linea in r.aiter_lines():
                        if not linea.startswith("data:"):
                            continue
                        dato = linea[5:].strip()
                        if dato == "[DONE]":
                            return
                        try:
                            obj = json.loads(dato)
                        except ValueError:
                            continue
                        if isinstance(obj, dict) and obj.get("error"):
                            raise LLMError(f"La API devolvió un error: {_detalle_error(json.dumps(obj))}")
                        for opcion in (obj.get("choices") or []) if isinstance(obj, dict) else []:
                            pieza = (opcion.get("delta") or {}).get("content")
                            if pieza:
                                yield pieza
                    return
    except httpx.HTTPError as e:
        raise _error_conexion_api(e) from e


def _limites(tipo: str, queda_otro: bool) -> tuple[httpx.Timeout, int]:
    """Con otro modelo disponible se espera poco y no se reintenta: es más rápido pasar al otro."""
    if queda_otro:
        return httpx.Timeout(min(_ESPERA_CON_RESPALDO[tipo], config.LLM_TIMEOUT), connect=10.0), 0
    return httpx.Timeout(config.LLM_TIMEOUT, connect=10.0), config.LLM_REINTENTOS


async def _chat_once_openai(messages: list[dict], temperature: float, num_predict: int) -> str:
    modelos = _modelos_a_probar()
    for modelo in modelos[:-1]:
        try:
            return await _chat_once_modelo(modelo, True, messages, temperature, num_predict)
        except LLMError as e:
            if not e.pasajero:
                raise
            _anotar_fallo(modelo, e)
    return await _chat_once_modelo(modelos[-1], False, messages, temperature, num_predict)


async def _chat_once_modelo(modelo: str, queda_otro: bool, messages: list[dict], temperature: float, num_predict: int) -> str:
    url = f"{config.LLM_BASE_URL}/chat/completions"
    cuerpo = _payload_openai(messages, False, temperature, num_predict, modelo)
    timeout, reintentos = _limites("completa", queda_otro)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for intento in range(reintentos + 1):
                r = await client.post(url, json=cuerpo, headers=_cabeceras())
                if r.status_code in _REINTENTABLES and intento < reintentos:
                    await _espera(intento, r)
                    continue
                break
    except httpx.HTTPError as e:
        raise _error_conexion_api(e) from e
    if r.status_code != 200:
        raise _error_http(r.status_code, r.text)
    try:
        opcion = r.json()["choices"][0]
        texto = (opcion.get("message") or {}).get("content") or ""
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise LLMError("La API devolvió una respuesta con un formato inesperado.") from e
    if not texto.strip() and opcion.get("finish_reason") == "length":
        log.warning("La API cortó la respuesta por longitud sin texto (¿un modelo que «piensa»? prueba LLM_EXTRA_BODY).")
    return texto.strip()


async def _health_openai() -> dict:
    """Estado de la API: consulta `/models` (no gasta tokens) y lo recuerda 60 s para cuidar la cuota."""
    base = {"proveedor": config.LLM_PROVIDER, "modelo": config.LLM_MODEL}
    try:
        _verificar_configuracion()
    except LLMError as e:
        return {**base, "llm": False, "ollama": False, "modelo_disponible": False, "error": str(e)}
    clave = (config.LLM_BASE_URL, config.LLM_MODEL, bool(config.LLM_API_KEY))
    if _health_cache["valor"] is not None and _health_cache["clave"] == clave and time.monotonic() < _health_cache["hasta"]:
        return _health_cache["valor"]
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{config.LLM_BASE_URL}/models", headers=_cabeceras())
    except httpx.HTTPError as e:
        return {**base, "llm": False, "ollama": False, "modelo_disponible": False, "error": str(_error_conexion_api(e))}
    if r.status_code in (401, 403):
        valor = {**base, "llm": False, "ollama": False, "modelo_disponible": False, "error": str(_error_http(r.status_code, r.text))}
    elif r.status_code == 200:
        try:
            ids = {str(m.get("id", "")).removeprefix("models/") for m in r.json().get("data", [])}
        except (ValueError, AttributeError):
            ids = set()
        # Si la lista viene vacía o con otro formato, no se puede comprobar: se asume que el modelo existe.
        valor = {**base, "llm": True, "ollama": True, "modelo_disponible": (not ids) or config.LLM_MODEL.removeprefix("models/") in ids}
    else:
        valor = {**base, "llm": True, "ollama": True, "modelo_disponible": True}  # la API no lista modelos: no se puede comprobar
    _health_cache.update(valor=valor, clave=clave, hasta=time.monotonic() + _HEALTH_TTL)
    return valor


# --------------------------------------------------------------------------- Anthropic (Claude)

def _cliente_anthropic():
    import anthropic  # import local: solo hace falta con este proveedor

    return anthropic.AsyncAnthropic(api_key=config.LLM_API_KEY, timeout=config.LLM_TIMEOUT, max_retries=config.LLM_REINTENTOS)


def _payload_anthropic(messages: list[dict], num_predict: int) -> dict:
    """Sin `temperature`: los modelos actuales de Claude la rechazan (400)."""
    mensajes = _normalizar_mensajes(messages)
    cuerpo = {
        "model": config.LLM_MODEL,
        "max_tokens": num_predict + config.LLM_MARGEN_TOKENS,
        "messages": [m for m in mensajes if m["role"] != "system"],
        "output_config": {"effort": "low"},  # chat y clasificación: respuestas cortas y rápidas
        # Si un filtro de seguridad rechaza la petición, la API la repite sola con otro modelo de Claude.
        "betas": ["server-side-fallback-2026-07-01"],
        "fallbacks": "default",
    }
    sistema = "\n\n".join(m["content"] for m in mensajes if m["role"] == "system")
    if sistema:
        cuerpo["system"] = sistema
    return cuerpo


def _error_anthropic(e: Exception) -> LLMError:
    import anthropic

    if isinstance(e, anthropic.APIStatusError):
        return _error_http(e.status_code, json.dumps(e.body) if isinstance(e.body, dict) else "")
    return LLMError(f"No se pudo conectar con la API de Anthropic ({type(e).__name__}). Revisa la conexión a internet.")


def _revisar_rechazo(mensaje) -> None:
    if mensaje.stop_reason == "refusal":
        raise LLMError("El modelo rechazó responder a esta petición. Reformula la pregunta.")


async def _stream_anthropic(messages: list[dict], num_predict: int) -> AsyncIterator[str]:
    import anthropic

    try:
        async with _cliente_anthropic() as cliente:
            async with cliente.beta.messages.stream(**_payload_anthropic(messages, num_predict)) as stream:
                async for pieza in stream.text_stream:
                    yield pieza
                _revisar_rechazo(await stream.get_final_message())
    except anthropic.APIError as e:
        raise _error_anthropic(e) from e


async def _chat_once_anthropic(messages: list[dict], num_predict: int) -> str:
    import anthropic

    try:
        async with _cliente_anthropic() as cliente:
            r = await cliente.beta.messages.create(**_payload_anthropic(messages, num_predict))
    except anthropic.APIError as e:
        raise _error_anthropic(e) from e
    _revisar_rechazo(r)
    return "".join(b.text for b in r.content if b.type == "text").strip()


async def _health_anthropic() -> dict:
    """Consulta el modelo configurado (no gasta tokens) y recuerda el resultado 60 s."""
    import anthropic

    base = {"proveedor": "anthropic", "modelo": config.LLM_MODEL}
    malo = {**base, "llm": False, "ollama": False, "modelo_disponible": False}
    try:
        _verificar_configuracion()
    except LLMError as e:
        return {**malo, "error": str(e)}
    clave = ("anthropic", config.LLM_MODEL, True)
    if _health_cache["valor"] is not None and _health_cache["clave"] == clave and time.monotonic() < _health_cache["hasta"]:
        return _health_cache["valor"]
    try:
        async with _cliente_anthropic().with_options(timeout=5.0, max_retries=0) as cliente:
            await cliente.models.retrieve(config.LLM_MODEL)
        valor = {**base, "llm": True, "ollama": True, "modelo_disponible": True}
    except anthropic.NotFoundError:
        valor = {**base, "llm": True, "ollama": True, "modelo_disponible": False}
    except anthropic.APIStatusError as e:
        valor = {**malo, "error": str(_error_anthropic(e))}
    except anthropic.APIError as e:
        return {**malo, "error": str(_error_anthropic(e))}
    _health_cache.update(valor=valor, clave=clave, hasta=time.monotonic() + _HEALTH_TTL)
    return valor


# --------------------------------------------------------------------------- interfaz pública

async def stream_chat(messages: list[dict], temperature: float = 0.7, num_predict: int = 180) -> AsyncIterator[str]:
    _verificar_configuracion()
    if _es_openai():
        async for pieza in _stream_openai(messages, temperature, num_predict):
            yield pieza
        return
    if _es_anthropic():
        async for pieza in _stream_anthropic(messages, num_predict):
            yield pieza
        return
    timeout = httpx.Timeout(120.0, connect=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream("POST", f"{config.OLLAMA_URL}/api/chat", json=_payload(messages, True, temperature, num_predict)) as r:
                if r.status_code != 200:
                    body = (await r.aread()).decode(errors="ignore")[:300]
                    raise LLMError(f"Ollama respondió {r.status_code}: {body}")
                async for line in r.aiter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise LLMError(f"Ollama: {data['error']}")
                    piece = data.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if data.get("done"):
                        break
    except httpx.HTTPError as e:
        raise _conn_error(e) from e


async def chat_once(messages: list[dict], temperature: float = 0.0, num_predict: int = 300) -> str:
    _verificar_configuracion()
    if _es_openai():
        return await _chat_once_openai(messages, temperature, num_predict)
    if _es_anthropic():
        return await _chat_once_anthropic(messages, num_predict)
    timeout = httpx.Timeout(120.0, connect=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(f"{config.OLLAMA_URL}/api/chat", json=_payload(messages, False, temperature, num_predict))
    except httpx.HTTPError as e:
        raise _conn_error(e) from e
    if r.status_code != 200:
        raise LLMError(f"Ollama respondió {r.status_code}: {r.text[:300]}")
    return r.json().get("message", {}).get("content", "").strip()


async def health() -> dict:
    """Estado del modelo de lenguaje. `ollama` se conserva como alias de `llm` (la interfaz antigua lo lee)."""
    if config.LLM_PROVIDER not in PROVEEDORES:
        return {"proveedor": config.LLM_PROVIDER, "modelo": config.LLM_MODEL, "llm": False, "ollama": False,
                "modelo_disponible": False, "error": _error_proveedor()}
    if _es_openai():
        return await _health_openai()
    if _es_anthropic():
        return await _health_anthropic()
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            r = await client.get(f"{config.OLLAMA_URL}/api/tags")
        names = [m.get("name", "") for m in r.json().get("models", [])]
        base = config.LLM_MODEL if ":" in config.LLM_MODEL else f"{config.LLM_MODEL}:latest"
        return {"proveedor": "ollama", "llm": True, "ollama": True, "modelo": config.LLM_MODEL, "modelo_disponible": base in names}
    except Exception:
        return {"proveedor": "ollama", "llm": False, "ollama": False, "modelo": config.LLM_MODEL, "modelo_disponible": False}


async def calentar() -> bool:
    """Carga el modelo en memoria con una petición mínima (solo Ollama; una API no necesita calentarse y cada
    petición cuesta). Nunca lanza: si Ollama no está, no pasa nada."""
    if config.LLM_PROVIDER != "ollama":
        return True
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=3.0)) as client:
            r = await client.post(f"{config.OLLAMA_URL}/api/chat", json=_payload([{"role": "user", "content": "hola"}], False, 0.0, 1))
        return r.status_code == 200
    except httpx.HTTPError:
        return False
