"""Provider-agnostic AI client contracts and shared helpers."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

import httpx

from app.config import AISettings, ai_settings


class AIError(Exception):
    """Base class for AI provider failures."""


class AIConfigurationError(AIError):
    """Raised when provider configuration is missing or invalid."""


class AIRequestError(AIError):
    """Raised when the provider returns an error response."""


class AIUnavailableError(AIRequestError):
    """Raised when the provider cannot be reached."""


class AIQuotaError(AIRequestError):
    """Wait for the provider budget to recover before generating again."""


class AIResponseError(AIError):
    """Raised when the provider response cannot be parsed."""


Message = Mapping[str, str]

_RETRYABLE_STATUS_CODES = frozenset({408, 409, 425, 500, 502, 503, 504})


@dataclass(frozen=True)
class AIHealth:
    """Result of a provider health check."""

    provider: str
    model: str
    available: bool
    model_available: bool = False
    detail: str = ""
    models: tuple[str, ...] = ()


class AIProvider(Protocol):
    """Minimal interface every AI provider must implement."""

    @property
    def provider_name(self) -> str:
        ...

    @property
    def model(self) -> str:
        ...

    def generate_json(
        self,
        messages: Sequence[Message],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        ...

    def generate_text(
        self,
        messages: Sequence[Message],
        *,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> str:
        ...

    def health(self) -> AIHealth:
        ...

    def preload(self) -> None:
        """Optionally load/pin the model before generation (Ollama only)."""

    def close(self) -> None:
        ...


def normalize_messages(messages: Sequence[Message]) -> list[dict[str, str]]:
    """Validate and normalize chat messages before sending them to a provider."""

    if not messages:
        raise AIConfigurationError("At least one message is required.")
    normalized: list[dict[str, str]] = []
    for message in messages:
        role = str(message.get("role", "")).strip()
        content = str(message.get("content", "")).strip()
        if not role or not content:
            raise AIConfigurationError(
                "Every message requires a non-empty role and content."
            )
        normalized.append({"role": role, "content": content})
    return normalized


def extract_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating fences and prose."""

    if not text or not text.strip():
        raise AIResponseError("AI provider returned an empty response.")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(cleaned[start : end + 1])
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError as exc:
            raise AIResponseError(
                f"AI provider returned invalid JSON: {exc}"
            ) from exc
    raise AIResponseError("AI provider response did not contain a JSON object.")


def request_with_retries(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    max_retries: int,
    retry_timeouts: bool = False,
    **kwargs: Any,
) -> httpx.Response:
    """Perform an HTTP request, retrying transient failures with backoff.

    Timeouts are not retried by default: a long generation call that already
    consumed the timeout must not be repeated transparently.
    """

    retries = max(0, int(max_retries))
    for attempt in range(retries + 1):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TimeoutException as exc:
            if not retry_timeouts or attempt >= retries:
                raise AIUnavailableError(
                    "AI provider request timed out. Retry later."
                ) from exc
            time.sleep(min(0.25 * (2**attempt), 2.0))
            continue
        except httpx.HTTPError as exc:
            if attempt >= retries:
                raise AIUnavailableError(
                    "AI provider connection failed. Retry later."
                ) from exc
            time.sleep(min(0.25 * (2**attempt), 2.0))
            continue
        if response.status_code in _RETRYABLE_STATUS_CODES and attempt < retries:
            time.sleep(min(0.25 * (2**attempt), 2.0))
            continue
        if response.status_code >= 400:
            # Provider response bodies may contain prompt text or credentials.
            if response.status_code == 429:
                raise AIQuotaError("AI provider returned HTTP 429. Check quota and retry later.")
            raise AIRequestError(f"AI provider returned HTTP {response.status_code}.")
        return response
    raise AIUnavailableError("AI provider request failed after retries.")


def build_company_provider() -> AIProvider:
    """Use the configured Gemini model for company MCQs, without changing mock tests."""
    import os
    from dataclasses import replace
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.1-flash-lite"
    if not key:
        return build_ai_provider()
    return build_ai_provider(replace(
        ai_settings(), provider="openai_compatible", model=model, api_key=key,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        timeout_seconds=45, max_retries=1,
    ))


def build_ai_provider(settings: AISettings | None = None) -> AIProvider:
    """Build the configured provider. Ollama is the default."""

    resolved = settings or ai_settings()
    provider = resolved.provider.strip().lower()
    if provider in {"ollama", "local"}:
        from .ollama import OllamaProvider

        return OllamaProvider(resolved)
    if provider in {"openai", "openai_compatible", "openai-compatible"}:
        from .openai_compatible import OpenAICompatibleProvider

        return OpenAICompatibleProvider(resolved)
    raise AIConfigurationError(
        f"Unsupported AI_PROVIDER '{resolved.provider}'. "
        "Use 'ollama' or 'openai_compatible'."
    )
