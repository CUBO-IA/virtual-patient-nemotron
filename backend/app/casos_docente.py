"""Casos clínicos creados por docentes (AGENTS.md §26).

Un caso del docente vive en la tabla `casos_docente` (no en `data/casos.json`), tiene id `x_<hex>` y NO entra al
sorteo aleatorio: solo se juega desde una tarea o examen de un grupo, o lo prueba su autor. Tiene la misma forma que
un caso de `casos.json`, así que el resto de la app (paciente, evaluación, pistas) lo usa sin cambios; no lleva
pruebas, plan, evolución ni signos vitales, por lo que esos módulos quedan apagados solos.

Nada de lo que escribe el docente se marca como validado: la revisión clínica queda en «docente» y la interfaz sigue
mostrando el aviso de contenido sin validar.
"""
import json
import re
import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import assign, auth, config, db
from .evaluate import _hit, norm

router = APIRouter(prefix="/api")

PREFIJO = "x_"
MAX_CASOS_POR_DOCENTE = 100
MIN_PERSONAS_COMPATIBLES = 5
MAX_CLAVES = 25  # palabras clave por pregunta esencial (los casos de la biblioteca llegan a ~15)
EDAD_MINIMA = 18  # las personas del dataset son adultas
# Palabras sueltas tan comunes que una clave con ellas casi siempre se activa sin querer (AGENTS.md §13)
CLAVES_GENERICAS = {"dolor", "pecho", "agua", "como", "cuando", "desde", "tiene", "tiempo", "algo", "mucho", "poco"}

REVISION = {
    "estado": "docente", "revisado_por": None, "fecha": None, "fuente": None,
    "observaciones": "Caso escrito por un docente. No ha pasado por revisión clínica de la plataforma.",
}


# --------------------------------------------------------------------------- modelo de entrada
# Pydantic solo vigila tipos y tamaños absurdos; las reglas del contenido y sus mensajes en español están en `validar`.

class ItemIn(BaseModel):
    texto: str = Field(default="", max_length=300)
    keywords: list[str] = Field(default_factory=list, max_length=40)
    pista: str | None = Field(default=None, max_length=300)


class DatoIn(BaseModel):
    tema: str = Field(default="", max_length=200)
    respuesta: str = Field(default="", max_length=600)


class DiferencialIn(BaseModel):
    nombre: str = Field(default="", max_length=200)
    alias: list[str] = Field(default_factory=list, max_length=20)


class RestriccionesIn(BaseModel):
    sexo: list[Literal["F", "M"]] = Field(default_factory=lambda: ["F", "M"])
    edad_min: int = Field(default=18, ge=0, le=200)
    edad_max: int = Field(default=70, ge=0, le=200)


class CasoIn(BaseModel):
    titulo: str = Field(default="", max_length=200)
    motivo_consulta: str = Field(default="", max_length=600)
    sintomas: list[str] = Field(default_factory=list, max_length=40)
    antecedentes: list[str] = Field(default_factory=list, max_length=40)
    habitos: list[str] = Field(default_factory=list, max_length=40)
    datos_si_pregunta: list[DatoIn] = Field(default_factory=list, max_length=40)
    restricciones: RestriccionesIn = Field(default_factory=RestriccionesIn)
    diagnostico: str = Field(default="", max_length=300)
    diagnostico_alias: list[str] = Field(default_factory=list, max_length=20)
    lista_verificacion: list[ItemIn] = Field(default_factory=list, max_length=40)
    banderas_rojas: list[ItemIn] = Field(default_factory=list, max_length=40)
    dificultad: int = Field(default=1, ge=1, le=3)
    diferenciales: list[DiferencialIn] = Field(default_factory=list, max_length=20)


# --------------------------------------------------------------------------- validación

def _una_linea(t: str) -> str:
    return " ".join((t or "").split())


