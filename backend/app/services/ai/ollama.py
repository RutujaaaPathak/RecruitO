"""Native Ollama provider (http://localhost:11434)."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

import httpx

from app.config import AISettings

from .provider import (
    AIConfigurationError,
    AIHealth,
    AIProvider,
    AIResponseError,
    extract_json_object,
    normalize_messages,
    request_with_retries,
)


class OllamaProvider(AIProvider):
    def __init__(
        self,
        settings: AISettings,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=settings.timeout_seconds)

    @property
    def provider_name(self) -> str:
        return "ollama"

    @property
    def model(self) -> str:
        return self._settings.model

    def _base_url(self) -> str:
        return self._settings.base_url.rstrip("/")

    def _chat_url(self) -> str:
        return f"{self._base_url()}/api/chat"

    def _tags_url(self) -> str:
        return f"{self._base_url()}/api/tags"

    def _generate(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float,
        max_tokens: int | None,
        json_mode: bool,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self._settings.model,
            "messages": normalize_messages(messages),
            "stream": False,
            "options": {"temperature": temperature},
        }
        if max_tokens is not None and int(max_tokens) > 0:
            payload["options"]["num_predict"] = int(max_tokens)
        if self._settings.ollama_keep_alive:
            payload["keep_alive"] = self._settings.ollama_keep_alive
        if self._settings.ollama_num_ctx and int(self._settings.ollama_num_ctx) > 0:
            payload["options"]["num_ctx"] = int(self._settings.ollama_num_ctx)
        if json_mode:
            payload["format"] = "json"

        response = request_with_retries(
            self._client,
            "POST",
            self._chat_url(),
            json=payload,
            max_retries=self._settings.max_retries,
        )
        try:
            body = response.json()
        except ValueError as exc:
            raise AIResponseError("Ollama returned a non-JSON response.") from exc
        if not isinstance(body, dict):
            raise AIResponseError("Ollama returned an unexpected response shape.")
        message = body.get("message")
        if not isinstance(message, dict):
            raise AIResponseError("Ollama response was missing message.content.")
        content = message.get("content")
        if not isinstance(content, str):
            raise AIResponseError("Ollama response content was not text.")
        return content

    def generate_json(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        content = self._generate(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=True,
        )
        return extract_json_object(content)

    def generate_text(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> str:
        return self._generate(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            json_mode=False,
        )

    def preload(self) -> None:
        payload: dict[str, Any] = {
            "model": self._settings.model,
            "prompt": "",
            "stream": False,
        }
        if self._settings.ollama_keep_alive:
            payload["keep_alive"] = self._settings.ollama_keep_alive
        request_with_retries(
            self._client,
            "POST",
            f"{self._base_url()}/api/generate",
            json=payload,
            max_retries=0,
        )

    def health(self) -> AIHealth:
        available = False
        model_available = False
        detail = ""
        models: list[str] = []
        try:
            response = request_with_retries(
                self._client,
                "GET",
                self._tags_url(),
                max_retries=0,
            )
            available = True
            try:
                body = response.json()
                for item in body.get("models", []) if isinstance(body, dict) else []:
                    if isinstance(item, dict):
                        name = item.get("name") or item.get("model")
                        if isinstance(name, str):
                            models.append(name)
            except ValueError:
                detail = "unable to parse /api/tags response"
            model_available = any(
                self._settings.model == name or name.startswith(
                    f"{self._settings.model}:"
                )
                for name in models
            )
            if not model_available and models:
                detail = (
                    f"model '{self._settings.model}' not found in Ollama tags; "
                    f"available={', '.join(models[:10])}"
                )
            elif not model_available:
                detail = f"model '{self._settings.model}' not found in Ollama tags"
        except AIConfigurationError as exc:
            detail = str(exc)
        except Exception as exc:
            detail = str(exc)
        return AIHealth(
            provider=self.provider_name,
            model=self._settings.model,
            available=available,
            model_available=model_available,
            detail=detail,
            models=tuple(models),
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()
