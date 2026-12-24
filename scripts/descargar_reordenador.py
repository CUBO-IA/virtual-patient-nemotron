"""Descarga el reordenador que mejora las citas de guías con Ollama y con Gemini (≈590 MB) a data/modelos/reordenador/.

Uso:
  .venv\\Scripts\\python.exe -m pip install -r backend\\requirements-reordenador.txt
  .venv\\Scripts\\python.exe scripts\\descargar_reordenador.py
"""
import hashlib
import sys
from importlib.util import find_spec
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import config, reordenar  # noqa: E402


def _sha256(archivo: Path) -> str:
    with archivo.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def descargar(nombre: str, ruta: str, esperado: str) -> bool:
    destino = config.REORDENADOR_DIR / nombre
    if destino.is_file() and _sha256(destino) == esperado:
        print(f"{nombre}: ya estaba descargado.")
        return True
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    url = f"https://huggingface.co/{reordenar.REPO}/resolve/{reordenar.REVISION}/{ruta}"
    print(f"{nombre}: descargando…")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=60.0) as r, parcial.open("wb") as f:
            r.raise_for_status()
            for bloque in r.iter_bytes(1 << 20):
                f.write(bloque)
    except (httpx.HTTPError, OSError) as e:
        parcial.unlink(missing_ok=True)
        print(f"{nombre}: no se pudo descargar ({type(e).__name__}). Vuelve a intentarlo.")
        return False
    if _sha256(parcial) != esperado:
        parcial.unlink()
        print(f"{nombre}: el archivo llegó dañado y se borró. Vuelve a intentarlo.")
        return False
    parcial.replace(destino)
    return True


def main() -> int:
    config.REORDENADOR_DIR.mkdir(parents=True, exist_ok=True)
    if not all([descargar(nombre, *datos) for nombre, datos in reordenar.ARCHIVOS.items()]):
        return 1
    if faltan := [p for p in reordenar.PAQUETES if not find_spec(p)]:
        print(f"Faltan paquetes ({', '.join(faltan)}): instala backend/requirements-reordenador.txt")
        return 1
    print("Listo. Reinicia el backend: con Ollama las citas ya no pasan por el modelo de lenguaje; con Gemini, solo se citan las mejores.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