def _limpio(datos: dict) -> dict:
    """Los mismos datos con los textos sin espacios de más, sin vacíos en las listas y con las claves normalizadas."""
    def lista(xs):
        return [_una_linea(x) for x in xs if _una_linea(x)]

    def item(i: dict, con_pista: bool) -> dict:
        claves = []
        for k in i.get("keywords", []):
            n = norm(k).strip()
            if n and n not in claves:
                claves.append(n)
        r = {"texto": _una_linea(i.get("texto", "")), "keywords": claves}
        if con_pista and _una_linea(i.get("pista") or ""):
            r["pista"] = _una_linea(i["pista"])
        return r

    r = datos.get("restricciones", {})
    return {
        "titulo": _una_linea(datos.get("titulo", "")),
        "motivo_consulta": _una_linea(datos.get("motivo_consulta", "")),
        "sintomas": lista(datos.get("sintomas", [])),
        "antecedentes": lista(datos.get("antecedentes", [])),
        "habitos": lista(datos.get("habitos", [])),
        "datos_si_pregunta": [
            {"tema": _una_linea(d.get("tema", "")), "respuesta": _una_linea(d.get("respuesta", ""))}
            for d in datos.get("datos_si_pregunta", []) if _una_linea(d.get("tema", "")) or _una_linea(d.get("respuesta", ""))
        ],
        "restricciones": {"sexo": sorted(set(r.get("sexo", []))), "edad_min": r.get("edad_min", 18), "edad_max": r.get("edad_max", 70)},
        "diagnostico": _una_linea(datos.get("diagnostico", "")),
        "diagnostico_alias": lista(datos.get("diagnostico_alias", [])),
        "lista_verificacion": [item(i, True) for i in datos.get("lista_verificacion", []) if _una_linea(i.get("texto", "")) or i.get("keywords")],
        "banderas_rojas": [item(i, False) for i in datos.get("banderas_rojas", []) if _una_linea(i.get("texto", "")) or i.get("keywords")],
        "dificultad": datos.get("dificultad", 1),
        "diferenciales": [
            {"nombre": _una_linea(d.get("nombre", "")), "alias": lista(d.get("alias", []))}
            for d in datos.get("diferenciales", []) if _una_linea(d.get("nombre", ""))
        ],
    }


def _aparece(nombre_norm: str, texto: str) -> bool:
    """¿El nombre aparece como palabras completas en el texto?"""
    return bool(nombre_norm.strip()) and nombre_norm in norm(texto)


