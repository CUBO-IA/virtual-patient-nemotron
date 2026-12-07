"""Casos clínicos escritos por docentes (backend/app/casos_docente.py). No necesitan Ollama."""
import json
import sqlite3

import pytest

from app import casos_docente, config, db, sessions
from .test_asignaciones import _crear, _empezar
from .test_cuentas import _cliente, _docente, _estudiante, _grupo, _insertar_consulta, _terminar, admin, cuentas  # noqa: F401

PROPIOS = "/api/docente/mis-casos"


def _caso(**extra):
    """Un caso válido (infección urinaria) con la forma que envía el editor."""
    base = {
        "titulo": "Infección urinaria",
        "motivo_consulta": "Me arde mucho al orinar desde hace dos días",
        "sintomas": ["ardor al orinar", "ganas de orinar a cada rato", "dolor en la parte baja de la barriga"],
        "antecedentes": ["no tiene enfermedades conocidas"],
        "habitos": ["toma poca agua durante el día"],
        "datos_si_pregunta": [
            {"tema": "fiebre", "respuesta": "anoche sintió un poquito de calentura"},
            {"tema": "sangre en la orina", "respuesta": "una vez la vio un poco rosada"},
        ],
        "restricciones": {"sexo": ["F"], "edad_min": 18, "edad_max": 60},
        "diagnostico": "Infección de vías urinarias",
        "diagnostico_alias": ["infección urinaria", "cistitis", "itu"],
        "lista_verificacion": [
            {"texto": "Ardor al orinar", "keywords": ["arde", "ardor", "orinar"]},
            {"texto": "Duración de los síntomas", "keywords": ["cuantos dias", "desde cuando", "hace cuanto"]},
            {"texto": "Fiebre", "keywords": ["fiebre", "calentura"]},
            {"texto": "Sangre en la orina", "keywords": ["sangre", "rosada", "color de la orina"]},
        ],
        "banderas_rojas": [{"texto": "Dolor en la espalda baja con fiebre", "keywords": ["espalda", "rinon", "riñones"]}],
        "dificultad": 1,
        "diferenciales": [{"nombre": "Vaginitis", "alias": ["vaginitis"]}],
    }
    return {**base, **extra}


def _docente_con_caso(admin, **extra):
    doc = _docente(admin)
    r = doc.post(PROPIOS, json=_caso(**extra))
    assert r.status_code == 200, r.text
    return doc, r.json()["id"]


def _errores(c, **extra):
    r = c.post(f"{PROPIOS}/validar", json=_caso(**extra))
    assert r.status_code == 200
    return r.json()["errores"]


# ---------------------------------------------------------------- acceso

def test_con_las_cuentas_apagadas_no_hay_casos_de_docente():
    c = _cliente()
    assert c.get(PROPIOS).status_code == 404
    assert c.post(PROPIOS, json=_caso()).status_code == 404


def test_un_estudiante_no_entra_al_editor(admin):
    est, _ = _estudiante()
    assert est.get(PROPIOS).status_code == 403
    assert est.post(PROPIOS, json=_caso()).status_code == 403
    assert est.get("/api/docente/biblioteca").status_code == 403


def test_la_base_vieja_recibe_la_tabla_de_casos(tmp_path, monkeypatch):
    ruta = tmp_path / "v3.db"
    con = sqlite3.connect(ruta)
    con.executescript(db._ESQUEMA_V1 + db._ESQUEMA_V2 + db._ESQUEMA_V3 + "PRAGMA user_version = 3;")
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DB_PATH", ruta)
    with db.conexion() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_ESQUEMA
        c.execute("SELECT * FROM casos_docente")


# ---------------------------------------------------------------- crear, leer y editar

def test_crear_un_caso_valido_lo_guarda_y_lo_lista(admin):
    doc, cid = _docente_con_caso(admin)
    assert cid.startswith("x_")
    lista = doc.get(PROPIOS).json()
    assert lista["maximo"] == casos_docente.MAX_CASOS_POR_DOCENTE
    assert [(c["id"], c["diagnostico"], c["en_uso"], c["archivado"]) for c in lista["casos"]] == [(cid, "Infección de vías urinarias", 0, False)]
    v = doc.get(f"{PROPIOS}/{cid}").json()
    assert v["caso"]["motivo_consulta"].startswith("Me arde") and v["archivado"] is False


