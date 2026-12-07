"""Progreso del estudiante guardado en su cuenta (AGENTS.md §25).

Sale de la tabla `consultas`: las consultas de práctica terminadas con la cuenta (no las tareas del docente, que se
ven en «Mis tareas», ni las urgencias). Así el progreso y los niveles desbloqueados siguen al estudiante entre equipos.

El historial que ya tenía en `localStorage` se puede subir una sola vez (`origen = 'importada'`): cuenta para su propio
progreso, pero el docente no lo ve, porque lo escribió el cliente y no el servidor.
"""
import hashlib
import json
import re
import sqlite3
import statistics
from collections import Counter
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import assign, auth, db

router = APIRouter(prefix="/api")
MAX_HISTORIAL = 200  # igual que el límite del progreso local
NIVELES_VALIDOS = {1, 2, 3}
_ID_CASO = re.compile(r"^c_[a-z0-9_]{1,60}$")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _puntaje_modulo(d: dict, clave: str):
    """Puntaje de pruebas o plan: el servidor lo guarda en `desglose`; las consultas importadas, directo en el detalle."""
    if f"{clave}_puntaje" in d:
        return d[f"{clave}_puntaje"]
    modulo = (d.get("desglose") or {}).get(clave)
    if isinstance(modulo, dict) and (modulo.get("maximo") or 0) > 0:
        return modulo.get("obtenido")
    return None


def _registro(f) -> dict:
    d = json.loads(f["detalle"])
    alertas = d["alertas_n"] if "alertas_n" in d else (
        len(d["alertas_seguridad"]) if isinstance(d.get("alertas_seguridad"), list) else None
    )
    return {
        "id": f["id"],
        "fecha": _iso(f["terminada_en"]),
        "nivel": f["nivel"] or 1,
        "caso_id": f["caso_id"],
        "diagnostico_real": d.get("diagnostico_real"),
        "puntaje": f["puntaje"],
        "diagnostico_correcto": bool(f["diagnostico_correcto"]),
        "pistas_usadas": f["pistas"],
        "preguntas_usadas": f["preguntas"],
        "pruebas_puntaje": _puntaje_modulo(d, "pruebas"),
        "plan_puntaje": _puntaje_modulo(d, "plan"),
        # Mismo criterio que el progreso local: solo hay alertas que contar si hubo plan.
        "alertas_seguridad": alertas if _puntaje_modulo(d, "plan") is not None else None,
        "importada": f["origen"] == "importada",
    }


def _resumen(filas) -> dict:
    """Qué se le olvida más y cómo va la tendencia, sobre las consultas de práctica del estudiante."""
    omitidos, banderas = Counter(), Counter()
    for f in filas:
        d = json.loads(f["detalle"])
        omitidos.update(set(d.get("faltantes", [])))
        banderas.update(set(d.get("banderas_faltantes", [])))
    n = len(filas)
    puntajes = [f["puntaje"] for f in filas]
    ultimas, previas = puntajes[-5:], puntajes[-10:-5]

    def top(c: Counter):
        return [{"texto": t, "veces": v, "porcentaje": round(100 * v / n)} for t, v in c.most_common(5)]

    return {
        "consultas": n,
        "promedio": round(statistics.mean(puntajes), 1) if puntajes else None,
        "promedio_ultimas": round(statistics.mean(ultimas), 1) if ultimas else None,
        "promedio_previas": round(statistics.mean(previas), 1) if previas else None,
        "olvidos_frecuentes": top(omitidos),
        "banderas_frecuentes": top(banderas),
    }


def _practica(con, usuario_id: str):
    """Las últimas consultas de práctica del estudiante, de la más antigua a la más reciente."""
    filas = con.execute(
        "SELECT * FROM consultas WHERE usuario_id = ? AND modo = 'consulta' AND asignacion_id IS NULL "
        "ORDER BY terminada_en DESC LIMIT ?",
        (usuario_id, MAX_HISTORIAL),
    ).fetchall()
    return list(reversed(filas))


