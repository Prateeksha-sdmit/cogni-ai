"""Configuration from environment variables (.env is optional)."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"


def _load_env_file() -> None:
    """Load simple KEY=VALUE lines from .env into os.environ."""
    path = BASE_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SQLITE_URL = f"sqlite:///{DATA_DIR / 'cogni.db'}"

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))

# --- Login ---
# Leave SECRET_KEY empty: the app makes a random key and saves data/secret.key.
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
SESSION_COOKIE = "cogni_session"
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "7"))
SESSION_SECURE = os.getenv("SESSION_SECURE", "").lower() in {"1", "true", "yes"}


def database_url() -> str:
    """MySQL when configured, otherwise SQLite for a zero-setup demo."""
    return DATABASE_URL or SQLITE_URL


def database_backend() -> str:
    """Return 'mysql' or 'sqlite', used by the UI and the stats endpoint."""
    return "mysql" if database_url().startswith("mysql") else "sqlite"


def llm_enabled() -> bool:
    return bool(LLM_API_KEY)


def llm_name() -> str:
    return f"llm:{LLM_MODEL}" if llm_enabled() else "rules"
