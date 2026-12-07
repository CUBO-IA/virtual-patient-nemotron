"""Libro de notas del grupo y peso de las tareas (backend/app/notas.py). No necesitan Ollama."""
import csv
import io
import json
import sqlite3
import time

import pytest

from app import config, db
from .test_asignaciones import _crear
from .test_cuentas import _cliente, _docente, _estudiante, _grupo, admin, cuentas  # noqa: F401


def _entregar(uid, aid, puntaje, agotado=False, cuando=None):
    """Guarda un intento terminado de una tarea, como lo haría /finish."""
    ahora = cuando or time.time()
    with db.conexion() as con:
        sid = db.nuevo_id()
        con.execute(
            "INSERT INTO consultas (id, usuario_id, modo, caso_id, nivel, puntaje, aprobado, diagnostico_correcto, preguntas, pistas, "
            "signos_tomados, duracion_seg, detalle, creada_en, terminada_en, asignacion_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, uid, "consulta", "c_dengue_01", 1, puntaje, int(puntaje >= 70), 1, 5, 0, 0, 100,
             json.dumps({"tiempo_agotado": agotado, "faltantes": [], "cumplidos": [], "desglose": {}, "alertas_seguridad": []}),
             ahora - 60, ahora, aid),
        )
        con.execute("INSERT INTO intentos (sesion_id, asignacion_id, usuario_id, iniciado_en, terminado_en) VALUES (?,?,?,?,?)",
                    (sid, aid, uid, ahora - 60, ahora))


def _cerrar(doc, aid):
    assert doc.post(f"/api/docente/asignaciones/{aid}/cerrar").status_code == 200


def _libro(doc, gid, escala=100):
    r = doc.get(f"/api/docente/grupos/{gid}/notas", params={"escala": escala})
    assert r.status_code == 200, r.text
    return r.json()


def _fila(libro, nombre):
    return next(e for e in libro["estudiantes"] if e["nombre"] == nombre)


def _dos_tareas(admin, pesos=(1, 3)):
    """Un docente, un grupo con Ana y Beto, y dos tareas con esos pesos."""
    doc = _docente(admin)
    g = _grupo(doc)
    ana, uid_ana = _estudiante("ana@uni.test", "Ana", codigo_grupo=g["codigo"])
    beto, uid_beto = _estudiante("beto@uni.test", "Beto", codigo_grupo=g["codigo"])
    t1 = _crear(doc, g, titulo="Parcial 1", peso=pesos[0]).json()["asignacion"]
    t2 = _crear(doc, g, titulo="Parcial 2", peso=pesos[1]).json()["asignacion"]
    return doc, g, (uid_ana, uid_beto), (t1, t2)


# ---------------------------------------------------------------- peso de las tareas

def test_el_peso_por_defecto_es_uno_y_se_puede_cambiar(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    a = _crear(doc, g).json()["asignacion"]
    assert a["peso"] == 1
    r = doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"peso": 40})
    assert r.status_code == 200 and r.json()["asignacion"]["peso"] == 40
    assert _crear(doc, g, peso=25).json()["asignacion"]["peso"] == 25


@pytest.mark.parametrize("peso", [0, -1, 101, 2.5])
def test_el_peso_debe_estar_entre_1_y_100(admin, peso):
    doc = _docente(admin)
    g = _grupo(doc)
    assert _crear(doc, g, peso=peso).status_code == 422
    a = _crear(doc, g).json()["asignacion"]
    assert doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"peso": peso}).status_code == 422
    assert doc.patch(f"/api/docente/asignaciones/{a['id']}", json={"peso": None}).status_code == 422


def test_una_base_de_la_version_4_recibe_el_peso(tmp_path, monkeypatch):
    ruta = tmp_path / "v4.db"
    con = sqlite3.connect(ruta)
    con.executescript(db._ESQUEMA_V1 + db._ESQUEMA_V2 + db._ESQUEMA_V3 + db._ESQUEMA_V4 + "PRAGMA user_version = 4;")
    con.execute("INSERT INTO usuarios (id, email, nombre, rol, clave_hash, creado_en) VALUES ('d','d@x.co','D','docente','x',1)")
    con.execute("INSERT INTO grupos (id, nombre, docente_id, codigo, creado_en) VALUES ('g','G','d','ABC123',1)")
    con.execute("INSERT INTO asignaciones (id, grupo_id, titulo, caso_id, nivel, modo, creada_en) VALUES ('a','g','T','c_dengue_01',1,'practica',1)")
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DB_PATH", ruta)
    with db.conexion() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_ESQUEMA
        assert c.execute("SELECT peso FROM asignaciones").fetchone()[0] == 1