def validar(datos: dict) -> tuple[dict, list[str], list[str]]:
    """Limpia el caso y devuelve (caso_limpio, errores, advertencias). Con errores no se guarda."""
    d = _limpio(datos)
    e: list[str] = []
    avisos: list[str] = []

    def largo(nombre: str, valor: str, minimo: int, maximo: int):
        if not (minimo <= len(valor) <= maximo):
            e.append(f"{nombre} debe tener entre {minimo} y {maximo} caracteres.")

    largo("El título", d["titulo"], 3, 80)
    largo("El motivo de consulta", d["motivo_consulta"], 5, 200)
    largo("El diagnóstico", d["diagnostico"], 3, 100)

    for campo, nombre, minimo, maximo in (("sintomas", "síntomas", 2, 12), ("antecedentes", "antecedentes", 0, 10), ("habitos", "hábitos", 0, 10)):
        n = len(d[campo])
        if not (minimo <= n <= maximo):
            e.append(f"Necesitas entre {minimo} y {maximo} {nombre} (hay {n}).")
        for t in d[campo]:
            if not (2 <= len(t) <= 160):
                e.append(f"Cada uno de los {nombre} debe tener entre 2 y 160 caracteres: «{t[:30]}».")
                break

    temas = set()
    if len(d["datos_si_pregunta"]) > 15:
        e.append("Puedes dar hasta 15 datos «si pregunta».")
    for x in d["datos_si_pregunta"]:
        if not x["tema"] or not x["respuesta"]:
            e.append("Cada dato «si pregunta» necesita el tema y la respuesta.")
            break
        if not (2 <= len(x["tema"]) <= 60) or not (2 <= len(x["respuesta"]) <= 240):
            e.append(f"En «{x['tema'][:30]}»: el tema va de 2 a 60 caracteres y la respuesta de 2 a 240.")
            break
        if norm(x["tema"]) in temas:
            e.append(f"El tema «{x['tema']}» está repetido.")
            break
        temas.add(norm(x["tema"]))

    # Restricciones: debe existir gente a quien asignar el caso
    r = d["restricciones"]
    if not r["sexo"]:
        e.append("Elige al menos un sexo para el paciente.")
    if r["edad_min"] < EDAD_MINIMA:
        e.append(f"La edad mínima es {EDAD_MINIMA} años: las personas del simulador son adultas.")
    elif r["edad_max"] > 100:
        e.append("La edad máxima es 100 años.")
    elif r["edad_min"] > r["edad_max"]:
        e.append("La edad mínima no puede ser mayor que la máxima.")
    elif r["sexo"]:
        try:
            personas, _ = assign._load()
        except FileNotFoundError:
            personas = []
        compatibles = [p for p in personas if p.get("sexo") in r["sexo"] and r["edad_min"] <= p.get("edad", -1) <= r["edad_max"]]
        if personas and len(compatibles) < MIN_PERSONAS_COMPATIBLES:
            e.append(f"Con ese sexo y esa edad hay solo {len(compatibles)} personas disponibles: amplía el rango (mínimo {MIN_PERSONAS_COMPATIBLES}).")

    # Diagnóstico y alias
    if len(d["diagnostico_alias"]) > 8:
        e.append("Puedes dar hasta 8 nombres alternativos del diagnóstico.")
    if any(not (2 <= len(a) <= 60) for a in d["diagnostico_alias"]):
        e.append("Cada nombre alternativo del diagnóstico debe tener entre 2 y 60 caracteres.")
    nombres = [x for x in [d["diagnostico"], *d["diagnostico_alias"]] if x]
    nombres_norm = [norm(x) for x in nombres]
    if not d["diagnostico_alias"]:
        avisos.append("Sin nombres alternativos, el estudiante solo acierta si escribe el diagnóstico completo. Agrega variantes («dengue», «DM2»…).")

    # El paciente nunca debe nombrar su enfermedad
    def sin_diagnostico(campo: str, textos: list[str]):
        for t in textos:
            if any(_aparece(n, t) for n in nombres_norm):
                e.append(f"{campo} menciona el diagnóstico («{t[:40]}»). El paciente no debe nombrar su enfermedad.")
                return

    sin_diagnostico("El motivo de consulta", [d["motivo_consulta"]])
    sin_diagnostico("Los síntomas", d["sintomas"])
    sin_diagnostico("Los antecedentes", d["antecedentes"])
    sin_diagnostico("Los hábitos", d["habitos"])
    sin_diagnostico("Los datos «si pregunta»", [x["tema"] for x in d["datos_si_pregunta"]] + [x["respuesta"] for x in d["datos_si_pregunta"]])

    # Listas de verificación y señales de alarma
    def revisar_items(nombre: str, singular: str, items: list[dict], minimo: int, maximo: int):
        if not (minimo <= len(items) <= maximo):
            e.append(f"Necesitas entre {minimo} y {maximo} {nombre} (hay {len(items)}).")
        for i, it in enumerate(items, start=1):
            etiqueta = f"{singular} {i}"
            if not (3 <= len(it["texto"]) <= 100):
                e.append(f"El texto de {etiqueta} debe tener entre 3 y 100 caracteres.")
            if not (1 <= len(it["keywords"]) <= MAX_CLAVES):
                e.append(f"{etiqueta[0].upper() + etiqueta[1:]} necesita entre 1 y {MAX_CLAVES} palabras clave (tiene {len(it['keywords'])}).")
            for k in it["keywords"]:
                if not (3 <= len(k) <= 40):
                    e.append(f"La palabra clave «{k}» de {etiqueta} debe tener entre 3 y 40 letras.")
                if any(n.strip() == k or _aparece(n, k) for n in nombres_norm):
                    e.append(f"La palabra clave «{k}» de {etiqueta} es el diagnóstico: las claves describen lo que se pregunta, no la enfermedad.")
                if k in CLAVES_GENERICAS:
                    avisos.append(f"La clave «{k}» de {etiqueta} es muy general y puede activarse sin querer.")
            if it.get("pista") and len(it["pista"]) > 200:
                e.append(f"La pista de {etiqueta} debe tener menos de 200 caracteres.")

    revisar_items("preguntas esenciales", "la pregunta esencial", d["lista_verificacion"], 3, 15)
    revisar_items("señales de alarma", "la señal de alarma", d["banderas_rojas"], 0, 8)
    if 3 <= len(d["lista_verificacion"]) < 5:
        avisos.append("Con menos de 5 preguntas esenciales la evaluación es poco informativa.")
    if not d["banderas_rojas"]:
        avisos.append("No hay señales de alarma: el 10 % del puntaje de las señales se otorga completo.")
    if not d["datos_si_pregunta"]:
        avisos.append("Sin datos «si pregunta», el paciente solo puede hablar de lo que escribiste en síntomas, antecedentes y hábitos.")

    # Diferenciales
    if len(d["diferenciales"]) > 6:
        e.append("Puedes dar hasta 6 diagnósticos diferenciales.")
    for x in d["diferenciales"]:
        if not (3 <= len(x["nombre"]) <= 80) or len(x["alias"]) > 5 or any(not (2 <= len(a) <= 60) for a in x["alias"]):
            e.append(f"El diferencial «{x['nombre'][:30]}» no es válido: nombre de 3 a 80 caracteres y hasta 5 alias de 2 a 60.")
            break
        if any(norm(c) == n for c in [x["nombre"], *x["alias"]] for n in nombres_norm):
            e.append(f"El diferencial «{x['nombre']}» coincide con el diagnóstico principal.")
            break
    return d, list(dict.fromkeys(e)), list(dict.fromkeys(avisos))


