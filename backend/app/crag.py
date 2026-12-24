"""Corrección de la recuperación (CRAG, arXiv 2401.15884) sobre las guías clínicas.

1. Busca trozos de la guía del caso con el nombre de la decisión y sus sinónimos. Solo pasan los que la nombran: un
   modelo pequeño tiende a aceptar trozos que solo comparten el tema.
2. El modelo califica cada trozo: 2 = habla de la decisión, 1 = relacionado, 0 = no sirve. Se usan los que no son 0.
3. Si no queda ninguno, el modelo propone otros términos y se repite la búsqueda una vez («corregido»).
4. Si tampoco aparece respaldo («incorrecto»), no se cita nada.

Con Ollama y el reordenador descargado (`reordenar.py`), los pasos 2 y 3 se reemplazan por el puntaje del reordenador: el 7B
rechazaba páginas correctas y tardaba mucho más. El filtro del paso 1 se mantiene: es lo que evita citar sin respaldo, porque
el puntaje no es comparable entre guías.

Con Gemini y el reordenador, el modelo califica los mejor puntuados aunque no nombren la decisión (paso 1) y solo se citan los
que reciben un 2, sin reformular. Aceptar aquí un 1 citaría en más de la mitad de los casos sin respaldo.

A diferencia del CRAG original, nunca busca en la web: es contenido médico y solo se citan las guías cargadas.
"""
import asyncio
import json
import logging
import re
from functools import lru_cache

from . import config, lexico, llm, prompts, rag, reordenar

log = logging.getLogger(__name__)

CANDIDATOS = 5
MAX_CITAS = 3
MAX_CITAS_REORDENADOR = 2  # con 3 hay más aciertos, pero también más citas que no hablan de la decisión
PUNTAJE_MINIMO = -6.0  # solo descarta lo que no tiene ninguna relación
_REVISADOS = 30
_CON_REORDENADOR = ("ollama", "gemini")  # las otras APIs no se han medido con él
_PALABRAS_JUEZ = 90  # por trozo: 5 trozos y las instrucciones caben en NUM_CTX=2048
_MAX_CACHE = 500
_cache: dict[tuple, dict] = {}
_BIBLIOGRAFIA = re.compile(r"lecturas recomendadas|referencias|bibliograf|available from|doi\.org|https?://|cochrane database|\bet al\b", re.I)


@lru_cache(maxsize=1)
def _sinonimos() -> dict[str, list[str]]:
    try:
        return json.loads((config.DATA_DIR / "sinonimos_medicos.json").read_text(encoding="utf-8"))["terminos"]
    except (OSError, ValueError, KeyError):
        log.warning("No se pudo leer data/sinonimos_medicos.json; se busca sin sinónimos.")
        return {}


def terminos(item_id: str) -> list[str]:
    return _sinonimos().get(item_id, [])


def es_bibliografia(texto: str) -> bool:
    return bool(_BIBLIOGRAFIA.search(texto))


