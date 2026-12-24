"""Descarga el reordenador que mejora las citas de guías con Ollama y con Gemini (≈590 MB) a data/modelos/reordenador/.

Uso:
  .venv\\Scripts\\python.exe -m pip install -r backend\\requirements-reordenador.txt
  .venv\\Scripts\\python.exe scripts\\descargar_reordenador.py
"""
import sys
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from _descarga import bajar, sha256  # noqa: E402
from app import config, reordenar  # noqa: E402


def descargar(nombre: str, ruta: str, esperado: str) -> bool:
    destino = config.REORDENADOR_DIR / nombre
    if destino.is_file() and sha256(destino) == esperado:
        print(f"{nombre}: ya estaba descargado.")
        return True
    return bajar(f"https://huggingface.co/{reordenar.REPO}/resolve/{reordenar.REVISION}/{ruta}", destino, esperado)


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
