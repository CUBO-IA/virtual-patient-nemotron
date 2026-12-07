"""Cuentas: contraseñas, accesos (cookie), roles y grupos (AGENTS.md §23).

- Contraseñas con scrypt (biblioteca estándar), con sal propia; nunca se guardan ni se devuelven.
- El acceso es una cookie HttpOnly con un token aleatorio; en la base solo se guarda su SHA-256, así que un
  volcado de la base no sirve para entrar.
- Límite de intentos fallidos por correo y dirección (en memoria).
- `AUTH_MODE=off` (por defecto): las rutas de cuentas responden 404 y la app funciona como siempre, anónima.
"""
import base64
import hashlib
import hmac
import re
import secrets
import time

from fastapi import HTTPException, Request, Response

from . import config, db

COOKIE = "pv_sesion"
ROLES = ("estudiante", "docente", "admin")
LONGITUD_MIN_CLAVE = 8
LONGITUD_MAX_CLAVE = 128  # acota el costo de scrypt
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_RE_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ALFABETO_CODIGO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sin letras ni cifras que se confunden (0/O, 1/I/L)
_LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}

# Intentos fallidos de acceso: {"correo|ip": [instantes]}. Es estado de seguridad (no de chat) y se pierde al reiniciar.
_fallos: dict[str, list[float]] = {}
MAX_FALLOS = 5
VENTANA_FALLOS = 15 * 60


# --------------------------------------------------------------------------- contraseñas

