"""Tareas y exámenes del docente (AGENTS.md §24).

Una asignación es una consulta que el docente pide a un grupo: con un caso fijo o al azar del nivel, un plazo, un
número de intentos y, si es examen, reglas más estrictas que el servidor hace cumplir (el cliente no decide nada):

- sin pistas y sin guía de anamnesis;
- tiempo límite para entrevistar (después de ese tiempo el chat se cierra y solo se puede entregar);
- «¿Por qué?» bloqueado hasta que cierre el plazo;
- opcionalmente, el estudiante no ve su resultado hasta que cierre el plazo (para que nadie comparta el diagnóstico).

Cada intento se reserva al EMPEZAR (aunque se abandone) con un INSERT atómico, así que no se pueden agotar los
intentos con peticiones simultáneas. Si el estudiante recarga la página a mitad de un intento, lo retoma sin gastar
otro. La calificación de una tarea es el mejor intento.
"""
import csv
import io
import json
import re
import statistics
import time
import unicodedata
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import assign, auth, casos_docente, cuentas, db, niveles, urgencias
from .docente import _celda, _fecha, _grupo_o_404
from .plazos import resultado_oculto as _resultado_oculto
from .plazos import ventana

router = APIRouter(prefix="/api")


# --------------------------------------------------------------------------- modelos

class AsignacionIn(BaseModel):
    titulo: str = Field(min_length=2, max_length=100)
    caso_id: str | None = Field(default=None, max_length=64)  # None: un caso al azar del nivel para cada estudiante
    nivel: int = Field(ge=1, le=3)
    modo: Literal["practica", "examen"] = "practica"
    abre_en: float | None = None
    cierra_en: float | None = None
    intentos_max: int = Field(default=1, ge=1, le=10)
    tiempo_limite_min: int | None = Field(default=None, ge=5, le=240)
    resultado_al_cierre: bool = False
    peso: int = Field(default=1, ge=1, le=100)  # peso en la nota final del grupo (AGENTS.md §28)


class AsignacionCambios(BaseModel):
    """Solo se puede cambiar lo que no altera el contenido de lo ya presentado (caso, nivel y tipo quedan fijos)."""
    titulo: str | None = Field(default=None, min_length=2, max_length=100)
    abre_en: float | None = None
    cierra_en: float | None = None
    intentos_max: int | None = Field(default=None, ge=1, le=10)
    tiempo_limite_min: int | None = Field(default=None, ge=5, le=240)
    resultado_al_cierre: bool | None = None
    peso: int | None = Field(default=None, ge=1, le=100)


# --------------------------------------------------------------------------- reglas

def sigue_abierta(asignacion_id: str | None) -> bool:
    """¿Todavía no cerró el plazo? (Una tarea que ya no existe cuenta como cerrada.)"""
    if not asignacion_id:
        return False
    with db.conexion() as con:
        a = con.execute("SELECT abre_en, cierra_en FROM asignaciones WHERE id = ?", (asignacion_id,)).fetchone()
    return bool(a) and ventana(a) != "cerrada"


def reglas_examen(cfg_nivel: dict) -> dict:
    """Configuración de nivel de un examen: el del nivel, pero sin pistas ni guía de anamnesis."""
    cfg = dict(cfg_nivel)
    cfg["guia_anamnesis"] = False
    cfg["pistas"] = {"permitidas": False, "penalizacion": 0, "max": 0}
    return cfg


def es_de_urgencias(caso_id: str | None) -> bool:
    """¿La tarea es de un caso del modo urgencias? (Sus ids empiezan por `u_`.)"""
    return bool(caso_id) and caso_id.startswith("u_")


def _validar(datos: dict, modo: str, nivel: int, caso_id: str | None, ahora: float | None = None) -> None:
    abre, cierra = datos.get("abre_en"), datos.get("cierra_en")
    if abre is not None and cierra is not None and cierra <= abre:
        raise HTTPException(422, "La fecha de cierre debe ser posterior a la de apertura.")
    if "cierra_en" in datos and cierra is not None and cierra <= (db.ahora() if ahora is None else ahora):
        raise HTTPException(422, "La fecha de cierre ya pasó.")
    if datos.get("tiempo_limite_min") and modo != "examen":
        raise HTTPException(422, "El tiempo límite es solo para exámenes.")
    if es_de_urgencias(caso_id):
        caso = urgencias.buscar_caso(caso_id)
        if not caso:
            raise HTTPException(422, "No existe ese caso de urgencias.")
        if not urgencias.habilitado(caso):
            raise HTTPException(422, "Urgencias no está disponible en este servidor: sus casos no tienen revisión clínica.")
        if datos.get("tiempo_limite_min"):
            raise HTTPException(422, "En urgencias el reloj lo fija el caso (3 minutos): no pongas tiempo límite.")
        return
    if caso_id:
        caso = assign.obtener_caso(caso_id)
        if not caso:
            raise HTTPException(422, "No existe ese caso.")
        maximo = niveles.obtener_nivel(nivel).get("casos", {}).get("dificultad_max", 3)
        if caso.get("dificultad", 1) > maximo:
            raise HTTPException(422, f"Ese caso es demasiado difícil para el nivel {nivel}: elige un nivel más alto.")


