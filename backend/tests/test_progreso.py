"""Progreso del estudiante en su cuenta (backend/app/progreso.py) y su vista para el docente. No necesitan Ollama."""
import json
import sqlite3
import time

import pytest

from app import config, db
from .test_cuentas import CLAVE, _cliente, _docente, _estudiante, _grupo, _insertar_consulta, _terminar, admin, cuentas  # noqa: F401

HACE_UN_DIA = 86400


def _local(**extra):
    """Un registro como el que guarda el progreso local del navegador."""
    base = {"fecha": "2026-03-01T10:00:00.000Z", "nivel": 1, "caso_id": "c_dengue_01", "diagnostico_real": "Dengue",
            "puntaje": 82, "diagnostico_correcto": True, "pistas_usadas": 1, "preguntas_usadas": 9,
            "pruebas_puntaje": None, "plan_puntaje": None, "alertas_seguridad": None}
    return {**base, **extra}


def _importar(est, *registros):
    return est.post("/api/mi-progreso/importar", json={"historial": list(registros)})


# ---------------------------------------------------------------- acceso

def test_con_las_cuentas_apagadas_no_hay_progreso_en_el_servidor():
    c = _cliente()
    assert c.get("/api/mi-progreso").status_code == 404
    assert c.post("/api/mi-progreso/importar", json={"historial": []}).status_code == 404


def test_sin_iniciar_sesion_da_401(cuentas):
    c = _cliente()
    assert c.get("/api/mi-progreso").status_code == 401
    assert c.post("/api/mi-progreso/importar", json={"historial": []}).status_code == 401


def test_la_base_vieja_recibe_la_columna_origen(tmp_path, monkeypatch):
    ruta = tmp_path / "v2.db"
    con = sqlite3.connect(ruta)
    con.executescript(db._ESQUEMA_V1 + db._ESQUEMA_V2 + "PRAGMA user_version = 2;")
    con.execute("INSERT INTO usuarios (id, email, nombre, rol, clave_hash, creado_en) VALUES ('u1','a@b.co','Ana','estudiante','x',1)")
    con.execute(
        "INSERT INTO consultas (id, usuario_id, modo, caso_id, nivel, puntaje, aprobado, diagnostico_correcto, preguntas, pistas, "
        "signos_tomados, detalle, creada_en, terminada_en) VALUES ('c1','u1','consulta','c_dengue_01',1,80,1,1,5,0,0,'{}',1,2)"
    )
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DB_PATH", ruta)
    with db.conexion() as c:
        assert c.execute("SELECT origen FROM consultas").fetchone()[0] == "servidor"
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_ESQUEMA


# ---------------------------------------------------------------- historial

def test_el_progreso_son_solo_las_consultas_de_practica_del_estudiante(admin):
    est, uid = _estudiante()
    otro, oid = _estudiante("otro@uni.test", "Otra Persona")
    _insertar_consulta(uid, puntaje=70, cuando=time.time() - 300)
    _insertar_consulta(uid, puntaje=90, cuando=time.time() - 100)
    _insertar_consulta(uid, modo="urgencias", puntaje=50)  # urgencias no entra en el progreso de práctica
    _insertar_consulta(oid, puntaje=10)
    with db.conexion() as con:  # una tarea del docente tampoco
        con.execute("INSERT INTO usuarios (id, email, nombre, rol, clave_hash, creado_en) VALUES ('d','d@x.co','D','docente','x',1)")
        con.execute("INSERT INTO grupos (id, nombre, docente_id, codigo, creado_en) VALUES ('g','G','d','ABC123',1)")
        con.execute(
            "INSERT INTO asignaciones (id, grupo_id, titulo, caso_id, nivel, modo, creada_en) VALUES ('a','g','T','c_dengue_01',1,'practica',1)"
        )
        con.execute("UPDATE consultas SET asignacion_id = 'a' WHERE puntaje = 70")
    r = est.get("/api/mi-progreso").json()
    assert [h["puntaje"] for h in r["historial"]] == [90]
    h = r["historial"][0]
    assert h["caso_id"] == "c_dengue_01" and h["nivel"] == 1 and h["diagnostico_correcto"] is True
    assert h["pistas_usadas"] == 0 and h["preguntas_usadas"] == 8 and h["importada"] is False
    assert h["fecha"].endswith("Z")


def test_una_consulta_terminada_con_la_cuenta_aparece_en_el_progreso(admin):
    est, _ = _estudiante()
    sid = est.post("/api/sessions", json={"nivel": 1, "caso_id": "c_dengue_01"}).json()["session_id"]
    res = _terminar(est, sid).json()
    h = est.get("/api/mi-progreso").json()["historial"]
    assert len(h) == 1
    assert h[0]["puntaje"] == res["puntaje"] and h[0]["diagnostico_real"] == res["diagnostico_real"]
    assert h[0]["diagnostico_correcto"] == res["diagnostico_correcto"]


