"""Explicación «¿Por qué?» de una decisión clínica, apoyada en guías (RAG).

Solo se usa tras /finish. `crag.py` busca los fragmentos y descarta los que no hablan de la decisión; si no queda
ninguno, el modelo razona en general, sin citas.
"""
import re

from . import crag, llm, prompts, seguimiento
from .texto import limpiar_texto_modelo
from .sessions import Session

TIPOS = ("prueba", "medicamento", "indicacion", "disposicion")

_DOSIS = re.compile(r"\s*\d[\d.,/\- ]*\s*(mg|mcg|g|ml|ui|%)\b[^()+;]*", re.I)


def sin_dosis(titulo: str) -> str:
    """Nombre sin la dosis («Enalapril 20 mg» → «Enalapril»): el modelo no debe razonar sobre dosis."""
    return re.sub(r"\s{2,}", " ", _DOSIS.sub(" ", titulo)).strip(" ,;/")


def resolver(caso: dict, resultado: dict, tipo: str, item_id: str) -> dict | None:
    """Título, valoración y nota (escrita en el caso) de un ítem. None si el ítem no existe."""
    if tipo == "prueba":
        p = seguimiento.obtener_prueba_catalogo(item_id)
        if not p:
            return None
        pert = caso.get("pruebas", {}).get("resultados", {}).get(item_id, {}).get("pertinencia")
        if item_id in caso.get("pruebas", {}).get("esenciales", []):
            pert = "esencial"
        valoracion = {"esencial": "prueba esencial", "util": "prueba útil"}.get(pert, "sin indicación clara en este caso")
        return {"titulo": p["nombre"], "valoracion": valoracion, "nota": p.get("nota")}
    if tipo == "medicamento":
        m = seguimiento.obtener_medicamento_catalogo(item_id)
        if not m:
            return None
        cfg = caso.get("plan_esperado", {}).get("medicamentos", {})
        for clave, val in (("adecuados", "adecuado"), ("aceptables", "aceptable"), ("contraindicados", "contraindicado")):
            for e in cfg.get(clave, []):
                if e["id"] == item_id:
                    return {"titulo": m["nombre"], "valoracion": val, "nota": e.get("nota") or e.get("motivo")}
        return {"titulo": m["nombre"], "valoracion": "innecesario en este caso", "nota": None}
    if tipo == "indicacion":
        i = seguimiento.obtener_indicacion_catalogo(item_id)
        return {"titulo": i["texto"], "valoracion": None, "nota": None} if i else None
    if tipo == "disposicion":
        d = seguimiento.obtener_disposicion_catalogo(item_id)
        return {"titulo": d["texto"], "valoracion": None, "nota": None} if d else None
    return None


async def explicar(session: Session, caso: dict, tipo: str, item_id: str) -> dict | None:
    """Explica una decisión. Origen: «guia» (apoyada en fragmentos), «ia» (razonamiento general del modelo,
    sin guía) o «caso» (el modelo no estuvo disponible: solo queda la nota escrita en el caso)."""
    info = resolver(caso, session.result or {}, tipo, item_id)
    if info is None:
        return None
    salida = {
        "tipo": tipo, "id": item_id, "titulo": info["titulo"], "valoracion": info["valoracion"],
        "nota": info["nota"], "explicacion": None, "fuentes": [], "origen": "caso", "modelo_no_disponible": False,
    }

    # 1) Con guía: el modelo redacta solo a partir de los fragmentos.
    frags = (await crag.recuperar(caso.get("guia_ref"), caso["diagnostico"], item_id, sin_dosis(info["titulo"])))["fragmentos"]
    if frags:
        try:
            texto = (await llm.chat_once([
                {"role": "system", "content": prompts.SYSTEM_EXPLICAR},
                {"role": "user", "content": prompts.user_explicar(
                    caso["diagnostico"], info["titulo"], info["valoracion"], info["nota"],
                    [f["fragmento"] for f in frags])},
            ], num_predict=260) or "").strip()
        except llm.LLMError:
            salida.update(fuentes=frags, origen="guia", modelo_no_disponible=True)  # se devuelven las citas literales
            return salida
        texto = limpiar_texto_modelo(texto, max_chars=900)
        if "SIN_SUSTENTO" not in texto and texto:
            salida.update(explicacion=texto, fuentes=frags, origen="guia")
            return salida
        # los fragmentos no hablan de esta decisión: se pasa al razonamiento general

    # 2) Sin guía que lo respalde: el modelo razona sobre la decisión (material educativo, sin validar).
    try:
        texto = (await llm.chat_once([
            {"role": "system", "content": prompts.SYSTEM_EXPLICAR_GENERAL},
            {"role": "user", "content": prompts.user_explicar_general(
                caso["diagnostico"], tipo, sin_dosis(info["titulo"]), info["valoracion"], info["nota"])},
        ], temperature=0.3, num_predict=360) or "").strip()
    except llm.LLMError:
        salida["modelo_no_disponible"] = True
        return salida
    texto = limpiar_texto_modelo(texto, max_chars=900)
    if texto:
        salida.update(explicacion=texto, origen="ia")
    return salida
