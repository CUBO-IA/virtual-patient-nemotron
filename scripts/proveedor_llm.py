"""Imprime el proveedor del modelo que usará la app según el .env (lo lee iniciar.bat)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import config  # noqa: E402

print(config.LLM_PROVIDER)
