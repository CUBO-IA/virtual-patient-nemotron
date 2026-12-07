"""Panel del docente: grupos, resultados de sus estudiantes, estadísticas y exportación (AGENTS.md §23).

Un docente solo ve sus propios grupos (un administrador ve todos). Del estudiante se ven resultados (puntaje, qué
preguntó y qué no, el diagnóstico que escribió), nunca la conversación. Solo cuentan las consultas terminadas
DESPUÉS de que el estudiante se unió al grupo.
"""
import csv
import io
import json
import re
import secrets
import statistics
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import auth, db
from .cuentas import nombre_de_caso

router = APIRouter(prefix="/api")
MAX_FILAS = 2000


class GrupoIn(BaseModel):
    nombre: str = Field(min_length=2, max_length=80)


class ArchivarIn(BaseModel):
    archivar: bool = True


class InvitacionIn(BaseModel):
    rol: Literal["docente", "admin"] = "docente"
    dias: int = Field(default=7, ge=1, le=60)


def _grupo_o_404(con, usuario: dict, grupo_id: str):
    g = con.execute(
        "SELECT g.*, u.nombre AS docente_nombre FROM grupos g JOIN usuarios u ON u.id = g.docente_id WHERE g.id = ?",
        (grupo_id,),
    ).fetchone()
    # Un grupo ajeno responde igual que uno inexistente: no se revela que existe.
    if not g or (usuario["rol"] != "admin" and g["docente_id"] != usuario["id"]):
        raise HTTPException(404, "No encontré ese grupo.")
    return g


def _fecha(ts: float | None) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M") if ts else ""


def _filas_resultados(con, grupo_id: str, limite: int = MAX_FILAS, estudiante_id: str | None = None):
    solo = " WHERE c.usuario_id = ?" if estudiante_id else ""
    return con.execute(
        "SELECT c.*, u.nombre AS estudiante, u.email AS correo, a.titulo AS tarea FROM consultas c "
        "JOIN miembros m ON m.usuario_id = c.usuario_id AND m.grupo_id = ? AND c.terminada_en >= m.unido_en "
        "AND c.origen = 'servidor' JOIN usuarios u ON u.id = c.usuario_id LEFT JOIN asignaciones a ON a.id = c.asignacion_id"
        f"{solo} ORDER BY c.terminada_en DESC LIMIT ?",
        (grupo_id, *((estudiante_id,) if estudiante_id else ()), limite),
    ).fetchall()


def _resultado_publico(f) -> dict:
    d = json.loads(f["detalle"])
    return {
        "id": f["id"], "estudiante": f["estudiante"], "correo": f["correo"], "modo": f["modo"],
        "caso_id": f["caso_id"], "caso": nombre_de_caso(f["caso_id"]), "nivel": f["nivel"], "puntaje": f["puntaje"],
        "aprobado": bool(f["aprobado"]),
        "diagnostico_correcto": None if f["diagnostico_correcto"] is None else bool(f["diagnostico_correcto"]),
        "diagnostico_estudiante": d.get("diagnostico_estudiante"), "preguntas": f["preguntas"], "pistas": f["pistas"],
        "signos_tomados": bool(f["signos_tomados"]), "duracion_seg": f["duracion_seg"], "terminada_en": f["terminada_en"],
        "faltantes": d.get("faltantes", []), "banderas_faltantes": d.get("banderas_faltantes", []),
        "alertas_seguridad": d.get("alertas_seguridad", []), "tarea": f["tarea"],
        "tiempo_agotado": bool(d.get("tiempo_agotado")),
    }


# --------------------------------------------------------------------------- grupos

def _codigo_nuevo(con) -> str:
    for _ in range(20):
        c = auth.codigo_corto(6)
        if not con.execute("SELECT 1 FROM grupos WHERE codigo = ?", (c,)).fetchone():
            return c
    raise HTTPException(500, "No se pudo generar un código de grupo. Inténtalo de nuevo.")


