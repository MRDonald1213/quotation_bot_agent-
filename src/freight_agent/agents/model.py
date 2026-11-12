from __future__ import annotations

import json
import urllib.error
import urllib.request

import httpx2
from openai import AsyncOpenAI
from pydantic_ai import Agent
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider

from ..config import Settings, validate_llm_settings
from ..domain.exceptions import ConfigurationError


def _validated_settings(settings: Settings) -> tuple[str, str]:
    try:
        validate_llm_settings(settings)
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc
    return settings.active_llm_model, settings.active_llm_base_url


def build_ollama_model(settings: Settings) -> OllamaModel:
    """Build the locally selected Ollama model.

    Kept as a separate entry point for existing callers and test doubles. This
    function never changes providers automatically.
    """
    if settings.active_llm_provider != "ollama":
        raise ConfigurationError("The selected provider is not Ollama.")
    model_name, base_url = _validated_settings(settings)
    provider = OllamaProvider(
        base_url=base_url,
        http_client=httpx2.AsyncClient(timeout=settings.llm_timeout_seconds),
    )
    return OllamaModel(model_name=model_name, provider=provider)


def build_openai_compatible_model(settings: Settings) -> OpenAIChatModel:
    """Build the configured OpenAI Chat Completions-compatible endpoint.

    Remote mode is selected only when a non-empty API key exists. The key is
    read only by the server-side SDK client.
    """
    if settings.active_llm_provider != "openai_compatible":
        raise ConfigurationError("The selected provider is not OpenAI-compatible.")
    model_name, base_url = _validated_settings(settings)
    client = AsyncOpenAI(
        base_url=base_url,
        api_key=settings.active_llm_api_key,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,
    )
    provider = OpenAIProvider(openai_client=client)
    return OpenAIChatModel(model_name=model_name, provider=provider)


def build_model(settings: Settings) -> OllamaModel | OpenAIChatModel:
    """Build the configured provider without attempting an automatic fallback."""
    if settings.active_llm_provider == "ollama":
        return build_ollama_model(settings)
    if settings.active_llm_provider == "openai_compatible":
        return build_openai_compatible_model(settings)
    raise ConfigurationError("The configured model provider could not be resolved.")


def check_ollama(settings: Settings) -> tuple[bool, str, list[str]]:
    """Health probe for the selected local Ollama endpoint; sends no document text."""
    try:
        model_name, base_url = _validated_settings(settings)
    except ConfigurationError as exc:
        return False, str(exc), []
    if settings.active_llm_provider != "ollama":
        return False, "Ollama is not the selected provider for this application instance.", []
    root_url = base_url.rstrip("/")
    root_url = root_url[: -len("/v1")] if root_url.endswith("/v1") else root_url
    try:
        with urllib.request.urlopen(f"{root_url}/api/tags", timeout=5) as response:
            data = json.loads(response.read().decode())
    except (urllib.error.URLError, OSError, ValueError):
        return False, "Configured local Ollama endpoint is not reachable.", []
    models = [model.get("name", "") for model in data.get("models", [])]
    if model_name and model_name not in models:
        return False, "Configured model was not found in the local Ollama model list.", models
    return True, "ok", models


def check_openai_compatible(settings: Settings) -> tuple[bool, str, list[str]]:
    """Probe the standard `/models` endpoint without sending prompt or document data."""
    try:
        model_name, base_url = _validated_settings(settings)
    except ConfigurationError as exc:
        return False, str(exc), []
    if settings.active_llm_provider != "openai_compatible":
        return False, "OpenAI-compatible endpoint is not the selected provider for this application instance.", []

    headers = {"Accept": "application/json"}
    if settings.active_llm_api_key:
        headers["Authorization"] = f"Bearer {settings.active_llm_api_key}"
    request = urllib.request.Request(f"{base_url.rstrip('/')}/models", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        if exc.code in {404, 405, 501}:
            return True, "Endpoint is reachable; it does not expose a model catalog.", []
        if exc.code in {401, 403}:
            return False, f"Endpoint authentication failed (HTTP {exc.code}). Check the configured model API key.", []
        return False, f"Endpoint health request failed (HTTP {exc.code}).", []
    except (urllib.error.URLError, OSError, ValueError):
        return False, "Configured OpenAI-compatible endpoint is not reachable or returned invalid JSON.", []

    rows = payload.get("data", []) if isinstance(payload, dict) else []
    if not isinstance(rows, list):
        rows = []
    models = [row.get("id", "") for row in rows if isinstance(row, dict) and row.get("id")]
    if models and model_name not in models:
        return True, "Endpoint is reachable; the configured model is not listed by its model catalog.", models
    return True, "ok", models


def check_model_provider(settings: Settings) -> tuple[bool, str, list[str]]:
    """Check only the provider resolved from the server's model API key configuration."""
    if settings.active_llm_provider == "ollama":
        return check_ollama(settings)
    if settings.active_llm_provider == "openai_compatible":
        return check_openai_compatible(settings)
    return False, "The configured model provider could not be resolved.", []


def make_agent(settings: Settings, output_type: type, system_prompt: str, name: str) -> Agent:
    return Agent(
        build_model(settings),
        output_type=output_type,
        system_prompt=system_prompt,
        retries=settings.llm_max_retries,  # bounded retries
        name=name,
    )
