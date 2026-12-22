"""Servicio de texto a voz para el paciente virtual.

Usa edge-tts con voces latinoamericanas repartidas por sexo y edad, y ajusta tono y velocidad según la edad.
"""

import asyncio
import hashlib
import logging
import re
from collections import OrderedDict
from pathlib import Path
from typing import AsyncIterator

import edge_tts

log = logging.getLogger(__name__)

# Voces por sexo y grupo de edad, elegidas de oído (2026-12). Cada paciente recibe siempre la misma de su grupo.
# Edge TTS no tiene voces de personas mayores: ese grupo usa voces graves y el perfil «adulto_mayor».
VOCES_POR_GRUPO = {
    ("F", "joven"): ("es-PE-CamilaNeural", "es-BO-SofiaNeural", "es-CL-CatalinaNeural"),
    ("F", "adulto"): (
        "es-SV-LorenaNeural", "es-GT-MartaNeural", "es-NI-YolandaNeural", "es-MX-DaliaNeural", "es-US-PalomaNeural",
    ),
    ("F", "adulto_mayor"): ("es-CO-SalomeNeural", "es-DO-RamonaNeural", "es-PY-TaniaNeural"),
    ("M", "joven"): ("es-PA-RobertoNeural", "es-BO-MarceloNeural"),
    ("M", "adulto"): (
        "es-MX-JorgeNeural", "es-CR-JuanNeural", "es-US-AlonsoNeural", "es-CL-LorenzoNeural", "es-PY-MarioNeural",
    ),
    ("M", "adulto_mayor"): ("es-NI-FedericoNeural", "es-EC-LuisNeural"),
}

# Claves en minúsculas: el nombre oficial lleva mayúsculas y un lookup
# con .lower() no lo encontraba.
VOCES_DISPONIBLES = {
    "femenina": "es-SV-LorenaNeural",
    "masculina": "es-SV-RodrigoNeural",
    "lorena": "es-SV-LorenaNeural",
    "rodrigo": "es-SV-RodrigoNeural",
    "es-sv-rodrigoneural": "es-SV-RodrigoNeural",
    **{voz.lower(): voz for voces in VOCES_POR_GRUPO.values() for voz in voces},
}

# edge-tts exige el signo en pitch y rate, incluso cuando el valor es cero.
PERFILES_EDAD = {
    "joven": {"pitch": "+25Hz", "rate": "+6%"},
    "adulto": {"pitch": "+0Hz", "rate": "+0%"},
    "adulto_mayor": {"pitch": "-12Hz", "rate": "-20%"},
}

_INTENTOS = 3


def resolver_voz(voz: str) -> str:
    """Devuelve el nombre oficial de la voz. Si no se reconoce, usa Rodrigo."""
    clave = (voz or "").strip().lower()
    return VOCES_DISPONIBLES.get(clave, "es-SV-RodrigoNeural")


def voz_y_perfil_persona(persona: dict) -> tuple[str, str]:
    """Elige la voz (según sexo y edad, siempre la misma para cada persona) y el perfil de edad del paciente."""
    sexo = "F" if (persona.get("sexo") or "M").strip().upper() == "F" else "M"

    try:
        edad = int(persona.get("edad", 35))
    except (TypeError, ValueError):
        edad = 35

    if edad < 30:
        perfil = "joven"
    elif edad >= 60:
        perfil = "adulto_mayor"
    else:
        perfil = "adulto"

    voces = VOCES_POR_GRUPO[(sexo, perfil)]
    # sha256 y no hash(): este último cambia en cada arranque y el paciente cambiaría de voz.
    clave = str(persona.get("id") or persona.get("nombre") or "")
    indice = int.from_bytes(hashlib.sha256(clave.encode("utf-8")).digest()[:4], "big") % len(voces)
    return voces[indice], perfil


def _perfil(perfil_edad: str) -> dict:
    clave = (perfil_edad or "adulto").strip().lower().replace(" ", "_")
    return PERFILES_EDAD.get(clave, PERFILES_EDAD["adulto"])


async def _sintetizar_una_vez(texto: str, voz: str, perfil_edad: str) -> bytes:
    config = _perfil(perfil_edad)
    comunicador = edge_tts.Communicate(
        text=texto,
        voice=resolver_voz(voz),
        pitch=config["pitch"],
        rate=config["rate"],
    )
    chunks: list[bytes] = []
    async for chunk in comunicador.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.append(chunk["data"])
    audio = b"".join(chunks)
    if not audio:
        raise RuntimeError("Edge TTS no devolvió audio.")
    return audio


def limpiar_texto_para_tts(texto: str) -> str:
    """Remueve marcas de formato y acotaciones tipo *tose* o *suspira*."""
    if not texto:
        return ""
    # Acotaciones entre corchetes: [tose]
    t = re.sub(r"\[[^\]]+\]", "", texto)
    # Acotaciones escénicas típicas entre asteriscos (ej. *suspira*, *se toca el pecho*)
    t = re.sub(r"\*(?:suspira|tose|queja|llora|pausa|duda|asiente|se\s+[^*]+|\w+ndo)\*", "", t, flags=re.IGNORECASE)
    # Quitar asteriscos y guiones bajos restantes (negritas/cursivas: **dolor** -> dolor)
    t = t.replace("*", "").replace("_", "")
    limpio = " ".join(t.split()).strip()
    return limpio or texto.strip()


