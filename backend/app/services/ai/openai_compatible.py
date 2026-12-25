"""OpenAI-compatible /chat/completions provider."""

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


class OpenAICompatibleProvider(AIProvider):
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
        return "openai_compatible"

    @property
    def model(self) -> str:
        return self._settings.model

    def _base_url(self) -> str:
        return self._settings.base_url.rstrip("/")

    def _completions_url(self) -> str:
        return f"{self._base_url()}/chat/completions"

    def _models_url(self) -> str:
        return f"{self._base_url()}/models"

    def _headers(self) -> dict[str, str]:
        if not self._settings.api_key:
            raise AIConfigurationError(
                "LLM_API_KEY is not set for the OpenAI-compatible provider."
            )
        return {
            "Authorization": f"Bearer {self._settings.api_key}",
            "Content-Type": "application/json",
        }

    def _generate(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        temperature: float,
        max_tokens: int | None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self._settings.model,
            "messages": normalize_messages(messages),
            "temperature": temperature,
        }
        if max_tokens is not None and int(max_tokens) > 0:
            payload["max_tokens"] = int(max_tokens)

        response = request_with_retries(
            self._client,
            "POST",
            self._completions_url(),
            headers=self._headers(),
            json=payload,
            max_retries=self._settings.max_retries,
        )
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise AIResponseError(
                "OpenAI-compatible response was missing "
                "choices[0].message.content."
            ) from exc
        if not isinstance(content, str):
            raise AIResponseError(
                "OpenAI-compatible response content was not a string."
            )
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
        )

    def health(self) -> AIHealth:
        available = False
        model_available = False
        detail = ""
        models: list[str] = []
        try:
            headers = self._headers()
        except AIConfigurationError as exc:
            return AIHealth(
                provider=self.provider_name,
                model=self._settings.model,
                available=False,
                detail=str(exc),
            )
        try:
            response = request_with_retries(
                self._client,
                "GET",
                self._models_url(),
                headers=headers,
                max_retries=0,
            )
            available = True
            try:
                body = response.json()
                for item in body.get("data", []) if isinstance(body, dict) else []:
                    if isinstance(item, dict):
                        name = item.get("id")
                        if isinstance(name, str):
                            models.append(name)
            except ValueError:
                detail = "unable to parse /models response"
            model_available = any(
                name == self._settings.model for name in models
            )
            if not model_available and models:
                detail = (
                    f"model '{self._settings.model}' not found; "
                    f"available={', '.join(models[:10])}"
                )
            elif not model_available:
                detail = f"model '{self._settings.model}' not found"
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
