"""Búsqueda en las guías clínicas (Chroma): por significado (embeddings) y por palabras (BM25), fusionadas.

Quién decide si lo encontrado sirve es `crag.py`; este módulo solo busca. Si no hay embeddings, busca solo por palabras.
"""

import asyncio
import logging
import math
import time
from urllib.parse import urlparse
import httpx

from . import config, lexico

logger = logging.getLogger(__name__)

# Índice nuevo (trozos por sección y vectores normalizados): no se mezcla con la colección «guias» anterior.
COLECCION = "guias_v2"
_TTL_GUIA = 300.0  # segundos que se recuerdan los trozos de una guía
_guias: dict[str, tuple[float, list[dict], lexico.Indice]] = {}


async def health() -> bool:
    """Verifica si Chroma está disponible."""
    if not config.RAG_ENABLED:
        return False
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            # Chroma 1.x eliminó la API v1 (responde 410); la v2 es la vigente.
            resp = await client.get(f"{config.CHROMA_URL}/api/v2/heartbeat")
            return resp.status_code == 200
    except Exception:
        return False


def _normalizar(vec: list[float]) -> list[float]:
    norma = math.sqrt(sum(x * x for x in vec))
    return [x / norma for x in vec] if norma else vec


async def embed_query(text: str) -> list[float] | None:
    """Vector normalizado del texto (Ollama, u OpenRouter con EMBED_PROVIDER=openrouter). None si no se pudo."""
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if config.EMBED_PROVIDER == "openrouter":
                resp = await client.post(
                    f"{config.OPENROUTER_BASE_URL}/embeddings",
                    json={"model": config.EMBED_MODEL_API, "input": text},
                    headers={"Authorization": f"Bearer {config.OPENROUTER_API_KEY}"},
                )
                vec = resp.json()["data"][0]["embedding"] if resp.status_code == 200 else None
            else:
                cuerpo: dict = {"model": config.EMBED_MODEL, "prompt": text, "keep_alive": config.OLLAMA_KEEP_ALIVE}
                if config.EMBED_EN_CPU:
                    cuerpo["options"] = {"num_gpu": 0}  # evita expulsar al modelo de lenguaje de la GPU
                resp = await client.post(f"{config.OLLAMA_URL}/api/embeddings", json=cuerpo)
                vec = resp.json().get("embedding") if resp.status_code == 200 else None
            return _normalizar(vec) if vec else None
    except Exception as e:
        logger.warning(f"Error al generar embedding para RAG: {type(e).__name__}")
    return None


def cliente_chroma():
    import chromadb

    u = urlparse(config.CHROMA_URL)
    return chromadb.HttpClient(host=u.hostname or "localhost", port=u.port or 8001)


def _leer_guia(guia_ref: str) -> tuple[list[dict], lexico.Indice]:
    """Todos los trozos de una guía y su índice de palabras (se recuerdan unos minutos)."""
    guardada = _guias.get(guia_ref)
    if guardada and time.monotonic() < guardada[0]:
        return guardada[1], guardada[2]
    datos = cliente_chroma().get_collection(name=COLECCION).get(
        where={"enfermedad": guia_ref}, include=["documents", "metadatas"])
    trozos = [
        {"id": i, "fuente": m.get("fuente", "Guía clínica"), "pagina": m.get("pagina"), "seccion": m.get("seccion", ""), "fragmento": d.strip()}
        for i, d, m in zip(datos["ids"], datos["documents"], datos["metadatas"]) if d and d.strip()
    ]
    indice = lexico.Indice([f"{t['seccion']} {t['fragmento']}" for t in trozos])
    if trozos:
        _guias[guia_ref] = (time.monotonic() + _TTL_GUIA, trozos, indice)
    return trozos, indice


def _por_significado(guia_ref: str, vec: list[float], k: int) -> list[str]:
    r = cliente_chroma().get_collection(name=COLECCION).query(
        query_embeddings=[vec], n_results=k, where={"enfermedad": guia_ref}, include=["distances"])
    return r["ids"][0]


async def consultar(guia_ref: str | None, query: str, top_k: int = 6) -> list[dict]:
    """Los `top_k` trozos mejor situados: [{fuente, pagina, seccion, fragmento}]. [] si el RAG está apagado o falla."""
    if not config.RAG_ENABLED or not guia_ref:
        return []
    try:
        trozos, indice = await asyncio.to_thread(_leer_guia, guia_ref)
        if not trozos:
            return []
        listas = [indice.buscar(query)]
        vec = await embed_query(query)
        if vec:
            try:
                pos = {t["id"]: i for i, t in enumerate(trozos)}
                ids = await asyncio.to_thread(_por_significado, guia_ref, vec, 20)
                listas.append([pos[i] for i in ids if i in pos])
            except Exception as e:  # p. ej. el índice se hizo con otro modelo de embeddings
                logger.warning(f"Búsqueda por significado no disponible: {type(e).__name__}")
        return [{k: v for k, v in trozos[i].items() if k != "id"} for i in lexico.fusionar(*listas)[:top_k]]
    except Exception as e:
        logger.warning(f"Error en consulta RAG a Chroma: {e}")
        return []
