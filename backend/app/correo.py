"""Envío de correo por SMTP con la biblioteca estándar (AGENTS.md §29). Hoy solo sirve para recuperar la contraseña.

La contraseña SMTP solo se lee de la configuración del servidor: nunca va en un mensaje de error ni en los registros.
"""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from . import config

log = logging.getLogger(__name__)
TIMEOUT = 10  # segundos: un SMTP lento no debe colgar el servidor


class CorreoError(Exception):
    """El correo no se pudo enviar. El mensaje es seguro de mostrar o registrar (no incluye credenciales)."""


def activo() -> bool:
    """¿Hay un servidor de correo configurado y una dirección pública para los enlaces?"""
    return bool(config.SMTP_HOST and config.SMTP_FROM and config.APP_URL)


def enviar(destino: str, asunto: str, texto: str) -> None:
    if not activo():
        raise CorreoError("El correo no está configurado en este servidor.")
    msg = EmailMessage()
    msg["From"] = config.SMTP_FROM
    msg["To"] = destino
    msg["Subject"] = asunto
    msg.set_content(texto)
    try:
        if config.SMTP_SEGURIDAD == "ssl":
            servidor = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=TIMEOUT, context=ssl.create_default_context())
        else:
            servidor = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=TIMEOUT)
        with servidor:
            if config.SMTP_SEGURIDAD == "starttls":
                servidor.starttls(context=ssl.create_default_context())
            if config.SMTP_USER:
                servidor.login(config.SMTP_USER, config.SMTP_PASSWORD)
            servidor.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        # Solo el tipo de error: el texto de la excepción podría traer datos del servidor o de la cuenta.
        raise CorreoError(f"No se pudo enviar el correo ({type(e).__name__}).") from None
