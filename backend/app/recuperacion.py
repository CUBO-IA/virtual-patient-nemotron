"""Recuperar y cambiar la contraseña (AGENTS.md §29).

- El enlace del correo lleva un token aleatorio de un solo uso que vale `RESTABLECER_MINUTOS`; en la base solo se guarda
  su SHA-256 (un volcado de la base no sirve para restablecer cuentas).
- Pedir el enlace responde siempre lo mismo exista o no el correo, y el envío va en segundo plano para que el tiempo de
  respuesta tampoco delate si existe. El enlace sale de `APP_URL`, nunca de la cabecera Host de la petición.
- Al restablecer o cambiar la contraseña se cierran los demás accesos de la cuenta.
"""
import logging
import secrets
import time

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import auth, config, correo, db
from .cuentas import ip_de

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

# Pedidos de enlace: {"clave": [instantes]}. Estado de seguridad en memoria (se pierde al reiniciar), como los fallos de acceso.
_pedidos: dict[str, list[float]] = {}
MAX_PEDIDOS_CORREO = 3  # por correo y dirección, por hora
MAX_PEDIDOS_IP = 10  # por dirección, por hora
VENTANA_PEDIDOS = 60 * 60

MENSAJE = "Si ese correo tiene una cuenta, te enviamos un enlace para elegir una contraseña nueva. Revisa también la carpeta de spam."


class RecuperarIn(BaseModel):
    email: str = Field(max_length=254)


class RestablecerIn(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    clave: str = Field(max_length=500)


class CambiarClaveIn(BaseModel):
    clave_actual: str = Field(max_length=500)
    clave_nueva: str = Field(max_length=500)


def _validar_clave_nueva(clave: str) -> None:
    if not (auth.LONGITUD_MIN_CLAVE <= len(clave or "") <= auth.LONGITUD_MAX_CLAVE):
        raise HTTPException(422, f"La contraseña debe tener entre {auth.LONGITUD_MIN_CLAVE} y {auth.LONGITUD_MAX_CLAVE} caracteres.")


def _limite_de_pedidos(email: str, ip: str) -> None:
    """429 si se pidieron demasiados enlaces (cuenta la petición, exista o no el correo)."""
    ahora = time.monotonic()
    for clave, maximo in ((f"{email}|{ip}", MAX_PEDIDOS_CORREO), (f"ip|{ip}", MAX_PEDIDOS_IP)):
        recientes = [t for t in _pedidos.get(clave, []) if ahora - t < VENTANA_PEDIDOS]
        if len(recientes) >= maximo:
            _pedidos[clave] = recientes
            raise HTTPException(429, "Pediste demasiados enlaces. Espera un rato e inténtalo de nuevo.")
        recientes.append(ahora)
        _pedidos[clave] = recientes


def _enviar_enlace(destino: str, nombre: str, token: str) -> None:
    """Tarea en segundo plano. Un fallo se registra sin datos sensibles y no cambia lo que vio quien lo pidió."""
    enlace = f"{config.APP_URL}/?restablecer={token}"
    texto = (
        f"Hola, {nombre}.\n\n"
        "Alguien pidió restablecer la contraseña de tu cuenta de Paciente Virtual. Si fuiste tú, abre este enlace "
        f"y elige una contraseña nueva (vale {config.RESTABLECER_MINUTOS} minutos y solo se puede usar una vez):\n\n"
        f"{enlace}\n\n"
        "Si no lo pediste, ignora este mensaje: tu contraseña sigue igual.\n"
    )
    try:
        correo.enviar(destino, "Restablece tu contraseña de Paciente Virtual", texto)
    except correo.CorreoError as e:
        log.warning("No se envió el correo de recuperación: %s", e)


@router.post("/auth/recuperar")
def recuperar(body: RecuperarIn, request: Request, segundo_plano: BackgroundTasks):
    auth.exigir_cuentas()
    if not correo.activo():
        raise HTTPException(503, "La recuperación por correo no está configurada en este servidor. Pide ayuda a tu docente o administrador.")
    email = (body.email or "").strip().lower()
    _limite_de_pedidos(email, ip_de(request))
    ahora = db.ahora()
    with db.conexion() as con:
        u = con.execute("SELECT id, nombre FROM usuarios WHERE email = ? AND activo = 1", (email,)).fetchone()
        if u:
            con.execute("DELETE FROM restablecimientos WHERE usuario_id = ? OR expira_en < ?", (u["id"], ahora))  # el enlace nuevo anula el anterior
            token = secrets.token_urlsafe(32)
            con.execute(
                "INSERT INTO restablecimientos (token_hash, usuario_id, creado_en, expira_en) VALUES (?, ?, ?, ?)",
                (auth._hash_token(token), u["id"], ahora, ahora + config.RESTABLECER_MINUTOS * 60),
            )
            segundo_plano.add_task(_enviar_enlace, email, u["nombre"], token)
    return {"ok": True, "mensaje": MENSAJE}


@router.post("/auth/restablecer")
def restablecer(body: RestablecerIn):
    auth.exigir_cuentas()
    _validar_clave_nueva(body.clave)  # antes de tocar el token: una contraseña corta no lo gasta
    ahora = db.ahora()
    with db.conexion() as con:
        f = con.execute(
            "SELECT r.usuario_id, u.email FROM restablecimientos r JOIN usuarios u ON u.id = r.usuario_id "
            "WHERE r.token_hash = ? AND r.usado_en IS NULL AND r.expira_en > ? AND u.activo = 1",
            (auth._hash_token(body.token), ahora),
        ).fetchone()
        if not f:
            raise HTTPException(400, "El enlace no es válido o ya venció. Pide uno nuevo.")
        con.execute("UPDATE usuarios SET clave_hash = ? WHERE id = ?", (auth.hash_clave(body.clave), f["usuario_id"]))
        con.execute("DELETE FROM restablecimientos WHERE usuario_id = ?", (f["usuario_id"],))
        con.execute("DELETE FROM accesos WHERE usuario_id = ?", (f["usuario_id"],))  # quien tuviera la cuenta abierta debe volver a entrar
    for clave in [k for k in auth._fallos if k.startswith(f["email"] + "|")]:
        auth._fallos.pop(clave, None)  # si estaba bloqueada por intentos fallidos, ya puede entrar
    return {"ok": True}


@router.post("/auth/cambiar-clave")
def cambiar_clave(body: CambiarClaveIn, request: Request, usuario: dict = Depends(auth.requerir_usuario)):
    _validar_clave_nueva(body.clave_nueva)
    ip = ip_de(request)
    auth.comprobar_limite(usuario["email"], ip)  # misma protección que el acceso: no se puede adivinar la actual
    with db.conexion() as con:
        f = con.execute("SELECT clave_hash FROM usuarios WHERE id = ?", (usuario["id"],)).fetchone()
        if not f or not auth.verificar_clave(body.clave_actual, f["clave_hash"]):
            auth.registrar_fallo(usuario["email"], ip)
            raise HTTPException(401, "La contraseña actual no es correcta.")
        con.execute("UPDATE usuarios SET clave_hash = ? WHERE id = ?", (auth.hash_clave(body.clave_nueva), usuario["id"]))
        actual = auth._hash_token(request.cookies.get(auth.COOKIE) or "")
        con.execute("DELETE FROM accesos WHERE usuario_id = ? AND token_hash != ?", (usuario["id"], actual))  # los demás equipos salen
        con.execute("DELETE FROM restablecimientos WHERE usuario_id = ?", (usuario["id"],))
    auth.limpiar_fallos(usuario["email"], ip)
    return {"ok": True}
