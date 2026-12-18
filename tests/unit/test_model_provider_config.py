from __future__ import annotations

import httpx2
import pytest
from pydantic_ai.models.openai import OpenAIChatModel

from freight_agent.agents.model import build_model, check_model_provider
from freight_agent.config import Settings
from freight_agent.domain.exceptions import ConfigurationError


REMOTE_ENV_KEYS = (
    "LLM_API_KEY", "OPENAI_API_KEY", "LLM_BASE_URL", "OPENAI_BASE_URL",
    "LLM_MODEL", "OPENAI_MODEL",
)


def test_without_model_api_key_uses_existing_ollama_settings(monkeypatch) -> None:
    for key in REMOTE_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    settings = Settings(
        _env_file=None,
        llm_model="remote-model-that-must-not-win",
        llm_base_url="https://remote.example/v1",
        ollama_model="local-model",
        ollama_base_url="http://localhost:11434/v1",
    )

    assert settings.active_llm_provider == "ollama"
    assert settings.active_llm_model == "local-model"
    assert settings.active_llm_base_url == "http://localhost:11434/v1"


def test_openai_environment_key_selects_compatible_endpoint(monkeypatch) -> None:
    for key in REMOTE_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://provider.example/v1")
    monkeypatch.setenv("OPENAI_MODEL", "provider-model")
    settings = Settings(
        _env_file=None,
        ollama_model="local-model",
        ollama_base_url="http://localhost:11434/v1",
    )

    assert settings.active_llm_provider == "openai_compatible"
    assert settings.active_llm_model == "provider-model"
    assert settings.active_llm_base_url == "https://provider.example/v1"
    assert isinstance(build_model(settings), OpenAIChatModel)


def test_model_api_key_with_incomplete_remote_settings_fails_instead_of_fallback() -> None:
    settings = Settings(
        _env_file=None,
        llm_api_key="unit-test-key",
        ollama_model="local-model",
        ollama_base_url="http://localhost:11434/v1",
    )

    assert settings.active_llm_provider == "openai_compatible"
    with pytest.raises(ConfigurationError, match="set LLM_MODEL"):
        build_model(settings)


def test_remote_http_endpoint_is_rejected_to_protect_api_key() -> None:
    settings = Settings(
        _env_file=None,
        llm_api_key="unit-test-key",
        llm_model="provider-model",
        llm_base_url="http://remote.example/v1",
    )

    with pytest.raises(ConfigurationError, match="HTTPS"):
        build_model(settings)


def test_remote_health_probe_uses_api_key_without_sending_document_text(monkeypatch) -> None:
    settings = Settings(
        _env_file=None,
        llm_api_key="unit-test-key",
        llm_model="provider-model",
        llm_base_url="https://provider.example/v1",
    )
    request_details: dict[str, str] = {}

    def fake_get(url, *, headers, timeout):
        request = httpx2.Request("GET", url, headers=headers)
        request_details["url"] = str(request.url)
        request_details["authorization"] = request.headers["Authorization"]
        request_details["method"] = request.method
        return httpx2.Response(200, json={"data": [{"id": "provider-model"}]}, request=request)

    monkeypatch.setattr("freight_agent.agents.model.httpx2.get", fake_get)

    reachable, detail, models = check_model_provider(settings)

    assert reachable is True
    assert detail == "ok"
    assert models == ["provider-model"]
    assert request_details == {
        "url": "https://provider.example/v1/models",
        "authorization": "Bearer unit-test-key",
        "method": "GET",
    }
