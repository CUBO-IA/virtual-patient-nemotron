"""Deja lista la demo con modelos locales (lo llama iniciar-local.bat): solo descarga o instala lo que falte.

Ollama y sus modelos, el reordenador, las guías clínicas, Chroma (sin Docker) y el índice de las guías.
Sin el modelo de lenguaje no hay paciente: termina con código 1. Lo demás solo afecta a las citas: avisa y sigue.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import descargar_guias  # noqa: E402
import descargar_reordenador  # noqa: E402
import ingest_guias  # noqa: E402
from app import config, rag, reordenar  # noqa: E402

# La misma versión que la imagen de docker-compose.yml. Va en su propio entorno: choca con chromadb-client del backend.
CHROMA = "chromadb==1.5.9"
VENV_CHROMA = ROOT / ".venv-chroma"
CHROMA_DATOS = ROOT / ".datos" / "chroma"
INDICE = ROOT / ".datos" / "guias_indexadas.json"  # qué guías se indexaron y cuántos trozos quedaron
WINDOWS = os.name == "nt"


def _responde(url: str) -> bool:
    try:
        return httpx.get(url, timeout=2.0).status_code == 200
    except httpx.HTTPError:
        return False


def _esperar(url: str, segundos: int) -> bool:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if _responde(url):
            return True
        time.sleep(1)
    return False


def _abrir_minimizado(orden: list[str]) -> None:
    """Deja el programa en su propia ventana minimizada: sigue abierto al terminar este script."""
    if not WINDOWS:
        subprocess.Popen(orden, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return
    ventana = subprocess.STARTUPINFO()
    ventana.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    ventana.wShowWindow = 7  # SW_SHOWMINNOACTIVE
    subprocess.Popen(orden, startupinfo=ventana, creationflags=subprocess.CREATE_NEW_CONSOLE)


# --------------------------------------------------------------------------- Ollama

def _ollama_exe() -> str | None:
    """Recién instalado, Ollama aún no está en el PATH de las ventanas abiertas: se busca también en su carpeta."""
    local = Path(os.getenv("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return shutil.which("ollama") or (str(local) if local.is_file() else None)


def _modelos() -> set[str]:
    return {m.get("name", "") for m in httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=10.0).json().get("models", [])}


def ollama() -> str | None:
    """Enciende Ollama si hace falta. Devuelve su ejecutable, o None si no se puede usar."""
    exe = _ollama_exe()
    if not exe:
        print("[ERROR] Ollama no esta instalado. Descargalo de https://ollama.com/download y vuelve a abrir este archivo.")
        return None
    if not _responde(f"{config.OLLAMA_URL}/api/tags"):
        print("[INFO] Encendiendo Ollama...", flush=True)
        _abrir_minimizado([exe, "serve"])
        if not _esperar(f"{config.OLLAMA_URL}/api/tags", 60):
            print("[ERROR] Ollama no respondio en un minuto.")
            return None
    return exe


def modelo(exe: str, nombre: str) -> bool:
    if (nombre if ":" in nombre else f"{nombre}:latest") in _modelos():
        return True
    print(f"[INFO] Descargando {nombre} (solo la primera vez)...", flush=True)
    return subprocess.run([exe, "pull", nombre]).returncode == 0


# --------------------------------------------------------------------------- Citas de guías

def reordenador() -> bool:
    if reordenar.disponible():
        return True
    print("[INFO] Instalando el reordenador de citas (590 MB, solo la primera vez)...", flush=True)
    pip = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "backend" / "requirements-reordenador.txt")])
    # En otro proceso: este no ve los paquetes recién instalados
    return pip.returncode == 0 and subprocess.run([sys.executable, descargar_reordenador.__file__]).returncode == 0


def chroma() -> bool:
    latido = f"{config.CHROMA_URL}/api/v2/heartbeat"
    if _responde(latido):  # ya abierto por un arranque anterior o por Docker
        return True
    carpeta = VENV_CHROMA / ("Scripts" if WINDOWS else "bin")
    exe = carpeta / ("chroma.exe" if WINDOWS else "chroma")
    if not exe.is_file():
        print("[INFO] Instalando Chroma, la base de las guias (solo la primera vez)...", flush=True)
        python = carpeta / ("python.exe" if WINDOWS else "python")
        for orden in ([sys.executable, "-m", "venv", str(VENV_CHROMA)], [str(python), "-m", "pip", "install", "-q", CHROMA]):
            if subprocess.run(orden).returncode:
                return False
    CHROMA_DATOS.mkdir(parents=True, exist_ok=True)
    print("[INFO] Encendiendo Chroma...", flush=True)
    url = httpx.URL(config.CHROMA_URL)
    _abrir_minimizado([str(exe), "run", "--path", str(CHROMA_DATOS), "--host", url.host, "--port", str(url.port or 8001)])
    return _esperar(latido, 60)


def _trozos_indexados() -> int:
    try:
        return rag.cliente_chroma().get_collection(name=rag.COLECCION).count()
    except Exception:  # la colección aún no existe
        return 0


def _guias_en_disco() -> dict[str, int]:
    return {f.name: f.stat().st_size for f in ingest_guias.archivos_de_guias()}


def indexado() -> bool:
    try:
        previo = json.loads(INDICE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return previo.get("guias") == _guias_en_disco() and 0 < previo.get("trozos", 0) == _trozos_indexados()


def indexar(exe: str) -> bool:
    if not _guias_en_disco():
        return False
    if indexado():
        return True
    print("[INFO] Indexando las guias (solo la primera vez o si cambian)...", flush=True)
    INDICE.unlink(missing_ok=True)
    # Aquí la GPU está libre y es mucho más rápida; al terminar se descarga para dejarle el sitio al paciente
    config.EMBED_EN_CPU = False
    try:
        bien = ingest_guias.main() == 0
    finally:
        config.EMBED_EN_CPU = True
        subprocess.run([exe, "stop", config.EMBED_MODEL], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if bien:
        INDICE.write_text(json.dumps({"guias": _guias_en_disco(), "trozos": _trozos_indexados()}, ensure_ascii=False), encoding="utf-8")
    return bien


def main() -> int:
    exe = ollama()
    if not exe or not modelo(exe, config.LLM_MODEL):
        print("[ERROR] Sin el modelo de lenguaje el paciente no puede responder.")
        return 1
    avisos = []
    if not reordenador():
        avisos.append("Sin reordenador: las citas las elige el modelo de lenguaje, mas lento.")
    if descargar_guias.main():
        avisos.append("Falta alguna guia (ver arriba): esos casos se explican sin citas.")
    if not (modelo(exe, config.EMBED_MODEL) and chroma() and indexar(exe)):
        avisos.append("El indice de guias no quedo listo: la evaluacion puede salir sin citas.")
    for aviso in avisos:
        print(f"[AVISO] {aviso}")
    print(f"[OK] Modelo local listo: {config.LLM_MODEL}." + ("" if avisos else " Citas de guias listas."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