def _publica(a, extra: dict | None = None) -> dict:
    d = {
        "id": a["id"], "grupo_id": a["grupo_id"], "titulo": a["titulo"], "caso_id": a["caso_id"], "nivel": a["nivel"],
        "modo": a["modo"], "abre_en": a["abre_en"], "cierra_en": a["cierra_en"], "intentos_max": a["intentos_max"],
        "tiempo_limite_min": a["tiempo_limite_min"], "resultado_al_cierre": bool(a["resultado_al_cierre"]),
        "estado": ventana(a), "peso": a["peso"], "tipo": "urgencias" if es_de_urgencias(a["caso_id"]) else "consulta",
    }
    return {**d, **(extra or {})}


# --------------------------------------------------------------------------- intentos (los usa main.crear_sesion)

def validar_inicio(usuario: dict, asignacion_id: str):
    """La tarea que el estudiante quiere empezar, o un error claro. Debe ser de un grupo suyo y estar abierta."""
    with db.conexion() as con:
        a = con.execute(
            "SELECT a.*, g.archivado AS grupo_archivado FROM asignaciones a JOIN grupos g ON g.id = a.grupo_id "
            "JOIN miembros m ON m.grupo_id = g.id AND m.usuario_id = ? WHERE a.id = ?",
            (usuario["id"], asignacion_id),
        ).fetchone()
    if not a or a["grupo_archivado"]:
        raise HTTPException(404, "No encontré esa tarea.")
    estado = ventana(a)
    if estado == "proximamente":
        raise HTTPException(409, "Esta tarea todavía no abre.")
    if estado == "cerrada":
        raise HTTPException(409, "El plazo de esta tarea ya cerró.")
    return a


def intento_en_curso(usuario_id: str, asignacion_id: str) -> str | None:
    with db.conexion() as con:
        f = con.execute(
            "SELECT sesion_id FROM intentos WHERE asignacion_id = ? AND usuario_id = ? AND terminado_en IS NULL "
            "ORDER BY iniciado_en DESC LIMIT 1",
            (asignacion_id, usuario_id),
        ).fetchone()
    return f["sesion_id"] if f else None


def reservar_intento(sesion_id: str, asignacion_id: str, usuario_id: str, intentos_max: int) -> None:
    """Gasta un intento de forma atómica; 409 si ya no quedan."""
    with db.conexion() as con:
        cur = con.execute(
            "INSERT INTO intentos (sesion_id, asignacion_id, usuario_id, iniciado_en) SELECT ?, ?, ?, ? "
            "WHERE (SELECT COUNT(*) FROM intentos WHERE asignacion_id = ? AND usuario_id = ?) < ?",
            (sesion_id, asignacion_id, usuario_id, db.ahora(), asignacion_id, usuario_id, intentos_max),
        )
        if cur.rowcount == 0:
            raise HTTPException(409, "Ya usaste todos tus intentos de esta tarea.")


def liberar_intento(sesion_id: str) -> None:
    with db.conexion() as con:
        con.execute("DELETE FROM intentos WHERE sesion_id = ?", (sesion_id,))


def descripcion_de_sesion(s) -> dict | None:
    """Lo que el cliente necesita saber de la tarea de una sesión (nada del contenido del caso)."""
    if not s.asignacion_id:
        return None
    with db.conexion() as con:
        a = con.execute("SELECT titulo, modo, cierra_en FROM asignaciones WHERE id = ?", (s.asignacion_id,)).fetchone()
    restante = None if not s.limite_seg else max(0, int(s.limite_seg - (time.time() - s.creada_en)))
    return {
        "id": s.asignacion_id, "titulo": a["titulo"] if a else "Tarea", "modo": a["modo"] if a else "practica",
        "examen": s.examen, "limite_seg": s.limite_seg, "restante_seg": restante,
        "resultado_diferido": s.resultado_diferido, "cierra_en": a["cierra_en"] if a else None,
    }


# --------------------------------------------------------------------------- estudiante