def test_el_resumen_cuenta_lo_que_mas_se_olvida_y_la_tendencia(admin):
    est, uid = _estudiante()
    for i, p in enumerate([40, 50, 60, 70, 80, 90]):
        _insertar_consulta(uid, puntaje=p, faltantes=["Duración de la fiebre"] + (["Viajes"] if i < 2 else []),
                           banderas=["Sangrado"] if i == 0 else [], cuando=time.time() - 1000 + i * 10)
    r = est.get("/api/mi-progreso").json()["resumen"]
    assert r["consultas"] == 6 and r["promedio"] == 65.0
    assert r["promedio_ultimas"] == 70.0 and r["promedio_previas"] == 40.0
    assert r["olvidos_frecuentes"][0] == {"texto": "Duración de la fiebre", "veces": 6, "porcentaje": 100}
    assert {"texto": "Viajes", "veces": 2, "porcentaje": 33} in r["olvidos_frecuentes"]
    assert r["banderas_frecuentes"][0]["texto"] == "Sangrado"


def test_un_estudiante_sin_consultas_tiene_un_progreso_vacio(admin):
    est, _ = _estudiante()
    r = est.get("/api/mi-progreso").json()
    assert r["historial"] == [] and r["resumen"]["promedio"] is None and r["importadas"] == 0


# ---------------------------------------------------------------- importar el historial local

def test_importar_guarda_el_historial_local_y_cuenta_para_el_progreso(admin):
    est, _ = _estudiante()
    r = _importar(est, _local(), _local(fecha="2026-03-02T10:00:00.000Z", puntaje=60, diagnostico_correcto=False,
                                         pruebas_puntaje=12.5, plan_puntaje=20, alertas_seguridad=1))
    assert r.status_code == 200 and r.json() == {"importadas": 2, "descartadas": 0}
    p = est.get("/api/mi-progreso").json()
    assert p["importadas"] == 2 and [h["puntaje"] for h in p["historial"]] == [82, 60]
    segundo = p["historial"][1]
    assert segundo["importada"] is True and segundo["pruebas_puntaje"] == 12.5
    assert segundo["plan_puntaje"] == 20 and segundo["alertas_seguridad"] == 1
    assert p["historial"][0]["pruebas_puntaje"] is None and p["historial"][0]["alertas_seguridad"] is None


def test_importar_dos_veces_lo_mismo_no_duplica(admin):
    est, _ = _estudiante()
    assert _importar(est, _local()).json()["importadas"] == 1
    r = _importar(est, _local())
    assert r.json() == {"importadas": 0, "descartadas": 1}
    assert len(est.get("/api/mi-progreso").json()["historial"]) == 1


def test_importar_descarta_lo_invalido_y_no_acepta_fechas_futuras(admin):
    est, _ = _estudiante()
    r = _importar(est, _local(caso_id="c_no_existe_99"), _local(caso_id="../../etc"), _local(fecha="no es fecha"),
                  _local(fecha="2999-01-01T00:00:00.000Z", puntaje=77))
    assert r.json() == {"importadas": 1, "descartadas": 3}
    h = est.get("/api/mi-progreso").json()["historial"]
    assert [x["puntaje"] for x in h] == [77] and h[0]["fecha"] < "2100"  # la fecha futura se recortó a «ahora»


@pytest.mark.parametrize("campo,valor", [("puntaje", 101), ("puntaje", -1), ("nivel", 4), ("nivel", 0), ("pistas_usadas", -1),
                                         ("plan_puntaje", 500), ("diagnostico_real", "x" * 300)])
def test_importar_valida_los_rangos(admin, campo, valor):
    est, _ = _estudiante()
    assert _importar(est, _local(**{campo: valor})).status_code == 422


def test_importar_no_acepta_mas_de_200_registros(admin):
    est, _ = _estudiante()
    assert _importar(est, *[_local(puntaje=i % 100) for i in range(201)]).status_code == 422


def test_el_limite_de_importadas_es_por_estudiante(admin):
    est, uid = _estudiante()
    with db.conexion() as con:
        for i in range(200):
            con.execute(
                "INSERT INTO consultas (id, usuario_id, modo, caso_id, nivel, puntaje, aprobado, diagnostico_correcto, preguntas, "
                "pistas, signos_tomados, detalle, creada_en, terminada_en, origen) VALUES (?,?,'consulta','c_dengue_01',1,50,0,0,1,0,0,'{}',1,?, 'importada')",
                (f"imp_{i}", uid, i + 1),
            )
    r = _importar(est, _local(fecha="2026-05-05T00:00:00.000Z"))
    assert r.json() == {"importadas": 0, "descartadas": 1}
    otro, _ = _estudiante("otro@uni.test", "Otra Persona")
    assert _importar(otro, _local()).json()["importadas"] == 1