@router.get("/mi-progreso")
def mi_progreso(usuario: dict = Depends(auth.requerir_usuario)):
    with db.conexion() as con:
        filas = _practica(con, usuario["id"])
        importadas = con.execute(
            "SELECT COUNT(*) FROM consultas WHERE usuario_id = ? AND origen = 'importada'", (usuario["id"],)
        ).fetchone()[0]
    return {"historial": [_registro(f) for f in filas], "resumen": _resumen(filas), "importadas": importadas}


class RegistroLocalIn(BaseModel):
    fecha: str = Field(max_length=40)
    nivel: int = Field(ge=1, le=3)
    caso_id: str = Field(max_length=64)
    diagnostico_real: str | None = Field(default=None, max_length=200)
    puntaje: int = Field(ge=0, le=100)
    diagnostico_correcto: bool = False
    pistas_usadas: int = Field(default=0, ge=0, le=50)
    preguntas_usadas: int = Field(default=0, ge=0, le=500)
    pruebas_puntaje: float | None = Field(default=None, ge=0, le=100)
    plan_puntaje: float | None = Field(default=None, ge=0, le=100)
    alertas_seguridad: int | None = Field(default=None, ge=0, le=50)


class ImportarIn(BaseModel):
    historial: list[RegistroLocalIn] = Field(max_length=MAX_HISTORIAL)


def _timestamp(fecha: str, ahora: float) -> float | None:
    try:
        ts = datetime.fromisoformat(fecha.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    return min(ts, ahora)  # una fecha futura no sirve para adelantarse en el historial


@router.post("/mi-progreso/importar")
def importar(body: ImportarIn, usuario: dict = Depends(auth.requerir_usuario)):
    """Sube el historial local una vez. Repetirlo no duplica nada (el id sale de la propia consulta)."""
    ahora = db.ahora()
    nuevos, descartados = 0, 0
    with db.conexion() as con:
        ya = con.execute(
            "SELECT COUNT(*) FROM consultas WHERE usuario_id = ? AND origen = 'importada'", (usuario["id"],)
        ).fetchone()[0]
        for r in body.historial:
            ts = _timestamp(r.fecha, ahora)
            caso_ok = bool(_ID_CASO.match(r.caso_id)) and assign.obtener_caso(r.caso_id) is not None
            if ts is None or not caso_ok or ya + nuevos >= MAX_HISTORIAL:
                descartados += 1
                continue
            cid = "imp_" + hashlib.sha256(f"{usuario['id']}|{r.fecha}|{r.caso_id}|{r.puntaje}".encode()).hexdigest()[:24]
            detalle = {
                "diagnostico_real": r.diagnostico_real, "pruebas_puntaje": r.pruebas_puntaje,
                "plan_puntaje": r.plan_puntaje,
                "alertas_n": r.alertas_seguridad,
            }
            try:
                cur = con.execute(
                    "INSERT OR IGNORE INTO consultas (id, usuario_id, modo, caso_id, nivel, puntaje, aprobado, "
                    "diagnostico_correcto, preguntas, pistas, signos_tomados, duracion_seg, detalle, creada_en, terminada_en, "
                    "origen) VALUES (?, ?, 'consulta', ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, ?, 'importada')",
                    (cid, usuario["id"], r.caso_id, r.nivel, r.puntaje, int(r.puntaje >= 70), int(r.diagnostico_correcto),
                     r.preguntas_usadas, r.pistas_usadas, json.dumps(detalle, ensure_ascii=False), ts, ts),
                )
            except sqlite3.Error as e:  # un registro raro no debe tirar la subida entera
                raise HTTPException(500, "No se pudo guardar el historial. Inténtalo de nuevo.") from e
            nuevos += cur.rowcount
            descartados += 1 - cur.rowcount
    return {"importadas": nuevos, "descartadas": descartados}
