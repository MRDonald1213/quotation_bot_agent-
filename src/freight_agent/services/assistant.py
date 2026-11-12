"""Grounded conversational answers for supplier-directory questions."""
from __future__ import annotations

import logging
from typing import Any

from ..agents.chat_agent import phrase
from ..config import Settings
from ..domain.exceptions import ModelUnavailableError
from .supplier_intelligence import query

logger = logging.getLogger(__name__)


def answer_supplier_directory(settings: Settings, question: str) -> dict[str, Any]:
    """Phrase deterministic directory findings with the configured model when available.

    Supplier matches and counts remain computed by Python. If Ollama or the configured
    OpenAI-compatible endpoint is unavailable, return the plain findings instead of an empty
    response or a failed assistant request.
    """
    result = query(question, settings.project_supplier_master_csv_path)
    plain_answer = result["explanation"]
    answer = plain_answer
    wording = "plain"
    try:
        answer = phrase(settings, question=question, findings=plain_answer)
        wording = "model"
    except ModelUnavailableError as exc:
        logger.info("Supplier assistant kept its deterministic answer: %s", exc)
    return {**result, "answer": answer, "plain_answer": plain_answer, "wording": wording}


__all__ = ["answer_supplier_directory"]
