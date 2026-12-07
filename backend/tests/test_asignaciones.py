"""Tareas y exámenes (backend/app/asignaciones.py y sus reglas en main.py). No necesitan Ollama."""
import csv
import io
import json
import sqlite3
import time
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException

from app import asignaciones, config, db, sessions
from .test_cuentas import _cliente, _docente, _estudiante, _grupo, _insertar_consulta, _registrar, admin, cuentas  # noqa: F401

FUTURO = 3600
PASADO = -3600


def _ahora() -> float:
    return time.time()


def _crear(doc, grupo, **extra):
    cuerpo = {"titulo": "Tarea de dengue", "caso_id": "c_dengue_01", "nivel": 1, "modo": "practica", **extra}
    return doc.post(f"/api/docente/grupos/{grupo['id']}/asignaciones", json=cuerpo)


def _escenario(admin, **extra):
    """Un docente con un grupo, una tarea y un estudiante en el grupo."""
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    r = _crear(doc, g, **extra)
    assert r.status_code == 200, r.text
    return doc, g, est, uid, r.json()["asignacion"]


def _empezar(est, aid, **extra):
    return est.post("/api/sessions", json={"asignacion_id": aid, **extra})


def _terminar(est, sid, dx="Dengue"):
    with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
        m.return_value = "Retroalimentación."
        return est.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": dx})


# ---------------------------------------------------------------- migración del esquema

def test_una_base_de_la_version_1_se_actualiza_sin_perder_datos(tmp_path, monkeypatch):
    ruta = tmp_path / "vieja.db"
    con = sqlite3.connect(ruta)
    con.executescript(db._ESQUEMA_V1 + "PRAGMA user_version = 1;")
    con.execute("INSERT INTO usuarios (id, email, nombre, rol, clave_hash, creado_en) VALUES ('u1','a@b.co','Ana','estudiante','x',1)")
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DB_PATH", ruta)
    with db.conexion() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_ESQUEMA == 2
        assert c.execute("SELECT nombre FROM usuarios").fetchone()[0] == "Ana"
        c.execute("SELECT * FROM asignaciones")
        c.execute("SELECT * FROM intentos")
        assert "asignacion_id" in [f[1] for f in c.execute("PRAGMA table_info(consultas)")]


# ---------------------------------------------------------------- crear tareas (docente)

@pytest.mark.parametrize("extra,mensaje", [
    ({"titulo": "x"}, None),
    ({"abre_en": _ahora() + 7200, "cierra_en": _ahora() + 3600}, "posterior"),
    ({"cierra_en": _ahora() + PASADO}, "ya pasó"),
    ({"tiempo_limite_min": 30}, "solo para exámenes"),
    ({"caso_id": "no_existe"}, "No existe"),
    ({"caso_id": "c_erc_01", "nivel": 1}, "demasiado difícil"),
])
def test_validaciones_al_crear_una_tarea(admin, extra, mensaje):
    doc = _docente(admin)
    g = _grupo(doc)
    r = _crear(doc, g, **extra)
    assert r.status_code == 422, r.text
    if mensaje:
        assert mensaje in r.json()["detail"]