@router.get("/docente/grupos")
def listar_grupos(usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        filtro, args = ("", ()) if usuario["rol"] == "admin" else ("WHERE g.docente_id = ?", (usuario["id"],))
        filas = con.execute(
            "SELECT g.id, g.nombre, g.codigo, g.archivado, g.creado_en, u.nombre AS docente, "
            "(SELECT COUNT(*) FROM miembros m WHERE m.grupo_id = g.id) AS estudiantes, "
            "(SELECT COUNT(*) FROM consultas c JOIN miembros m ON m.usuario_id = c.usuario_id AND m.grupo_id = g.id "
            " AND c.terminada_en >= m.unido_en AND c.origen = 'servidor') AS consultas "
            f"FROM grupos g JOIN usuarios u ON u.id = g.docente_id {filtro} ORDER BY g.archivado, g.creado_en DESC",
            args,
        ).fetchall()
    return {"grupos": [{**dict(f), "archivado": bool(f["archivado"])} for f in filas]}


@router.post("/docente/grupos")
def crear_grupo(body: GrupoIn, usuario: dict = Depends(auth.requerir_docente)):
    nombre = " ".join(body.nombre.split())
    with db.conexion() as con:
        gid, codigo = db.nuevo_id(), _codigo_nuevo(con)
        con.execute(
            "INSERT INTO grupos (id, nombre, docente_id, codigo, creado_en) VALUES (?, ?, ?, ?, ?)",
            (gid, nombre, usuario["id"], codigo, db.ahora()),
        )
    return {"grupo": {"id": gid, "nombre": nombre, "codigo": codigo}}


@router.get("/docente/grupos/{grupo_id}")
def ver_grupo(grupo_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        g = _grupo_o_404(con, usuario, grupo_id)
        miembros = con.execute(
            "SELECT u.id, u.nombre, u.email, m.unido_en FROM miembros m JOIN usuarios u ON u.id = m.usuario_id "
            "WHERE m.grupo_id = ? ORDER BY u.nombre",
            (grupo_id,),
        ).fetchall()
        filas = _filas_resultados(con, grupo_id)
    por_estudiante: dict[str, list] = {}
    for f in filas:
        por_estudiante.setdefault(f["usuario_id"], []).append(f)
    estudiantes = []
    for m in miembros:
        mias = por_estudiante.get(m["id"], [])
        estudiantes.append({
            "id": m["id"], "nombre": m["nombre"], "correo": m["email"], "unido_en": m["unido_en"],
            "consultas": len(mias),
            "promedio": round(statistics.mean(f["puntaje"] for f in mias), 1) if mias else None,
            "ultima": max((f["terminada_en"] for f in mias), default=None),
        })
    return {
        "grupo": {"id": g["id"], "nombre": g["nombre"], "codigo": g["codigo"], "archivado": bool(g["archivado"]),
                  "docente": g["docente_nombre"]},
        "estudiantes": estudiantes,
    }


@router.post("/docente/grupos/{grupo_id}/archivar")
def archivar_grupo(grupo_id: str, body: ArchivarIn, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        _grupo_o_404(con, usuario, grupo_id)
        con.execute("UPDATE grupos SET archivado = ? WHERE id = ?", (int(body.archivar), grupo_id))
    return {"ok": True, "archivado": body.archivar}


@router.get("/docente/grupos/{grupo_id}/estudiantes/{estudiante_id}")
def ver_estudiante(grupo_id: str, estudiante_id: str, usuario: dict = Depends(auth.requerir_docente)):
    """Evolución de un estudiante del grupo: resultados desde que se unió (nunca la conversación) y en qué falla más."""
    with db.conexion() as con:
        _grupo_o_404(con, usuario, grupo_id)
        m = con.execute(
            "SELECT u.id, u.nombre, u.email, mi.unido_en FROM miembros mi JOIN usuarios u ON u.id = mi.usuario_id "
            "WHERE mi.grupo_id = ? AND mi.usuario_id = ?",
            (grupo_id, estudiante_id),
        ).fetchone()
        if not m:  # un estudiante de otro grupo responde igual que uno inexistente
            raise HTTPException(404, "No encontré a ese estudiante en el grupo.")
        filas = _filas_resultados(con, grupo_id, 500, estudiante_id)
    cronologicas = list(reversed(filas))
    omitidos, banderas = Counter(), Counter()
    for f in filas:
        d = json.loads(f["detalle"])
        omitidos.update(set(d.get("faltantes", [])))
        banderas.update(set(d.get("banderas_faltantes", [])))
    medidos = [f for f in filas if f["diagnostico_correcto"] is not None]
    por_nivel = []
    for nivel in sorted({f["nivel"] for f in filas if f["nivel"] is not None}):
        de_nivel = [f for f in filas if f["nivel"] == nivel]
        por_nivel.append({"nivel": nivel, "consultas": len(de_nivel), "promedio": round(statistics.mean(f["puntaje"] for f in de_nivel), 1)})
    n = len(filas)
    return {
        "estudiante": {"id": m["id"], "nombre": m["nombre"], "correo": m["email"], "unido_en": m["unido_en"]},
        "resumen": {
            "consultas": n,
            "promedio": round(statistics.mean(f["puntaje"] for f in filas), 1) if filas else None,
            "mejor": max((f["puntaje"] for f in filas), default=None),
            "diagnosticos_acertados": round(100 * sum(1 for f in medidos if f["diagnostico_correcto"]) / len(medidos)) if medidos else None,
            "pistas": sum(f["pistas"] for f in filas),
            "por_nivel": por_nivel,
            "tendencia": [f["puntaje"] for f in cronologicas[-20:]],
            "olvidos_frecuentes": _top(omitidos, n, 5),
            "banderas_frecuentes": _top(banderas, n, 5),
        },
        "resultados": [_resultado_publico(f) for f in filas],
    }


@router.delete("/docente/grupos/{grupo_id}/estudiantes/{estudiante_id}")
def quitar_estudiante(grupo_id: str, estudiante_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        _grupo_o_404(con, usuario, grupo_id)
        con.execute("DELETE FROM miembros WHERE grupo_id = ? AND usuario_id = ?", (grupo_id, estudiante_id))
    return {"ok": True}


# --------------------------------------------------------------------------- resultados

@router.get("/docente/grupos/{grupo_id}/resultados")
def resultados(grupo_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        _grupo_o_404(con, usuario, grupo_id)
        filas = _filas_resultados(con, grupo_id, 500)
    return {"resultados": [_resultado_publico(f) for f in filas]}


def _top(contador: Counter, total: int, n: int = 10) -> list[dict]:
    return [
        {"texto": t, "veces": v, "porcentaje": round(100 * v / total) if total else 0}
        for t, v in contador.most_common(n)
    ]


@router.get("/docente/grupos/{grupo_id}/estadisticas")
def estadisticas(grupo_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        g = _grupo_o_404(con, usuario, grupo_id)
        total_estudiantes = con.execute("SELECT COUNT(*) FROM miembros WHERE grupo_id = ?", (grupo_id,)).fetchone()[0]
        filas = _filas_resultados(con, grupo_id)
    n = len(filas)
    detalles = [json.loads(f["detalle"]) for f in filas]
    omitidos, banderas = Counter(), Counter()
    for d in detalles:
        omitidos.update(set(d.get("faltantes", [])))
        banderas.update(set(d.get("banderas_faltantes", [])))
    de_consulta = [f for f in filas if f["modo"] == "consulta"]
    por_caso = []
    for caso_id in sorted({f["caso_id"] for f in filas}):
        del_caso = [f for f in filas if f["caso_id"] == caso_id]
        medidos = [f for f in del_caso if f["diagnostico_correcto"] is not None]
        por_caso.append({
            "caso_id": caso_id, "caso": nombre_de_caso(caso_id), "consultas": len(del_caso),
            "promedio": round(statistics.mean(f["puntaje"] for f in del_caso), 1),
            "diagnostico_correcto_pct": round(100 * sum(f["diagnostico_correcto"] for f in medidos) / len(medidos)) if medidos else None,
        })
    return {
        "grupo": {"id": g["id"], "nombre": g["nombre"]},
        "estudiantes": total_estudiantes,
        "estudiantes_activos": len({f["usuario_id"] for f in filas}),
        "consultas": n,
        "promedio": round(statistics.mean(f["puntaje"] for f in filas), 1) if n else None,
        "aprobacion_pct": round(100 * sum(f["aprobado"] for f in filas) / n) if n else None,
        "pistas_promedio": round(statistics.mean(f["pistas"] for f in filas), 1) if n else None,
        "signos_vitales_pct": round(100 * sum(f["signos_tomados"] for f in de_consulta) / len(de_consulta)) if de_consulta else None,
        "por_caso": por_caso,
        "items_mas_omitidos": _top(omitidos, n),
        "banderas_mas_omitidas": _top(banderas, n),
    }


_COLUMNAS_CSV = [
    "Estudiante", "Correo", "Fecha (UTC)", "Modo", "Caso", "Nivel", "Puntaje", "Aprobado", "Diagnóstico correcto",
    "Diagnóstico del estudiante", "Preguntas", "Pistas", "Signos vitales", "Duración (min)", "Preguntas omitidas",
    "Tarea", "Fuera de tiempo",
]


def _celda(valor) -> str:
    """Evita la inyección de fórmulas en Excel/Sheets: una celda que empieza con = + - @ se convierte en texto."""
    texto = "" if valor is None else str(valor)
    return "'" + texto if texto[:1] in ("=", "+", "-", "@", "\t", "\r") else texto


@router.get("/docente/grupos/{grupo_id}/resultados.csv")
def exportar_csv(grupo_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        g = _grupo_o_404(con, usuario, grupo_id)
        filas = _filas_resultados(con, grupo_id)
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow(_COLUMNAS_CSV)
    si_no = lambda v: "" if v is None else ("sí" if v else "no")  # noqa: E731
    for f in filas:
        r = _resultado_publico(f)
        w.writerow([_celda(x) for x in (
            r["estudiante"], r["correo"], _fecha(r["terminada_en"]), r["modo"], r["caso"], r["nivel"], r["puntaje"],
            si_no(r["aprobado"]), si_no(r["diagnostico_correcto"]), r["diagnostico_estudiante"], r["preguntas"], r["pistas"],
            si_no(r["signos_tomados"]), round((r["duracion_seg"] or 0) / 60, 1), "; ".join(r["faltantes"]),
            r["tarea"], "sí" if r["tiempo_agotado"] else "",
        )])
    sin_acentos = unicodedata.normalize("NFKD", g["nombre"]).encode("ascii", "ignore").decode("ascii")
    nombre = re.sub(r"[^A-Za-z0-9_-]+", "-", sin_acentos).strip("-") or "grupo"
    return Response(
        content="﻿" + salida.getvalue(),  # BOM: Excel abre bien los acentos
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="resultados-{nombre}.csv"'},
    )


# --------------------------------------------------------------------------- administración

@router.post("/admin/invitaciones")
def crear_invitacion(body: InvitacionIn, usuario: dict = Depends(auth.requerir_admin)):
    """Código de un solo uso para que alguien se registre como docente (o administrador)."""
    codigo, ahora = secrets.token_urlsafe(9), db.ahora()
    with db.conexion() as con:
        con.execute(
            "INSERT INTO invitaciones (codigo, rol, creada_por, creada_en, expira_en) VALUES (?, ?, ?, ?, ?)",
            (codigo, body.rol, usuario["id"], ahora, ahora + body.dias * 86400),
        )
    return {"codigo": codigo, "rol": body.rol, "expira_en": ahora + body.dias * 86400}
