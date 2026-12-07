"""Libro de notas del grupo (AGENTS.md §28): una fila por estudiante, una columna por tarea y una nota final ponderada.

Es solo lectura sobre lo que ya guardan las tareas (`asignaciones`, `consultas`): no hay datos nuevos salvo el `peso` de cada tarea.
Reglas, para que el docente sepa qué está leyendo:
- La nota de una tarea es el **mejor intento** (igual que en la tarea).
- Una tarea **cuenta** para la nota final de un estudiante si la entregó, o si ya cerró y estaba en el grupo cuando se creó
  (entonces vale 0). Una tarea abierta sin entregar, o creada antes de que se uniera, no cuenta.
- Nota final = promedio de las tareas que cuentan, ponderado por su `peso`.
"""
import csv
import io
import json
import re
import statistics
import unicodedata

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from . import auth, db
from .cuentas import nombre_de_caso
from .docente import _celda, _grupo_o_404
from .plazos import ventana

router = APIRouter(prefix="/api")
ESCALAS = (100, 10)

# Estado de la celda de un estudiante en una tarea
ENTREGADA, SIN_ENTREGAR, PENDIENTE, NO_APLICA = "entregada", "sin_entregar", "pendiente", "no_aplica"


def _escalar(valor: float | None, escala: int) -> float | None:
    if valor is None:
        return None
    return round(valor * escala / 100, 1)


def libro_de_notas(con, grupo_id: str, escala: int = 100) -> dict:
    tareas = con.execute("SELECT * FROM asignaciones WHERE grupo_id = ? ORDER BY creada_en, id", (grupo_id,)).fetchall()
    miembros = con.execute(
        "SELECT u.id, u.nombre, u.email, m.unido_en FROM miembros m JOIN usuarios u ON u.id = m.usuario_id "
        "WHERE m.grupo_id = ? ORDER BY u.nombre, u.id",
        (grupo_id,),
    ).fetchall()
    ids = [t["id"] for t in tareas]
    intentos: dict[tuple[str, str], list] = {}
    if ids:
        marcas = ",".join("?" * len(ids))
        for c in con.execute(
            f"SELECT usuario_id, asignacion_id, puntaje, detalle FROM consultas WHERE asignacion_id IN ({marcas})", ids
        ):
            intentos.setdefault((c["usuario_id"], c["asignacion_id"]), []).append(c)

    columnas = [{
        "id": t["id"], "titulo": t["titulo"], "modo": t["modo"], "peso": t["peso"], "estado": ventana(t),
        "tipo": "urgencias" if (t["caso_id"] or "").startswith("u_") else "consulta",
        "caso": nombre_de_caso(t["caso_id"]) if t["caso_id"] else None, "cierra_en": t["cierra_en"],
    } for t in tareas]

    filas, por_tarea = [], {t["id"]: [] for t in tareas}
    for m in miembros:
        celdas, suma, pesos, contadas = {}, 0.0, 0, 0
        for t in tareas:
            hechas = intentos.get((m["id"], t["id"]), [])
            if hechas:
                mejor = max(hechas, key=lambda c: c["puntaje"])
                fuera = bool(json.loads(mejor["detalle"]).get("tiempo_agotado"))
                celdas[t["id"]] = {"estado": ENTREGADA, "nota": _escalar(mejor["puntaje"], escala), "intentos": len(hechas), "fuera_de_tiempo": fuera}
                por_tarea[t["id"]].append(mejor["puntaje"])
                suma += t["peso"] * mejor["puntaje"]
            elif t["creada_en"] < m["unido_en"]:
                celdas[t["id"]] = {"estado": NO_APLICA, "nota": None, "intentos": 0, "fuera_de_tiempo": False}
                continue
            elif ventana(t) == "cerrada":
                celdas[t["id"]] = {"estado": SIN_ENTREGAR, "nota": _escalar(0, escala), "intentos": 0, "fuera_de_tiempo": False}
            else:
                celdas[t["id"]] = {"estado": PENDIENTE, "nota": None, "intentos": 0, "fuera_de_tiempo": False}
                continue
            pesos += t["peso"]
            contadas += 1
        filas.append({
            "id": m["id"], "nombre": m["nombre"], "correo": m["email"], "celdas": celdas,
            "final": _escalar(suma / pesos, escala) if pesos else None, "contadas": contadas,
        })

    for col in columnas:
        notas = por_tarea[col["id"]]
        col["entregaron"] = len(notas)
        col["promedio"] = _escalar(statistics.mean(notas), escala) if notas else None
    finales = [f["final"] for f in filas if f["final"] is not None]
    return {
        "escala": escala, "tareas": columnas, "estudiantes": filas,
        "promedio_final": round(statistics.mean(finales), 1) if finales else None,
        "reglas": {"mejor_intento": True, "peso_total": sum(t["peso"] for t in tareas)},
    }


def _validar_escala(escala: int) -> int:
    if escala not in ESCALAS:
        raise HTTPException(422, "La escala debe ser 100 o 10.")
    return escala


@router.get("/docente/grupos/{grupo_id}/notas")
def notas(grupo_id: str, escala: int = 100, usuario: dict = Depends(auth.requerir_docente)):
    _validar_escala(escala)
    with db.conexion() as con:
        g = _grupo_o_404(con, usuario, grupo_id)
        libro = libro_de_notas(con, grupo_id, escala)
    return {"grupo": {"id": g["id"], "nombre": g["nombre"]}, **libro}


@router.get("/docente/grupos/{grupo_id}/notas.csv")
def notas_csv(grupo_id: str, escala: int = 100, usuario: dict = Depends(auth.requerir_docente)):
    """El libro de notas para una hoja de cálculo: números en las celdas, vacío cuando la tarea no cuenta."""
    _validar_escala(escala)
    with db.conexion() as con:
        g = _grupo_o_404(con, usuario, grupo_id)
        libro = libro_de_notas(con, grupo_id, escala)
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow([_celda(x) for x in (
        "Estudiante", "Correo", *[f"{t['titulo']} (peso {t['peso']})" for t in libro["tareas"]], f"Nota final (sobre {escala})", "Tareas contadas",
    )])
    for e in libro["estudiantes"]:
        w.writerow([_celda(x) for x in (
            e["nombre"], e["correo"], *[e["celdas"][t["id"]]["nota"] for t in libro["tareas"]], e["final"], e["contadas"],
        )])
    w.writerow([_celda(x) for x in ("Promedio de la tarea", "", *[t["promedio"] for t in libro["tareas"]], libro["promedio_final"], "")])
    sin_acentos = unicodedata.normalize("NFKD", g["nombre"]).encode("ascii", "ignore").decode("ascii")
    nombre = re.sub(r"[^A-Za-z0-9_-]+", "-", sin_acentos).strip("-") or "grupo"
    return Response(
        content="﻿" + salida.getvalue(),  # BOM: Excel abre bien los acentos
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="notas-{nombre}.csv"'},
    )
