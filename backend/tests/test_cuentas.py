"""Cuentas, grupos y panel del docente (backend/app/auth.py, cuentas.py, docente.py). No necesitan Ollama."""
import csv
import io
import json
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app import auth, config, db, sessions
from app.main import app

CLAVE = "clave-segura-1"


@pytest.fixture
def cuentas(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "opcional")


def _cliente() -> TestClient:
    return TestClient(app)  # cada cliente tiene su propia cookie


def _registrar(c, email, nombre="Persona Prueba", clave=CLAVE, **extra):
    return c.post("/api/auth/registro", json={"email": email, "nombre": nombre, "clave": clave, **extra})


@pytest.fixture
def admin(cuentas):
    c = _cliente()
    r = _registrar(c, "admin@uni.test", "Admin Uno")
    assert r.status_code == 200 and r.json()["usuario"]["rol"] == "admin", r.text
    return c


def _docente(admin_client, email="doc@uni.test", nombre="Docente Uno"):
    codigo = admin_client.post("/api/admin/invitaciones", json={"rol": "docente"}).json()["codigo"]
    c = _cliente()
    r = _registrar(c, email, nombre, codigo_invitacion=codigo)
    assert r.status_code == 200 and r.json()["usuario"]["rol"] == "docente", r.text
    return c


def _grupo(docente_client, nombre="Semiología 2026"):
    return docente_client.post("/api/docente/grupos", json={"nombre": nombre}).json()["grupo"]


def _estudiante(email="est@uni.test", nombre="Estudiante Uno", codigo_grupo=None):
    c = _cliente()
    extra = {"codigo_grupo": codigo_grupo} if codigo_grupo else {}
    r = _registrar(c, email, nombre, **extra)
    assert r.status_code == 200 and r.json()["usuario"]["rol"] == "estudiante", r.text
    return c, r.json()["usuario"]["id"]


def _insertar_consulta(usuario_id, caso_id="c_dengue_01", puntaje=80, aprobado=True, faltantes=(), banderas=(),
                       dx="Dengue", correcto=True, modo="consulta", pistas=0, signos=False, cuando=None):
    ahora = cuando or db.ahora()
    with db.conexion() as con:
        con.execute(
            "INSERT INTO consultas (id, usuario_id, modo, caso_id, nivel, puntaje, aprobado, diagnostico_correcto, preguntas, "
            "pistas, signos_tomados, duracion_seg, detalle, creada_en, terminada_en) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (db.nuevo_id(), usuario_id, modo, caso_id, 1, puntaje, int(aprobado), int(correcto), 8, pistas, int(signos), 300,
             json.dumps({"diagnostico_estudiante": dx, "faltantes": list(faltantes), "banderas_faltantes": list(banderas),
                         "cumplidos": [], "desglose": {}, "alertas_seguridad": []}), ahora - 60, ahora),
        )


# ---------------------------------------------------------------- con las cuentas apagadas todo sigue igual

def test_con_cuentas_apagadas_la_app_es_anonima_como_siempre():
    c = _cliente()
    assert c.get("/api/auth/yo").json() == {"modo": "off", "usuario": None, "recuperacion": False}
    assert _registrar(c, "a@b.co").status_code == 404
    assert c.post("/api/auth/login", json={"email": "a@b.co", "clave": CLAVE}).status_code == 404
    assert c.get("/api/docente/grupos").status_code == 404
    assert c.post("/api/sessions", json={"nivel": 1}).status_code == 200
    assert c.get("/api/health").json()["cuentas"] == "off"


# ---------------------------------------------------------------- registro y acceso

def test_el_primer_usuario_local_es_admin_y_los_demas_estudiantes(cuentas):
    c1, c2 = _cliente(), _cliente()
    assert _registrar(c1, "uno@uni.test").json()["usuario"]["rol"] == "admin"
    assert _registrar(c2, "dos@uni.test").json()["usuario"]["rol"] == "estudiante"


