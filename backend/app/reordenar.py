"""Reordenador (cross-encoder) que puntúa cada fragmento de guía frente a una decisión.

En el modo local reemplaza al modelo de lenguaje como juez de `crag.py`. Corre en la CPU, para no quitarle memoria de la
GPU al paciente. Es opcional: sin los paquetes o sin el modelo descargado, `disponible()` es False y `crag.py` sigue con el juez.
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from threading import Lock

from . import config

log = logging.getLogger(__name__)

# Versión int8 de BAAI/bge-reranker-v2-m3 (Apache 2.0, multilingüe). Archivo local: (ruta en el repositorio, SHA-256).
REPO = "onnx-community/bge-reranker-v2-m3-ONNX"
REVISION = "6f5ff65298512715a1e669753bc754d2bc8f367b"
ARCHIVOS = {
    "model_int8.onnx": ("onnx/model_int8.onnx", "912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d"),
    "tokenizer.json": ("tokenizer.json", "8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3"),
}
PAQUETES = ("onnxruntime", "tokenizers", "numpy")
_HILOS = 4
_MAX_TOKENS = 512
_candado = Lock()
_modelo = None
_roto = False


def disponible() -> bool:
    return not _roto and all((config.REORDENADOR_DIR / a).is_file() for a in ARCHIVOS) and all(find_spec(p) for p in PAQUETES)


def _cargar():
    global _modelo
    with _candado:
        if _modelo is None:
            import onnxruntime
            from tokenizers import Tokenizer

            opciones = onnxruntime.SessionOptions()
            opciones.intra_op_num_threads = 1  # se reparten los fragmentos entre hilos, no cada fragmento
            opciones.enable_cpu_mem_arena = False  # con textos de largos distintos, la reserva de memoria no deja de crecer
            sesion = onnxruntime.InferenceSession(
                str(config.REORDENADOR_DIR / "model_int8.onnx"), opciones, providers=["CPUExecutionProvider"])
            tokenizador = Tokenizer.from_file(str(config.REORDENADOR_DIR / "tokenizer.json"))
            tokenizador.no_padding()
            tokenizador.enable_truncation(_MAX_TOKENS)
            _modelo = (sesion, tokenizador)
        return _modelo


def puntuar(consulta: str, textos: list[str]) -> list[float] | None:
    """Puntaje de cada texto (más alto = más relacionado; sin normalizar). None si el modelo no se pudo usar."""
    global _roto
    if not textos:
        return []
    try:
        import numpy as np

        sesion, tokenizador = _cargar()

        def uno(texto: str) -> float:
            t = tokenizador.encode(consulta, texto)
            salida = sesion.run(None, {"input_ids": np.array([t.ids], dtype=np.int64),
                                       "attention_mask": np.array([t.attention_mask], dtype=np.int64)})
            return float(salida[0].ravel()[0])

        with ThreadPoolExecutor(_HILOS) as hilos:
            return list(hilos.map(uno, textos))
    except Exception as e:
        _roto = True  # no se reintenta en cada consulta: se vuelve al juez hasta reiniciar
        log.warning(f"El reordenador no se pudo usar; las citas las califica el modelo de lenguaje: {type(e).__name__}: {e}")
        return None