@router.get("/mis-tareas")
def mis_tareas(usuario: dict = Depends(auth.requerir_usuario)):
    with db.conexion() as con:
        filas = con.execute(
            "SELECT a.*, g.nombre AS grupo, d.nombre AS docente FROM asignaciones a JOIN grupos g ON g.id = a.grupo_id "
            "JOIN usuarios d ON d.id = g.docente_id JOIN miembros m ON m.grupo_id = g.id AND m.usuario_id = ? "
            "WHERE g.archivado = 0 ORDER BY COALESCE(a.cierra_en, 9e15), a.creada_en DESC",
            (usuario["id"],),
        ).fetchall()
        tareas = []
        for a in filas:
            usados = con.execute(
                "SELECT COUNT(*) FROM intentos WHERE asignacion_id = ? AND usuario_id = ?", (a["id"], usuario["id"])
            ).fetchone()[0]
            mejor = con.execute(
                "SELECT id, puntaje, aprobado, diagnostico_correcto FROM consultas WHERE asignacion_id = ? AND usuario_id = ? "
                "ORDER BY puntaje DESC, terminada_en DESC LIMIT 1",
                (a["id"], usuario["id"]),
            ).fetchone()
            en_curso = con.execute(
                "SELECT 1 FROM intentos WHERE asignacion_id = ? AND usuario_id = ? AND terminado_en IS NULL", (a["id"], usuario["id"])
            ).fetchone()
            estado = ventana(a)
            oculto = _resultado_oculto(a)
            tareas.append(_publica(a, {
                "grupo": a["grupo"], "docente": a["docente"], "intentos_usados": usados, "entregada": bool(mejor),
                "en_curso": bool(en_curso),
                "puede_empezar": estado == "abierta" and (usados < a["intentos_max"] or bool(en_curso)),
                "resultado_oculto": bool(mejor) and oculto,
                "resultado": None if (not mejor or oculto) else {
                    "consulta_id": mejor["id"], "puntaje": mejor["puntaje"], "aprobado": bool(mejor["aprobado"]),
                    "diagnostico_correcto": None if mejor["diagnostico_correcto"] is None else bool(mejor["diagnostico_correcto"]),
                },
            }))
    return {"tareas": tareas}


@router.get("/mis-consultas/{consulta_id}")
def mi_consulta(consulta_id: str, usuario: dict = Depends(auth.requerir_usuario)):
    """Detalle de un resultado propio (qué preguntó y qué no). Una tarea con resultado al cierre no lo da antes."""
    with db.conexion() as con:
        c = con.execute("SELECT * FROM consultas WHERE id = ? AND usuario_id = ?", (consulta_id, usuario["id"])).fetchone()
        if not c:
            raise HTTPException(404, "No encontré esa consulta.")
        if c["asignacion_id"]:
            a = con.execute("SELECT * FROM asignaciones WHERE id = ?", (c["asignacion_id"],)).fetchone()
            if a and _resultado_oculto(a):
                raise HTTPException(409, "Tu resultado se publica cuando cierre el plazo de la tarea.")
    d = json.loads(c["detalle"])
    return {
        "id": c["id"], "caso": cuentas.nombre_de_caso(c["caso_id"]), "modo": c["modo"], "nivel": c["nivel"],
        "puntaje": c["puntaje"], "aprobado": bool(c["aprobado"]), "terminada_en": c["terminada_en"],
        "diagnostico_estudiante": d.get("diagnostico_estudiante"), "diagnostico_real": d.get("diagnostico_real"),
        "cumplidos": d.get("cumplidos", []), "faltantes": d.get("faltantes", []),
        "banderas_faltantes": d.get("banderas_faltantes", []), "tiempo_agotado": bool(d.get("tiempo_agotado")),
    }


# --------------------------------------------------------------------------- docente

def _asignacion_o_404(con, usuario: dict, asignacion_id: str):
    a = con.execute("SELECT * FROM asignaciones WHERE id = ?", (asignacion_id,)).fetchone()
    if not a:
        raise HTTPException(404, "No encontré esa tarea.")
    _grupo_o_404(con, usuario, a["grupo_id"])  # 404 también si el grupo es de otro docente
    return a


@router.get("/docente/casos")
def casos_disponibles(usuario: dict = Depends(auth.requerir_docente)):
    """Casos que se pueden asignar (el docente sí ve el diagnóstico)."""
    _, casos = assign._load()
    base = [{"id": c["id"], "nombre": c["diagnostico"], "dificultad": c.get("dificultad", 1)} for c in casos]
    if urgencias.disponible():  # solo si el modo está habilitado en este servidor
        base += [
            {"id": c["id"], "nombre": c["diagnostico"], "dificultad": None, "tipo": "urgencias"}
            for c in urgencias.cargar_casos() if urgencias.habilitado(c)
        ]
    return {"casos": base + casos_docente.listar_asignables(usuario)}


