"""A short affirmative can validate one existing value in one sent question."""
import json
import re
import unicodedata
from email.utils import parseaddr
from sqlalchemy.orm import Session

from ..agents.destination_extractor import interpret_confirmation
from ..config import Settings
from ..db.models import GmailAttachmentRow, GmailMessageRow, SupplierEmailDraftRow as Draft


def question_context(session: Session, message: GmailMessageRow, proposal_id: str,
                     original: dict, targets: list[dict]) -> dict | None:
    from .supplier_workflow import _clarification_body

    if not message.gmail_thread_id or not message.sent_at:
        return None
    sent = session.query(Draft).filter(
        Draft.gmail_account_id == message.account_id, Draft.gmail_thread_id == message.gmail_thread_id,
        Draft.status == "sent", Draft.sent_at <= message.sent_at).order_by(Draft.sent_at.desc()).limit(2).all()
    if not sent or (len(sent) > 1 and sent[0].sent_at == sent[1].sent_at):
        return None
    draft = sent[0]
    sender = parseaddr(message.sender or "")[1].casefold()
    if (not sender or sender != (draft.approved_recipient or "").casefold()
            or draft.destination_proposal_id != proposal_id or not draft.sent_message_id
            or draft.draft_type != "supplier_confirmation" or not draft.immutable_approved_body
            or session.query(GmailAttachmentRow).filter_by(message_id=message.id).first()):
        return None
    fields = json.loads(draft.requested_fields_json or "[]")
    if len(fields) != 1 or fields[0] not in original.get("uncertain", []):
        return None
    if any(event.get("gmail_message_id") != message.id and event.get("received_at", "") >= draft.sent_at
           for event in original.get("reply_history", [])):
        return None
    name = fields[0]
    schema = {field["name"]: field for field in targets}
    values, evidence = original["values"], original["evidence"]
    if name not in schema or not values.get(name) or not evidence.get(name):
        return None
    body = draft.immutable_approved_body.strip()
    if body.count("•") != 1:
        return None
    for language in ("en", "az", "ru"):
        for follow_up in (False, True):
            expected = _clarification_body(values.get("Quotation_Reference") or values.get("Quotation_ID"),
                values, evidence, schema, fields, True, follow_up, original["uncertain"], language)
            if body == expected:
                return {"field": name, "confirmed_value": values[name], "draft_id": draft.id,
                        "question": body.split("•", 1)[1].splitlines()[0].strip()}
    return None


def confirmation_score(settings: Settings, context: dict | None, reply: str) -> float | None:
    """Zero means acknowledgement without usable evidence. None allows ordinary extraction."""
    text = reply.strip()
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("\u0307", "")
    words = re.sub(r"[\s,!。.،，！]+", " ", normalized).strip()
    words = re.sub(r"^(?:salam|hello|hi|здравствуйте|добрый день|你好|bonjour) ", "", words)
    if words in {"bəli", "təsdiq edirəm", "bəli təsdiq edirəm", "yes", "confirmed", "yes confirmed",
                 "да", "подтверждаю", "да подтверждаю", "是的", "确认", "oui", "sí", "ja"}:
        return 1.0 if context else 0.0
    if words in {"no", "нет", "xeyr", "salam", "thanks", "ok", "yes?", "bəli?"}:
        return 0.0
    if context and len(text) <= 500 and not re.search(r"[?？؟\d]", text):
        try:
            result = interpret_confirmation(settings, context["question"], text)
        except Exception:
            return 0.0
        if result.intent == "affirm" and result.full_reply == text and result.confidence >= .9:
            return result.confidence
        if result.intent != "other":
            return 0.0
    return None
