"""Evaluación: palabras clave sobre lo que PREGUNTÓ el estudiante + diagnóstico + feedback del LLM.

Las keywords se comparan como prefijo de palabra sobre texto sin tildes ni mayúsculas
("viaj" detecta "viajó", "viajado"). Limitación conocida: es una heurística; no entiende
negaciones ni paráfrasis lejanas.

Con los módulos de SEGUIMIENTO.md activos, el puntaje también incluye las pruebas pedidas y el
plan de tratamiento. Todo es determinista: el modelo solo redacta la retroalimentación.
"""
import math
import re
import unicodedata
from functools import lru_cache

from . import config, llm, prompts, rag, seguimiento, signos
from .sessions import Session
from .texto import limpiar_texto_modelo

PESOS_POR_DEFECTO = {"checklist": 60, "diagnostico": 30, "banderas": 10, "diferenciales": 0}
COMPONENTES = ("checklist", "diagnostico", "banderas", "diferenciales", "pruebas", "plan")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return f" {text.strip()} "


SUFIJOS = [
    "amientos", "imientos", "amiento", "imiento", "aciones", "iciones", "acion", "icion",
    "ando", "iendo", "ados", "idos", "adas", "idas", "ado", "ido", "ada", "ida",
    "ar", "er", "ir", "es", "as", "os", "an", "en", "a", "e", "o", "s"
]
EQUIV = {"del": "de", "al": "a"}


@lru_cache(maxsize=8192)
def _raiz(w: str) -> str:
    if len(w) <= 4:
        return w
    for s in SUFIJOS:
        if w.endswith(s) and len(w) - len(s) >= 4:
            return w[: -len(s)]
    return w


@lru_cache(maxsize=65536)
def _tok_coincide(k: str, t: str) -> bool:
    if k == t or t.startswith(k):  # comportamiento actual
        return True
    if len(k) <= 4 or len(t) <= 4:
        return False
    rk, rt = _raiz(k), _raiz(t)
    return (
        len(rk) >= 4
        and len(rt) >= 4
        and abs(len(rk) - len(rt)) <= 4
        and (rk.startswith(rt) or rt.startswith(rk))
    )


@lru_cache(maxsize=4096)
def _clave_tokens(k: str) -> tuple[str, ...]:
    return tuple(EQUIV.get(p, p) for p in norm(k).split())


def _hit(keywords: list[str], texto: str) -> bool:
    palabras = [EQUIV.get(p, p) for p in texto.split()]
    for k in keywords:
        clave = _clave_tokens(k)
        if clave and any(
            all(_tok_coincide(clave[j], palabras[i + j]) for j in range(len(clave)))
            for i in range(len(palabras) - len(clave) + 1)
        ):
            return True
    return False


NEGADORES = {"no", "ni", "nunca", "tampoco", "descarto", "descartado", "descartada", "descartar"}
VENTANA_NEGACION = 4  # palabras previas al alias que se revisan
MAX_DIAGNOSTICOS_EN_RESPUESTA = 2  # con más de 2 diagnósticos distintos se trata de una lista «a ver si acierto»


def _presente(alias_norm: str, texto_norm: str) -> bool:
    """¿El alias (normalizado, con espacios en los bordes) aparece como palabra completa y sin negarse?

    «no creo que sea dengue» o «descarto dengue» no cuentan. Es una heurística: mira las 4 palabras
    anteriores al alias.
    """
    inicio = texto_norm.find(alias_norm)
    while inicio != -1:
        previas = texto_norm[:inicio].split()[-VENTANA_NEGACION:]
        if not any(p in NEGADORES for p in previas):
            return True
        inicio = texto_norm.find(alias_norm, inicio + 1)
    return False


def _clausulas(texto: str) -> list[str]:
    """Trozos de la respuesta separados por coma, punto y coma, punto o salto de línea, ya normalizados.

    La negación solo afecta a su propia cláusula: «no es gripe, es dengue» sigue diciendo dengue.
    """
    return [norm(c) for c in re.split(r"[,;.\n]+", texto) if c.strip()]


def _diagnosticos_distintos(clausulas: list[str]) -> int:
    """Cuántos casos distintos de casos.json tienen su diagnóstico (o un alias) en la respuesta."""
    from . import assign  # import local: assign no depende de evaluate

    try:
        _, casos = assign._load()
    except FileNotFoundError:
        return 0
    return sum(
        1 for c in casos
        if any(_presente(norm(a), cl) for cl in clausulas for a in [c["diagnostico"], *c.get("diagnostico_alias", [])])
    )