def probar_deteccion(items: list[dict], pregunta: str) -> list[str]:
    """Textos de los ítems que se activarían con esta pregunta del estudiante (misma lógica que la evaluación)."""
    texto = norm(pregunta)
    return [
        it["texto"] for it in items
        if [norm(k).strip() for k in it.get("keywords", []) if norm(k).strip()] and _hit(it.get("keywords", []), texto)
    ]


# --------------------------------------------------------------------------- del formulario al caso jugable

def armar_caso(caso_id: str, d: dict) -> dict:
    """Caso con la forma de `casos.json` a partir de los datos limpios del editor."""
    verificacion = [{"id": f"v{i}", "texto": it["texto"], "keywords": it["keywords"]} for i, it in enumerate(d["lista_verificacion"], start=1)]
    pistas = []
    for it, v in zip(d["lista_verificacion"], verificacion):
        texto = v["texto"].rstrip(".").lower()
        pistas.append({
            "item": v["id"],
            "nivel_1": f"Piensa en este aspecto de la consulta: {texto}.",
            "nivel_2": it.get("pista") or f"Pregunta por: {texto}.",
            "nivel_3": it.get("pista") or f"Pregunta directamente por «{texto}».",
        })
    return {
        "id": caso_id,
        "origen": "docente",
        "motivo_consulta": d["motivo_consulta"],
        "sintomas": d["sintomas"],
        "antecedentes": d["antecedentes"],
        "habitos": d["habitos"],
        "datos_si_pregunta": {x["tema"]: x["respuesta"] for x in d["datos_si_pregunta"]},
        "restricciones": {"sexo": d["restricciones"]["sexo"], "edad_min": d["restricciones"]["edad_min"], "edad_max": d["restricciones"]["edad_max"]},
        "diagnostico": d["diagnostico"],
        "diagnostico_alias": d["diagnostico_alias"],
        "lista_verificacion": verificacion,
        "banderas_rojas": [{"id": f"b{i}", "texto": it["texto"], "keywords": it["keywords"]} for i, it in enumerate(d["banderas_rojas"], start=1)],
        "pistas": pistas,
        "prevalencia": 2,
        "dificultad": d["dificultad"],
        "diferenciales": [{"nombre": x["nombre"], "alias": x["alias"] or [x["nombre"].lower()]} for x in d["diferenciales"]],
        "revision_clinica": dict(REVISION),
    }


