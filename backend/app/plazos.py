"""Plazos de las tareas (AGENTS.md §24). Aparte para que lo usen `asignaciones` y `cuentas` sin importarse entre sí."""
from . import db


def ventana(a, ahora: float | None = None) -> str:
    """«proximamente», «abierta» o «cerrada» según las fechas de la tarea (`a` tiene abre_en y cierra_en)."""
    ahora = db.ahora() if ahora is None else ahora
    if a["abre_en"] is not None and ahora < a["abre_en"]:
        return "proximamente"
    if a["cierra_en"] is not None and ahora >= a["cierra_en"]:
        return "cerrada"
    return "abierta"


def resultado_oculto(a) -> bool:
    """¿El docente publica los resultados al cierre y todavía no cerró?"""
    return bool(a["resultado_al_cierre"]) and ventana(a) != "cerrada"
