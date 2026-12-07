"""Recuperar y cambiar la contraseña (backend/app/recuperacion.py y correo.py). No envían correos de verdad."""
import logging
import re
import sqlite3
import time
from unittest.mock import MagicMock, patch

import pytest

from app import auth, config, correo, db, recuperacion
from .test_cuentas import CLAVE, _cliente, _registrar, admin, cuentas  # noqa: F401

NUEVA = "otra-clave-larga-9"
APP = "https://pv.uni.test"


@pytest.fixture(autouse=True)
def _aislar(monkeypatch):
    recuperacion._pedidos.clear()
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.uni.test")
    monkeypatch.setattr(config, "SMTP_FROM", "Paciente Virtual <no-responder@uni.test>")
    monkeypatch.setattr(config, "APP_URL", APP)
    monkeypatch.setattr(config, "RESTABLECER_MINUTOS", 60)


@pytest.fixture
def buzon(monkeypatch):
    """Los correos que se «enviarían»: lista de (destino, asunto, texto)."""
    enviados = []
    monkeypatch.setattr(correo, "enviar", lambda destino, asunto, texto: enviados.append((destino, asunto, texto)))
    return enviados


def _token(texto: str) -> str:
    m = re.search(r"\?restablecer=([A-Za-z0-9_-]+)", texto)
    assert m, texto
    return m.group(1)


def _pedir(c, email="ana@uni.test", **kw):
    return c.post("/api/auth/recuperar", json={"email": email}, **kw)


def _cuenta(admin, email="ana@uni.test"):
    c = _cliente()
    assert _registrar(c, email, "Ana Prueba").status_code == 200
    return c


# ---------------------------------------------------------------- disponibilidad

def test_con_las_cuentas_apagadas_no_hay_recuperacion():
    c = _cliente()
    assert _pedir(c).status_code == 404
    assert c.post("/api/auth/restablecer", json={"token": "x", "clave": NUEVA}).status_code == 404
    assert c.post("/api/auth/cambiar-clave", json={"clave_actual": CLAVE, "clave_nueva": NUEVA}).status_code == 404