def _activo() -> bool:
    return config.AUTH_MODE in ("opcional", "obligatoria")


def cargar(caso_id: str) -> dict | None:
    """Caso del docente por id, o None. Lo usan `assign.obtener_caso` y quienes restauran sesiones."""
    if not caso_id.startswith(PREFIJO) or not _activo():
        return None
    try:
        with db.conexion() as con:
            f = con.execute("SELECT id, datos FROM casos_docente WHERE id = ?", (caso_id,)).fetchone()
    except sqlite3.Error:
        return None
    return armar_caso(f["id"], json.loads(f["datos"])) if f else None


def es_visible_para(usuario: dict | None, caso_id: str) -> bool:
    """¿Este usuario puede usar el caso fuera de una tarea? Solo su autor y los administradores."""
    if not usuario:
        return False
    with db.conexion() as con:
        f = con.execute("SELECT docente_id FROM casos_docente WHERE id = ?", (caso_id,)).fetchone()
    return bool(f) and (usuario["rol"] == "admin" or f["docente_id"] == usuario["id"])


def exigir_visible(usuario: dict, caso_id: str | None) -> None:
    """404 si es un caso de otro docente (igual que si no existiera)."""
    if caso_id and caso_id.startswith(PREFIJO) and not es_visible_para(usuario, caso_id):
        raise HTTPException(404, "No encontré ese caso.")


def listar_asignables(usuario: dict) -> list[dict]:
    """Casos propios (no archivados) que el docente puede asignar."""
    with db.conexion() as con:
        filtro, args = ("", ()) if usuario["rol"] == "admin" else ("AND docente_id = ?", (usuario["id"],))
        filas = con.execute(f"SELECT id, datos FROM casos_docente WHERE archivado = 0 {filtro} ORDER BY actualizado_en DESC", args).fetchall()
    out = []
    for f in filas:
        d = json.loads(f["datos"])
        out.append({"id": f["id"], "nombre": d["diagnostico"], "titulo": d["titulo"], "dificultad": d["dificultad"], "propio": True})
    return out


# --------------------------------------------------------------------------- rutas

def _error_422(errores: list[str]):
    return HTTPException(422, detail={"mensaje": errores[0] if len(errores) == 1 else f"Hay {len(errores)} cosas por corregir.", "errores": errores})


def _propio_o_404(con, usuario: dict, caso_id: str):
    f = con.execute("SELECT * FROM casos_docente WHERE id = ?", (caso_id,)).fetchone()
    if not f or (usuario["rol"] != "admin" and f["docente_id"] != usuario["id"]):
        raise HTTPException(404, "No encontré ese caso.")  # uno ajeno responde igual que uno inexistente
    return f


def _en_uso(con, caso_id: str) -> int:
    return con.execute("SELECT COUNT(*) FROM asignaciones WHERE caso_id = ?", (caso_id,)).fetchone()[0]