def hash_clave(clave: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(clave.encode("utf-8"), salt=sal, dklen=32, maxmem=64 * 1024 * 1024, **_SCRYPT)
    return "scrypt${n}${r}${p}${sal}${h}".format(
        **_SCRYPT, sal=base64.b64encode(sal).decode(), h=base64.b64encode(h).decode()
    )


def verificar_clave(clave: str, almacenado: str) -> bool:
    try:
        _, n, r, p, sal, esperado = almacenado.split("$")
        h = hashlib.scrypt(
            clave.encode("utf-8"), salt=base64.b64decode(sal), n=int(n), r=int(r), p=int(p),
            dklen=32, maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(h, base64.b64decode(esperado))
    except (ValueError, TypeError):
        return False


_HASH_FALSO = hash_clave("clave-que-nadie-usa")  # para tardar lo mismo cuando el correo no existe


def validar_datos(email: str, nombre: str, clave: str) -> tuple[str, str]:
    email = (email or "").strip().lower()
    nombre = " ".join((nombre or "").split())
    if not _RE_EMAIL.match(email) or len(email) > 254:
        raise HTTPException(422, "Escribe un correo válido.")
    if not (2 <= len(nombre) <= 80):
        raise HTTPException(422, "El nombre debe tener entre 2 y 80 caracteres.")
    if not (LONGITUD_MIN_CLAVE <= len(clave or "") <= LONGITUD_MAX_CLAVE):
        raise HTTPException(422, f"La contraseña debe tener entre {LONGITUD_MIN_CLAVE} y {LONGITUD_MAX_CLAVE} caracteres.")
    return email, nombre


# --------------------------------------------------------------------------- modo y accesos

def cuentas_activas() -> bool:
    return config.AUTH_MODE in ("opcional", "obligatoria")


def exigir_cuentas() -> None:
    if not cuentas_activas():
        raise HTTPException(404, "Las cuentas están desactivadas en este servidor (AUTH_MODE=off).")


def _publico(fila) -> dict:
    return {"id": fila["id"], "email": fila["email"], "nombre": fila["nombre"], "rol": fila["rol"]}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def crear_acceso(con, usuario_id: str) -> str:
    ahora = db.ahora()
    con.execute("DELETE FROM accesos WHERE expira_en < ?", (ahora,))  # limpieza oportunista
    token = secrets.token_urlsafe(32)
    con.execute(
        "INSERT INTO accesos (token_hash, usuario_id, creado_en, expira_en) VALUES (?, ?, ?, ?)",
        (_hash_token(token), usuario_id, ahora, ahora + config.SESION_AUTH_DIAS * 86400),
    )
    return token


def poner_cookie(respuesta: Response, token: str) -> None:
    respuesta.set_cookie(
        COOKIE, token, max_age=config.SESION_AUTH_DIAS * 86400, httponly=True, samesite="lax",
        secure=config.COOKIE_SECURE, path="/",
    )


def quitar_cookie(respuesta: Response) -> None:
    respuesta.delete_cookie(COOKIE, path="/")


def usuario_de_token(token: str | None) -> dict | None:
    if not token or not cuentas_activas():
        return None
    with db.conexion() as con:
        fila = con.execute(
            "SELECT u.* FROM accesos a JOIN usuarios u ON u.id = a.usuario_id "
            "WHERE a.token_hash = ? AND a.expira_en > ? AND u.activo = 1",
            (_hash_token(token), db.ahora()),
        ).fetchone()
    return _publico(fila) if fila else None


def usuario_actual(request: Request) -> dict | None:
    """Usuario de la cookie, o None (sin cuenta, cuentas apagadas o acceso vencido)."""
    return usuario_de_token(request.cookies.get(COOKIE))


def requerir_usuario(request: Request) -> dict:
    exigir_cuentas()
    u = usuario_actual(request)
    if not u:
        raise HTTPException(401, "Inicia sesión para continuar.")
    return u


def requerir_docente(request: Request) -> dict:
    u = requerir_usuario(request)
    if u["rol"] not in ("docente", "admin"):
        raise HTTPException(403, "Esta sección es para docentes.")
    return u


def requerir_admin(request: Request) -> dict:
    u = requerir_usuario(request)
    if u["rol"] != "admin":
        raise HTTPException(403, "Esta sección es para administradores.")
    return u


# --------------------------------------------------------------------------- intentos fallidos

def _clave_intentos(email: str, ip: str) -> str:
    return f"{email.strip().lower()}|{ip}"


def comprobar_limite(email: str, ip: str) -> None:
    clave = _clave_intentos(email, ip)
    ahora = time.monotonic()
    recientes = [t for t in _fallos.get(clave, []) if ahora - t < VENTANA_FALLOS]
    _fallos[clave] = recientes
    if len(recientes) >= MAX_FALLOS:
        raise HTTPException(429, "Demasiados intentos fallidos. Espera unos minutos e inténtalo de nuevo.")


def registrar_fallo(email: str, ip: str) -> None:
    _fallos.setdefault(_clave_intentos(email, ip), []).append(time.monotonic())


def limpiar_fallos(email: str, ip: str) -> None:
    _fallos.pop(_clave_intentos(email, ip), None)


# --------------------------------------------------------------------------- registro y acceso

def codigo_corto(n: int = 6) -> str:
    return "".join(secrets.choice(_ALFABETO_CODIGO) for _ in range(n))


def _rol_inicial(con, email: str, ip: str) -> str:
    """El primer administrador sale de ADMIN_EMAIL; sin eso, solo si nadie se ha registrado y la petición es local."""
    if config.ADMIN_EMAIL:
        return "admin" if email == config.ADMIN_EMAIL else "estudiante"
    hay_usuarios = con.execute("SELECT 1 FROM usuarios LIMIT 1").fetchone()
    return "admin" if (not hay_usuarios and ip in _LOOPBACK) else "estudiante"


def registrar(email: str, nombre: str, clave: str, ip: str, codigo_invitacion: str | None = None,
              codigo_grupo: str | None = None) -> tuple[dict, str]:
    """Crea la cuenta y su acceso. Devuelve (usuario, token). Todo o nada."""
    email, nombre = validar_datos(email, nombre, clave)
    ahora = db.ahora()
    with db.conexion() as con:
        if con.execute("SELECT 1 FROM usuarios WHERE email = ?", (email,)).fetchone():
            raise HTTPException(409, "Ya existe una cuenta con ese correo. Inicia sesión.")
        rol = _rol_inicial(con, email, ip)
        invitacion = None
        if codigo_invitacion:
            invitacion = con.execute(
                "SELECT * FROM invitaciones WHERE codigo = ? AND usada_por IS NULL AND expira_en > ?",
                (codigo_invitacion.strip(), ahora),
            ).fetchone()
            if not invitacion:
                raise HTTPException(422, "El código de invitación no es válido, ya se usó o venció.")
            rol = invitacion["rol"]
        grupo = None
        if codigo_grupo:
            grupo = con.execute(
                "SELECT id FROM grupos WHERE codigo = ? AND archivado = 0", (codigo_grupo.strip().upper(),)
            ).fetchone()
            if not grupo:
                raise HTTPException(422, "No existe un grupo con ese código.")
        uid = db.nuevo_id()
        con.execute(
            "INSERT INTO usuarios (id, email, nombre, rol, clave_hash, creado_en) VALUES (?, ?, ?, ?, ?, ?)",
            (uid, email, nombre, rol, hash_clave(clave), ahora),
        )
        if invitacion:
            con.execute("UPDATE invitaciones SET usada_por = ? WHERE codigo = ?", (uid, invitacion["codigo"]))
        if grupo and rol == "estudiante":
            con.execute("INSERT INTO miembros (grupo_id, usuario_id, unido_en) VALUES (?, ?, ?)", (grupo["id"], uid, ahora))
        token = crear_acceso(con, uid)
    return {"id": uid, "email": email, "nombre": nombre, "rol": rol}, token


def iniciar_sesion(email: str, clave: str, ip: str) -> tuple[dict, str]:
    email = (email or "").strip().lower()
    comprobar_limite(email, ip)
    with db.conexion() as con:
        fila = con.execute("SELECT * FROM usuarios WHERE email = ?", (email,)).fetchone()
        ok = verificar_clave(clave or "", fila["clave_hash"] if fila else _HASH_FALSO)
        if not (fila and ok and fila["activo"]):
            registrar_fallo(email, ip)
            raise HTTPException(401, "Correo o contraseña incorrectos.")
        limpiar_fallos(email, ip)
        return _publico(fila), crear_acceso(con, fila["id"])


def cerrar_sesion(token: str | None) -> None:
    if not token:
        return
    with db.conexion() as con:
        con.execute("DELETE FROM accesos WHERE token_hash = ?", (_hash_token(token),))


def unirse_a_grupo(usuario: dict, codigo: str) -> dict:
    if usuario["rol"] != "estudiante":
        raise HTTPException(403, "Solo las cuentas de estudiante se unen a grupos.")
    with db.conexion() as con:
        g = con.execute(
            "SELECT g.id, g.nombre, u.nombre AS docente FROM grupos g JOIN usuarios u ON u.id = g.docente_id "
            "WHERE g.codigo = ? AND g.archivado = 0",
            ((codigo or "").strip().upper(),),
        ).fetchone()
        if not g:
            raise HTTPException(404, "No existe un grupo con ese código.")
        con.execute(
            "INSERT OR IGNORE INTO miembros (grupo_id, usuario_id, unido_en) VALUES (?, ?, ?)",
            (g["id"], usuario["id"], db.ahora()),
        )
    return {"id": g["id"], "nombre": g["nombre"], "docente": g["docente"]}