def _alias_principales_efectivos(caso: dict, texto_norm: str) -> list[str]:
    """Alias del diagnóstico principal presentes en el texto (ya normalizado).

    Un alias que forma parte de un diferencial más específico NO cuenta: «diabetes» dentro de
    «diabetes insípida» no convierte a ese texto en el diagnóstico principal (diabetes mellitus).
    """
    principales = [caso["diagnostico"]] + caso.get("diagnostico_alias", [])
    coinciden = [a for a in principales if _presente(norm(a), texto_norm)]
    if not coinciden:
        return []
    alias_dif = [
        a
        for d in caso.get("diferenciales", [])
        for a in [d.get("nombre", "")] + d.get("alias", [])
        if a and norm(a) in texto_norm
    ]
    return [a for a in coinciden if not any(norm(a) in norm(da) and norm(a) != norm(da) for da in alias_dif)]


def _diagnostico_correcto(caso: dict, dx_estudiante: str) -> bool:
    # palabra completa (norm agrega espacios en los bordes)
    clausulas = _clausulas(dx_estudiante) or [norm(dx_estudiante)]
    if _diagnosticos_distintos(clausulas) > MAX_DIAGNOSTICOS_EN_RESPUESTA:
        return False  # lista de varios diagnósticos: no es una conclusión
    return any(_alias_principales_efectivos(caso, cl) for cl in clausulas)


def _feedback_base(correcto: bool, caso: dict, faltantes: list[str], banderas_faltantes: list[str]) -> str:
    partes = [
        "Diagnóstico correcto." if correcto else f"El diagnóstico real era: {caso['diagnostico']}.",
    ]
    if faltantes:
        partes.append("Te faltó explorar: " + "; ".join(faltantes) + ".")
    if banderas_faltantes:
        partes.append("Señales de alarma que no preguntaste: " + "; ".join(banderas_faltantes) + ".")
    if not faltantes and not banderas_faltantes:
        partes.append("Cubriste todos los temas clave de la entrevista.")
    return " ".join(partes)


def _feedback_modulos(pruebas: dict | None, plan: dict | None) -> str:
    """Frases deterministas sobre pruebas y plan. Las alertas de seguridad van primero."""
    partes = []
    if plan and plan["alertas_seguridad"]:
        partes.append("ALERTA DE SEGURIDAD: " + " ".join(plan["alertas_seguridad"]))
    if pruebas:
        if pruebas["esenciales_faltantes"]:
            partes.append("Pruebas esenciales que no pediste: " + "; ".join(pruebas["esenciales_faltantes"]) + ".")
        if pruebas["innecesarias"]:
            partes.append("Pruebas sin indicación en este caso: " + "; ".join(pruebas["innecesarias"]) + ".")
    if plan:
        if plan["medicamentos_faltantes"]:
            partes.append("Medicamentos que faltaban en el plan: " + "; ".join(plan["medicamentos_faltantes"]) + ".")
        if plan["disposicion"]["veredicto"] == "insuficiente":
            partes.append("La disposición elegida no era suficiente para este caso.")
        if plan["indicaciones"]["faltantes"]:
            partes.append("Indicaciones esenciales que faltaron: " + "; ".join(plan["indicaciones"]["faltantes"]) + ".")
    return " ".join(partes)


def _texto_modulos_para_llm(pruebas: dict | None, plan: dict | None) -> str:
    """Listas ya calculadas que el modelo puede usar. No debe salirse de ellas."""
    lineas = []
    if pruebas:
        lineas.append("Pruebas solicitadas: " + ("; ".join(f"{s['nombre']} ({s['pertinencia']})" for s in pruebas["solicitadas"]) or "ninguna") + ".")
        lineas.append("Pruebas esenciales no solicitadas: " + ("; ".join(pruebas["esenciales_faltantes"]) or "ninguna") + ".")
    if plan:
        lineas.append("Medicamentos recetados: " + ("; ".join(f"{m['nombre']} ({m['veredicto']}" + (f": {m['nota']}" if m.get("nota") else "") + ")" for m in plan["medicamentos"]) or "ninguno") + ".")
        lineas.append("Medicamentos adecuados que faltaron: " + ("; ".join(plan["medicamentos_faltantes"]) or "ninguno") + ".")
        lineas.append(f"Disposición elegida: {plan['disposicion']['texto']} ({plan['disposicion']['veredicto']}).")
        lineas.append("Indicaciones esenciales que faltaron: " + ("; ".join(plan["indicaciones"]["faltantes"]) or "ninguna") + ".")
        lineas.append("Alertas de seguridad: " + ("; ".join(plan["alertas_seguridad"]) or "ninguna") + ".")
    return "\n".join(lineas)