def test_el_docente_crea_una_tarea_y_ve_los_casos_disponibles(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    casos = doc.get("/api/docente/casos").json()["casos"]
    assert {c["id"] for c in casos} >= {"c_dengue_01", "c_erc_01"} and all({"nombre", "dificultad"} <= set(c) for c in casos)
    a = _crear(doc, g, cierra_en=_ahora() + FUTURO, nivel=2, caso_id=None).json()["asignacion"]
    assert a["estado"] == "abierta" and a["caso_id"] is None and a["intentos_max"] == 1
    assert [x["id"] for x in doc.get(f"/api/docente/grupos/{g['id']}/asignaciones").json()["asignaciones"]] == [a["id"]]


def test_solo_el_docente_del_grupo_gestiona_sus_tareas(admin):
    a_doc, b_doc = _docente(admin, "a@uni.test", "Doc A"), _docente(admin, "b@uni.test", "Doc B")
    g = _grupo(a_doc)
    est, _ = _estudiante(codigo_grupo=g["codigo"])
    aid = _crear(a_doc, g).json()["asignacion"]["id"]
    assert est.post(f"/api/docente/grupos/{g['id']}/asignaciones", json={"titulo": "Mía", "nivel": 1}).status_code == 403
    assert b_doc.get(f"/api/docente/grupos/{g['id']}/asignaciones").status_code == 404
    assert _crear(b_doc, g).status_code == 404
    for metodo, ruta in (("GET", ""), ("PATCH", ""), ("POST", "/cerrar"), ("DELETE", ""), ("GET", "/resultados.csv")):
        r = b_doc.request(metodo, f"/api/docente/asignaciones/{aid}{ruta}", json={} if metodo == "PATCH" else None)
        assert r.status_code == 404, (metodo, ruta)
        assert est.request(metodo, f"/api/docente/asignaciones/{aid}{ruta}", json={} if metodo == "PATCH" else None).status_code == 403
    assert admin.get(f"/api/docente/asignaciones/{aid}").status_code == 200


# ---------------------------------------------------------------- empezar una tarea

def test_el_estudiante_ve_sus_tareas_y_empieza_una_con_las_reglas_del_docente(admin):
    doc, g, est, uid, a = _escenario(admin, nivel=2, caso_id="c_hta_01")
    otra, _ = _estudiante("otro@uni.test", "Otra Persona")  # no es del grupo
    assert otra.get("/api/mis-tareas").json()["tareas"] == []
    t = est.get("/api/mis-tareas").json()["tareas"][0]
    assert t["titulo"] == "Tarea de dengue" and t["puede_empezar"] is True and t["intentos_usados"] == 0
    assert "caso_id" in t  # el id no dice nada del diagnóstico; el nombre del caso no sale
    assert "diagnostico" not in json.dumps(t).lower()
    r = _empezar(est, a["id"], nivel=1, caso_id="c_dengue_01")  # el cliente no decide nivel ni caso
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["nivel"]["id"] == 2 and s["asignacion"]["titulo"] == "Tarea de dengue" and s["asignacion"]["examen"] is False
    ses = sessions.get(s["session_id"])
    assert ses.caso["id"] == "c_hta_01" and ses.usuario_id == uid and ses.asignacion_id == a["id"]
    assert otra.post("/api/sessions", json={"asignacion_id": a["id"]}).status_code == 404
    assert _cliente().post("/api/sessions", json={"asignacion_id": a["id"]}).status_code == 401


def test_el_caso_al_azar_respeta_la_dificultad_del_nivel(admin):
    doc, g, est, uid, a = _escenario(admin, caso_id=None, nivel=1)
    s = _empezar(est, a["id"])
    assert s.status_code == 200
    assert sessions.get(s.json()["session_id"]).caso["dificultad"] <= 1


def test_plazos_antes_de_abrir_y_despues_de_cerrar(admin):
    doc, g, est, _, futura = _escenario(admin, abre_en=_ahora() + FUTURO)
    assert est.get("/api/mis-tareas").json()["tareas"][0]["estado"] == "proximamente"
    r = _empezar(est, futura["id"])
    assert r.status_code == 409 and "todavía no abre" in r.json()["detail"]
    vencida = _crear(doc, g, titulo="Vencida").json()["asignacion"]
    with db.conexion() as con:
        con.execute("UPDATE asignaciones SET cierra_en = ? WHERE id = ?", (_ahora() - 1, vencida["id"]))
    r = _empezar(est, vencida["id"])
    assert r.status_code == 409 and "ya cerró" in r.json()["detail"]
    assert next(t for t in est.get("/api/mis-tareas").json()["tareas"] if t["id"] == vencida["id"])["puede_empezar"] is False


def test_un_grupo_archivado_oculta_sus_tareas(admin):
    doc, g, est, _, a = _escenario(admin)
    doc.post(f"/api/docente/grupos/{g['id']}/archivar", json={"archivar": True})
    assert est.get("/api/mis-tareas").json()["tareas"] == []
    assert _empezar(est, a["id"]).status_code == 404


# ---------------------------------------------------------------- intentos

def test_los_intentos_se_gastan_al_empezar_y_recargar_retoma_el_mismo(admin):
    doc, g, est, uid, a = _escenario(admin, intentos_max=1)
    s1 = _empezar(est, a["id"]).json()
    with patch("app.llm.stream_chat") as m:
        async def falso(mensajes, **k):
            yield "Vengo por fiebre."
        m.side_effect = falso
        assert est.post(f"/api/sessions/{s1['session_id']}/chat", json={"message": "¿Desde cuándo?"}).status_code == 200
    s2 = _empezar(est, a["id"]).json()  # recargó la página
    assert s2["session_id"] == s1["session_id"] and s2["reanudada"] is True
    assert [m["role"] for m in s2["mensajes"]] == ["user", "assistant"] and s2["mensajes"][0]["content"] == "¿Desde cuándo?"
    t = est.get("/api/mis-tareas").json()["tareas"][0]
    assert t["intentos_usados"] == 1 and t["en_curso"] is True and t["puede_empezar"] is True
    assert _terminar(est, s1["session_id"]).status_code == 200
    r = _empezar(est, a["id"])
    assert r.status_code == 409 and "intentos" in r.json()["detail"]
    t = est.get("/api/mis-tareas").json()["tareas"][0]
    assert t["entregada"] is True and t["puede_empezar"] is False


def test_con_dos_intentos_se_puede_repetir_y_cuenta_el_mejor(admin):
    doc, g, est, uid, a = _escenario(admin, intentos_max=2)
    s1 = _empezar(est, a["id"]).json()["session_id"]
    _terminar(est, s1, "algo")
    s2 = _empezar(est, a["id"]).json()["session_id"]
    assert s2 != s1
    _terminar(est, s2, "Dengue con signos de alarma")
    assert _empezar(est, a["id"]).status_code == 409
    det = doc.get(f"/api/docente/asignaciones/{a['id']}").json()
    e = det["estudiantes"][0]
    assert e["intentos"] == 2 and e["estado"] == "entregado" and e["mejor"] >= e["ultimo"]
    assert det["resumen"]["entregaron"] == 1 and det["resumen"]["promedio"] == e["mejor"]


def test_reservar_intento_es_atomico_y_no_pasa_del_limite(admin):
    doc, g, est, uid, a = _escenario(admin, intentos_max=2)
    asignaciones.reservar_intento("s1", a["id"], uid, 2)
    asignaciones.reservar_intento("s2", a["id"], uid, 2)
    with pytest.raises(HTTPException) as e:
        asignaciones.reservar_intento("s3", a["id"], uid, 2)
    assert e.value.status_code == 409
    asignaciones.liberar_intento("s2")
    asignaciones.reservar_intento("s4", a["id"], uid, 2)  # al liberar uno, vuelve a haber lugar


def test_un_intento_abandonado_cuenta_pero_se_puede_retomar_tras_un_reinicio(admin):
    doc, g, est, uid, a = _escenario(admin)
    sid = _empezar(est, a["id"]).json()["session_id"]
    sessions._store.pop(sid)  # reinicio del servidor: la sesión se recupera del disco
    r = _empezar(est, a["id"]).json()
    assert r["session_id"] == sid and r["reanudada"] is True
    assert doc.get(f"/api/docente/asignaciones/{a['id']}").json()["estudiantes"][0]["estado"] == "en_curso"


# ---------------------------------------------------------------- reglas del examen

def test_un_examen_no_tiene_pistas_ni_guia_y_bloquea_el_por_que_hasta_el_cierre(admin):
    doc, g, est, uid, a = _escenario(admin, modo="examen", nivel=1, tiempo_limite_min=20)
    s = _empezar(est, a["id"]).json()
    sid = s["session_id"]
    assert s["asignacion"]["examen"] is True and s["asignacion"]["limite_seg"] == 1200 and s["asignacion"]["restante_seg"] > 1100
    assert s["nivel"]["guia_anamnesis"] is None and s["nivel"]["pistas"]["permitidas"] is False
    assert est.post(f"/api/sessions/{sid}/pista").status_code == 403
    assert _terminar(est, sid).status_code == 200
    r = est.post(f"/api/sessions/{sid}/explicar", json={"tipo": "prueba", "id": "x"})
    assert r.status_code == 409 and "cierra el plazo" in r.json()["detail"]
    assert doc.post(f"/api/docente/asignaciones/{a['id']}/cerrar").json()["asignacion"]["estado"] == "cerrada"
    r = est.post(f"/api/sessions/{sid}/explicar", json={"tipo": "prueba", "id": "x"})
    assert r.status_code != 409  # ya no se bloquea (404: ese id de prueba no existe)


def test_un_examen_se_guarda_con_sus_reglas_tras_un_reinicio(admin):
    doc, g, est, uid, a = _escenario(admin, modo="examen", tiempo_limite_min=10, resultado_al_cierre=True)
    sid = _empezar(est, a["id"]).json()["session_id"]
    sessions._store.pop(sid)
    s = sessions.get(sid)
    assert s.examen is True and s.limite_seg == 600 and s.resultado_diferido is True and s.asignacion_id == a["id"]


def test_el_tiempo_limite_cierra_el_chat_pero_se_puede_entregar(admin):
    doc, g, est, uid, a = _escenario(admin, modo="examen", tiempo_limite_min=5)
    sid = _empezar(est, a["id"]).json()["session_id"]
    s = sessions.get(sid)
    s.creada_en = _ahora() - 301
    sessions.guardar(s)
    r = est.post(f"/api/sessions/{sid}/chat", json={"message": "¿Y ahora?"})
    assert r.status_code == 409 and "Se acabó el tiempo" in r.json()["detail"]
    assert _terminar(est, sid).status_code == 200
    e = doc.get(f"/api/docente/asignaciones/{a['id']}").json()["estudiantes"][0]
    assert e["tiempo_agotado"] is True
    res = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"][0]
    assert res["tiempo_agotado"] is True and res["tarea"] == "Tarea de dengue"


def test_una_tarea_de_practica_conserva_la_guia_y_las_pistas_del_nivel(admin):
    doc, g, est, uid, a = _escenario(admin, modo="practica", nivel=1)
    s = _empezar(est, a["id"]).json()
    assert s["nivel"]["guia_anamnesis"] and s["nivel"]["pistas"]["permitidas"] is True


# ---------------------------------------------------------------- resultado al cierre

def test_con_resultado_al_cierre_el_estudiante_no_ve_nada_hasta_que_cierra(admin):
    doc, g, est, uid, a = _escenario(admin, modo="examen", resultado_al_cierre=True)
    sid = _empezar(est, a["id"]).json()["session_id"]
    r = _terminar(est, sid, "Dengue con signos de alarma")
    assert r.status_code == 200 and r.json()["enviado"] is True
    for clave in ("puntaje", "diagnostico_real", "faltantes", "cumplidos"):
        assert clave not in r.text
    assert est.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": "otra"}).json()["enviado"] is True  # idempotente
    t = est.get("/api/mis-tareas").json()["tareas"][0]
    assert t["entregada"] and t["resultado_oculto"] is True and t["resultado"] is None
    mis = est.get("/api/mis-consultas").json()["consultas"][0]
    assert mis["oculto"] is True and mis["puntaje"] is None and mis["caso"] == "Tarea: Tarea de dengue"
    assert "Dengue" not in json.dumps(mis)  # el nombre del caso es el diagnóstico
    assert est.get(f"/api/mis-consultas/{mis['id']}").status_code == 409
    assert doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"][0]["puntaje"] is not None  # el docente sí

    doc.post(f"/api/docente/asignaciones/{a['id']}/cerrar")
    t = est.get("/api/mis-tareas").json()["tareas"][0]
    assert t["resultado_oculto"] is False and t["resultado"]["puntaje"] >= 0 and t["resultado"]["diagnostico_correcto"] is True
    detalle = est.get(f"/api/mis-consultas/{t['resultado']['consulta_id']}").json()
    assert detalle["diagnostico_real"] == "Dengue con signos de alarma" and isinstance(detalle["faltantes"], list)
    completo = est.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": "x"}).json()
    assert "enviado" not in completo and completo["diagnostico_real"] == "Dengue con signos de alarma"


def test_sin_resultado_diferido_el_estudiante_ve_su_resultado_enseguida(admin):
    doc, g, est, uid, a = _escenario(admin, resultado_al_cierre=False)
    sid = _empezar(est, a["id"]).json()["session_id"]
    r = _terminar(est, sid)
    assert "enviado" not in r.json() and "puntaje" in r.json()


def test_nadie_lee_el_resultado_de_otro(admin):
    doc, g, est, uid, a = _escenario(admin)
    sid = _empezar(est, a["id"]).json()["session_id"]
    _terminar(est, sid)
    cid = est.get("/api/mis-consultas").json()["consultas"][0]["id"]
    otro, _ = _estudiante("otro@uni.test", "Otra Persona", g["codigo"])
    assert otro.get(f"/api/mis-consultas/{cid}").status_code == 404


# ---------------------------------------------------------------- seguimiento del docente

def test_el_docente_ve_quien_entrego_quien_empezo_y_quien_no(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    (c1, u1), (c2, u2), (c3, u3) = (_estudiante(f"e{i}@uni.test", f"Estudiante {i}", g["codigo"]) for i in (1, 2, 3))
    a = _crear(doc, g, cierra_en=_ahora() + FUTURO).json()["asignacion"]
    _terminar(c1, _empezar(c1, a["id"]).json()["session_id"])
    _empezar(c2, a["id"])
    det = doc.get(f"/api/docente/asignaciones/{a['id']}").json()
    estados = {e["nombre"]: e["estado"] for e in det["estudiantes"]}
    assert estados == {"Estudiante 1": "entregado", "Estudiante 2": "en_curso", "Estudiante 3": "sin_iniciar"}
    assert det["resumen"] == {"estudiantes": 3, "entregaron": 1, "sin_iniciar": 1, "promedio": det["estudiantes"][0]["mejor"]}
    assert det["caso"] == "Dengue con signos de alarma"
    lista = doc.get(f"/api/docente/grupos/{g['id']}/asignaciones").json()["asignaciones"][0]
    assert lista["entregaron"] == 1 and lista["estudiantes"] == 3


def test_exportar_las_entregas_de_una_tarea_en_csv(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante("e@uni.test", "=cmd|' /C calc'!A0", g["codigo"])
    a = _crear(doc, g, titulo="Examen Ñandú 1").json()["asignacion"]
    _terminar(est, _empezar(est, a["id"]).json()["session_id"])
    r = doc.get(f"/api/docente/asignaciones/{a['id']}/resultados.csv")
    assert r.status_code == 200 and r.text.startswith("﻿") and 'filename="tarea-Examen-Nandu-1.csv"' in r.headers["content-disposition"]
    filas = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    fila = dict(zip(filas[0], filas[1]))
    assert fila["Estudiante"].startswith("'=") and fila["Estado"] == "entregado" and fila["Intentos"] == "1"


def test_cambiar_cerrar_y_borrar_una_tarea(admin):
    doc, g, est, uid, a = _escenario(admin)
    nuevo_cierre = _ahora() + 5 * FUTURO
    r = doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"cierra_en": nuevo_cierre, "titulo": "  Otro   título ", "caso_id": "c_erc_01", "nivel": 3, "modo": "examen"})
    assert r.status_code == 200
    n = r.json()["asignacion"]
    assert n["cierra_en"] == nuevo_cierre and n["titulo"] == "Otro título"
    assert (n["caso_id"], n["nivel"], n["modo"]) == ("c_dengue_01", 1, "practica")  # caso, nivel y tipo quedan fijos
    assert doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"titulo": None}).status_code == 422
    assert doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"abre_en": nuevo_cierre + 10}).status_code == 422
    assert doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"cierra_en": None}).json()["asignacion"]["cierra_en"] is None
    assert doc.delete(f"/api/docente/asignaciones/{a['id']}").status_code == 200  # nadie la había empezado
    otra = _crear(doc, g).json()["asignacion"]
    _empezar(est, otra["id"])
    r = doc.delete(f"/api/docente/asignaciones/{otra['id']}")
    assert r.status_code == 409 and "ciérrala" in r.json()["detail"]
    assert doc.post(f"/api/docente/asignaciones/{otra['id']}/cerrar").json()["asignacion"]["estado"] == "cerrada"
    assert _empezar(est, otra["id"]).status_code == 409  # cerrada: ni se empieza ni se retoma


def test_la_cuenta_borrada_se_lleva_sus_intentos_y_la_tarea_sigue(admin):
    doc, g, est, uid, a = _escenario(admin)
    _terminar(est, _empezar(est, a["id"]).json()["session_id"])
    assert est.request("DELETE", "/api/auth/cuenta", json={"clave": "clave-segura-1"}).status_code == 200
    with db.conexion() as con:
        assert con.execute("SELECT COUNT(*) FROM intentos").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM asignaciones").fetchone()[0] == 1
    assert doc.get(f"/api/docente/asignaciones/{a['id']}").json()["estudiantes"] == []


def test_los_resultados_de_una_tarea_salen_en_los_del_grupo_con_su_titulo(admin):
    doc, g, est, uid, a = _escenario(admin)
    _terminar(est, _empezar(est, a["id"]).json()["session_id"])
    _insertar_consulta(uid)  # una consulta libre, sin tarea
    res = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]
    assert sorted((r["tarea"] or "") for r in res) == ["", "Tarea de dengue"]
    csv_texto = doc.get(f"/api/docente/grupos/{g['id']}/resultados.csv").text
    assert "Tarea,Fuera de tiempo" in csv_texto.splitlines()[0]