def _ventana(texto: str, claves: list[str], palabras: int) -> str:
    """Parte del trozo alrededor de la primera palabra clave."""
    partes = texto.split()
    if len(partes) <= palabras:
        return texto
    raices = {r for c in claves for r in lexico.raices(c)}
    pos = next((i for i, p in enumerate(partes) if raices.intersection(lexico.raices(p))), 0)
    ini = min(max(0, pos - palabras // 3), len(partes) - palabras)
    return " ".join(partes[ini: ini + palabras])


def _nombra(texto: str, claves: list[str]) -> bool:
    """¿El trozo contiene completa alguna de las expresiones (todas sus palabras)?"""
    raices = set(lexico.raices(texto))
    return any((r := set(lexico.raices(c))) and r <= raices for c in claves)


def leer_notas(respuesta: str, cuantos: int) -> list[int] | None:
    """Notas del juez, una por trozo. Acepta {"1": 2, …} o líneas «1: 2». None si no se entienden."""
    notas = {int(n): int(v) for n, v in re.findall(r'"?\b(\d{1,2})"?\s*[:=]\s*"?([012])\b', respuesta or "")}
    if not any(1 <= n <= cuantos for n in notas):
        return None
    return [notas.get(i, 0) for i in range(1, cuantos + 1)]


async def _notas(titulo: str, diagnostico: str, claves: list[str], trozos: list[dict]) -> list[int] | None:
    """Notas que da el modelo; None si no contestó o no se entiende."""
    textos = [_ventana(t["fragmento"], claves, _PALABRAS_JUEZ) for t in trozos]
    try:
        return leer_notas(await llm.chat_once([
            {"role": "system", "content": prompts.SYSTEM_JUEZ},
            {"role": "user", "content": prompts.user_juez(diagnostico, titulo, claves, textos)},
        ], temperature=0.0, num_predict=60), len(trozos))
    except llm.LLMError:
        return None


async def _calificar(titulo: str, diagnostico: str, claves: list[str], trozos: list[dict]) -> list[int]:
    if not trozos or not config.CRAG_ENABLED:
        return [1] * len(trozos)
    # sin juez se confía en que el trozo nombra la decisión
    return await _notas(titulo, diagnostico, claves, trozos) or [1] * len(trozos)


async def _reformular(titulo: str, diagnostico: str) -> list[str]:
    try:
        r = await llm.chat_once([
            {"role": "system", "content": prompts.SYSTEM_REFORMULAR},
            {"role": "user", "content": f"Diagnóstico: {diagnostico}\nDecisión: {titulo}"},
        ], temperature=0.0, num_predict=60)
    except llm.LLMError:
        return []
    enfermedad = set(lexico.raices(diagnostico))
    nuevos = [p.split(":")[-1].strip(" .\"'«»-•*") for p in re.split(r"[,;\n]", r)]
    # un término que solo repite la enfermedad encontraría cualquier página de la guía
    return [t for t in nuevos if 2 <= len(t) <= 60 and set(lexico.raices(t)) - enfermedad and not enfermedad & set(lexico.raices(t))][:5]


def _la_nombra(trozo: dict, claves: list[str]) -> bool:
    return _nombra(f"{trozo['seccion']} {trozo['fragmento']}", claves)


async def _buscar(guia_ref: str, claves: list[str], maximo: int = CANDIDATOS, exigir_nombre: bool = True) -> list[dict] | None:
    """Trozos de la guía que nombran alguna de las claves; None si la guía no está disponible."""
    trozos = await rag.consultar(guia_ref, " ".join(claves), top_k=_REVISADOS)
    if not trozos:
        return None
    trozos = [{"seccion": "", **t} for t in trozos if not es_bibliografia(t["fragmento"])]
    return [t for t in trozos if not exigir_nombre or _la_nombra(t, claves)][:maximo]


def _usa_reordenador() -> bool:
    return config.CRAG_ENABLED and config.REORDENADOR_ENABLED and config.LLM_PROVIDER in _CON_REORDENADOR and reordenar.disponible()


async def _elegir_con_reordenador(titulo: str, diagnostico: str, claves: list[str], trozos: list[dict]) -> list[int] | None:
    """Posiciones de los trozos que se citan; None si el reordenador no se pudo usar."""
    sinonimos = f" ({', '.join(claves[1:])})" if claves[1:] else ""
    textos = [f"{t['seccion']}. {t['fragmento']}" if t["seccion"] else t["fragmento"] for t in trozos]
    puntajes = await asyncio.to_thread(reordenar.puntuar, f"{titulo}{sinonimos} en {diagnostico}", textos)
    if puntajes is None:
        return None
    orden = sorted(range(len(trozos)), key=lambda i: -puntajes[i])
    if config.LLM_PROVIDER != "ollama" and trozos:
        mejores = orden[:CANDIDATOS]
        notas = await _notas(titulo, diagnostico, claves, [trozos[i] for i in mejores])
        if notas is not None:
            return [i for i, n in zip(mejores, notas) if n == 2][:MAX_CITAS]
    # modo local, o la API no contestó: basta el puntaje, pero solo entre los que nombran la decisión
    return [i for i in orden if puntajes[i] > PUNTAJE_MINIMO and _la_nombra(trozos[i], claves)][:MAX_CITAS_REORDENADOR]


async def _elegir_con_juez(guia_ref: str, titulo: str, diagnostico: str, claves: list[str],
                           trozos: list[dict]) -> tuple[str, list[dict], list[str], list[int]]:
    """El modelo de lenguaje califica los trozos y, si ninguno sirve, reformula y busca una vez más."""
    notas = await _calificar(titulo, diagnostico, claves, trozos)
    estado = "correcto"
    if not any(notas) and config.CRAG_ENABLED:
        nuevas = await _reformular(titulo, diagnostico)
        claves = [titulo, *nuevas]
        trozos = (await _buscar(guia_ref, claves) if nuevas else None) or []
        notas = await _calificar(titulo, diagnostico, claves, trozos)
        estado = "corregido"
    orden = sorted((i for i, n in enumerate(notas) if n), key=lambda i: -notas[i])[:MAX_CITAS]
    return estado, trozos, claves, orden


async def recuperar(guia_ref: str | None, diagnostico: str, item_id: str, titulo: str) -> dict:
    """{"estado": "correcto" | "corregido" | "incorrecto", "fragmentos": [{fuente, pagina, seccion, fragmento}]}."""
    vacio = {"estado": "incorrecto", "fragmentos": []}
    if not config.RAG_ENABLED or not guia_ref:
        return vacio
    llave = (guia_ref, item_id, titulo, config.LLM_PROVIDER, config.LLM_MODEL, config.CRAG_ENABLED, _usa_reordenador())
    if llave in _cache:
        return _cache[llave]

    claves = [titulo, *terminos(item_id)]
    con_reordenador = _usa_reordenador()
    if con_reordenador:
        trozos = await _buscar(guia_ref, claves, _REVISADOS, exigir_nombre=config.LLM_PROVIDER == "ollama")
    else:
        trozos = await _buscar(guia_ref, claves)
    if trozos is None:
        return vacio  # guía sin cargar o Chroma caído: no se recuerda
    estado = "correcto"
    orden = await _elegir_con_reordenador(titulo, diagnostico, claves, trozos) if con_reordenador else None
    if orden is None:
        trozos = [t for t in trozos if _la_nombra(t, claves)]
        estado, trozos, claves, orden = await _elegir_con_juez(guia_ref, titulo, diagnostico, claves, trozos[:CANDIDATOS])
    salida = {"estado": estado if orden else "incorrecto",
              "fragmentos": [{**trozos[i], "fragmento": _ventana(trozos[i]["fragmento"], claves, 130)} for i in orden]}
    if len(_cache) >= _MAX_CACHE:
        _cache.clear()
    _cache[llave] = salida
    return salida


async def citas_del_diagnostico(caso: dict, maximo: int = 2) -> list[dict]:
    """Citas para la evaluación. No llama al modelo, para no alargar /finish: exige que el trozo nombre el diagnóstico."""
    claves = [caso["diagnostico"], *caso.get("diagnostico_alias", [])]
    trozos = await rag.consultar(caso.get("guia_ref"), f"{caso['diagnostico']} diagnóstico criterios", top_k=CANDIDATOS + 5)
    return [t for t in trozos if not es_bibliografia(t["fragmento"])
            and _nombra(f"{t.get('seccion', '')} {t['fragmento']}", claves)][:maximo]