@router.get("/docente/grupos/{grupo_id}/asignaciones")
def listar_asignaciones(grupo_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        _grupo_o_404(con, usuario, grupo_id)
        total = con.execute("SELECT COUNT(*) FROM miembros WHERE grupo_id = ?", (grupo_id,)).fetchone()[0]
        filas = con.execute("SELECT * FROM asignaciones WHERE grupo_id = ? ORDER BY creada_en DESC", (grupo_id,)).fetchall()
        res = []
        for a in filas:
            entregas = con.execute(
                "SELECT COUNT(DISTINCT c.usuario_id) FROM consultas c JOIN miembros m ON m.usuario_id = c.usuario_id "
                "AND m.grupo_id = ? WHERE c.asignacion_id = ?", (grupo_id, a["id"]),
            ).fetchone()[0]
            res.append(_publica(a, {"entregaron": entregas, "estudiantes": total}))
    return {"asignaciones": res}


@router.post("/docente/grupos/{grupo_id}/asignaciones")
def crear_asignacion(grupo_id: str, body: AsignacionIn, usuario: dict = Depends(auth.requerir_docente)):
    datos = body.model_dump()
    casos_docente.exigir_visible(usuario, body.caso_id)
    _validar(datos, body.modo, body.nivel, body.caso_id)
    aid = db.nuevo_id()
    with db.conexion() as con:
        _grupo_o_404(con, usuario, grupo_id)
        con.execute(
            "INSERT INTO asignaciones (id, grupo_id, titulo, caso_id, nivel, modo, abre_en, cierra_en, intentos_max, "
            "tiempo_limite_min, resultado_al_cierre, creada_por, creada_en, peso) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, grupo_id, " ".join(body.titulo.split()), body.caso_id, 1 if es_de_urgencias(body.caso_id) else body.nivel, body.modo, body.abre_en, body.cierra_en,
             body.intentos_max, body.tiempo_limite_min, int(body.resultado_al_cierre), usuario["id"], db.ahora(), body.peso),
        )
        a = con.execute("SELECT * FROM asignaciones WHERE id = ?", (aid,)).fetchone()
    return {"asignacion": _publica(a)}