def test_el_servidor_limpia_los_textos_y_normaliza_las_claves(admin):
    doc, cid = _docente_con_caso(admin, motivo_consulta="  Me arde   mucho al orinar  ", sintomas=["ardor al orinar", "  ", "dolor   de barriga"],
                                 lista_verificacion=[
                                     {"texto": "Ardor", "keywords": ["ARDE", "Orinár", "arde", "  "]},
                                     {"texto": "Tiempo", "keywords": ["¿Cuántos días?", "desde cuando"]},
                                     {"texto": "Fiebre", "keywords": ["fiebre"]},
                                 ])
    c = doc.get(f"{PROPIOS}/{cid}").json()["caso"]
    assert c["motivo_consulta"] == "Me arde mucho al orinar"
    assert c["sintomas"] == ["ardor al orinar", "dolor de barriga"]
    assert c["lista_verificacion"][0]["keywords"] == ["arde", "orinar"]  # sin mayúsculas, tildes ni repetidas
    assert c["lista_verificacion"][1]["keywords"] == ["cuantos dias", "desde cuando"]


def test_editar_un_caso_cambia_lo_que_se_juega(admin):
    doc, cid = _docente_con_caso(admin)
    r = doc.put(f"{PROPIOS}/{cid}", json=_caso(motivo_consulta="Siento ardor cada vez que voy al baño"))
    assert r.status_code == 200
    assert casos_docente.cargar(cid)["motivo_consulta"] == "Siento ardor cada vez que voy al baño"
    assert doc.put(f"{PROPIOS}/{cid}", json=_caso(diagnostico="")).status_code == 422


@pytest.mark.parametrize("cambio,texto", [
    ({"titulo": "ab"}, "título"),
    ({"motivo_consulta": "no"}, "motivo"),
    ({"sintomas": ["uno solo"]}, "síntomas"),
    ({"diagnostico": ""}, "diagnóstico"),
    ({"restricciones": {"sexo": [], "edad_min": 18, "edad_max": 60}}, "sexo"),
    ({"restricciones": {"sexo": ["F"], "edad_min": 10, "edad_max": 60}}, "18 años"),
    ({"restricciones": {"sexo": ["F"], "edad_min": 50, "edad_max": 30}}, "mínima"),
    ({"restricciones": {"sexo": ["F"], "edad_min": 18, "edad_max": 150}}, "100"),
    ({"lista_verificacion": [{"texto": "Fiebre", "keywords": ["fiebre"]}]}, "preguntas esenciales"),
    ({"lista_verificacion": [{"texto": "A", "keywords": ["fiebre"]}, {"texto": "Dolor de barriga", "keywords": ["barriga"]},
                             {"texto": "Orina", "keywords": ["orina"]}]}, "texto de la pregunta esencial 1"),
    ({"lista_verificacion": [{"texto": "Fiebre", "keywords": []}, {"texto": "Dolor", "keywords": ["barriga"]},
                             {"texto": "Orina", "keywords": ["orina"]}]}, "palabra"),
    ({"datos_si_pregunta": [{"tema": "fiebre", "respuesta": "sí"}, {"tema": "Fiebre", "respuesta": "otra vez"}]}, "repetido"),
    ({"datos_si_pregunta": [{"tema": "fiebre", "respuesta": ""}]}, "tema y la respuesta"),
    ({"dificultad": 1, "diferenciales": [{"nombre": "Cistitis", "alias": []}]}, "coincide"),
])
def test_el_editor_rechaza_los_casos_incompletos_o_mal_escritos(admin, cambio, texto):
    doc = _docente(admin)
    errores = _errores(doc, **cambio)
    assert errores and any(texto in e for e in errores), errores
    r = doc.post(PROPIOS, json=_caso(**cambio))
    assert r.status_code == 422 and r.json()["detail"]["errores"] == errores


def test_el_paciente_no_puede_nombrar_su_enfermedad(admin):
    doc = _docente(admin)
    for campo, valor in (
        ("motivo_consulta", "Creo que tengo cistitis, me arde al orinar"),
        ("sintomas", ["ardor al orinar", "los síntomas de una infección urinaria"]),
        ("antecedentes", ["tuvo una infección de vías urinarias el año pasado"]),
        ("habitos", ["le dijeron que podía ser ITU"]),
        ("datos_si_pregunta", [{"tema": "cistitis", "respuesta": "no sabe"}]),
        ("datos_si_pregunta", [{"tema": "fiebre", "respuesta": "el médico dijo cistitis"}]),
    ):
        errores = _errores(doc, **{campo: valor})
        assert any("menciona el diagnóstico" in e for e in errores), (campo, errores)


