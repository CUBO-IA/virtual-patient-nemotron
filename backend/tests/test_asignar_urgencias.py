"""Tareas y exámenes con casos del modo urgencias (backend/app/asignaciones.py y main.py). No necesitan Ollama."""
import json
import time

import pytest

from app import config, sessions
from .test_asignaciones import _crear, _empezar
from .test_cuentas import _cliente, _docente, _estudiante, _grupo, admin, cuentas  # noqa: F401

CASO = "u_infarto_01"
OCULTOS = ("signos_activos", "accion_esperada", "datos_ocultos", "explicacion", "diagnostico", "lista_verificacion", "banderas_rojas", "keywords")


@pytest.fixture(autouse=True)
def _demo(monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)


def _escenario(admin, **extra):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    r = _crear(doc, g, caso_id=CASO, titulo="Triaje del infarto", **extra)
    assert r.status_code == 200, r.text
    return doc, g, est, uid, r.json()["asignacion"]


def _con_preguntas(sid, *preguntas):
    s = sessions.get(sid)
    s.mensajes = [{"role": "user", "content": q} for q in preguntas]
    sessions.guardar(s)


def _triaje(est, sid, prioridad="rojo", accion="emergencias"):
    return est.post(f"/api/sessions/{sid}/triaje", json={"prioridad": prioridad, "accion": accion})


def _terminar(est, a, **kw):
    sid = _empezar(est, a["id"]).json()["session_id"]
    _con_preguntas(sid, "¿Le duele el pecho?", "¿Desde cuándo?", "¿Le falta el aire?")
    return sid, _triaje(est, sid, **kw)


# ---------------------------------------------------------------- crear la tarea

def test_el_docente_crea_una_tarea_de_urgencias(admin):
    doc, g, _, _, a = _escenario(admin, nivel=3)
    assert a["tipo"] == "urgencias" and a["caso_id"] == CASO
    assert a["nivel"] == 1  # el nivel no aplica a urgencias
    lista = doc.get(f"/api/docente/grupos/{g['id']}/asignaciones").json()["asignaciones"]
    assert lista[0]["tipo"] == "urgencias"