# ---------------------------------------------------------------- libro de notas

def test_la_nota_final_es_el_promedio_ponderado_de_las_tareas_que_cuentan(admin):
    doc, g, (ana, beto), (t1, t2) = _dos_tareas(admin, pesos=(1, 3))
    _entregar(ana, t1["id"], 80)
    _entregar(ana, t2["id"], 40)
    _entregar(beto, t1["id"], 60)
    _cerrar(doc, t1["id"])
    _cerrar(doc, t2["id"])
    libro = _libro(doc, g["id"])
    assert [t["titulo"] for t in libro["tareas"]] == ["Parcial 1", "Parcial 2"]
    ana_f, beto_f = _fila(libro, "Ana"), _fila(libro, "Beto")
    assert ana_f["final"] == 50.0 and ana_f["contadas"] == 2  # (1×80 + 3×40) / 4
    assert beto_f["final"] == 15.0  # la tarea cerrada que no entregó cuenta como 0: (1×60 + 3×0) / 4
    assert beto_f["celdas"][t2["id"]] == {"estado": "sin_entregar", "nota": 0.0, "intentos": 0, "fuera_de_tiempo": False}
    assert libro["promedio_final"] == 32.5
    assert [t["entregaron"] for t in libro["tareas"]] == [2, 1] and [t["promedio"] for t in libro["tareas"]] == [70.0, 40.0]


def test_una_tarea_abierta_sin_entregar_no_cuenta(admin):
    doc, g, (ana, beto), (t1, t2) = _dos_tareas(admin)
    _entregar(beto, t1["id"], 60)
    _cerrar(doc, t1["id"])  # t2 sigue abierta y Beto no la entregó
    f = _fila(_libro(doc, g["id"]), "Beto")
    assert f["celdas"][t2["id"]]["estado"] == "pendiente" and f["celdas"][t2["id"]]["nota"] is None
    assert f["final"] == 60.0 and f["contadas"] == 1


def test_cuenta_el_mejor_intento_y_marca_el_fuera_de_tiempo(admin):
    doc, g, (ana, _), (t1, _) = _dos_tareas(admin)
    _entregar(ana, t1["id"], 50)
    _entregar(ana, t1["id"], 90, agotado=True, cuando=time.time() + 5)
    celda = _fila(_libro(doc, g["id"]), "Ana")["celdas"][t1["id"]]
    assert celda == {"estado": "entregada", "nota": 90.0, "intentos": 2, "fuera_de_tiempo": True}