def test_sin_smtp_la_recuperacion_esta_apagada_y_lo_dice(admin, monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    assert admin.get("/api/auth/yo").json()["recuperacion"] is False
    r = _pedir(admin)
    assert r.status_code == 503 and "no está configurada" in r.json()["detail"]
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.uni.test")
    monkeypatch.setattr(config, "APP_URL", "")  # sin dirección pública no se puede armar el enlace
    assert admin.get("/api/auth/yo").json()["recuperacion"] is False


def test_con_smtp_la_interfaz_puede_ofrecerla(admin):
    assert admin.get("/api/auth/yo").json()["recuperacion"] is True


# ---------------------------------------------------------------- pedir el enlace

def test_la_respuesta_es_la_misma_exista_o_no_el_correo(admin, buzon):
    _cuenta(admin)
    existe = _pedir(_cliente(), "ana@uni.test")
    no_existe = _pedir(_cliente(), "nadie@uni.test")
    assert existe.status_code == no_existe.status_code == 200
    assert existe.json() == no_existe.json() and "Si ese correo" in existe.json()["mensaje"]
    assert [d for d, _, _ in buzon] == ["ana@uni.test"]  # solo se escribe a quien tiene cuenta


def test_el_correo_lleva_un_enlace_de_app_url_y_no_de_la_peticion(admin, buzon):
    _cuenta(admin)
    _pedir(_cliente(), "ana@uni.test", headers={"Host": "malo.example", "X-Forwarded-Host": "malo.example"})
    destino, asunto, texto = buzon[0]
    assert "Restablece tu contraseña" in asunto and "Ana Prueba" in texto and "60 minutos" in texto
    assert f"{APP}/?restablecer=" in texto and "malo.example" not in texto
    assert CLAVE not in texto


def test_app_url_con_barra_final_no_duplica_la_barra(admin, buzon, monkeypatch):
    monkeypatch.setattr(config, "APP_URL", "https://pv.uni.test")  # config ya la normaliza al leer el .env
    _cuenta(admin)
    _pedir(_cliente())
    assert "https://pv.uni.test/?restablecer=" in buzon[0][2] and "//?restablecer" not in buzon[0][2]


def test_solo_se_guarda_el_hash_del_token(admin, buzon):
    _cuenta(admin)
    _pedir(_cliente())
    token = _token(buzon[0][2])
    with db.conexion() as con:
        filas = con.execute("SELECT * FROM restablecimientos").fetchall()
    assert len(filas) == 1 and token not in "".join(str(tuple(f)) for f in filas)
    assert filas[0]["token_hash"] == auth._hash_token(token) and filas[0]["usado_en"] is None


def test_el_correo_distingue_mayusculas_y_espacios_del_que_se_escribio(admin, buzon):
    _cuenta(admin)
    assert _pedir(_cliente(), "  ANA@Uni.Test ").status_code == 200
    assert len(buzon) == 1


def test_un_enlace_nuevo_anula_el_anterior(admin, buzon):
    _cuenta(admin)
    _pedir(_cliente())
    _pedir(_cliente())
    primero, segundo = (_token(b[2]) for b in buzon)
    c = _cliente()
    assert c.post("/api/auth/restablecer", json={"token": primero, "clave": NUEVA}).status_code == 400
    assert c.post("/api/auth/restablecer", json={"token": segundo, "clave": NUEVA}).status_code == 200


def test_una_cuenta_desactivada_no_recibe_enlace(admin, buzon):
    _cuenta(admin)
    with db.conexion() as con:
        con.execute("UPDATE usuarios SET activo = 0 WHERE email = 'ana@uni.test'")
    assert _pedir(_cliente()).status_code == 200
    assert buzon == []


def test_limite_de_pedidos_por_correo_y_por_direccion(admin, buzon):
    _cuenta(admin)
    c = _cliente()
    for _ in range(recuperacion.MAX_PEDIDOS_CORREO):
        assert _pedir(c).status_code == 200
    r = _pedir(c)
    assert r.status_code == 429  # cuenta aunque el correo no exista, así no delata nada
    assert _pedir(c, "otra@uni.test").status_code == 200  # otro correo sigue pudiendo
    recuperacion._pedidos.clear()
    for i in range(recuperacion.MAX_PEDIDOS_IP):
        assert _pedir(c, f"u{i}@uni.test").status_code == 200
    assert _pedir(c, "u99@uni.test").status_code == 429


def test_si_el_correo_falla_quien_lo_pidio_no_se_entera_y_no_se_registra_el_token(admin, monkeypatch, caplog):
    _cuenta(admin)

    def roto(destino, asunto, texto):
        raise correo.CorreoError("No se pudo enviar el correo (SMTPAuthenticationError).")

    monkeypatch.setattr(correo, "enviar", roto)
    with caplog.at_level(logging.DEBUG):
        r = _pedir(_cliente())
    assert r.status_code == 200 and "Si ese correo" in r.json()["mensaje"]
    assert "No se envió el correo de recuperación" in caplog.text
    with db.conexion() as con:
        token_hash = con.execute("SELECT token_hash FROM restablecimientos").fetchone()[0]
    assert token_hash not in caplog.text and "restablecer=" not in caplog.text


# ---------------------------------------------------------------- restablecer

def test_restablecer_cambia_la_clave_cierra_los_accesos_y_el_enlace_es_de_un_uso(admin, buzon):
    abierta = _cuenta(admin)  # ya tiene un acceso abierto en otro equipo
    assert abierta.get("/api/auth/yo").json()["usuario"] is not None
    _pedir(_cliente())
    token = _token(buzon[0][2])
    c = _cliente()
    assert c.post("/api/auth/restablecer", json={"token": token, "clave": NUEVA}).json() == {"ok": True}
    assert abierta.get("/api/auth/yo").json()["usuario"] is None  # el acceso viejo ya no sirve
    assert _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 401
    assert _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": NUEVA}).status_code == 200
    again = c.post("/api/auth/restablecer", json={"token": token, "clave": "tercera-clave-77"})
    assert again.status_code == 400 and "no es válido" in again.json()["detail"]


def test_restablecer_no_inicia_sesion_solo(admin, buzon):
    _cuenta(admin)
    _pedir(_cliente())
    c = _cliente()
    r = c.post("/api/auth/restablecer", json={"token": _token(buzon[0][2]), "clave": NUEVA})
    assert r.status_code == 200 and "set-cookie" not in r.headers and c.get("/api/auth/yo").json()["usuario"] is None


@pytest.mark.parametrize("clave", ["corta", "x" * 129, ""])
def test_una_clave_invalida_no_gasta_el_enlace(admin, buzon, clave):
    _cuenta(admin)
    _pedir(_cliente())
    token = _token(buzon[0][2])
    c = _cliente()
    assert c.post("/api/auth/restablecer", json={"token": token, "clave": clave}).status_code == 422
    assert c.post("/api/auth/restablecer", json={"token": token, "clave": NUEVA}).status_code == 200


def test_enlaces_vencidos_o_inventados_dan_el_mismo_error(admin, buzon):
    _cuenta(admin)
    _pedir(_cliente())
    token = _token(buzon[0][2])
    with db.conexion() as con:
        con.execute("UPDATE restablecimientos SET expira_en = ?", (time.time() - 1,))
    c = _cliente()
    vencido = c.post("/api/auth/restablecer", json={"token": token, "clave": NUEVA})
    falso = c.post("/api/auth/restablecer", json={"token": "no-existe", "clave": NUEVA})
    assert vencido.status_code == falso.status_code == 400 and vencido.json() == falso.json()
    assert _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 200  # nada cambió


def test_restablecer_levanta_el_bloqueo_por_intentos_fallidos(admin, buzon):
    _cuenta(admin)
    c = _cliente()
    for _ in range(auth.MAX_FALLOS):
        c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": "mal-mal-mal"})
    assert c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 429
    _pedir(_cliente())
    c.post("/api/auth/restablecer", json={"token": _token(buzon[0][2]), "clave": NUEVA})
    assert c.post("/api/auth/login", json={"email": "ana@uni.test", "clave": NUEVA}).status_code == 200


def test_la_clave_nueva_no_se_guarda_en_claro(admin, buzon):
    _cuenta(admin)
    _pedir(_cliente())
    _cliente().post("/api/auth/restablecer", json={"token": _token(buzon[0][2]), "clave": NUEVA})
    with db.conexion() as con:
        h = con.execute("SELECT clave_hash FROM usuarios WHERE email = 'ana@uni.test'").fetchone()[0]
    assert h.startswith("scrypt$") and NUEVA not in h


# ---------------------------------------------------------------- cambiar la clave con la sesión abierta

def test_cambiar_clave_mantiene_este_equipo_y_cierra_los_demas(admin):
    c1 = _cuenta(admin)
    c2 = _cliente()
    assert c2.post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 200
    r = c1.post("/api/auth/cambiar-clave", json={"clave_actual": CLAVE, "clave_nueva": NUEVA})
    assert r.status_code == 200
    assert c1.get("/api/auth/yo").json()["usuario"] is not None
    assert c2.get("/api/auth/yo").json()["usuario"] is None
    assert _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": NUEVA}).status_code == 200
    assert _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 401


def test_cambiar_clave_exige_la_actual_y_la_protege_del_adivinador(admin):
    c = _cuenta(admin)
    for _ in range(auth.MAX_FALLOS):
        r = c.post("/api/auth/cambiar-clave", json={"clave_actual": "incorrecta-1", "clave_nueva": NUEVA})
        assert r.status_code == 401
    bloqueado = c.post("/api/auth/cambiar-clave", json={"clave_actual": CLAVE, "clave_nueva": NUEVA})
    assert bloqueado.status_code == 429  # el contador es el mismo que el del acceso, por correo y dirección
    auth._fallos.clear()
    assert _cliente().post("/api/auth/login", json={"email": "ana@uni.test", "clave": CLAVE}).status_code == 200  # no cambió


def test_cambiar_clave_valida_la_nueva_y_pide_sesion(admin):
    c = _cuenta(admin)
    assert c.post("/api/auth/cambiar-clave", json={"clave_actual": CLAVE, "clave_nueva": "corta"}).status_code == 422
    assert _cliente().post("/api/auth/cambiar-clave", json={"clave_actual": CLAVE, "clave_nueva": NUEVA}).status_code == 401


def test_cambiar_clave_anula_los_enlaces_pendientes(admin, buzon):
    c = _cuenta(admin)
    _pedir(_cliente())
    token = _token(buzon[0][2])
    c.post("/api/auth/cambiar-clave", json={"clave_actual": CLAVE, "clave_nueva": NUEVA})
    assert _cliente().post("/api/auth/restablecer", json={"token": token, "clave": "tercera-clave-77"}).status_code == 400


# ---------------------------------------------------------------- el envío por SMTP (sin red)

def _enviar_con(seguridad, usuario="cuenta", clave="secreta-smtp", monkeypatch=None):
    monkeypatch.setattr(config, "SMTP_SEGURIDAD", seguridad)
    monkeypatch.setattr(config, "SMTP_USER", usuario)
    monkeypatch.setattr(config, "SMTP_PASSWORD", clave)
    servidor = MagicMock()
    servidor.__enter__.return_value = servidor
    with patch("app.correo.smtplib.SMTP", return_value=servidor) as plano, patch("app.correo.smtplib.SMTP_SSL", return_value=servidor) as ssl_:
        correo.enviar("ana@uni.test", "Asunto", "Texto")
    return servidor, plano, ssl_


def test_smtp_con_starttls_inicia_sesion_y_envia(monkeypatch):
    servidor, plano, ssl_ = _enviar_con("starttls", monkeypatch=monkeypatch)
    plano.assert_called_once()
    assert plano.call_args.kwargs["timeout"] == correo.TIMEOUT and not ssl_.called
    servidor.starttls.assert_called_once()
    servidor.login.assert_called_once_with("cuenta", "secreta-smtp")
    msg = servidor.send_message.call_args.args[0]
    assert msg["To"] == "ana@uni.test" and msg["Subject"] == "Asunto" and "no-responder@uni.test" in msg["From"]


def test_smtp_con_ssl_directo(monkeypatch):
    servidor, plano, ssl_ = _enviar_con("ssl", monkeypatch=monkeypatch)
    ssl_.assert_called_once() and not plano.called
    assert not servidor.starttls.called and servidor.send_message.called


def test_smtp_sin_cuenta_ni_cifrado_no_inicia_sesion(monkeypatch):
    servidor, _, _ = _enviar_con("ninguna", usuario="", monkeypatch=monkeypatch)
    assert not servidor.starttls.called and not servidor.login.called and servidor.send_message.called


def test_un_fallo_de_smtp_no_filtra_la_clave_ni_el_texto_del_servidor(monkeypatch):
    import smtplib

    monkeypatch.setattr(config, "SMTP_PASSWORD", "secreta-smtp")
    servidor = MagicMock()
    servidor.__enter__.return_value = servidor
    servidor.login.side_effect = smtplib.SMTPAuthenticationError(535, b"usuario cuenta y clave secreta-smtp incorrectos")
    monkeypatch.setattr(config, "SMTP_USER", "cuenta")
    with patch("app.correo.smtplib.SMTP", return_value=servidor), pytest.raises(correo.CorreoError) as e:
        correo.enviar("ana@uni.test", "A", "T")
    assert "secreta-smtp" not in str(e.value) and "SMTPAuthenticationError" in str(e.value)
    with patch("app.correo.smtplib.SMTP", side_effect=OSError("no hay ruta a smtp.uni.test")), pytest.raises(correo.CorreoError) as e2:
        correo.enviar("ana@uni.test", "A", "T")
    assert "smtp.uni.test" not in str(e2.value)


def test_enviar_sin_configuracion_da_error_claro(monkeypatch):
    monkeypatch.setattr(config, "SMTP_HOST", "")
    with pytest.raises(correo.CorreoError, match="no está configurado"):
        correo.enviar("a@b.co", "A", "T")


# ---------------------------------------------------------------- migración

def test_una_base_de_la_version_5_recibe_la_tabla_de_enlaces(tmp_path, monkeypatch):
    ruta = tmp_path / "v5.db"
    con = sqlite3.connect(ruta)
    con.executescript("".join(db._MIGRACIONES[:5]) + "PRAGMA user_version = 5;")
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DB_PATH", ruta)
    with db.conexion() as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == db.VERSION_ESQUEMA
        c.execute("SELECT * FROM restablecimientos")
