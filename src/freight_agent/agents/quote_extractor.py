from __future__ import annotations

import httpx2
from openai import APIError as OpenAIAPIError
from pydantic import ValidationError
from pydantic_ai import Agent
from pydantic_ai.exceptions import ModelHTTPError, ModelTimeoutError, UnexpectedModelBehavior

from ..config import Settings
from ..domain.exceptions import LLMOutputInvalidError, ModelUnavailableError
from ..domain.models import QuoteExtraction
from . import prompts
from .model import make_agent


def build_extractor_agent(settings: Settings) -> Agent:
    return make_agent(settings, QuoteExtraction, prompts.EXTRACTOR_SYSTEM, "quote_extractor")


def run_extraction(agent: Agent, filename: str, text: str,
                   settings: Settings) -> QuoteExtraction:
    user_prompt = (
        prompts.wrap_untrusted(filename, text)
        + "\n\nExtract the QuoteExtraction now. Remember: unknown=null, evidence required."
    )
    try:
        return agent.run_sync(user_prompt).output
    except (httpx2.HTTPError, ModelHTTPError, ModelTimeoutError, OpenAIAPIError,
            ConnectionError, TimeoutError) as exc:
        provider = "local Ollama" if settings.active_llm_provider == "ollama" else "OpenAI-compatible"
        raise ModelUnavailableError(
            f"Configured {provider} model provider failed quotation extraction; "
            "check `freight health` and retry."
        ) from exc
    except (UnexpectedModelBehavior, ValidationError) as exc:
        raise LLMOutputInvalidError(
            f"extraction output failed schema validation after bounded retries: {exc}"
        ) from exc