def test_el_administrador_puede_fijarse_con_admin_email(cuentas, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_EMAIL", "jefa@uni.test")
    assert _registrar(_cliente(), "otro@uni.test").json()["usuario"]["rol"] == "estudiante"  # el primero ya no es admin
    assert _registrar(_cliente(), "Jefa@Uni.test").json()["usuario"]["rol"] == "admin"


def test_el_primer_admin_automatico_solo_desde_la_misma_maquina(cuentas):
    usuario, _ = auth.registrar("remoto@uni.test", "Persona Remota", CLAVE, ip="203.0.113.7")
    assert usuario["rol"] == "estudiante"


@pytest.mark.parametrize("cuerpo,estado", [
    ({"email": "no-es-correo", "nombre": "Ana Pérez", "clave": CLAVE}, 422),
    ({"email": "a@b.co", "nombre": "A", "clave": CLAVE}, 422),
    ({"email": "a@b.co", "nombre": "Ana Pérez", "clave": "corta"}, 422),
    ({"email": "a@b.co", "nombre": "Ana Pérez", "clave": "x" * 129}, 422),
])
def test_el_registro_valida_los_datos(cuentas, cuerpo, estado):
    assert _cliente().post("/api/auth/registro", json=cuerpo).status_code == estado


def test_correo_repetido_da_409_sin_importar_mayusculas(cuentas):
    _registrar(_cliente(), "ana@uni.test")
    assert _registrar(_cliente(), "ANA@uni.test").status_code == 409


def test_acceso_cookie_y_cierre_de_sesion(cuentas):
    c = _cliente()
    r = _registrar(c, "ana@uni.test", "Ana Pérez")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    yo = c.get("/api/auth/yo").json()
    assert yo["modo"] == "opcional" and yo["usuario"]["email"] == "ana@uni.test"
    assert c.post("/api/auth/logout").json() == {"ok": True}
    assert c.get("/api/auth/yo").json()["usuario"] is None
    assert c.post("/api/auth/login", json={"email": "ANA@uni.test", "clave": CLAVE}).status_code == 200
    assert c.get("/api/auth/yo").json()["usuario"]["nombre"] == "Ana Pérez"


def test_la_clave_y_el_token_no_se_guardan_en_claro_ni_se_devuelven(cuentas):
    c = _cliente()
    r = _registrar(c, "ana@uni.test")
    token = c.cookies.get(auth.COOKIE)
    assert CLAVE not in r.text and "hash" not in r.text and "clave" not in json.dumps(r.json())
    with db.conexion() as con:
        h = con.execute("SELECT clave_hash FROM usuarios").fetchone()[0]
        guardados = [f[0] for f in con.execute("SELECT token_hash FROM accesos")]
    assert h.startswith("scrypt$") and CLAVE not in h
    assert token not in guardados and auth._hash_token(token) in guardados


def test_clave_incorrecta_y_correo_inexistente_dan_el_mismo_mensaje(cuentas):
    _registrar(_cliente(), "ana@uni.test")
    a = _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": "otra-clave-1"})
    b = _cliente().post("/api/auth/login", json={"email": "nadie@uni.test", "clave": "otra-clave-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_demasiados_intentos_fallidos_se_bloquean_y_el_acierto_los_reinicia(cuentas):
    _registrar(_cliente(), "ana@uni.test")
    c = _cliente()
    for _ in range(auth.MAX_FALLOS):
        assert c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": "mala-clave-1"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE})
    assert r.status_code == 429  # ni con la clave buena mientras dure el bloqueo
    auth._fallos.clear()
    assert c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 200


def test_acceso_vencido_o_usuario_desactivado_ya_no_entra(cuentas):
    c = _cliente()
    uid = _registrar(c, "ana@uni.test").json()["usuario"]["id"]
    with db.conexion() as con:
        con.execute("UPDATE accesos SET expira_en = ?", (db.ahora() - 1,))
    assert c.get("/api/auth/yo").json()["usuario"] is None
    c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE})
    assert c.get("/api/auth/yo").json()["usuario"] is not None
    with db.conexion() as con:
        con.execute("UPDATE usuarios SET activo = 0 WHERE id = ?", (uid,))
    assert c.get("/api/auth/yo").json()["usuario"] is None
    assert c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 401


# ---------------------------------------------------------------- invitaciones, roles y grupos

def test_invitaciones_de_un_solo_uso_y_solo_para_administradores(admin):
    est, _ = _estudiante()
    assert est.post("/api/admin/invitaciones", json={"rol": "docente"}).status_code == 403
    assert _cliente().post("/api/admin/invitaciones", json={"rol": "docente"}).status_code == 401
    codigo = admin.post("/api/admin/invitaciones", json={"rol": "docente"}).json()["codigo"]
    assert _registrar(_cliente(), "d1@uni.test", codigo_invitacion=codigo).json()["usuario"]["rol"] == "docente"
    r = _registrar(_cliente(), "d2@uni.test", codigo_invitacion=codigo)
    assert r.status_code == 422 and "invitación" in r.json()["detail"]
    assert _registrar(_cliente(), "d3@uni.test", codigo_invitacion="inventado").status_code == 422


def test_invitacion_vencida_no_sirve(admin):
    codigo = admin.post("/api/admin/invitaciones", json={"rol": "docente"}).json()["codigo"]
    with db.conexion() as con:
        con.execute("UPDATE invitaciones SET expira_en = ?", (db.ahora() - 1,))
    assert _registrar(_cliente(), "d@uni.test", codigo_invitacion=codigo).status_code == 422


def test_un_registro_fallido_no_deja_cuenta_ni_gasta_la_invitacion(admin):
    codigo = admin.post("/api/admin/invitaciones", json={"rol": "docente"}).json()["codigo"]
    r = _registrar(_cliente(), "d@uni.test", codigo_invitacion=codigo, codigo_grupo="NOEXISTE")
    assert r.status_code == 422
    with db.conexion() as con:
        assert con.execute("SELECT COUNT(*) FROM usuarios WHERE email = 'd@uni.test'").fetchone()[0] == 0
        assert con.execute("SELECT usada_por FROM invitaciones").fetchone()[0] is None


def test_grupos_el_docente_los_crea_y_el_estudiante_se_une_con_el_codigo(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    assert len(g["codigo"]) == 6 and set(g["codigo"]) <= set(auth._ALFABETO_CODIGO)
    est, uid = _estudiante(codigo_grupo=g["codigo"].lower())  # el código no distingue mayúsculas
    assert est.get("/api/mis-grupos").json()["grupos"][0]["nombre"] == "Semiología 2026"
    otro, _ = _estudiante("otro@uni.test", "Otra Persona")
    assert otro.get("/api/mis-grupos").json()["grupos"] == []
    assert otro.post("/api/grupos/unirse", json={"codigo": g["codigo"]}).status_code == 200
    assert otro.post("/api/grupos/unirse", json={"codigo": g["codigo"]}).status_code == 200  # repetir no duplica
    assert otro.post("/api/grupos/unirse", json={"codigo": "XXXXXX"}).status_code == 404
    ver = doc.get(f"/api/docente/grupos/{g['id']}").json()
    assert sorted(e["nombre"] for e in ver["estudiantes"]) == ["Estudiante Uno", "Otra Persona"]


def test_un_grupo_archivado_ya_no_acepta_estudiantes(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    assert doc.post(f"/api/docente/grupos/{g['id']}/archivar", json={"archivar": True}).json()["archivado"] is True
    est, _ = _estudiante()
    assert est.post("/api/grupos/unirse", json={"codigo": g["codigo"]}).status_code == 404
    assert _registrar(_cliente(), "x@uni.test", codigo_grupo=g["codigo"]).status_code == 422


def test_los_estudiantes_no_entran_a_las_rutas_de_docente(admin):
    est, _ = _estudiante()
    for ruta in ("/api/docente/grupos",):
        assert est.get(ruta).status_code == 403
        assert _cliente().get(ruta).status_code == 401
    assert est.post("/api/docente/grupos", json={"nombre": "Mío"}).status_code == 403


def test_un_docente_solo_ve_sus_grupos_y_el_admin_ve_todos(admin):
    a, b = _docente(admin, "a@uni.test", "Doc A"), _docente(admin, "b@uni.test", "Doc B")
    ga = _grupo(a, "Grupo A")
    assert [g["nombre"] for g in b.get("/api/docente/grupos").json()["grupos"]] == []
    for ruta in ("", "/estadisticas", "/resultados", "/resultados.csv"):
        assert b.get(f"/api/docente/grupos/{ga['id']}{ruta}").status_code == 404, ruta
    assert b.post(f"/api/docente/grupos/{ga['id']}/archivar", json={}).status_code == 404
    assert b.delete(f"/api/docente/grupos/{ga['id']}/estudiantes/x").status_code == 404
    assert [g["nombre"] for g in admin.get("/api/docente/grupos").json()["grupos"]] == ["Grupo A"]
    assert admin.get(f"/api/docente/grupos/{ga['id']}").status_code == 200
    assert a.get("/api/docente/grupos/%27%20OR%201%3D1%20--").status_code == 404  # sin inyección SQL


def test_el_docente_puede_quitar_a_un_estudiante(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    _, uid = _estudiante(codigo_grupo=g["codigo"])
    assert doc.delete(f"/api/docente/grupos/{g['id']}/estudiantes/{uid}").json() == {"ok": True}
    assert doc.get(f"/api/docente/grupos/{g['id']}").json()["estudiantes"] == []


# ---------------------------------------------------------------- las consultas con cuenta quedan guardadas

def _terminar(c, sid, dx="Dengue con signos de alarma"):
    with patch("app.llm.chat_once", new_callable=AsyncMock) as m:
        m.return_value = "Retroalimentación."
        return c.post(f"/api/sessions/{sid}/finish", json={"diagnostico_estudiante": dx})


def test_una_consulta_con_cuenta_se_guarda_y_el_docente_la_ve(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    sid = est.post("/api/sessions", json={"nivel": 1, "caso_id": "c_dengue_01"}).json()["session_id"]
    assert sessions.get(sid).usuario_id == uid
    r = _terminar(est, sid)
    assert r.status_code == 200
    res = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]
    assert len(res) == 1 and res[0]["estudiante"] == "Estudiante Uno" and res[0]["puntaje"] == r.json()["puntaje"]
    assert res[0]["caso"] == "Dengue con signos de alarma" and res[0]["diagnostico_estudiante"] == "Dengue con signos de alarma"
    assert res[0]["faltantes"] == r.json()["faltantes"]
    # no se guarda la conversación
    with db.conexion() as con:
        crudo = con.execute("SELECT detalle FROM consultas").fetchone()[0]
    assert "mensajes" not in crudo and "content" not in crudo
    # el estudiante ve su propio historial
    mis = est.get("/api/mis-consultas").json()["consultas"]
    assert len(mis) == 1 and mis[0]["id"] == sid


def test_la_consulta_de_un_invitado_no_se_guarda(cuentas):
    c = _cliente()
    sid = c.post("/api/sessions", json={"nivel": 1}).json()["session_id"]
    assert sessions.get(sid).usuario_id is None
    assert _terminar(c, sid).status_code == 200
    with db.conexion() as con:
        assert con.execute("SELECT COUNT(*) FROM consultas").fetchone()[0] == 0


def test_con_cuentas_obligatorias_hay_que_entrar_para_practicar(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "obligatoria")
    c = _cliente()
    r = c.post("/api/sessions", json={"nivel": 1})
    assert r.status_code == 401 and "Inicia sesión" in r.json()["detail"]
    _registrar(c, "ana@uni.test")
    assert c.post("/api/sessions", json={"nivel": 1}).status_code == 200


def test_un_error_de_la_base_no_rompe_la_evaluacion(admin, monkeypatch):
    est, _ = _estudiante()
    sid = est.post("/api/sessions", json={"nivel": 1}).json()["session_id"]

    def roto():
        raise OSError("disco lleno")

    monkeypatch.setattr(db, "conexion", roto)
    assert _terminar(est, sid).status_code == 200


def test_la_consulta_recuerda_a_su_usuario_tras_un_reinicio(cuentas):
    c = _cliente()
    uid = _registrar(c, "ana@uni.test").json()["usuario"]["id"]
    sid = c.post("/api/sessions", json={"nivel": 1}).json()["session_id"]
    sessions._store.pop(sid)
    assert sessions.get(sid).usuario_id == uid


def test_el_triaje_de_urgencias_tambien_se_guarda(admin, monkeypatch):
    monkeypatch.setattr(config, "SEGUIMIENTO_DEMO", True)
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    sid = est.post("/api/sessions", json={"modo": "urgencias", "caso_id": "u_infarto_01"}).json()["session_id"]
    s = sessions.get(sid)
    s.mensajes = [{"role": "user", "content": f"pregunta {i}"} for i in range(4)]
    sessions.guardar(s)
    assert est.post(f"/api/sessions/{sid}/triaje", json={"prioridad": "rojo", "accion": "emergencias"}).status_code == 200
    res = doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]
    assert len(res) == 1 and res[0]["modo"] == "urgencias" and res[0]["nivel"] is None


def test_el_docente_no_ve_lo_hecho_antes_de_que_el_estudiante_se_uniera(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante()
    _insertar_consulta(uid, cuando=db.ahora() - 1000)
    assert est.post("/api/grupos/unirse", json={"codigo": g["codigo"]}).status_code == 200
    assert doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"] == []
    _insertar_consulta(uid)  # una nueva sí cuenta
    assert len(doc.get(f"/api/docente/grupos/{g['id']}/resultados").json()["resultados"]) == 1


# ---------------------------------------------------------------- estadísticas y exportación

def test_estadisticas_del_grupo(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    (_, u1), (_, u2) = _estudiante("e1@uni.test", "Ana Uno", g["codigo"]), _estudiante("e2@uni.test", "Beto Dos", g["codigo"])
    _estudiante("e3@uni.test", "Sin Consultas", g["codigo"])
    _insertar_consulta(u1, puntaje=90, aprobado=True, faltantes=["Duración de la fiebre", "Viajes"], banderas=["Sangrado"], pistas=0, signos=True)
    _insertar_consulta(u1, "c_gea_01", puntaje=50, aprobado=False, faltantes=["Viajes"], correcto=False, pistas=2)
    _insertar_consulta(u2, puntaje=70, aprobado=True, faltantes=["Viajes", "Medicamentos"], banderas=["Sangrado"], signos=True)
    e = doc.get(f"/api/docente/grupos/{g['id']}/estadisticas").json()
    assert e["estudiantes"] == 3 and e["estudiantes_activos"] == 2 and e["consultas"] == 3
    assert e["promedio"] == 70.0 and e["aprobacion_pct"] == 67 and e["pistas_promedio"] == 0.7
    assert e["signos_vitales_pct"] == 67
    assert e["items_mas_omitidos"][0] == {"texto": "Viajes", "veces": 3, "porcentaje": 100}
    assert e["banderas_mas_omitidas"][0] == {"texto": "Sangrado", "veces": 2, "porcentaje": 67}
    casos = {c["caso_id"]: c for c in e["por_caso"]}
    assert casos["c_dengue_01"]["consultas"] == 2 and casos["c_dengue_01"]["diagnostico_correcto_pct"] == 100
    assert casos["c_gea_01"]["diagnostico_correcto_pct"] == 0
    ver = doc.get(f"/api/docente/grupos/{g['id']}").json()["estudiantes"]
    ana = next(x for x in ver if x["nombre"] == "Ana Uno")
    assert ana["consultas"] == 2 and ana["promedio"] == 70.0
    assert next(x for x in ver if x["nombre"] == "Sin Consultas")["promedio"] is None


def test_estadisticas_de_un_grupo_vacio_no_fallan(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    e = doc.get(f"/api/docente/grupos/{g['id']}/estadisticas").json()
    assert e["consultas"] == 0 and e["promedio"] is None and e["por_caso"] == [] and e["items_mas_omitidos"] == []


def test_exportar_csv_con_acentos_y_sin_inyeccion_de_formulas(admin):
    doc = _docente(admin)
    g = _grupo(doc, 'Grupo "Ñandú" <b>')
    _, uid = _estudiante("e1@uni.test", "Ángel Muñoz", g["codigo"])
    _insertar_consulta(uid, dx="=HYPERLINK(\"http://malo.test\",\"clic\")", faltantes=["+Viajes", "Fiebre"])
    r = doc.get(f"/api/docente/grupos/{g['id']}/resultados.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.text.startswith("﻿") and "filename=" in r.headers["content-disposition"]
    assert '"' not in r.headers["content-disposition"].split("filename=")[1].strip('"')
    assert 'filename="resultados-Grupo-Nandu-b.csv"' in r.headers["content-disposition"]  # sin acentos ni símbolos
    filas = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert filas[0][0] == "Estudiante" and len(filas) == 2
    fila = dict(zip(filas[0], filas[1]))
    assert fila["Estudiante"] == "Ángel Muñoz" and fila["Puntaje"] == "80" and fila["Aprobado"] == "sí"
    assert fila["Diagnóstico del estudiante"].startswith("'=")  # texto, no fórmula
    assert fila["Preguntas omitidas"] == "'+Viajes; Fiebre"


# ---------------------------------------------------------------- privacidad: borrar la propia cuenta

def test_el_estudiante_puede_borrar_su_cuenta_y_sus_resultados(admin):
    doc = _docente(admin)
    g = _grupo(doc)
    est, uid = _estudiante(codigo_grupo=g["codigo"])
    _insertar_consulta(uid)
    assert est.request("DELETE", "/api/auth/cuenta", json={"clave": "incorrecta-1"}).status_code == 401
    r = est.request("DELETE", "/api/auth/cuenta", json={"clave": CLAVE})
    assert r.status_code == 200
    with db.conexion() as con:
        for tabla in ("usuarios", "consultas", "miembros", "accesos"):
            assert con.execute(f"SELECT COUNT(*) FROM {tabla} WHERE {'id' if tabla == 'usuarios' else 'usuario_id'} = ?", (uid,)).fetchone()[0] == 0, tabla
    assert est.get("/api/auth/yo").json()["usuario"] is None
    assert doc.get(f"/api/docente/grupos/{g['id']}").json()["estudiantes"] == []


def test_los_docentes_no_se_borran_solos(admin):
    doc = _docente(admin)
    assert doc.request("DELETE", "/api/auth/cuenta", json={"clave": CLAVE}).status_code == 403