def test_las_claves_no_pueden_ser_el_diagnostico_pero_si_palabras_de_su_nombre(admin):
    doc = _docente(admin)
    malas = [{"texto": "Ardor", "keywords": ["cistitis"]}, {"texto": "Tiempo", "keywords": ["desde cuando"]}, {"texto": "Fiebre", "keywords": ["fiebre"]}]
    assert any("es el diagnóstico" in e for e in _errores(doc, lista_verificacion=malas))
    buenas = [{"texto": "Vías", "keywords": ["vias"]}, {"texto": "Tiempo", "keywords": ["desde cuando"]}, {"texto": "Fiebre", "keywords": ["fiebre"]}]
    assert _errores(doc, lista_verificacion=buenas) == []  # «vías» solo es una palabra del nombre, no el nombre


def test_con_poca_gente_compatible_avisa(admin):
    doc = _docente(admin)
    errores = _errores(doc, restricciones={"sexo": ["F"], "edad_min": 99, "edad_max": 100})
    assert any("personas disponibles" in e for e in errores)


def test_las_advertencias_no_impiden_guardar(admin):
    doc = _docente(admin)
    r = doc.post(f"{PROPIOS}/validar", json=_caso(diagnostico_alias=[], banderas_rojas=[], datos_si_pregunta=[],
                                                lista_verificacion=[{"texto": "Ardor", "keywords": ["dolor"]}, {"texto": "Tiempo", "keywords": ["tiempo"]}, {"texto": "Fiebre", "keywords": ["fiebre"]}])).json()
    assert r["valido"] is True
    texto = " ".join(r["advertencias"])
    for esperado in ("nombres alternativos", "señales de alarma", "si pregunta", "muy general", "menos de 5"):
        assert esperado in texto, (esperado, texto)
    assert doc.post(PROPIOS, json=_caso(diagnostico_alias=[])).status_code == 200


def test_el_limite_de_casos_por_docente(admin, monkeypatch):
    monkeypatch.setattr(casos_docente, "MAX_CASOS_POR_DOCENTE", 2)
    doc = _docente(admin)
    assert doc.post(PROPIOS, json=_caso()).status_code == 200
    assert doc.post(PROPIOS, json=_caso()).status_code == 200
    r = doc.post(PROPIOS, json=_caso())
    assert r.status_code == 409 and "límite" in r.json()["detail"]
    otro = _docente(admin, "doc2@uni.test", "Docente Dos")
    assert otro.post(PROPIOS, json=_caso()).status_code == 200


# ---------------------------------------------------------------- de quién es cada caso

def test_un_docente_no_ve_ni_toca_los_casos_de_otro(admin):
    doc, cid = _docente_con_caso(admin)
    otro = _docente(admin, "doc2@uni.test", "Docente Dos")
    assert otro.get(PROPIOS).json()["casos"] == []
    assert otro.get(f"{PROPIOS}/{cid}").status_code == 404
    assert otro.put(f"{PROPIOS}/{cid}", json=_caso()).status_code == 404
    assert otro.post(f"{PROPIOS}/{cid}/archivar", json={"archivar": True}).status_code == 404
    assert otro.delete(f"{PROPIOS}/{cid}").status_code == 404
    assert otro.get(f"{PROPIOS}/x_noexiste").status_code == 404
    assert [c["id"] for c in doc.get(PROPIOS).json()["casos"]] == [cid]
    assert [c["id"] for c in admin.get(PROPIOS).json()["casos"]] == [cid]  # el administrador sí los ve


def test_los_casos_propios_aparecen_al_crear_tareas_y_los_ajenos_no(admin):
    doc, cid = _docente_con_caso(admin)
    otro = _docente(admin, "doc2@uni.test", "Docente Dos")
    mios = doc.get("/api/docente/casos").json()["casos"]
    assert any(c["id"] == cid and c.get("propio") for c in mios) and any(c["id"] == "c_dengue_01" for c in mios)
    assert all(c["id"] != cid for c in otro.get("/api/docente/casos").json()["casos"])
    g_otro = _grupo(otro)
    assert _crear(otro, g_otro, caso_id=cid).status_code == 404
    g = _grupo(doc)
    assert _crear(doc, g, caso_id=cid).status_code == 200


def test_archivar_lo_quita_de_la_lista_pero_la_tarea_sigue(admin):
    doc, cid = _docente_con_caso(admin)
    g = _grupo(doc)
    est, _ = _estudiante(codigo_grupo=g["codigo"])
    a = _crear(doc, g, caso_id=cid).json()["asignacion"]
    assert doc.post(f"{PROPIOS}/{cid}/archivar", json={"archivar": True}).json()["archivado"] is True
    assert all(c["id"] != cid for c in doc.get("/api/docente/casos").json()["casos"])
    assert _empezar(est, a["id"]).status_code == 200  # lo ya asignado sigue funcionando
    assert doc.post(f"{PROPIOS}/{cid}/archivar", json={"archivar": False}).json()["archivado"] is False
    assert any(c["id"] == cid for c in doc.get("/api/docente/casos").json()["casos"])


