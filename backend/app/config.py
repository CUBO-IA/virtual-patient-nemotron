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


# Proveedor del modelo de lenguaje. «auto» usa la primera clave que encuentre (Gemini, Anthropic, OpenRouter) y, si no
# hay ninguna, Ollama local. «openai» es cualquier otra API con el formato de OpenAI (vLLM, LM Studio, Azure…).
# Las claves viven en el .env del servidor: nunca viajan al navegador ni se devuelven en /api/health.
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
_APIS = {  # orden de preferencia de «auto»
    "gemini": {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "modelo": "gemini-3.8-flash",
               "respaldo": "gemini-3.5-flash-lite", "extra": {"reasoning_effort": "low"}},
    "anthropic": {"base": "", "modelo": "claude-opus-5-6", "extra": {}},
    "openrouter": {"base": OPENROUTER_BASE_URL, "modelo": "google/gemini-3.8-flash", "extra": {"reasoning": {"effort": "low"}}},
}


def resolver_llm(env) -> dict:
    """Proveedor, URL, clave y modelo que se usarán según las variables de entorno."""
    pedido = (env.get("LLM_PROVIDER") or "auto").strip().lower()
    if pedido == "auto":
        pedido = next((p for p in _APIS if (env.get(f"{p.upper()}_API_KEY") or "").strip()), "ollama")
    if pedido in _APIS:
        api, pre = _APIS[pedido], pedido.upper()
        return {"proveedor": pedido, "base": api["base"], "clave": (env.get(f"{pre}_API_KEY") or "").strip(),
                "modelo": (env.get(f"{pre}_MODEL") or "").strip() or api["modelo"], "extra": api["extra"], "margen": 2048,
                "respaldo": env.get(f"{pre}_RESPALDO", api.get("respaldo", "")).strip()}
    return {"proveedor": pedido, "base": (env.get("LLM_BASE_URL") or "").strip().rstrip("/"),
            "clave": (env.get("LLM_API_KEY") or "").strip(), "modelo": env.get("LLM_MODEL") or "qwen2.5:7b", "extra": {}, "margen": 0, "respaldo": ""}


_llm = resolver_llm(os.environ)
LLM_PROVIDER = _llm["proveedor"]
LLM_BASE_URL = _llm["base"]
LLM_API_KEY = _llm["clave"]
LLM_MODEL = _llm["modelo"]
# Otro modelo de la misma API (hoy solo Gemini) que contesta si el principal está saturado o no responde. Vacío: sin respaldo.
LLM_RESPALDO = _llm["respaldo"]
LLM_EXTRA_BODY = _json_env("LLM_EXTRA_BODY") or _llm["extra"]  # campos extra del cuerpo de la petición
# Los modelos que «piensan» gastan parte del límite de tokens antes de contestar: sin margen, la respuesta sale cortada.
LLM_MARGEN_TOKENS = int(os.getenv("LLM_MARGEN_TOKENS") or _llm["margen"])
LLM_MAX_TOKENS_PARAM = os.getenv("LLM_MAX_TOKENS_PARAM", "max_tokens").strip() or "max_tokens"  # o max_completion_tokens
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))
LLM_REINTENTOS = int(os.getenv("LLM_REINTENTOS", "2"))  # ante 429/5xx de una API (no aplica a Ollama)
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
# De dónde salen los embeddings: «ollama» u «openrouter». Hay que indexar y consultar con el mismo.
EMBED_PROVIDER = os.getenv("EMBED_PROVIDER", "ollama").strip().lower()
EMBED_MODEL_API = os.getenv("EMBED_MODEL_API", "baai/bge-m3")
CHROMA_URL = os.getenv("CHROMA_URL", "http://localhost:8001").rstrip("/")
RAG_ENABLED = os.getenv("RAG_ENABLED", "false").lower() in ("true", "1", "yes")
# Los embeddings de las consultas corren en CPU: con 6 GB de VRAM, cargar bge-m3 en la GPU expulsaba a qwen2.5:7b y cada
# respuesta posterior tenía que recargarlo (≈17 s por consulta en vez de ≈5 s). Pon EMBED_EN_CPU=false si tienes VRAM de sobra.
EMBED_EN_CPU = os.getenv("EMBED_EN_CPU", "true").lower() in ("true", "1", "yes")
# Al arrancar, carga los modelos en segundo plano para que la primera respuesta no tarde 10-20 s.
CALENTAR_MODELOS = os.getenv("CALENTAR_MODELOS", "true").lower() in ("true", "1", "yes")
# Cuánto deja Ollama los modelos en memoria sin uso (iniciar-local.bat lo sube a 24h).
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "").strip() or "30m"
# Corrección del RAG (CRAG): el modelo califica lo encontrado y, si no basta, reformula y busca otra vez.
# Con «false» solo se conservan los trozos que nombran la decisión o un sinónimo.
CRAG_ENABLED = os.getenv("CRAG_ENABLED", "true").lower() in ("true", "1", "yes")
# Si el reordenador está descargado: con Ollama elige las citas en lugar del modelo; con Gemini elige los fragmentos que este califica.
REORDENADOR_ENABLED = os.getenv("REORDENADOR_ENABLED", "true").lower() in ("true", "1", "yes")
REORDENADOR_DIR = DATA_DIR / "modelos" / "reordenador"
GUIAS_DIR = DATA_DIR / "guias"
NUM_CTX = int(os.getenv("NUM_CTX", "2048"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]

# Mensajes de historial enviados al modelo (evita desbordar el contexto y perder el prompt de sistema).
MAX_HISTORY = 12
# Las APIs tienen contexto de sobra: con la consulta completa el paciente recuerda lo que ya dijo y no se contradice.
MAX_HISTORY_API = 80


def max_historial() -> int:
    return MAX_HISTORY if LLM_PROVIDER == "ollama" else MAX_HISTORY_API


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
# Prueba A/B de la vista de consulta (AGENTS.md §25). Apagada: todos ven la de escritorio.
AB_VISTA = os.getenv("AB_VISTA", "false").strip().lower() in ("true", "1", "yes")
AB_VISTA_ARCHIVO = Path(os.getenv("AB_VISTA_ARCHIVO", str(ROOT / ".datos" / "ab_vista.jsonl")))  # no se sube a git
SESION_AUTH_DIAS = int(os.getenv("SESION_AUTH_DIAS", "7"))
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() in ("true", "1", "yes")  # true detrás de HTTPS