def test_las_tareas_anteriores_a_la_union_no_aplican(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    vieja = _crear(doc, g, titulo="Antes de llegar").json()["asignacion"]
    time.sleep(0.02)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    nueva = _crear(doc, g, titulo="Después").json()["asignacion"]
    _cerrar(doc, vieja["id"])
    _cerrar(doc, nueva["id"])
    f = _fila(_libro(doc, g["id"]), "Estudiante Uno")
    assert f["celdas"][vieja["id"]]["estado"] == "no_aplica" and f["celdas"][vieja["id"]]["nota"] is None
    assert f["celdas"][nueva["id"]]["estado"] == "sin_entregar"
    assert f["final"] == 0.0 and f["contadas"] == 1  # solo cuenta la que se creó cuando ya estaba


def test_sin_tareas_o_sin_estudiantes_no_falla(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    vacio = _libro(doc, g["id"])
    assert vacio["tareas"] == [] and vacio["estudiantes"] == [] and vacio["promedio_final"] is None
    est, _ = _estudiante(codigo_grupo=g["codigo"])
    solo = _libro(doc, g["id"])
    assert solo["estudiantes"][0]["final"] is None and solo["estudiantes"][0]["contadas"] == 0
    r = doc.get(f"/api/docente/grupos/{g['id']}/notas.csv")
    assert r.status_code == 200


def test_el_estudiante_que_sale_del_grupo_ya_no_aparece(admin):
    doc, g, (ana, beto), (t1, _) = _dos_tareas(admin)
    _entregar(ana, t1["id"], 80)
    doc.delete(f"/api/docente/grupos/{g['id']}/estudiantes/{ana}")
    assert [e["nombre"] for e in _libro(doc, g["id"])["estudiantes"]] == ["Beto"]


def test_las_tareas_de_urgencias_figuran_con_su_tipo(admin, monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)
    doc = _docente(admin)
    g = _grupo(doc)
    _crear(doc, g, caso_id="u_infarto_01", titulo="Triaje")
    t = _libro(doc, g["id"])["tareas"][0]
    assert t["tipo"] == "urgencias" and t["caso"] == "Sospecha de síndrome coronario agudo"


def test_el_docente_ve_las_notas_aunque_el_resultado_este_diferido(admin):
    doc, g, (ana, _), _ = _dos_tareas(admin)
    t = _crear(doc, g, titulo="Examen", modo="examen", resultado_al_cierre=True).json()["asignacion"]
    _entregar(ana, t["id"], 77)
    assert _fila(_libro(doc, g["id"]), "Ana")["celdas"][t["id"]]["nota"] == 77.0


# ---------------------------------------------------------------- escala y CSV

def test_la_escala_de_10_divide_las_notas(admin):
    doc, g, (ana, _), (t1, t2) = _dos_tareas(admin)
    _entregar(ana, t1["id"], 85)
    _cerrar(doc, t1["id"])
    libro = _libro(doc, g["id"], escala=10)
    f = _fila(libro, "Ana")
    assert libro["escala"] == 10 and f["celdas"][t1["id"]]["nota"] == 8.5 and f["final"] == 8.5
    assert libro["tareas"][0]["promedio"] == 8.5


@pytest.mark.parametrize("escala", [0, 5, 20, 1000])
def test_la_escala_debe_ser_100_o_10(admin, escala):
    doc = _docente(admin)
    g = _grupo(doc)
    assert doc.get(f"/api/docente/grupos/{g['id']}/notas", params={"escala": escala}).status_code == 422
    assert doc.get(f"/api/docente/grupos/{g['id']}/notas.csv", params={"escala": escala}).status_code == 422


def test_el_csv_trae_numeros_pesos_y_el_promedio(admin):
    doc, g, (ana, beto), (t1, t2) = _dos_tareas(admin, pesos=(1, 3))
    _entregar(ana, t1["id"], 80)
    _entregar(ana, t2["id"], 40)
    _entregar(beto, t1["id"], 60)
    _cerrar(doc, t1["id"])
    _cerrar(doc, t2["id"])
    r = doc.get(f"/api/docente/grupos/{g['id']}/notas.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"] and "notas-" in r.headers["content-disposition"]
    assert r.text.startswith("﻿")  # BOM para Excel
    filas = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert filas[0] == ["Estudiante", "Correo", "Parcial 1 (peso 1)", "Parcial 2 (peso 3)", "Nota final (sobre 100)", "Tareas contadas"]
    assert filas[1][:2] == ["Ana", "ana@uni.test"] and filas[1][2:] == ["80.0", "40.0", "50.0", "2"]
    assert filas[2][2:] == ["60.0", "0.0", "15.0", "2"]
    assert filas[3] == ["Promedio de la tarea", "", "70.0", "40.0", "32.5", ""]
    en10 = doc.get(f"/api/docente/grupos/{g['id']}/notas.csv", params={"escala": 10}).text
    assert "Nota final (sobre 10)" in en10 and "8.0" in en10


def test_el_csv_neutraliza_formulas_en_titulos_y_nombres(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    _crear(doc, g, titulo="=HYPERLINK(\"http://x\")")
    _estudiante("evil@uni.test", "=cmd|' /C calc'!A0", codigo_grupo=g["codigo"])
    texto = doc.get(f"/api/docente/grupos/{g['id']}/notas.csv").text.lstrip("﻿")
    for linea in list(csv.reader(io.StringIO(texto))):
        for celda in linea:
            assert not celda.startswith(("=", "+", "-", "@")), celda


# ---------------------------------------------------------------- quién puede

def test_solo_el_docente_del_grupo_lee_las_notas(admin):
    doc, g, _, _ = _dos_tareas(admin)
    otro = _docente(admin, "doc2@uni.test", "Docente Dos")
    est, _ = _estudiante("otra@uni.test", "Otra Persona")
    for ruta in ("notas", "notas.csv"):
        url = f"/api/docente/grupos/{g['id']}/{ruta}"
        assert otro.get(url).status_code == 404  # un grupo ajeno responde igual que uno inexistente
        assert est.get(url).status_code == 403
        assert _cliente().get(url).status_code == 401
        assert admin.get(url).status_code == 200
    assert doc.get("/api/docente/grupos/no-existe/notas").status_code == 404


def test_con_las_cuentas_apagadas_no_hay_libro_de_notas():
    assert _cliente().get("/api/docente/grupos/x/notas").status_code == 404
