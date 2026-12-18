from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parseaddr
from uuid import uuid4

from google.auth.transport.requests import Request
from googleapiclient.discovery import build

from ..config import Settings
from ..db.engine import get_session
from ..db.models import AuditEventRow, DestinationProposalRow, GmailMessageRow, IntakeItemRow, SupplierEmailDraftRow, utcnow_iso
from ..domain.exceptions import ConfigurationError, NotFoundError, ValidationFailureError
from .gmail_sync import _read_credentials, SEND_SCOPE, _connection_operation
from ..db.models import GmailAccountRow




def _address(value: str | None) -> str:
    _, address = parseaddr(str(value or ""))
    return (address or "").strip().lower()


def _mime_message(draft: SupplierEmailDraftRow) -> EmailMessage:
    message = EmailMessage()
    message["To"] = draft.approved_recipient or draft.recipient
    if draft.cc:
        message["Cc"] = draft.cc
    message["Subject"] = draft.approved_subject or draft.subject
    message.set_content(draft.immutable_approved_body or draft.body)
    return message


@_connection_operation
def send_approved_draft(settings: Settings, draft_id: str, password_verified: bool, idempotency_key: str, *, actor: str = "admin", revision: str | None = None) -> dict:
    if password_verified is not True:
        raise ValidationFailureError("Confirm your account password")
    if not idempotency_key.strip() or len(idempotency_key)>64:
        raise ValidationFailureError("An idempotency key is required")

    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    with get_session(settings) as session:
        from sqlalchemy import text
        session.execute(text("BEGIN IMMEDIATE"))
        draft = session.get(SupplierEmailDraftRow, draft_id)
        if draft is None:
            raise NotFoundError("Email draft not found")
        if draft.status == "sent":
            if draft.sent_message_id:
                return {"status": "sent", "sent_message_id": draft.sent_message_id, "idempotent": True,
                        "recipient": draft.approved_recipient or draft.recipient}
            raise ValidationFailureError("Draft is marked sent but has no sent message ID")
        if draft.status != "approved":
            raise ValidationFailureError("Only a human-approved draft may be sent")
        from .gmail_drafts import assert_current, content_revision
        if revision is not None and revision != content_revision(draft):
            raise ValidationFailureError("Message changed. Review the latest approved version.")
        if draft.body != draft.immutable_approved_body or draft.subject != draft.approved_subject:
            raise ValidationFailureError("Message changed since approval.")
        assert_current(session, draft)
        if not draft.immutable_approved_body or not draft.approved_subject:
            raise ValidationFailureError("Approved draft content is incomplete")
        if session.query(SupplierEmailDraftRow.id).filter(
            SupplierEmailDraftRow.id != draft_id,
            SupplierEmailDraftRow.idempotency_key == idempotency_key.strip()
        ).first():
            raise ValidationFailureError("This submission key belongs to another message.")
        if draft.idempotency_key and draft.idempotency_key != idempotency_key.strip():
            raise ValidationFailureError("This draft has a different idempotency key")
        # Whatever the person approved is what goes out — and it goes only to whoever sent us the quotation.
        if draft.bound_recipient and _address(draft.recipient) != _address(draft.bound_recipient):
            raise ValidationFailureError(
                f"This reply can only go to {draft.bound_recipient}, the sender of the quotation email.")
        if draft.approved_recipient and _address(draft.approved_recipient) != _address(draft.recipient):
            raise ValidationFailureError("The approved recipient and the draft recipient no longer match.")
        recipient = draft.approved_recipient or draft.recipient
        thread_id = draft.gmail_thread_id
        proposal = session.get(DestinationProposalRow, draft.destination_proposal_id) if draft.destination_proposal_id else None
        intake = session.get(IntakeItemRow, proposal.intake_id) if proposal else None
        original = session.get(GmailMessageRow, intake.gmail_message_id) if intake and intake.gmail_message_id else None
        if thread_id and not proposal and draft.draft_type=="correspondence":
            events=session.query(AuditEventRow).filter_by(action="comparison_followup")
            for event in events:
                link=json.loads(event.details_json)
                if link.get("draft_id")==draft.id and link.get("reply_id"):
                    original=session.get(GmailMessageRow,link["reply_id"])
                    break
        original_gmail_id = original.gmail_message_id if original and original.gmail_thread_id == thread_id else None
        if settings.company_scope:
            account = session.query(GmailAccountRow).filter_by(status="connected").first()
            if not settings.enable_gmail_send or not account or SEND_SCOPE not in json.loads(account.scopes_json or "[]"):
                raise ConfigurationError("Ask the owner to sign in to Google again and grant sending access.")
            if draft.gmail_account_id != account.id or (original and original.account_id != account.id):
                raise ValidationFailureError("This draft belongs to a different mailbox.")
            if original_gmail_id:
                # Company intake namespaces local keys by account. Gmail needs the raw ID.
                original_gmail_id = original_gmail_id.removeprefix(f"{account.id}:")
                if not original_gmail_id or ":" in original_gmail_id:
                    raise ValidationFailureError("The original Gmail message does not match this mailbox.")
            credentials = _read_credentials(settings)
            if not credentials.has_scopes([SEND_SCOPE]):
                raise ConfigurationError("Reconnect Gmail to grant sending access.")
        message = _mime_message(draft)
        from sqlalchemy import update
        claimed = session.execute(update(SupplierEmailDraftRow).where(
            SupplierEmailDraftRow.id == draft_id, SupplierEmailDraftRow.status == "approved",
            SupplierEmailDraftRow.updated_at == draft.updated_at, SupplierEmailDraftRow.cc == draft.cc,
            SupplierEmailDraftRow.subject == draft.subject, SupplierEmailDraftRow.body == draft.body,
            SupplierEmailDraftRow.recipient == draft.recipient
        ).values(status="sending", updated_at=now, idempotency_key=idempotency_key.strip()))
        if claimed.rowcount != 1:
            raise ValidationFailureError("This draft is already being sent")
        attempt = str(uuid4())
        message["Message-ID"] = f"<{attempt}@freight.invalid>"
        session.add(AuditEventRow(id=attempt, entity_type="supplier_email_draft", entity_id=draft.id,
            action="send_started", details_json=json.dumps({"actor": actor, "mailbox": draft.gmail_account_id,
            "revision": revision, "submission": idempotency_key.strip()}), created_at=now))
        session.commit()

    reading_parent = False
    submitted = False
    body = {}
    if thread_id:
        body["threadId"] = thread_id
    try:
        if not settings.company_scope:
            credentials = _read_credentials(settings)
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
        service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        if thread_id and original_gmail_id:
            reading_parent = True
            parent = service.users().messages().get(userId="me", id=original_gmail_id, format="metadata",
                                                     metadataHeaders=["Message-ID", "References"]).execute()
            reading_parent = False
            headers = {header["name"].casefold(): header["value"] for header in parent.get("payload", {}).get("headers", [])}
            if headers.get("message-id"):
                message["In-Reply-To"] = headers["message-id"]
                message["References"] = " ".join(filter(None, (headers.get("references"), headers["message-id"])))
        body["raw"] = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        if settings.company_scope:
            gmail_draft_id = None
            operation = service.users().messages().send(userId="me", body=body)
        else:
            created = service.users().drafts().create(userId="me", body={"message": body}).execute(num_retries=0)
            gmail_draft_id = created.get("id")
            if not gmail_draft_id:
                raise ValidationFailureError("Gmail did not return a draft ID for the approved content")
            operation = service.users().drafts().send(userId="me", body={"id": gmail_draft_id})
        submitted = True
        sent = operation.execute(num_retries=0)
        sent_message_id = sent.get("id")
        if not sent_message_id:
            raise ValueError("Missing Gmail receipt")
    except Exception as exc:
        code = getattr(getattr(exc, "resp", None), "status", None)
        uncertain = submitted and code not in {400, 401, 403, 404, 413, 429}
        status = "pending_confirmation" if uncertain else "send_failed"
        with get_session(settings) as session:
            session.execute(update(SupplierEmailDraftRow).where(
                SupplierEmailDraftRow.id == draft_id, SupplierEmailDraftRow.status == "sending",
                SupplierEmailDraftRow.idempotency_key == idempotency_key.strip()
            ).values(status=status, updated_at=utcnow_iso()))
            session.add(AuditEventRow(id=str(uuid4()), entity_type="supplier_email_draft", entity_id=draft_id,
                action=status, details_json=json.dumps({"attempt": attempt, "actor": actor,
                "reason": "unconfirmed" if uncertain else "rejected" if submitted else "parent_lookup" if reading_parent else "connection",
                "http": code if isinstance(code, int) else None}), created_at=utcnow_iso()))
            session.commit()
        if reading_parent:
            raise ConfigurationError("Gmail could not open the original message. No reply was submitted.") from None
        raise ConfigurationError("Confirmation pending. Check Gmail Sent before taking further action."
                                 if uncertain else "Send failed. Check the mailbox and recipient, then approve again.") from None
    now = utcnow_iso()
    with get_session(settings) as session:
        draft = session.get(SupplierEmailDraftRow, draft_id)
        if draft is None:
            raise NotFoundError("Email draft not found")
        if draft.status == "sent":
            return {"status": "sent", "sent_message_id": str(draft.sent_message_id), "idempotent": True,
                    "recipient": recipient}
        if draft.status != "sending" or draft.idempotency_key != idempotency_key.strip():
            raise ValidationFailureError("The send attempt changed. Check Gmail Sent.")
        draft.gmail_thread_id = sent.get("threadId") or thread_id
        draft.gmail_draft_id = gmail_draft_id
        draft.status = "sent"
        draft.sent_message_id = sent_message_id
        draft.sent_at = now
        draft.idempotency_key = idempotency_key.strip()
        draft.updated_at = now
        session.add(AuditEventRow(id=str(uuid4()), entity_type="supplier_email_draft", entity_id=draft.id,
                                  action="human_sent", details_json=json.dumps(
                                      {"actor": actor, "attempt": attempt, "sent_message_id": sent_message_id, "recipient": recipient,
                                       "idempotency_key": idempotency_key.strip()}), created_at=now))
        session.commit()
    return {"status": "sent", "sent_message_id": sent_message_id, "idempotent": False, "recipient": recipient}


