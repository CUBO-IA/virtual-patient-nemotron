"""Prueba A/B de la vista de consulta: «clasica» (ficha y chat) frente a «escritorio» (paciente de cuerpo completo).

Apagada por defecto (`AB_VISTA=false`). Cada navegador empieza por una vista al azar y alterna en cada consulta, de modo
que con pocos participantes cada uno se compara consigo mismo. Lo que se mide queda en un archivo local, una línea JSON
por evento (`AB_VISTA_ARCHIVO`), y lo resume `scripts/comparar_vistas.py`.

No se guarda nada personal: ni nombre, ni cuenta, ni IP, ni lo que se escribió; solo un código al azar por navegador.
Es de mejor esfuerzo, como `sessions.guardar`: si no se puede escribir, la consulta sigue igual.
"""
import json
import logging
import threading
import time

from fastapi import APIRouter, HTTPException

from . import config, sessions
from .models import ExperimentoIn, VistaIn

log = logging.getLogger(__name__)
router = APIRouter()
_candado = threading.Lock()


def _anotar(evento: str, s: sessions.Session, **datos) -> bool:
    x = s.experimento
    fila = {
        "t": round(time.time(), 1), "evento": evento, "sesion": s.id, "participante": x["participante"],
        "vista": x["vista"], "caso": s.caso.get("id"), "nivel": s.nivel.get("id"), **datos,
    }
    try:
        with _candado:
            config.AB_VISTA_ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
            with config.AB_VISTA_ARCHIVO.open("a", encoding="utf-8") as f:
                f.write(json.dumps(fila, ensure_ascii=False) + "\n")
        return True
    except OSError as e:
        log.warning("No se pudo anotar el experimento de la sesión %s: %s", s.id, e)
        return False


def iniciar(s: sessions.Session, vista: VistaIn | None) -> None:
    """Inscribe la consulta en la prueba. Las tareas, los exámenes y las urgencias quedan fuera."""
    if not config.AB_VISTA or vista is None or s.modo != "consulta" or s.asignacion_id:
        return
    s.experimento = {"participante": vista.participante, "vista": vista.vista, "cambios": 0, "zonas": 0}
    sessions.guardar(s)
    _anotar("inicio", s)


def terminar(s: sessions.Session) -> None:
    """Anota el resultado. `vista` es la asignada, aunque el estudiante haya cambiado a la otra."""
    if not s.experimento or not s.result:
        return
    cumplidos, faltantes = len(s.result.get("cumplidos", [])), len(s.result.get("faltantes", []))
    _anotar(
        "fin", s,
        puntaje=s.result.get("puntaje"),
        diagnostico_correcto=bool(s.result.get("diagnostico_correcto")),
        cobertura=round(cumplidos / (cumplidos + faltantes), 3) if cumplidos + faltantes else None,
        preguntas=s.preguntas_usadas,
        pistas=int(s.pistas_usadas),
        signos=bool(s.signos_tomados),
        duracion_seg=max(0, int(time.time() - s.creada_en)),
        cambios=s.experimento["cambios"],
        zonas=s.experimento["zonas"],
    )


@router.post("/api/sessions/{session_id}/experimento")
def anotar(session_id: str, body: ExperimentoIn):
    s = sessions.get(session_id)
    if not s:
        raise HTTPException(404, "Sesión no encontrada. Pulsa «Nuevo paciente».")
    if not s.experimento:
        raise HTTPException(409, "Esta consulta no participa en la prueba de vistas.")
    if body.opinion is not None and not s.finished:
        raise HTTPException(409, "La opinión se envía al terminar la consulta.")
    if body.cambio:
        s.experimento["cambios"] += 1
    if body.zona:
        s.experimento["zonas"] += 1
    if body.cambio or body.zona:
        sessions.guardar(s)
    if body.opinion is not None:
        _anotar("opinion", s, opinion=body.opinion)
    return {"ok": True}