def test_las_tareas_normales_son_de_tipo_consulta(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    assert _crear(doc, g, caso_id="c_dengue_01").json()["asignacion"]["tipo"] == "consulta"


def test_la_lista_de_casos_incluye_urgencias_solo_si_esta_habilitado(admin, monkeypatch):
    doc = _docente(admin)
    casos = doc.get("/api/docente/casos").json()["casos"]
    urg = [c for c in casos if c.get("tipo") == "urgencias"]
    assert len(urg) == 5 and all(c["id"].startswith("u_") and c["dificultad"] is None for c in urg)
    assert {c["id"] for c in casos if c.get("tipo") != "urgencias"} >= {"c_dengue_01"}
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", False)
    assert not [c for c in doc.get("/api/docente/casos").json()["casos"] if c.get("tipo") == "urgencias"]


def test_no_se_puede_crear_una_tarea_de_urgencias_si_no_esta_habilitado(admin, monkeypatch):
    doc = _docente(admin)
    g = _grupo(doc)
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", False)
    r = _crear(doc, g, caso_id=CASO)
    assert r.status_code == 422 and "revisión clínica" in r.json()["detail"]


def test_un_caso_de_urgencias_que_no_existe_da_422(admin):
    doc = _docente(admin)
    r = _crear(doc, _grupo(doc), caso_id="u_no_existe_99")
    assert r.status_code == 422


def test_urgencias_no_acepta_tiempo_limite_porque_el_reloj_es_del_caso(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    r = _crear(doc, g, caso_id=CASO, modo="examen", tiempo_limite_min=30)
    assert r.status_code == 422 and "reloj" in r.json()["detail"]
    ok = _crear(doc, g, caso_id=CASO, modo="examen")
    assert ok.status_code == 200
    r = doc.patch(f"/api/docente/asignaciones/{ok.json()['asignacion']['id']}", json={"tiempo_limite_min": 30})
    assert r.status_code == 422


# ---------------------------------------------------------------- hacerla

def test_el_estudiante_empieza_una_tarea_de_urgencias_sin_ver_nada_oculto(admin):
    _, _, est, uid, a = _escenario(admin)
    r = _empezar(est, a["id"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["modo"] == "urgencias" and d["tiempo_limite_seg"] > 0 and d["max_preguntas"] > 0
    assert d["asignacion"]["titulo"] == "Triaje del infarto"
    texto = json.dumps(d, ensure_ascii=False)
    for k in OCULTOS:
        assert k not in texto, k
    s = sessions.get(d["session_id"])
    assert s.modo == "urgencias" and s.asignacion_id == a["id"] and s.usuario_id == uid and s.limite_seg is None
    assert s.iniciada_en is not None


def test_un_examen_de_urgencias_marca_la_sesion_como_examen(admin):
    _, _, est, _, a = _escenario(admin, modo="examen")
    s = sessions.get(_empezar(est, a["id"]).json()["session_id"])
    assert s.examen is True and s.modo == "urgencias"


def test_los_intentos_tambien_se_limitan(admin):
    _, _, est, _, a = _escenario(admin, intentos_max=1)
    sid, r = _terminar(est, a)
    assert r.status_code == 200
    again = _empezar(est, a["id"])
    assert again.status_code == 409 and "intentos" in again.json()["detail"]


def test_recargar_retoma_la_sesion_con_el_reloj_del_servidor(admin):
    _, _, est, _, a = _escenario(admin)
    primera = _empezar(est, a["id"]).json()
    sid = primera["session_id"]
    s = sessions.get(sid)
    s.mensajes = [{"role": "user", "content": "¿Le duele el pecho?"}, {"role": "assistant", "content": "Sí, mucho."}]
    s.iniciada_en = time.time() - 50
    sessions.guardar(s)
    sessions._store.pop(sid)  # como tras un reinicio del servidor
    r = _empezar(est, a["id"]).json()
    assert r["session_id"] == sid and r["reanudada"] is True and r["modo"] == "urgencias"
    assert [m["content"] for m in r["mensajes"]] == ["¿Le duele el pecho?", "Sí, mucho."]
    limite = primera["tiempo_limite_seg"]
    assert limite - 55 <= r["restante_seg"] <= limite - 49
    for k in OCULTOS:
        assert k not in json.dumps(r, ensure_ascii=False), k
    assert est.get("/api/mis-tareas").json()["tareas"][0]["intentos_usados"] == 1  # no gastó otro intento


def test_si_el_tiempo_se_acabo_al_volver_el_reloj_marca_cero(admin):
    _, _, est, _, a = _escenario(admin)
    sid = _empezar(est, a["id"]).json()["session_id"]
    s = sessions.get(sid)
    s.iniciada_en = time.time() - 10_000
    sessions.guardar(s)
    assert _empezar(est, a["id"]).json()["restante_seg"] == 0
    assert est.post(f"/api/sessions/{sid}/chat", json={"message": "¿Le duele?"}).status_code == 409  # el límite lo aplica el servidor


def test_el_triaje_de_una_tarea_se_guarda_y_el_docente_lo_ve(admin):
    doc, g, est, uid, a = _escenario(admin)
    sid, r = _terminar(est, a)
    assert r.status_code == 200
    res = r.json()
    assert res["prioridad_correcta"] == "rojo" and 0 <= res["puntaje"] <= 100
    det = doc.get(f"/api/docente/asignaciones/{a['id']}").json()
    assert det["caso"] == "Sospecha de síndrome coronario agudo"
    assert det["estudiantes"][0]["estado"] == "entregado" and det["estudiantes"][0]["mejor"] == res["puntaje"]
    filas = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]
    assert len(filas) == 1 and filas[0]["modo"] == "urgencias" and filas[0]["tarea"] == "Triaje del infarto"
    assert filas[0]["diagnostico_correcto"] is None
    csv = doc.get(f"/api/docente/asignaciones/{a['id']}/resultados.csv")
    assert csv.status_code == 200 and "entregado" in csv.text and "est@uni.test" in csv.text
    mis = est.get("/api/mis-tareas").json()["tareas"][0]
    assert mis["entregada"] is True and mis["resultado"]["puntaje"] == res["puntaje"] and mis["tipo"] == "urgencias"


def test_con_resultado_al_cierre_el_triaje_solo_confirma_la_entrega(admin):
    doc, _, est, _, a = _escenario(admin, resultado_al_cierre=True)
    sid = _empezar(est, a["id"]).json()["session_id"]
    _con_preguntas(sid, "¿Le duele el pecho?", "¿Desde cuándo?", "¿Le falta el aire?")
    r = _triaje(est, sid)
    assert r.status_code == 200
    d = r.json()
    assert d["enviado"] is True and "cierre" in d["mensaje"]
    texto = json.dumps(d, ensure_ascii=False)
    for oculto in ("prioridad_correcta", "puntaje", "signos", "explicacion", "accion_correcta"):
        assert oculto not in texto, oculto
    mis = est.get("/api/mis-tareas").json()["tareas"][0]
    assert mis["entregada"] is True and mis["resultado_oculto"] is True and mis["resultado"] is None
    assert est.get("/api/mis-consultas").json()["consultas"][0]["puntaje"] is None
    assert doc.post(f"/api/docente/asignaciones/{a['id']}/cerrar").status_code == 200
    final = est.get("/api/mis-tareas").json()["tareas"][0]
    assert final["resultado_oculto"] is False and final["resultado"]["puntaje"] >= 0


def test_el_triaje_sigue_exigiendo_el_minimo_de_preguntas(admin):
    _, _, est, _, a = _escenario(admin)
    sid = _empezar(est, a["id"]).json()["session_id"]
    assert _triaje(est, sid).status_code == 409


def test_quien_no_es_del_grupo_no_puede_empezarla(admin):
    _, _, _, _, a = _escenario(admin)
    otro, _ = _estudiante("otro@uni.test", "Otra Persona")
    assert _empezar(otro, a["id"]).status_code == 404
    assert _empezar(_cliente(), a["id"]).status_code == 401


def test_con_el_plazo_cerrado_no_se_puede_empezar(admin):
    doc, _, est, _, a = _escenario(admin)
    doc.post(f"/api/docente/asignaciones/{a['id']}/cerrar")
    assert _empezar(est, a["id"]).status_code == 409


def test_si_urgencias_se_deshabilita_despues_el_estudiante_recibe_un_error_claro(admin, monkeypatch):
    _, _, est, _, a = _escenario(admin)
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", False)
    r = _empezar(est, a["id"])
    assert r.status_code == 403 and "desactivado" in r.json()["detail"]
    assert est.get("/api/mis-tareas").json()["tareas"][0]["intentos_usados"] == 0  # no se gastó el intento


def test_la_practica_libre_de_urgencias_sigue_igual(admin):
    est, _ = _estudiante()
    r = est.post("/api/sessions", json={"modo": "urgencias", "caso_id": CASO})
    assert r.status_code == 200 and r.json()["modo"] == "urgencias" and "asignacion" not in r.json()