@_connection_operation
def reconcile_delivery(settings: Settings, draft_id: str, *, actor: str) -> dict:
    """Verify a specific RFC message ID against Gmail Sent. Absence never permits a retry."""
    from sqlalchemy import update
    with get_session(settings) as session:
        draft = session.get(SupplierEmailDraftRow, draft_id)
        if not draft or draft.status not in {"pending_confirmation", "sending"}:
            raise ValidationFailureError("Only a pending submission can be checked.")
        account = session.get(GmailAccountRow, draft.gmail_account_id)
        if not account or account.status != "connected":
            raise ConfigurationError("Reconnect the sending mailbox to check this message.")
        attempts = session.query(AuditEventRow).filter_by(entity_type="supplier_email_draft",
            entity_id=draft_id, action="send_started").order_by(AuditEventRow.created_at.desc()).all()
        if not attempts or (len(attempts)>1 and attempts[0].created_at == attempts[1].created_at):
            raise ValidationFailureError("No unique attempt reference. Check Gmail Sent manually.")
        attempt = attempts[0].id
        recipient = draft.approved_recipient
        key = draft.idempotency_key
        mailbox = account.email
    reference = f"{attempt}@freight.invalid"
    try:
        service = build("gmail", "v1", credentials=_read_credentials(settings), cache_discovery=False)
        if service.users().getProfile(userId="me").execute()["emailAddress"].casefold() != mailbox.casefold():
            raise ValueError("Wrong mailbox")
        messages = service.users().messages()
        found = messages.list(userId="me", labelIds=["SENT"], q="rfc822msgid:"+reference).execute().get("messages", [])
        if len(found) != 1:
            raise ValueError("No unique receipt")
        result = messages.get(userId="me", id=found[0]["id"], format="metadata",
                              metadataHeaders=["Message-ID", "To"]).execute()
        headers = {item["name"].lower(): item["value"] for item in result["payload"]["headers"]}
        if ("SENT" not in result["labelIds"] or headers["message-id"].strip("<>") != reference
                or _address(headers["to"]) != _address(recipient) or not result["id"]):
            raise ValueError("Receipt mismatch")
        timestamp = datetime.fromtimestamp(int(result["internalDate"])/1000, timezone.utc).isoformat(timespec="seconds")
    except Exception:
        raise ConfigurationError("No matching Gmail receipt yet. Check Sent manually. Resending remains locked.") from None
    with get_session(settings) as session:
        saved = session.execute(update(SupplierEmailDraftRow).where(
            SupplierEmailDraftRow.id == draft_id, SupplierEmailDraftRow.status.in_(["pending_confirmation","sending"]),
            SupplierEmailDraftRow.idempotency_key == key
        ).values(status="sent", sent_at=timestamp, sent_message_id=result["id"], updated_at=utcnow_iso()))
        if saved.rowcount != 1:
            raise ValidationFailureError("Message changed. Reload to check the receipt.")
        session.add(AuditEventRow(id=str(uuid4()), entity_type="supplier_email_draft", entity_id=draft_id,
            action="delivery_reconciled", details_json=json.dumps({"actor":actor, "attempt":attempt,
                "message_id":result["id"]}), created_at=utcnow_iso()))
        session.commit()
    return {"status":"sent", "sent_message_id":result["id"], "sent_at":timestamp}
