"""Fail closed before automatic clarification, never before human review."""
import json
import logging
import re
from email.utils import parseaddr
from uuid import uuid4

from ..agents.draft_decision import DraftDecision, classify_draft
from ..config import Settings
from ..db.models import AuditEventRow, utcnow_iso

logger = logging.getLogger(__name__)


def skip(reason: str, confidence: float = 1.0) -> DraftDecision:
    return DraftDecision(should_create_draft=False, category="NO_DRAFT", confidence=confidence, reason=reason)


def routine_reason(sender: str, subject: str, body: str, *, attachment=False) -> str | None:
    """Use the latest body, not the inherited subject, for acknowledgements."""
    if re.match(r"(?:no[._-]?reply|do[._-]?not[._-]?reply|mailer-daemon)@", parseaddr(sender)[1], re.I):
        return "automated_sender"
    if re.search(r"(?im)^\s*(?:automatic reply|auto[- ]?reply|out of (?:the )?office|delivery status notification)\b"
                 r"|\b(?:this is an? automated (?:message|notification)|I am out of (?:the )?office)\b",
                 subject + "\n" + body):
        return "automatic_notification"
    if attachment:
        return None  # A short cover note can carry a complete new offer.
    if re.search(r"(?i)\b(?:newsletter|unsubscribe|promotional offer|payment receipt|order receipt|"
                 r"no (?:response|reply|action) (?:is )?(?:needed|required)|FYI only)\b", body):
        return "informational"
    if re.fullmatch(r"(?is)\s*(?:(?:hello|hi)[,!\s]+)?(?:thanks|thank you|noted|received|acknowledged|ok)"
                    r"(?:[,\s]+(?:noted|received|for (?:the|your) (?:update|message|email)))?[\s.!,]*", body):
        return "acknowledgement"
    return None


def decide(settings: Settings, source: str, remaining: set[str], *, answered: set[str] | None = None,
           offer_confidence: float | None = None) -> DraftDecision:
    if not remaining:
        return skip("all_requested_fields_resolved")
    if answered is not None and not answered:
        return skip("no_grounded_answer")
    if not source.strip() or len(source) > settings.max_text_chars:
        return skip("missing_or_oversize_source", 0.0)
    threshold = max(.80, settings.classification_confidence_threshold)
    if offer_confidence is not None and offer_confidence >= threshold:
        # A document already accepted by the classifier with an explicitly
        # grounded supplier, reference and route needs no duplicate model call.
        return DraftDecision(should_create_draft=True, category="DRAFT_REQUIRED",
                             confidence=offer_confidence, reason="verified_structured_offer_with_open_fields")
    try:
        result = classify_draft(settings, source, sorted(remaining), sorted(answered or ()))
    except Exception as exc:  # provider errors and invalid structured responses are not authorization
        return skip("decision_failed:" + type(exc).__name__, 0.0)
    if result.confidence < threshold:
        return skip("low_confidence", result.confidence)
    if result.should_create_draft != (result.category == "DRAFT_REQUIRED"):
        return skip("inconsistent_decision", result.confidence)
    return result


def audit(session, message_id: str, decision: DraftDecision, proposal_id: str | None = None) -> None:
    data = {"gmail_message_id": message_id, "proposal_id": proposal_id, **decision.model_dump()}
    session.add(AuditEventRow(id=str(uuid4()), entity_type="gmail_message", entity_id=message_id,
                              action="draft_decision", details_json=json.dumps(data), created_at=utcnow_iso()))
    # Do not copy supplier text or free-form model reasons to the application log.
    logger.info("draft_decision message=%s proposal=%s category=%s confidence=%.2f",
                message_id, proposal_id, decision.category, decision.confidence)
