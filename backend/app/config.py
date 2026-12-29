import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

# Absolute path to the .env file at the backend project root, so environment
# variables load correctly regardless of the current working directory.
BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_DIR / ".env"

# Frontend origins allowed to call the API. Defaults to the Vite dev server;
# override with a comma-separated CORS_ORIGINS value in .env for other
# environments.
#
# Both loopback spellings are listed because "localhost" and "127.0.0.1" are
# distinct CORS origins. A browser opened at http://127.0.0.1:5173 sends that
# Origin and every API preflight is rejected unless it is explicitly allowed;
# the frontend then reports "Failed to fetch". The API base URL in the frontend
# already uses 127.0.0.1, so both must be accepted for local development.
DEFAULT_CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def load_env():
    """Load the backend .env file into the process environment.

    Anchored to the project root so it works no matter where uvicorn is
    started from (e.g. ``uvicorn app.main:app`` run from backend/ or from
    another directory). Existing environment variables take precedence and
    are never overridden.
    """
    load_dotenv(dotenv_path=ENV_FILE, override=False)


def cors_origins() -> list[str]:
    """Return the CORS allow-list parsed from the ``CORS_ORIGINS`` env var.

    The value is a comma-separated list of origins (whitespace-trimmed, empty
    entries dropped). When unset, falls back to the local Vite dev server origin
    so localhost development keeps working out of the box.
    """
    raw = os.getenv("CORS_ORIGINS")
    if not raw:
        return list(DEFAULT_CORS_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def production() -> bool:
    """RECRUITO_ENV=production switches on the checks below and hides the API's own documentation pages."""
    return os.getenv("RECRUITO_ENV", "").strip().lower() == "production"


def production_problems() -> list[str]:
    """Settings that are fine on a developer's computer but unsafe or broken on a public server."""
    problems = []
    if os.getenv("BYPASS_EMAIL_OTP", "").strip().lower() in ("1", "true", "yes", "on"):
        problems.append("BYPASS_EMAIL_OTP must not be on: anyone could sign up with an email that is not theirs.")
    if os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower() in ("0", "false", "no", "off"):
        problems.append("RATE_LIMIT_ENABLED must stay on: it slows down password guessing.")
    if not os.getenv("EMAIL_ADDRESS", "").strip() or not os.getenv("EMAIL_PASSWORD", "").strip():
        problems.append("EMAIL_ADDRESS and EMAIL_PASSWORD are needed: sign up and password reset send codes by email.")
    for origin in cors_origins() if os.getenv("CORS_ORIGINS") else [""]:
        if not origin.startswith("https://"):
            problems.append("CORS_ORIGINS must be the website's https address, for example https://example.com.")
            break
    if ":postgres@" in os.getenv("DATABASE_URL", ""):
        problems.append("DATABASE_URL uses the default database password. Choose a strong one.")
    if os.getenv("ADMIN_PASSWORD", "") == "change-me-strong-password":
        problems.append("ADMIN_PASSWORD is still the example value.")
    return problems


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class AISettings:
    """Resolved AI provider settings, read fresh for each request."""

    provider: str = "ollama"
    base_url: str = "http://localhost:11434"
    model: str = "qwen2.5:7b"
    timeout_seconds: float = 120.0
    max_retries: int = 2
    api_key: str = ""
    ollama_keep_alive: str = "5m"
    ollama_num_ctx: int = 8192
    generation_batch_size: int = 5
    generation_batching_enabled: bool = False
    generation_max_tokens: int = 4096
    generation_max_concurrency: int = 1
    generation_retry_limit: int = 4
    generation_prompt_version: str = "v1"


def ai_settings() -> AISettings:
    """Return AI provider settings from the environment.

    ``AI_PROVIDER=ollama`` (the default) uses the ``OLLAMA_*`` variables and
    never requires an API key. ``AI_PROVIDER=openai_compatible`` reuses the
    existing ``LLM_*`` variables so OpenAI-compatible deployments keep working.
    """

    provider = os.getenv("AI_PROVIDER", "ollama").strip().lower() or "ollama"
    if provider in {"openai", "openai_compatible", "openai-compatible"}:
        provider = "openai_compatible"
        base_url = os.getenv(
            "LLM_BASE_URL", "https://api.openai.com/v1"
        ).rstrip("/")
        model = os.getenv("LLM_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        timeout = _env_float("LLM_TIMEOUT", 60.0)
        api_key = os.getenv("LLM_API_KEY", "").strip()
    else:
        base_url = os.getenv(
            "OLLAMA_BASE_URL", "http://localhost:11434"
        ).rstrip("/")
        model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip() or "qwen2.5:7b"
        timeout = _env_float("OLLAMA_TIMEOUT", 300.0)
        api_key = ""

    return AISettings(
        provider=provider,
        base_url=base_url,
        model=model,
        timeout_seconds=timeout,
        max_retries=_env_int("GENERATION_MAX_RETRIES", 2),
        api_key=api_key,
        ollama_keep_alive=(
            os.getenv("OLLAMA_KEEP_ALIVE", "15m").strip() or "15m"
        ),
        ollama_num_ctx=_env_int("OLLAMA_NUM_CTX", 8192),
        generation_batch_size=_env_int("GENERATION_BATCH_SIZE", 5),
        generation_batching_enabled=_env_bool("GENERATION_BATCHING_ENABLED", True),
        generation_max_tokens=_env_int("GENERATION_MAX_TOKENS", 4096),
        generation_max_concurrency=_env_int("GENERATION_MAX_CONCURRENCY", 1),
        generation_retry_limit=_env_int("GENERATION_RETRY_LIMIT", 4),
        generation_prompt_version=(
            os.getenv("GENERATION_PROMPT_VERSION", "v1").strip() or "v1"
        ),
    )
