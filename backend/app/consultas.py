"""Guarda en la base el resultado de cada consulta hecha con una cuenta (para el panel del docente).

Es de mejor esfuerzo, como `sessions.guardar`: si la base falla, la petición del estudiante no se rompe. Solo se
guardan resultados (puntaje, qué preguntó y qué no); la conversación completa NO se guarda en la base.
"""
import json
import logging
import sqlite3

from . import db

log = logging.getLogger(__name__)


def _detalle_consulta(res: dict, dx_estudiante: str | None, tiempo_agotado: bool = False) -> dict:
    return {
        "tiempo_agotado": tiempo_agotado,
        "diagnostico_estudiante": dx_estudiante,
        "diagnostico_real": res.get("diagnostico_real"),
        "cumplidos": res.get("cumplidos", []),
        "faltantes": res.get("faltantes", []),
        "banderas_faltantes": [b["texto"] for b in res.get("banderas", []) if not b.get("cumplida")],
        "desglose": {k: v for k, v in (res.get("desglose") or {}).items() if isinstance(v, dict)},
        "alertas_seguridad": res.get("alertas_seguridad") or [],
    }


def _detalle_triaje(res: dict) -> dict:
    return {
        "prioridad_correcta": res.get("prioridad_correcta"),
        "prioridad_elegida": res.get("prioridad_elegida"),
        "accion_correcta": res.get("accion_correcta"),
        "accion_elegida": res.get("accion_elegida"),
        "faltantes": (res.get("preguntas_esenciales") or {}).get("faltantes", []),
        "banderas_faltantes": (res.get("signos") or {}).get("faltantes", []),
        "desglose": res.get("desglose") or {},
        "alertas_seguridad": [res["alerta_seguridad"]] if res.get("alerta_seguridad") else [],
    }


def registrar(s, resultado: dict, dx_estudiante: str | None = None) -> bool:
    """Guarda el resultado si la consulta es de una cuenta. Devuelve False si no se guardó."""
    if not getattr(s, "usuario_id", None) or not resultado:
        return False
    urg = s.modo == "urgencias"
    ahora = db.ahora()
    duracion = max(0, int(ahora - s.creada_en))
    agotado = bool(getattr(s, "limite_seg", None) and duracion > s.limite_seg)
    try:
        with db.conexion() as con:
            con.execute(
                "INSERT OR REPLACE INTO consultas (id, usuario_id, modo, caso_id, nivel, puntaje, aprobado, "
                "diagnostico_correcto, preguntas, pistas, signos_tomados, duracion_seg, detalle, creada_en, terminada_en, "
                "asignacion_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    s.id, s.usuario_id, s.modo, s.caso.get("id", ""),
                    None if urg else (s.nivel or {}).get("id"),
                    int(resultado.get("puntaje", 0)), int(bool(resultado.get("aprobado"))),
                    None if urg else int(bool(resultado.get("diagnostico_correcto"))),
                    s.preguntas_usadas, int(s.pistas_usadas), int(bool(s.signos_tomados)),
                    duracion,
                    json.dumps(_detalle_triaje(resultado) if urg else _detalle_consulta(resultado, dx_estudiante, agotado), ensure_ascii=False),
                    s.creada_en, ahora, getattr(s, "asignacion_id", None),
                ),
            )
            if getattr(s, "asignacion_id", None):
                con.execute("UPDATE intentos SET terminado_en = ? WHERE sesion_id = ?", (ahora, s.id))
        return True
    except (sqlite3.Error, OSError, TypeError, ValueError) as e:
        log.warning("No se pudo guardar el resultado de la consulta %s: %s", s.id, e)
        return False
