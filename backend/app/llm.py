"""Cliente del modelo de lenguaje. Dos proveedores, elegidos con LLM_PROVIDER:

- «ollama» (por defecto): Ollama local, `/api/chat`.
- «openai»: cualquier API con el formato de OpenAI (`/chat/completions`): Gemini (su endpoint de compatibilidad),
  vLLM, llama.cpp, LM Studio, Azure OpenAI… La URL y la clave las pone quien instala la app.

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

PROVEEDORES = ("ollama", "openai")
_REINTENTABLES = {429, 500, 502, 503, 504}
_HEALTH_TTL = 60.0  # segundos que se recuerda el estado de una API (consultarlo en cada carga gasta cuota)
_health_cache: dict = {"hasta": 0.0, "valor": None, "clave": None}


class LLMError(Exception):
    pass


def _es_openai() -> bool:
    return config.LLM_PROVIDER == "openai"


def _verificar_configuracion() -> None:
    """Lanza LLMError con un mensaje claro si la configuración del proveedor no sirve."""
    if config.LLM_PROVIDER not in PROVEEDORES:
        raise LLMError(f"LLM_PROVIDER debe ser «ollama» u «openai» (no «{config.LLM_PROVIDER}»).")
    if _es_openai():
        if not config.LLM_BASE_URL:
            raise LLMError("Falta LLM_BASE_URL en el .env (p. ej. la URL de la API compatible con OpenAI).")
        if not config.LLM_API_KEY:
            raise LLMError("Falta LLM_API_KEY en el .env.")


# --------------------------------------------------------------------------- Ollama

def _payload(messages: list[dict], stream: bool, temperature: float, num_predict: int) -> dict:
    return {
        "model": config.LLM_MODEL,
        "messages": messages,
        "stream": stream,
        "keep_alive": "30m",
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


def _payload_openai(messages: list[dict], stream: bool, temperature: float, num_predict: int) -> dict:
    cuerpo = {
        "model": config.LLM_MODEL,
        "messages": _normalizar_mensajes(messages),
        "stream": stream,
        "temperature": temperature,
        config.LLM_MAX_TOKENS_PARAM: num_predict,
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
    detalle = _detalle_error(cuerpo)
    if status in (401, 403):
        return LLMError(f"La API rechazó la clave ({status}). Revisa LLM_API_KEY y los permisos de la cuenta. {detalle}".strip())
    if status == 404:
        return LLMError(f"La API no encontró el modelo o la ruta ({status}). Revisa LLM_MODEL y LLM_BASE_URL. {detalle}".strip())
    if status == 429:
        return LLMError("La API alcanzó el límite de uso o la cuota (429). Espera un momento o revisa la cuenta del proveedor.")
    return LLMError(f"La API respondió {status}. {detalle}".strip())


def _error_conexion_api(e: Exception) -> LLMError:
    return LLMError(f"No se pudo conectar con la API del modelo ({type(e).__name__}). Revisa la conexión a internet y LLM_BASE_URL.")


async def _espera(intento: int, respuesta: httpx.Response | None = None) -> None:
    pausa = 1.5 * (intento + 1)
    if respuesta is not None:
        try:
            pausa = min(max(float(respuesta.headers.get("retry-after", pausa)), 0.5), 10.0)
        except ValueError:
            pass
    await asyncio.sleep(pausa)


async def _stream_openai(messages: list[dict], temperature: float, num_predict: int) -> AsyncIterator[str]:
    url = f"{config.LLM_BASE_URL}/chat/completions"
    cuerpo = _payload_openai(messages, True, temperature, num_predict)
    timeout = httpx.Timeout(config.LLM_TIMEOUT, connect=10.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for intento in range(config.LLM_REINTENTOS + 1):
                async with client.stream("POST", url, json=cuerpo, headers=_cabeceras()) as r:
                    if r.status_code in _REINTENTABLES and intento < config.LLM_REINTENTOS:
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


async def _chat_once_openai(messages: list[dict], temperature: float, num_predict: int) -> str:
    url = f"{config.LLM_BASE_URL}/chat/completions"
    cuerpo = _payload_openai(messages, False, temperature, num_predict)
    timeout = httpx.Timeout(config.LLM_TIMEOUT, connect=10.0)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            for intento in range(config.LLM_REINTENTOS + 1):
                r = await client.post(url, json=cuerpo, headers=_cabeceras())
                if r.status_code in _REINTENTABLES and intento < config.LLM_REINTENTOS:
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
    base = {"proveedor": "openai", "modelo": config.LLM_MODEL}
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


# --------------------------------------------------------------------------- interfaz pública

async def stream_chat(messages: list[dict], temperature: float = 0.7, num_predict: int = 180) -> AsyncIterator[str]:
    _verificar_configuracion()
    if _es_openai():
        async for pieza in _stream_openai(messages, temperature, num_predict):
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
                "modelo_disponible": False, "error": f"LLM_PROVIDER debe ser «ollama» u «openai» (no «{config.LLM_PROVIDER}»)."}
    if _es_openai():
        return await _health_openai()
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