def test_lo_importado_no_lo_ve_el_docente_pero_si_lo_propio(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    assert _importar(est, _local(fecha=time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()))).json()["importadas"] == 1
    sid = est.post("/api/sessions", json={"nivel": 1, "caso_id": "c_dengue_01"}).json()["session_id"]
    assert _terminar(est, sid).status_code == 200
    assert len(est.get("/api/mi-progreso").json()["historial"]) == 2
    res = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]
    assert len(res) == 1  # solo la consulta hecha en el servidor
    assert doc.get("/api/docente/grupos").json()["grupos"][0]["consultas"] == 1
    miembro = doc.get(f"/api/docente/grupos/{g['id']}").json()["estudiantes"][0]
    assert miembro["consultas"] == 1
    assert doc.get(f"/api/docente/grupos/{g['id']}/estadisticas").json()["consultas"] == 1
    assert len(doc.get(f"/api/docente/grupos/{g['id']}/estudiantes/{uid}").json()["resultados"]) == 1


def test_borrar_la_cuenta_borra_tambien_lo_importado(admin):
    est, uid = _estudiante()
    _importar(est, _local())
    _insertar_consulta(uid)
    assert est.request("DELETE", "/api/auth/cuenta", json={"clave": CLAVE}).status_code == 200
    with db.conexion() as con:
        assert con.execute("SELECT COUNT(*) FROM consultas WHERE usuario_id = ?", (uid,)).fetchone()[0] == 0


# ---------------------------------------------------------------- el docente ve la evolución de un estudiante

def test_el_docente_ve_la_evolucion_de_un_estudiante_de_su_grupo(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    ahora = time.time()
    for i, p in enumerate([50, 70, 90]):
        _insertar_consulta(uid, puntaje=p, faltantes=["Duración de la fiebre"], pistas=i, cuando=ahora + i)
    r = doc.get(f"/api/docente/grupos/{g['id']}/estudiantes/{uid}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["estudiante"]["nombre"] == "Estudiante Uno" and d["estudiante"]["correo"] == "est@uni.test"
    s = d["resumen"]
    assert s["consultas"] == 3 and s["promedio"] == 70.0 and s["mejor"] == 90 and s["pistas"] == 3
    assert s["tendencia"] == [50, 70, 90]  # de la más antigua a la más reciente
    assert s["olvidos_frecuentes"][0] == {"texto": "Duración de la fiebre", "veces": 3, "porcentaje": 100}
    assert s["por_nivel"] == [{"nivel": 1, "consultas": 3, "promedio": 70.0}]
    assert s["diagnosticos_acertados"] == 100
    assert [x["puntaje"] for x in d["resultados"]] == [90, 70, 50]
    assert "mensajes" not in json.dumps(d) and "content" not in json.dumps(d)


def test_no_se_ve_lo_hecho_antes_de_unirse_al_grupo(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante()
    _insertar_consulta(uid, puntaje=33, cuando=time.time() - HACE_UN_DIA)
    assert est.post("/api/grupos/unirse", json={"codigo": g["codigo"]}).status_code == 200
    d = doc.get(f"/api/docente/grupos/{g['id']}/estudiantes/{uid}").json()
    assert d["resumen"]["consultas"] == 0 and d["resumen"]["promedio"] is None and d["resultados"] == []


def test_un_estudiante_ajeno_o_de_otro_grupo_da_404(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    _, uid = _estudiante(codigo_grupo=g["codigo"])
    otro_doc = _docente(admin, "doc2@uni.test", "Docente Dos")
    g2 = _grupo(otro_doc, "Otro grupo")
    _, uid2 = _estudiante("e2@uni.test", "Estudiante Dos", codigo_grupo=g2["codigo"])
    assert otro_doc.get(f"/api/docente/grupos/{g['id']}/estudiantes/{uid}").status_code == 404  # grupo ajeno
    assert doc.get(f"/api/docente/grupos/{g['id']}/estudiantes/{uid2}").status_code == 404  # no es de su grupo
    assert doc.get(f"/api/docente/grupos/{g['id']}/estudiantes/no-existe").status_code == 404


def test_un_estudiante_no_entra_a_la_vista_del_docente(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    assert est.get(f"/api/docente/grupos/{g['id']}/estudiantes/{uid}").status_code == 403