def test_no_se_borra_un_caso_en_uso_ni_con_consultas(admin):
    doc, cid = _docente_con_caso(admin)
    g = _grupo(doc)
    _crear(doc, g, caso_id=cid)
    r = doc.delete(f"{PROPIOS}/{cid}")
    assert r.status_code == 409 and "tarea" in r.json()["detail"]
    assert doc.get(PROPIOS).json()["casos"][0]["en_uso"] == 1
    libre = doc.post(PROPIOS, json=_caso()).json()["id"]
    _, uid = _estudiante()
    _insertar_consulta(uid, caso_id=libre)
    assert doc.delete(f"{PROPIOS}/{libre}").status_code == 409
    solo = doc.post(PROPIOS, json=_caso()).json()["id"]
    assert doc.delete(f"{PROPIOS}/{solo}").status_code == 200 and casos_docente.cargar(solo) is None


# ---------------------------------------------------------------- jugar un caso del docente

def test_el_autor_prueba_su_caso_y_nadie_mas_puede_pedirlo(admin):
    doc, cid = _docente_con_caso(admin)
    r = doc.post("/api/sessions", json={"nivel": 1, "caso_id": cid})
    assert r.status_code == 200 and r.json()["motivo_consulta"].startswith("Me arde")
    est, _ = _estudiante()
    otro = _docente(admin, "doc2@uni.test", "Docente Dos")
    assert est.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).status_code == 404
    assert otro.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).status_code == 404
    assert _cliente().post("/api/sessions", json={"nivel": 1, "caso_id": cid}).status_code == 404  # invitado
    assert admin.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).status_code == 200


def test_los_casos_de_docente_nunca_salen_en_el_sorteo_aleatorio(admin):
    _docente_con_caso(admin)
    est, _ = _estudiante()
    for _ in range(25):
        sid = est.post("/api/sessions", json={"nivel": 1}).json()["session_id"]
        assert not sessions.get(sid).caso["id"].startswith("x_")


def test_un_estudiante_juega_el_caso_del_docente_desde_la_tarea(admin):
    doc, cid = _docente_con_caso(admin)
    g = _grupo(doc)
    est, _ = _estudiante(codigo_grupo=g["codigo"])
    a = _crear(doc, g, caso_id=cid).json()["asignacion"]
    r = _empezar(est, a["id"])
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    texto = json.dumps(cuerpo, ensure_ascii=False).lower()
    # nada del contenido oculto antes de /finish
    for oculto in ("infección de vías urinarias", "cistitis", "lista_verificacion", "datos_si_pregunta", "banderas", "sangre en la orina", "piensa en este aspecto"):
        assert oculto not in texto, oculto
    s = sessions.get(cuerpo["session_id"])
    assert s.caso["id"] == cid and s.persona["sexo"] == "F" and 18 <= s.persona["edad"] <= 60
    assert cuerpo["revision_clinica"]["contenido_sin_validar"] is True
    assert cuerpo["origen"] == "docente"
    assert est.post("/api/sessions", json={"nivel": 1, "caso_id": "c_dengue_01"}).json()["origen"] == "plataforma"


def test_un_caso_del_docente_no_activa_pruebas_plan_ni_signos(admin, monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)
    doc, cid = _docente_con_caso(admin)
    cuerpo = doc.post("/api/sessions", json={"nivel": 3, "caso_id": cid}).json()
    assert cuerpo["modulos"] == {"pruebas": False, "plan": False, "seguimiento": False}
    assert cuerpo["signos_vitales"] is False
    assert doc.post(f"/api/sessions/{cuerpo['session_id']}/signos").status_code == 404


def test_el_caso_se_recupera_tras_un_reinicio_del_servidor(admin):
    doc, cid = _docente_con_caso(admin)
    sid = doc.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).json()["session_id"]
    sessions._store.pop(sid)
    assert sessions.get(sid).caso["id"] == cid


def test_la_evaluacion_con_un_caso_del_docente(admin):
    doc, cid = _docente_con_caso(admin)
    sid = doc.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).json()["session_id"]
    r = _terminar(doc, sid, dx="Es una cistitis")
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["diagnostico_real"] == "Infección de vías urinarias" and res["diagnostico_correcto"] is True
    assert res["revision_clinica"]["estado"] == "pendiente"
    assert {i for i in res["faltantes"]} >= {"Ardor al orinar"}  # no preguntó nada: faltan todas
    mal = _terminar(doc, doc.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).json()["session_id"], dx="Apendicitis")
    assert mal.json()["diagnostico_correcto"] is False