@router.get("/docente/asignaciones/{asignacion_id}")
def ver_asignacion(asignacion_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        a = _asignacion_o_404(con, usuario, asignacion_id)
        miembros = con.execute(
            "SELECT u.id, u.nombre, u.email FROM miembros m JOIN usuarios u ON u.id = m.usuario_id WHERE m.grupo_id = ? ORDER BY u.nombre",
            (a["grupo_id"],),
        ).fetchall()
        intentos = {r["usuario_id"]: r["n"] for r in con.execute(
            "SELECT usuario_id, COUNT(*) AS n FROM intentos WHERE asignacion_id = ? GROUP BY usuario_id", (asignacion_id,))}
        consultas = con.execute(
            "SELECT usuario_id, puntaje, terminada_en, detalle FROM consultas WHERE asignacion_id = ? ORDER BY terminada_en",
            (asignacion_id,),
        ).fetchall()
    por_usuario: dict[str, list] = {}
    for c in consultas:
        por_usuario.setdefault(c["usuario_id"], []).append(c)
    estudiantes, mejores = [], []
    for m in miembros:
        mias = por_usuario.get(m["id"], [])
        mejor = max((c["puntaje"] for c in mias), default=None)
        if mejor is not None:
            mejores.append(mejor)
        estudiantes.append({
            "id": m["id"], "nombre": m["nombre"], "correo": m["email"], "intentos": intentos.get(m["id"], 0),
            "estado": "entregado" if mias else ("en_curso" if intentos.get(m["id"]) else "sin_iniciar"),
            "mejor": mejor, "ultimo": mias[-1]["puntaje"] if mias else None,
            "entregado_en": mias[-1]["terminada_en"] if mias else None,
            "tiempo_agotado": any(json.loads(c["detalle"]).get("tiempo_agotado") for c in mias),
        })
    return {
        "asignacion": _publica(a),
        "caso": cuentas.nombre_de_caso(a["caso_id"]) if a["caso_id"] else None,
        "estudiantes": estudiantes,
        "resumen": {
            "estudiantes": len(estudiantes), "entregaron": len(mejores),
            "sin_iniciar": sum(1 for e in estudiantes if e["estado"] == "sin_iniciar"),
            "promedio": round(statistics.mean(mejores), 1) if mejores else None,
        },
    }


@router.patch("/docente/asignaciones/{asignacion_id}")
def cambiar_asignacion(asignacion_id: str, body: AsignacionCambios, usuario: dict = Depends(auth.requerir_docente)):
    cambios = body.model_dump(exclude_unset=True)
    if any(k in cambios and cambios[k] is None for k in ("titulo", "intentos_max", "resultado_al_cierre", "peso")):
        raise HTTPException(422, "El título, los intentos, el peso y la publicación del resultado no pueden quedar vacíos.")
    with db.conexion() as con:
        a = _asignacion_o_404(con, usuario, asignacion_id)
        final = {**dict(a), **cambios}
        _validar({k: cambios[k] for k in ("abre_en", "cierra_en", "tiempo_limite_min") if k in cambios}, a["modo"], a["nivel"], None)
        if es_de_urgencias(a["caso_id"]) and cambios.get("tiempo_limite_min"):
            raise HTTPException(422, "En urgencias el reloj lo fija el caso: no se puede poner tiempo límite.")
        if final["abre_en"] is not None and final["cierra_en"] is not None and final["cierra_en"] <= final["abre_en"]:
            raise HTTPException(422, "La fecha de cierre debe ser posterior a la de apertura.")
        if "titulo" in cambios:
            cambios["titulo"] = " ".join(cambios["titulo"].split())
        if "resultado_al_cierre" in cambios:
            cambios["resultado_al_cierre"] = int(bool(cambios["resultado_al_cierre"]))
        if cambios:
            sets = ", ".join(f"{k} = ?" for k in cambios)  # las claves vienen del modelo, no del cliente
            con.execute(f"UPDATE asignaciones SET {sets} WHERE id = ?", (*cambios.values(), asignacion_id))
        a = con.execute("SELECT * FROM asignaciones WHERE id = ?", (asignacion_id,)).fetchone()
    return {"asignacion": _publica(a)}


@router.post("/docente/asignaciones/{asignacion_id}/cerrar")
def cerrar_asignacion(asignacion_id: str, usuario: dict = Depends(auth.requerir_docente)):
    """Cierra el plazo ahora: nadie puede empezar y se publican los resultados que estaban diferidos."""
    with db.conexion() as con:
        _asignacion_o_404(con, usuario, asignacion_id)
        con.execute("UPDATE asignaciones SET cierra_en = ? WHERE id = ?", (db.ahora(), asignacion_id))
        a = con.execute("SELECT * FROM asignaciones WHERE id = ?", (asignacion_id,)).fetchone()
    return {"asignacion": _publica(a)}


@router.delete("/docente/asignaciones/{asignacion_id}")
def borrar_asignacion(asignacion_id: str, usuario: dict = Depends(auth.requerir_docente)):
    """Solo se borra una tarea que nadie ha empezado; si ya hay intentos se cierra en su lugar."""
    with db.conexion() as con:
        _asignacion_o_404(con, usuario, asignacion_id)
        if con.execute("SELECT 1 FROM intentos WHERE asignacion_id = ? LIMIT 1", (asignacion_id,)).fetchone():
            raise HTTPException(409, "Ya hay estudiantes que la empezaron: ciérrala en lugar de borrarla.")
        con.execute("DELETE FROM asignaciones WHERE id = ?", (asignacion_id,))
    return {"ok": True}


@router.get("/docente/asignaciones/{asignacion_id}/resultados.csv")
def exportar_asignacion(asignacion_id: str, usuario: dict = Depends(auth.requerir_docente)):
    datos = ver_asignacion(asignacion_id, usuario)
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow(["Estudiante", "Correo", "Estado", "Intentos", "Mejor puntaje", "Último puntaje", "Fuera de tiempo", "Entregado (UTC)"])
    estados = {"entregado": "entregado", "en_curso": "en curso", "sin_iniciar": "sin iniciar"}
    for e in datos["estudiantes"]:
        w.writerow([_celda(x) for x in (
            e["nombre"], e["correo"], estados[e["estado"]], e["intentos"], e["mejor"], e["ultimo"],
            "sí" if e["tiempo_agotado"] else "", _fecha(e["entregado_en"]),
        )])
    sin_acentos = unicodedata.normalize("NFKD", datos["asignacion"]["titulo"]).encode("ascii", "ignore").decode("ascii")
    nombre = re.sub(r"[^A-Za-z0-9_-]+", "-", sin_acentos).strip("-") or "tarea"
    return Response(
        content="﻿" + salida.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="tarea-{nombre}.csv"'},
    )