MAX_CHARS_CITA = 450


async def _citas_relevantes(caso: dict, dx_estudiante: str) -> list[dict]:
    """Fragmentos de guía para mostrar bajo la evaluación: solo los relevantes (umbral de distancia), sin
    bibliografía y recortados. Los fragmentos crudos miden hasta ~2.800 caracteres de texto de PDF."""
    from . import explicar  # import local: explicar usa rag/llm, no evaluate

    crudas = await rag.consultar(
        caso.get("guia_ref"), query=f"{caso['diagnostico']} {dx_estudiante}", top_k=3, max_distancia=config.RAG_MAX_DISTANCIA
    )
    citas = []
    for c in crudas or []:
        frag = (c.get("fragmento") or "").strip()
        if not frag or explicar._BIBLIOGRAFIA.search(frag):
            continue
        frag = re.sub(r"\s+", " ", frag)
        if len(frag) > MAX_CHARS_CITA:
            corte = frag[:MAX_CHARS_CITA].rsplit(" ", 1)[0].rstrip(" ,;:-")
            frag = corte + "…"
        citas.append({"fuente": c.get("fuente", "Guía clínica"), "fragmento": frag})
    return citas[:2]


def _feedback_desviado(texto: str) -> bool:
    listas = re.findall(r"(?m)^\s*(?:[-*+]\s+|\d+[.)]\s+)", texto or "")
    return bool(re.search(r"(?m)^\s*#{1,6}\s", texto or "")) or len(texto or "") > 900 or len(listas) >= 3


def _aciertos_diferenciales(caso: dict, dx_estudiante: str, diferenciales: list[str]) -> list[str]:
    """Evalúa los diagnósticos diferenciales ingresados por el estudiante contra los del caso.

    Un diferencial es acertado si su texto normalizado contiene (palabra completa) algún alias
    de un elemento de caso['diferenciales'], no se ha contado ya, y no repite el diagnóstico principal.
    """
    if not diferenciales or not caso.get("diferenciales"):
        return []

    acertados = []
    elementos_contados = set()

    for d_user in diferenciales:
        if not d_user or not isinstance(d_user, str) or not d_user.strip():
            continue
        norm_user = norm(d_user)
        # El diagnóstico principal no puede puntuar también como diferencial
        if _alias_principales_efectivos(caso, norm_user):
            continue

        for elem in caso.get("diferenciales", []):
            elem_nom = elem.get("nombre", "")
            if elem_nom in elementos_contados:
                continue
            aliases = [elem_nom] + elem.get("alias", [])
            if any(norm(a) in norm_user for a in aliases):
                acertados.append(elem_nom)
                elementos_contados.add(elem_nom)
                break

    return acertados


def _redondear(x: float) -> int:
    """Redondeo escolar (0,5 sube). `round()` de Python va al par más cercano: round(0.5) == 0, round(2.5) == 2."""
    return int(math.floor(x + 0.5))


def _reescalar(base: dict, excluir: set[str]) -> dict:
    """Reparte a 100 los pesos de los componentes que aplican; los excluidos quedan en 0."""
    conservados = {k: float(v) for k, v in base.items() if k not in excluir}
    total = sum(conservados.values())
    factor = (100.0 / total) if total > 0 else 1.0
    pesos = {k: conservados.get(k, 0.0) * factor for k in COMPONENTES}
    return pesos


