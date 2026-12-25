"""Hermetic tests for the Phase 1 AI provider layer (no network, no DB)."""

import json
import sys
from pathlib import Path

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import AISettings, ai_settings  # noqa: E402
from app.services.ai import (  # noqa: E402
    AIConfigurationError,
    AIRequestError,
    AIResponseError,
    AIUnavailableError,
    OpenAICompatibleProvider,
    OllamaProvider,
    build_ai_provider,
    extract_json_object,
)
from app.services.ai.provider import request_with_retries  # noqa: E402


def _settings(**overrides):
    base = dict(
        provider="ollama",
        base_url="http://ollama.test",
        model="qwen2.5:7b",
        timeout_seconds=5.0,
        max_retries=0,
    )
    base.update(overrides)
    return AISettings(**base)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)


def test_ai_settings_defaults_to_ollama(monkeypatch):
    for name in (
        "AI_PROVIDER",
        "OLLAMA_BASE_URL",
        "OLLAMA_MODEL",
        "GROQ_API_KEY",
        "GENERATION_MAX_RETRIES",
        "GENERATION_RETRY_LIMIT",
        "GENERATION_BATCH_SIZE",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = ai_settings()
    assert settings.provider == "ollama"
    assert settings.base_url == "http://localhost:11434"
    assert settings.model == "qwen2.5:7b"
    assert settings.api_key == ""
    assert settings.max_retries == 2
    assert settings.generation_retry_limit == 4


def test_ai_settings_openai_compatible_reuses_llm_env(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai_compatible")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("LLM_MODEL", "gpt-test")
    monkeypatch.setenv("LLM_TIMEOUT", "42")
    settings = ai_settings()
    assert settings.provider == "openai_compatible"
    assert settings.api_key == "secret"
    assert settings.base_url == "https://example.test/v1"
    assert settings.model == "gpt-test"
    assert settings.timeout_seconds == 42.0


def test_build_ai_provider_factory():
    ollama = build_ai_provider(_settings(provider="ollama"))
    assert isinstance(ollama, OllamaProvider)
    ollama.close()

    compatible = build_ai_provider(
        _settings(provider="openai_compatible", api_key="secret")
    )
    assert isinstance(compatible, OpenAICompatibleProvider)
    compatible.close()

    with pytest.raises(AIConfigurationError):
        build_ai_provider(_settings(provider="unknown"))


def test_ollama_generate_json_sends_native_payload():
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": "```json\n{\"questions\": [1, 2]}\n```",
                }
            },
        )

    provider = OllamaProvider(_settings(), client=_client(handler))
    result = provider.generate_json(
        [{"role": "user", "content": "generate"}],
        temperature=0.1,
        max_tokens=256,
    )

    assert result == {"questions": [1, 2]}
    assert captured["url"] == "http://ollama.test/api/chat"
    assert captured["body"]["model"] == "qwen2.5:7b"
    assert captured["body"]["stream"] is False
    assert captured["body"]["format"] == "json"
    assert captured["body"]["keep_alive"] == "5m"
    assert captured["body"]["options"]["temperature"] == 0.1
    assert captured["body"]["options"]["num_predict"] == 256
    assert captured["body"]["options"]["num_ctx"] == 8192


def test_ollama_generate_text_omits_json_format():
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"message": {"content": "hello"}})

    provider = OllamaProvider(_settings(), client=_client(handler))
    result = provider.generate_text([{"role": "user", "content": "hi"}])

    assert result == "hello"
    assert "format" not in captured["body"]


def test_ollama_health_reports_models():
    def handler(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "qwen2.5:7b"},
                    {"name": "llama3:8b"},
                ]
            },
        )

    provider = OllamaProvider(_settings(), client=_client(handler))
    health = provider.health()

    assert health.available is True
    assert health.model_available is True
    assert health.models == ("qwen2.5:7b", "llama3:8b")


def test_ollama_health_flags_missing_model():
    def handler(request):
        return httpx.Response(200, json={"models": [{"name": "llama3:8b"}]})

    provider = OllamaProvider(_settings(), client=_client(handler))
    health = provider.health()

    assert health.available is True
    assert health.model_available is False
    assert "not found" in health.detail