def _resumen(con, f) -> dict:
    d = json.loads(f["datos"])
    return {
        "id": f["id"], "titulo": d["titulo"], "diagnostico": d["diagnostico"], "dificultad": d["dificultad"],
        "archivado": bool(f["archivado"]), "actualizado_en": f["actualizado_en"], "en_uso": _en_uso(con, f["id"]),
    }


@router.get("/docente/mis-casos")
def mis_casos(usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        filtro, args = ("", ()) if usuario["rol"] == "admin" else ("WHERE docente_id = ?", (usuario["id"],))
        filas = con.execute(f"SELECT * FROM casos_docente {filtro} ORDER BY archivado, actualizado_en DESC", args).fetchall()
        return {"casos": [_resumen(con, f) for f in filas], "maximo": MAX_CASOS_POR_DOCENTE}


@router.post("/docente/mis-casos/validar")
def validar_caso(body: CasoIn, usuario: dict = Depends(auth.requerir_docente)):
    """Revisa el caso sin guardarlo: errores (impiden guardar) y advertencias (se puede guardar)."""
    _, errores, avisos = validar(body.model_dump())
    return {"valido": not errores, "errores": errores, "advertencias": avisos}


class ProbarIn(BaseModel):
    items: list[ItemIn] = Field(max_length=40)
    pregunta: str = Field(max_length=500)


@router.post("/docente/mis-casos/probar-deteccion")
def probar_deteccion_ruta(body: ProbarIn, usuario: dict = Depends(auth.requerir_docente)):
    """Qué preguntas esenciales activaría una pregunta del estudiante, con las claves tal como están escritas ahora."""
    return {"detectadas": probar_deteccion([i.model_dump() for i in body.items], body.pregunta)}


def _contar_propios(con, usuario: dict) -> int:
    return con.execute("SELECT COUNT(*) FROM casos_docente WHERE docente_id = ?", (usuario["id"],)).fetchone()[0]


def _guardar_nuevo(usuario: dict, limpio: dict) -> str:
    cid = PREFIJO + db.nuevo_id()[:12]
    ahora = db.ahora()
    with db.conexion() as con:
        if _contar_propios(con, usuario) >= MAX_CASOS_POR_DOCENTE:
            raise HTTPException(409, f"Llegaste al límite de {MAX_CASOS_POR_DOCENTE} casos. Elimina alguno que no uses.")
        con.execute(
            "INSERT INTO casos_docente (id, docente_id, datos, archivado, creado_en, actualizado_en) VALUES (?,?,?,0,?,?)",
            (cid, usuario["id"], json.dumps(limpio, ensure_ascii=False), ahora, ahora),
        )
    return cid


@router.post("/docente/mis-casos")
def crear_caso(body: CasoIn, usuario: dict = Depends(auth.requerir_docente)):
    limpio, errores, avisos = validar(body.model_dump())
    if errores:
        raise _error_422(errores)
    cid = _guardar_nuevo(usuario, limpio)
    return {"id": cid, "advertencias": avisos}


def _publico(f, limpio: dict, avisos: list[str], con) -> dict:
    return {"id": f["id"], "caso": limpio, "archivado": bool(f["archivado"]), "en_uso": _en_uso(con, f["id"]), "advertencias": avisos}


@router.get("/docente/mis-casos/{caso_id}")
def ver_caso(caso_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        f = _propio_o_404(con, usuario, caso_id)
        datos = json.loads(f["datos"])
        _, _, avisos = validar(datos)
        return _publico(f, datos, avisos, con)


@router.put("/docente/mis-casos/{caso_id}")
def actualizar_caso(caso_id: str, body: CasoIn, usuario: dict = Depends(auth.requerir_docente)):
    limpio, errores, avisos = validar(body.model_dump())
    if errores:
        raise _error_422(errores)
    with db.conexion() as con:
        _propio_o_404(con, usuario, caso_id)
        con.execute("UPDATE casos_docente SET datos = ?, actualizado_en = ? WHERE id = ?",
                    (json.dumps(limpio, ensure_ascii=False), db.ahora(), caso_id))
    return {"id": caso_id, "advertencias": avisos}


class ArchivarIn(BaseModel):
    archivar: bool = True


@router.post("/docente/mis-casos/{caso_id}/archivar")
def archivar_caso(caso_id: str, body: ArchivarIn, usuario: dict = Depends(auth.requerir_docente)):
    """Un caso archivado ya no se ofrece al crear tareas; las tareas que ya lo usan siguen funcionando."""
    with db.conexion() as con:
        _propio_o_404(con, usuario, caso_id)
        con.execute("UPDATE casos_docente SET archivado = ? WHERE id = ?", (int(body.archivar), caso_id))
    return {"ok": True, "archivado": body.archivar}


@router.delete("/docente/mis-casos/{caso_id}")
def borrar_caso(caso_id: str, usuario: dict = Depends(auth.requerir_docente)):
    with db.conexion() as con:
        _propio_o_404(con, usuario, caso_id)
        if _en_uso(con, caso_id):
            raise HTTPException(409, "Una tarea usa este caso: no se puede eliminar. Archívalo para que no se ofrezca más.")
        hechas = con.execute("SELECT COUNT(*) FROM consultas WHERE caso_id = ?", (caso_id,)).fetchone()[0]
        if hechas:
            raise HTTPException(409, "Ya hay consultas hechas con este caso: no se puede eliminar. Archívalo.")
        con.execute("DELETE FROM casos_docente WHERE id = ?", (caso_id,))
    return {"ok": True}


@router.post("/docente/mis-casos/desde/{caso_base_id}")
def copiar_de_biblioteca(caso_base_id: str, usuario: dict = Depends(auth.requerir_docente)):
    """Copia un caso de la biblioteca como punto de partida editable. Solo se copia el contenido de la entrevista
    (no pruebas, plan, evolución ni signos vitales: esos no los puede editar un docente). Devuelve el borrador
    SIN guardar para que lo revise y lo guarde con `POST /docente/mis-casos`."""
    _, casos = assign._load()
    base = next((c for c in casos if c.get("id") == caso_base_id), None)
    if not base:
        raise HTTPException(404, "No encontré ese caso de la biblioteca.")
    pistas = {p["item"]: p for p in base.get("pistas", [])}
    borrador = {
        "titulo": f"Copia de {base['diagnostico']}"[:80],
        "motivo_consulta": base["motivo_consulta"],
        "sintomas": base["sintomas"], "antecedentes": base["antecedentes"], "habitos": base["habitos"],
        "datos_si_pregunta": [{"tema": k, "respuesta": v} for k, v in base["datos_si_pregunta"].items()],
        "restricciones": {"sexo": base["restricciones"]["sexo"], "edad_min": base["restricciones"]["edad_min"], "edad_max": base["restricciones"]["edad_max"]},
        "diagnostico": base["diagnostico"], "diagnostico_alias": base.get("diagnostico_alias", []),
        "lista_verificacion": [
            {"texto": i["texto"], "keywords": i["keywords"], "pista": (pistas.get(i["id"]) or {}).get("nivel_3")}
            for i in base["lista_verificacion"]
        ],
        "banderas_rojas": [{"texto": i["texto"], "keywords": i["keywords"]} for i in base["banderas_rojas"]],
        "dificultad": base.get("dificultad", 1),
        "diferenciales": [{"nombre": d["nombre"], "alias": d.get("alias", [])} for d in base.get("diferenciales", [])],
    }
    return {"caso": borrador}


@router.get("/docente/biblioteca")
def biblioteca(usuario: dict = Depends(auth.requerir_docente)):
    """Casos de la biblioteca de la plataforma que se pueden copiar."""
    _, casos = assign._load()
    return {"casos": [{"id": c["id"], "nombre": c["diagnostico"], "dificultad": c.get("dificultad", 1)} for c in casos]}