async def evaluar(
    session: Session,
    dx_estudiante: str,
    diferenciales_estudiante: list[str] | None = None,
    plan_estudiante: dict | None = None,
) -> dict:
    caso = session.caso
    mensajes_est = [m["content"] for m in session.mensajes if m["role"] == "user"]
    texto = norm(" . ".join(mensajes_est))

    cumplidos, faltantes = [], []
    for it in caso["lista_verificacion"]:
        (cumplidos if _hit(it["keywords"], texto) else faltantes).append(it["texto"])

    banderas = [{"id": b["id"], "texto": b["texto"], "cumplida": _hit(b["keywords"], texto)} for b in caso["banderas_rojas"]]
    banderas_faltantes = [b["texto"] for b in banderas if not b["cumplida"]]

    correcto = _diagnostico_correcto(caso, dx_estudiante)

    # --- Configuración del nivel y módulos que aplican -------------------------------------
    nivel_cfg = session.nivel or {}
    modulos = session.modulos_activos or {}
    diferenciales_req = int(nivel_cfg.get("diferenciales_requeridos", 0))
    pistas_cfg = nivel_cfg.get("pistas", {})
    penalizacion_pista = float(pistas_cfg.get("penalizacion", config.PENALIZACION_PISTA))

    pruebas_aplica = bool(modulos.get("pruebas")) and "pruebas" in caso
    plan_aplica = bool(modulos.get("plan")) and "plan_esperado" in caso and plan_estudiante is not None

    # Sin módulos se usan los pesos clásicos (pesos_sin_modulos): el puntaje no cambia.
    legacy = nivel_cfg.get("pesos_sin_modulos")
    if not pruebas_aplica and not plan_aplica and legacy:
        base_pesos = legacy
    else:
        base_pesos = nivel_cfg.get("pesos", PESOS_POR_DEFECTO)

    excluir: set[str] = set()
    if not pruebas_aplica:
        excluir.add("pruebas")
    if not plan_aplica:
        excluir.add("plan")
    # Un caso sin `diferenciales` en un nivel que los exige: el componente no aplica (§5.4 de NIVELES.md)
    if diferenciales_req > 0 and not caso.get("diferenciales"):
        excluir.add("diferenciales")
        diferenciales_req = 0
    pesos = _reescalar(base_pesos, excluir)

    # --- Componentes ----------------------------------------------------------------------
    frac_items = len(cumplidos) / max(len(caso["lista_verificacion"]), 1)
    frac_banderas = sum(b["cumplida"] for b in banderas) / max(len(banderas), 1)

    aciertos_dif = _aciertos_diferenciales(caso, dx_estudiante, diferenciales_estudiante or [])
    frac_diferenciales = (len(aciertos_dif) / max(diferenciales_req, 1)) if diferenciales_req > 0 else 0.0

    pruebas_eval = seguimiento.evaluar_pruebas(caso, session.pruebas_pedidas) if "pruebas" in caso else None
    plan_eval = seguimiento.evaluar_plan(caso, plan_estudiante, mensajes_est) if plan_aplica else None

    obt = {
        "checklist": pesos["checklist"] * frac_items,
        "diagnostico": pesos["diagnostico"] * (1.0 if correcto else 0.0),
        "banderas": pesos["banderas"] * frac_banderas,
        "diferenciales": pesos["diferenciales"] * frac_diferenciales,
        "pruebas": pesos["pruebas"] * pruebas_eval["factor"] if pruebas_aplica and pruebas_eval else 0.0,
        "plan": pesos["plan"] * plan_eval["factor"] if plan_aplica and plan_eval else 0.0,
    }
    total_obtenido = sum(obt.values())
    puntaje_base = _redondear(total_obtenido)
    # El descuento va exacto (0,5 por pista) y se redondea una sola vez, sobre el puntaje: así la primera pista
    # no sale gratis (round() de Python redondea 0,5 a 0) y la interfaz no promete más de lo que resta.
    descuento_pistas = round(session.pistas_usadas * penalizacion_pista, 2)
    puntaje = max(0, _redondear(total_obtenido - descuento_pistas))

    aprobado_desde = nivel_cfg.get("aprobado_desde", 70)
    aprobado = puntaje >= aprobado_desde

    # --- Seguridad clínica ----------------------------------------------------------------
    alertas = list(plan_eval["alertas_seguridad"]) if plan_eval else []
    bloquea = bool(nivel_cfg.get("modulos", {}).get("plan", {}).get("bloquea_aprobado_si_contraindicado", False))
    recorte_seguridad = None
    if alertas and bloquea:
        aprobado = False
        tope = aprobado_desde - 1
        if puntaje > tope:
            recorte_seguridad = {"puntaje_original": puntaje, "tope": tope}
            puntaje = tope

    desglose = {k: {"obtenido": round(obt[k], 2), "maximo": round(pesos[k], 2)} for k in COMPONENTES}
    desglose["pistas"] = {"descuento": descuento_pistas}
    if recorte_seguridad:
        desglose["seguridad"] = recorte_seguridad

    # --- Seguimiento (control) --------------------------------------------------------------
    seguimiento_res = None
    if plan_eval and modulos.get("seguimiento"):
        variables = dict(plan_eval["_variables"])
        if pruebas_aplica and pruebas_eval:
            variables["pidio_pruebas_esenciales"] = pruebas_eval["todas_esenciales"]
            variables["no_pidio_pruebas_esenciales"] = pruebas_eval["ninguna_esencial"]
        else:  # sin módulo de pruebas el predicado es neutro
            variables["pidio_pruebas_esenciales"] = True
            variables["no_pidio_pruebas_esenciales"] = False
        seguimiento_res = seguimiento.resolver_evolucion(caso, variables)

    # --- RAG y retroalimentación -----------------------------------------------------------
    citas = []
    if config.RAG_ENABLED:
        try:
            citas = await _citas_relevantes(caso, dx_estudiante)
        except Exception:
            citas = []

    pruebas_pub = None
    if pruebas_aplica and pruebas_eval:
        pruebas_pub = {k: pruebas_eval[k] for k in ("solicitadas", "esenciales_faltantes", "esenciales_faltantes_ids", "innecesarias", "costo_total")}
    plan_pub = {k: v for k, v in plan_eval.items() if k not in ("factor", "_variables")} if plan_eval else None

    feedback = " ".join(p for p in (
        _feedback_modulos(pruebas_pub, plan_pub),
        _feedback_base(correcto, caso, faltantes, banderas_faltantes),
    ) if p)
    if session.mensajes:
        try:
            mensajes_feedback = [
                {"role": "system", "content": prompts.SYSTEM_FEEDBACK},
                {"role": "user", "content": prompts.user_feedback(
                    caso, dx_estudiante, correcto, cumplidos, faltantes, banderas_faltantes,
                    citas=None, extra=_texto_modulos_para_llm(pruebas_pub, plan_pub),
                )},
            ]
            crudo = await llm.chat_once(mensajes_feedback, temperature=0.2, num_predict=220)
            if _feedback_desviado(crudo):
                crudo = await llm.chat_once(mensajes_feedback, temperature=0.0, num_predict=220)
                desviado = _feedback_desviado(crudo)
            else:
                desviado = False
            narrativo = "" if desviado else limpiar_texto_modelo(crudo)
            if narrativo:
                # La alerta de seguridad nunca depende de que el modelo la mencione.
                alerta = _feedback_modulos(None, plan_pub)
                feedback = limpiar_texto_modelo((alerta + " " + narrativo).strip()) if alertas else narrativo
        except llm.LLMError:
            pass  # se conserva el feedback determinista

    diferenciales_razonables = [d["nombre"] for d in caso.get("diferenciales", [])]

    return {
        "caso_id": caso["id"],
        "nivel": {
            "id": nivel_cfg.get("id", 2),
            "nombre": nivel_cfg.get("nombre", "Intermedio"),
        },
        "preguntas_usadas": session.preguntas_usadas,
        "aprobado": aprobado,
        "desglose": desglose,
        "diferenciales_razonables": diferenciales_razonables,
        "diagnostico_real": caso["diagnostico"],
        "diagnostico_correcto": correcto,
        "puntaje": puntaje,
        "puntaje_base": puntaje_base,
        "pistas_usadas": session.pistas_usadas,
        "descuento_pistas": descuento_pistas,
        "cumplidos": cumplidos,
        "faltantes": faltantes,
        "banderas": banderas,
        "pruebas": pruebas_pub,
        "plan": plan_pub,
        "seguimiento": seguimiento_res,
        "alertas_seguridad": alertas,
        # Informativo: no suma puntos (los pesos de los niveles suman 100 sin este componente).
        "examen_fisico": {"signos_vitales_tomados": session.signos_tomados} if signos.activo(caso) else None,
        "revision_clinica": seguimiento.resumen_revision(caso),
        "feedback": feedback,
        "citas": citas,
    }
