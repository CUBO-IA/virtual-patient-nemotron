import json
import os
from pathlib import Path

ROOT =Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"


def _load_env_file():
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434").rstrip("/")


def _json_env(nombre: str) -> dict:
    """Objeto JSON de una variable de entorno. Si es inválido, se ignora y se avisa (no tumba el arranque)."""
    crudo = os.getenv(nombre, "").strip()
    if not crudo:
        return {}
    try:
        valor = json.loads(crudo)
    except ValueError:
        print(f"[config] {nombre} no es JSON válido; se ignora.")
        return {}
    if not isinstance(valor, dict):
        print(f"[config] {nombre} debe ser un objeto JSON; se ignora.")
        return {}
    return valor


# Proveedor del modelo de lenguaje: «ollama» (local, por defecto) u «openai» (cualquier API compatible con el
# formato de OpenAI: Gemini, vLLM, llama.cpp, LM Studio, Azure OpenAI…). Con «openai» la clave la pone quien instala
# la app (p. ej. la universidad) en el .env del servidor: nunca viaja al navegador ni se devuelve en /api/health.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_EXTRA_BODY = _json_env("LLM_EXTRA_BODY")  # campos extra del cuerpo, p. ej. {"reasoning_effort": "none"} (Gemini 2.5)
LLM_MAX_TOKENS_PARAM = os.getenv("LLM_MAX_TOKENS_PARAM", "max_tokens").strip() or "max_tokens"  # o max_completion_tokens
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))
LLM_REINTENTOS = int(os.getenv("LLM_REINTENTOS", "2"))  # ante 429/5xx de una API (no aplica a Ollama)
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
CHROMA_URL = os.getenv("CHROMA_URL", "http://localhost:8001").rstrip("/")
RAG_ENABLED = os.getenv("RAG_ENABLED", "false").lower() in ("true", "1", "yes")
# Distancia L2 máxima para considerar relevante un fragmento (medido con bge-m3: relevantes 480-640, ajenos > 700).
RAG_MAX_DISTANCIA = float(os.getenv("RAG_MAX_DISTANCIA", "660"))
# Los embeddings de las consultas corren en CPU: con 6 GB de VRAM, cargar bge-m3 en la GPU expulsaba a qwen2.5:7b y cada
# respuesta posterior tenía que recargarlo (≈17 s por consulta en vez de ≈5 s). Pon EMBED_EN_CPU=false si tienes VRAM de sobra.
EMBED_EN_CPU = os.getenv("EMBED_EN_CPU", "true").lower() in ("true", "1", "yes")
# Al arrancar, carga los modelos en segundo plano para que la primera respuesta no tarde 10-20 s.
CALENTAR_MODELOS = os.getenv("CALENTAR_MODELOS", "true").lower() in ("true", "1", "yes")
# Candidatos más lejanos solo valen si contienen un término propio de la decisión (búsqueda híbrida).
RAG_MAX_DISTANCIA_LEXICA = float(os.getenv("RAG_MAX_DISTANCIA_LEXICA", "780"))
GUIAS_DIR = DATA_DIR / "guias"
NUM_CTX = int(os.getenv("NUM_CTX", "2048"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

# Mensajes de historial enviados al modelo (evita desbordar el contexto y perder el prompt de sistema).
MAX_HISTORY = 12

# Activa los módulos de pruebas, plan y control aunque el caso NO esté validado por un profesional
# (revision_clinica.estado != "validado"). Solo para demostraciones: la interfaz muestra el aviso
# «Contenido sin validar clínicamente». Por defecto está apagado.
SEGUIMIENTO_DEMO = os.getenv("SEGUIMIENTO_DEMO", "false").lower() in ("true", "1", "yes")

# Las sesiones se guardan en disco para que sobrevivan a un reinicio del servidor (p. ej. uvicorn --reload).
SESIONES_DIR = Path(os.getenv("SESIONES_DIR", str(ROOT / ".sesiones")))
SESIONES_TTL_HORAS = float(os.getenv("SESIONES_TTL_HORAS", "24"))  # las más viejas se borran
MAX_SESIONES_DISCO = int(os.getenv("MAX_SESIONES_DISCO", "500"))

# Penalización en puntaje por cada pista usada (configurable por .env)
PENALIZACION_PISTA = float(os.getenv("PENALIZACION_PISTA", "0.5"))

# Cuentas y panel del docente (ver AGENTS.md §23). «off»: sin cuentas, todo anónimo como siempre (por defecto).
# «opcional»: se puede entrar o practicar como invitado (solo las consultas con cuenta quedan guardadas para el docente).
# «obligatoria»: hay que entrar para practicar.
AUTH_MODE = os.getenv("AUTH_MODE", "off").strip().lower()
DB_PATH = Path(os.getenv("DB_PATH", str(ROOT / ".datos" / "app.db")))  # SQLite; no se sube a git
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()  # quién queda como administrador al registrarse
SESION_AUTH_DIAS = int(os.getenv("SESION_AUTH_DIAS", "7"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() in ("true", "1", "yes")  # true detrás de HTTPS

# Correo para recuperar la contraseña (AGENTS.md §29). Sin SMTP_HOST la recuperación queda apagada y no se ofrece en la interfaz.
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")  # solo vive en el .env del servidor
SMTP_FROM = os.getenv("SMTP_FROM", "").strip()  # p. ej. Paciente Virtual <no-responder@universidad.edu>
SMTP_SEGURIDAD = os.getenv("SMTP_SEGURIDAD", "starttls").strip().lower()  # starttls | ssl | ninguna
APP_URL = os.getenv("APP_URL", "").strip().rstrip("/")  # dirección pública de la app; los enlaces del correo salen de aquí, no de la petición
RESTABLECER_MINUTOS = int(os.getenv("RESTABLECER_MINUTOS", "60"))