def test_ollama_health_handles_unreachable_server():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    provider = OllamaProvider(_settings(), client=_client(handler))
    health = provider.health()

    assert health.available is False
    assert health.detail


def test_ollama_http_error_raises_request_error():
    def handler(request):
        return httpx.Response(500, text="boom")

    provider = OllamaProvider(_settings(), client=_client(handler))
    with pytest.raises(AIRequestError):
        provider.generate_text([{"role": "user", "content": "hi"}])


@pytest.mark.parametrize("status,expected_calls", [(429, 1), (503, 2)])
def test_provider_error_privacy_and_backoff(status, expected_calls):
    calls = []
    def handler(request):
        calls.append(1)
        return httpx.Response(status, text="sensitive-response-marker")
    with _client(handler) as client, pytest.raises(AIRequestError) as failure:
        request_with_retries(client, "POST", "https://example.invalid", max_retries=1)
    assert len(calls) == expected_calls
    assert str(status) in str(failure.value)
    assert "sensitive-response-marker" not in str(failure.value)


def test_request_with_retries_does_not_repeat_timeouts():
    calls = {"count": 0}

    def handler(request):
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out")

    client = httpx.Client(transport=httpx.MockTransport(handler), timeout=1.0)
    with pytest.raises(AIUnavailableError):
        request_with_retries(
            client,
            "POST",
            "http://ollama.test/api/chat",
            max_retries=2,
            json={},
        )
    assert calls["count"] == 1


def test_ollama_invalid_json_raises_response_error():
    def handler(request):
        return httpx.Response(200, json={"message": {"content": "not json"}})

    provider = OllamaProvider(_settings(), client=_client(handler))
    with pytest.raises(AIResponseError):
        provider.generate_json([{"role": "user", "content": "hi"}])


def test_ollama_missing_content_raises_response_error():
    def handler(request):
        return httpx.Response(200, json={"done": True})

    provider = OllamaProvider(_settings(), client=_client(handler))
    with pytest.raises(AIResponseError):
        provider.generate_json([{"role": "user", "content": "hi"}])


def test_openai_compatible_generate_json_and_auth():
    captured = {}

    def handler(request):
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "{\"ok\": true}"}}]},
        )

    provider = OpenAICompatibleProvider(
        _settings(
            provider="openai_compatible",
            base_url="https://openai.test/v1",
            model="gpt-test",
            api_key="secret",
        ),
        client=_client(handler),
    )
    result = provider.generate_json(
        [{"role": "user", "content": "hi"}], max_tokens=32
    )

    assert result == {"ok": True}
    assert captured["url"] == "https://openai.test/v1/chat/completions"
    assert captured["auth"] == "Bearer secret"
    assert captured["body"]["model"] == "gpt-test"
    assert captured["body"]["max_tokens"] == 32


def test_openai_compatible_requires_api_key():
    provider = OpenAICompatibleProvider(
        _settings(
            provider="openai_compatible",
            base_url="https://openai.test/v1",
            api_key="",
        ),
        client=_client(lambda request: httpx.Response(200, json={})),
    )
    with pytest.raises(AIConfigurationError):
        provider.generate_text([{"role": "user", "content": "hi"}])

    health = provider.health()
    assert health.available is False
    assert "LLM_API_KEY" in health.detail


def test_openai_compatible_health_reports_models():
    def handler(request):
        assert request.url.path == "/v1/models"
        assert request.headers.get("authorization") == "Bearer secret"
        return httpx.Response(200, json={"data": [{"id": "gpt-test"}]})

    provider = OpenAICompatibleProvider(
        _settings(
            provider="openai_compatible",
            base_url="https://openai.test/v1",
            model="gpt-test",
            api_key="secret",
        ),
        client=_client(handler),
    )
    health = provider.health()

    assert health.available is True
    assert health.model_available is True
    assert health.models == ("gpt-test",)


def test_extract_json_object_accepts_fences_and_prose():
    assert extract_json_object("```json\n{\"a\": 1}\n```") == {"a": 1}
    assert extract_json_object("Here you go: {\"a\": 2} done") == {"a": 2}
    with pytest.raises(AIResponseError):
        extract_json_object("no json here")