def test_las_pistas_salen_de_la_lista_de_verificacion(admin):
    doc, cid = _docente_con_caso(admin, lista_verificacion=[
        {"texto": "Ardor al orinar", "keywords": ["arde"], "pista": "Pregunta qué siente al ir al baño."},
        {"texto": "Fiebre", "keywords": ["fiebre"]},
        {"texto": "Tiempo", "keywords": ["desde cuando"]},
    ])
    sid = doc.post("/api/sessions", json={"nivel": 1, "caso_id": cid}).json()["session_id"]
    p = doc.post(f"/api/sessions/{sid}/pista").json()
    assert p["disponible"] is True and p["pista"]
    assert "orinar" not in p["pista"].lower() or "Piensa" in p["pista"]  # nivel 1: la genérica
    assert "cistitis" not in json.dumps(p).lower()


def test_los_resultados_del_docente_muestran_el_nombre_del_caso(admin):
    doc, cid = _docente_con_caso(admin)
    g = _grupo(doc)
    _, uid = _estudiante(codigo_grupo=g["codigo"])
    _insertar_consulta(uid, caso_id=cid)
    res = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]
    assert res[0]["caso"] == "Infección de vías urinarias"


# ---------------------------------------------------------------- biblioteca y ayudas del editor

def test_la_biblioteca_lista_los_casos_de_la_plataforma(admin):
    doc = _docente(admin)
    b = doc.get("/api/docente/biblioteca").json()["casos"]
    assert len(b) == 8 and all(set(c) == {"id", "nombre", "dificultad"} for c in b)


@pytest.mark.parametrize("base", ["c_dengue_01", "c_hta_01", "c_dm2_01", "c_nac_01", "c_trauma_01", "c_erc_01", "c_depresion_01", "c_gea_01"])
def test_copiar_un_caso_de_la_biblioteca_da_un_borrador_valido(admin, base):
    doc = _docente(admin)
    r = doc.post(f"{PROPIOS}/desde/{base}")
    if r.status_code == 404:
        pytest.skip(f"{base} no existe en esta biblioteca")
    borrador = r.json()["caso"]
    assert not any(k in borrador for k in ("pruebas", "plan_esperado", "evolucion", "signos_vitales"))
    v = doc.post(f"{PROPIOS}/validar", json=borrador).json()
    assert v["errores"] == [], v
    assert doc.get(PROPIOS).json()["casos"] == []  # copiar no guarda nada hasta que el docente lo decida
    assert doc.post(PROPIOS, json=borrador).status_code == 200


def test_copiar_un_caso_que_no_existe_da_404(admin):
    assert _docente(admin).post(f"{PROPIOS}/desde/c_no_existe_99").status_code == 404


def test_probar_deteccion_usa_la_misma_logica_que_la_evaluacion(admin):
    doc = _docente(admin)
    items = [{"texto": "Fiebre", "keywords": ["fiebre", "calentura"]}, {"texto": "Tiempo", "keywords": ["desde cuando", "cuantos dias"]},
             {"texto": "Sangre", "keywords": ["sangre"]}]
    r = doc.post(f"{PROPIOS}/probar-deteccion", json={"items": items, "pregunta": "¿Desde cuándo tiene calentura?"})
    assert r.status_code == 200 and r.json()["detectadas"] == ["Fiebre", "Tiempo"]
    assert doc.post(f"{PROPIOS}/probar-deteccion", json={"items": items, "pregunta": "Hola, buenas tardes"}).json()["detectadas"] == []
    est, _ = _estudiante()
    assert est.post(f"{PROPIOS}/probar-deteccion", json={"items": items, "pregunta": "x"}).status_code == 403


def test_los_ids_de_los_casos_del_docente_no_chocan_con_los_de_la_biblioteca(admin):
    _, cid = _docente_con_caso(admin)
    assert cid.startswith("x_") and not cid.startswith("c_")
    assert casos_docente.cargar("c_dengue_01") is None and casos_docente.cargar("x_inexistente") is None


def test_con_las_cuentas_apagadas_un_id_de_docente_no_se_resuelve(admin, monkeypatch):
    _, cid = _docente_con_caso(admin)
    monkeypatch.setattr(config, "AUTH_MODE", "off")
    assert casos_docente.cargar(cid) is None
