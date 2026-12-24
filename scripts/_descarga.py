"""Descarga de archivos con comprobación de SHA-256 (la usan descargar_reordenador.py y descargar_guias.py)."""
import hashlib
from pathlib import Path

import httpx


def sha256(archivo: Path) -> str:
    with archivo.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def bajar(url: str, destino: Path, esperado: str) -> bool:
    """Deja el archivo en `destino` solo si llegó completo y es el esperado."""
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    print(f"{destino.name}: descargando…", flush=True)
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as r, parcial.open("wb") as f:
            r.raise_for_status()
            for bloque in r.iter_bytes(1 << 20):
                f.write(bloque)
    except (httpx.HTTPError, OSError) as e:
        parcial.unlink(missing_ok=True)
        print(f"{destino.name}: no se pudo descargar ({type(e).__name__}). Vuelve a intentarlo.")
        return False
    if sha256(parcial) != esperado:
        parcial.unlink()
        print(f"{destino.name}: el archivo no es el esperado (llegó dañado o cambió en su sitio) y se borró.")
        return False
    parcial.replace(destino)
    return True