async def sintetizar_bytes(texto: str, voz: str, perfil_edad: str) -> bytes:
    """Genera el MP3 en memoria. Reintenta si el servicio de Microsoft no manda audio."""
    limpio = (texto or "").strip()
    if not limpio:
        raise ValueError("El texto a sintetizar no puede estar vacío.")

    texto_audio = limpiar_texto_para_tts(limpio)
    ultimo: Exception | None = None
    for intento in range(1, _INTENTOS + 1):
        try:
            return await _sintetizar_una_vez(texto_audio, voz, perfil_edad)
        except ValueError:
            raise
        except Exception as e:
            ultimo = e
            log.warning("Intento %s/%s de TTS falló: %s", intento, _INTENTOS, e)
            if intento < _INTENTOS:
                await asyncio.sleep(0.4 * intento)

    raise RuntimeError(f"No se pudo generar la voz: {ultimo}")


# --------------------------------------------------------------------------- streaming y caché
# Antes se esperaba el MP3 completo (≈2 s) para empezar a sonar. Edge TTS manda el audio por trozos y el primero llega
# en ≈0,6-0,9 s, así que se reenvía al navegador a medida que llega y el audio empieza casi enseguida. Las respuestas
# completas se recuerdan (las más recientes) para que volver a escuchar un mensaje sea instantáneo.
_CACHE_MAX = 64
_cache: "OrderedDict[tuple, bytes]" = OrderedDict()


def _clave_cache(texto_audio: str, voz: str, perfil_edad: str) -> tuple:
    return (texto_audio, resolver_voz(voz), (perfil_edad or "adulto").strip().lower().replace(" ", "_"))


def desde_cache(texto: str, voz: str, perfil_edad: str) -> bytes | None:
    """Audio ya sintetizado del mismo texto, voz y perfil; None si no está."""
    clave = _clave_cache(limpiar_texto_para_tts((texto or "").strip()), voz, perfil_edad)
    audio = _cache.get(clave)
    if audio is not None:
        _cache.move_to_end(clave)
    return audio


def _guardar_en_cache(clave: tuple, audio: bytes) -> None:
    _cache[clave] = audio
    _cache.move_to_end(clave)
    while len(_cache) > _CACHE_MAX:
        _cache.popitem(last=False)


async def _stream_una_vez(texto: str, voz: str, perfil_edad: str) -> AsyncIterator[bytes]:
    config = _perfil(perfil_edad)
    comunicador = edge_tts.Communicate(text=texto, voice=resolver_voz(voz), pitch=config["pitch"], rate=config["rate"])
    async for chunk in comunicador.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            yield chunk["data"]


async def stream_audio(texto: str, voz: str, perfil_edad: str) -> AsyncIterator[bytes]:
    """Trozos de MP3 a medida que Edge TTS los produce. Reintenta solo si falla ANTES del primer trozo (después ya
    se envió audio y repetirlo lo duplicaría). Al terminar guarda la respuesta completa en la caché."""
    limpio = (texto or "").strip()
    if not limpio:
        raise ValueError("El texto a sintetizar no puede estar vacío.")
    texto_audio = limpiar_texto_para_tts(limpio)
    clave = _clave_cache(texto_audio, voz, perfil_edad)
    ultimo: Exception | None = None
    for intento in range(1, _INTENTOS + 1):
        partes: list[bytes] = []
        try:
            async for trozo in _stream_una_vez(texto_audio, voz, perfil_edad):
                partes.append(trozo)
                yield trozo
        except Exception as e:
            if partes:  # ya salió audio: no se puede reintentar sin duplicarlo
                raise RuntimeError(f"La voz se cortó a mitad: {e}") from e
            ultimo = e
            log.warning("Intento %s/%s de TTS falló: %s", intento, _INTENTOS, e)
            if intento < _INTENTOS:
                await asyncio.sleep(0.4 * intento)
            continue
        if not partes:
            ultimo = RuntimeError("Edge TTS no devolvió audio.")
            continue
        _guardar_en_cache(clave, b"".join(partes))
        return
    raise RuntimeError(f"No se pudo generar la voz: {ultimo}")


async def generar_audio_paciente(
    texto: str,
    voz: str,
    perfil_edad: str,
    nombre_archivo: str = "respuesta_paciente.mp3",
) -> str:
    """Genera un archivo MP3 en disco. Pensado para pruebas manuales."""
    try:
        audio_bytes = await sintetizar_bytes(texto, voz, perfil_edad)
        ruta = Path(nombre_archivo)
        if ruta.parent and not ruta.parent.exists():
            ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(audio_bytes)
        return f"Audio generado: {ruta} ({len(audio_bytes)} bytes)"
    except Exception as e:
        return f"Error al generar audio con Edge-TTS: {e}"
