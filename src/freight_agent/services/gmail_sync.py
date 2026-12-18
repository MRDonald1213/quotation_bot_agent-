from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from itertools import islice
import threading
import time
import re
from email.utils import parseaddr, parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from pathlib import Path
from dataclasses import dataclass, field
from functools import lru_cache, wraps
from tempfile import NamedTemporaryFile
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError
from uuid import uuid4

from sqlalchemy import and_, func, or_
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

from ..config import Settings
from ..db.engine import get_session
from ..db.models import GmailAccountRow, GmailAttachmentRow, GmailMessageRow, utcnow_iso
from ..domain.exceptions import ConfigurationError, ValidationFailureError

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.compose"]
logger = logging.getLogger("freight_agent.gmail_sync")
_SYNC_LOCK = threading.RLock()
_SYNC_STATUS = {
    "automatic": False,
    "running": False,
    "last_successful_sync_at": None,
    "next_sync_at": None,
    "new_messages": 0,
    "quotation_messages": 0,
    "ignored_messages": 0,
    "error": None,
}


_QUEUE_STATUS: dict[str, object] = {"running": False, "queued": 0, "reading_message_id": None,
                                    "last_read_message_id": None, "last_read_at": None, "error": None}

@dataclass
class MailboxRuntime:
    lock: threading.RLock = field(default_factory=threading.RLock)
    sync: dict = field(default_factory=lambda: dict.fromkeys(_SYNC_STATUS) | {
        "automatic": False, "running": False, "new_messages": 0,
        "quotation_messages": 0, "ignored_messages": 0,
    })
    queue: dict = field(default_factory=lambda: dict.fromkeys(_QUEUE_STATUS) | {"running": False, "queued": 0})


_LEGACY_MAILBOX = MailboxRuntime(_SYNC_LOCK, _SYNC_STATUS, _QUEUE_STATUS)


@lru_cache(maxsize=None)
def _company_runtime(database_url: str) -> MailboxRuntime:
    return MailboxRuntime()


def mailbox_runtime(settings: Settings) -> MailboxRuntime:
    return _company_runtime(settings.database_url) if settings.company_scope else _LEGACY_MAILBOX


def _connection_operation(operation):
    @wraps(operation)
    def locked(settings: Settings, *args, **kwargs):
        if not settings.company_scope:
            return operation(settings, *args, **kwargs)
        with mailbox_runtime(settings).lock:
            return operation(settings, *args, **kwargs)
    return locked


def _ensure_receive_cutoffs(settings: Settings) -> dict[str, str]:
    """Keep legacy mailbox history out of the fresh receive workflow, without deleting it."""
    with get_session(settings) as session:
        accounts = session.query(GmailAccountRow).all()
        now = utcnow_iso()
        changed = False
        for account in accounts:
            if not account.sync_after_at:
                # Existing accounts start after their latest completed sync; a new
                # connection starts at its creation time and will receive only new mail.
                account.sync_after_at = account.last_synced_at or account.created_at or now
                changed = True
        if changed:
            session.commit()
        return {account.id: account.sync_after_at for account in accounts if account.sync_after_at}


def _receive_cutoff_filter(cutoffs: dict[str, str], *, inclusive: bool = False):
    if not cutoffs:
        return None
    received_at = func.coalesce(GmailMessageRow.sent_at, GmailMessageRow.created_at)
    eligible = [and_(GmailMessageRow.account_id == account_id,
                     received_at >= cutoff if inclusive else received_at > cutoff)
                for account_id, cutoff in cutoffs.items()]
    # Rows without a local Gmail account link are retained for migrated/test data.
    return or_(GmailMessageRow.account_id.is_(None), *eligible)


def _credential_path(settings: Settings) -> Path:
    if not settings.google_oauth_credentials_path:
        raise ConfigurationError("Gmail OAuth is not configured: set GOOGLE_OAUTH_CREDENTIALS_PATH in .env")
    path = settings.project_credentials_path
    if not path.is_file():
        raise ConfigurationError(f"Gmail OAuth credentials file not found: {path}")
    return path


def _token_path(settings: Settings) -> Path:
    path = settings.project_oauth_token_path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write_token_file(token_path: Path, payload: str, *, settings: Settings | None = None) -> None:
    """Replace the token atomically. Company tokens are encrypted before touching disk."""
    if settings and settings.company_scope:
        from .company_gmail import encrypt_token
        data = encrypt_token(settings, payload)
    else:
        data = payload.encode()
    with NamedTemporaryFile(dir=token_path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            os.replace(temporary, token_path)
        finally:
            temporary.unlink(missing_ok=True)


RESET_SUBJECT = "Freight AI Agent password reset code"
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"


def _scopes(settings: Settings) -> list[str]:
    if settings.company_scope:
        return SCOPES[:1] + ([SEND_SCOPE] if settings.enable_gmail_send else [])
    return SCOPES


def gmail_status(settings: Settings) -> dict:
    runtime = mailbox_runtime(settings)
    with get_session(settings) as session:
        accounts = session.query(GmailAccountRow).order_by(GmailAccountRow.updated_at.desc()).all()
    send_ready = settings.enable_gmail_send
    if settings.company_scope:
        send_ready = send_ready and _token_path(settings).is_file() and any(
            row.status == "connected" and SEND_SCOPE in json.loads(row.scopes_json or "[]") for row in accounts)
    sync_status = dict(runtime.sync)
    if settings.company_scope:
        active = next((row for row in accounts if row.status in {"connected", "needs_reconnect"}), None)
        sync_status["last_successful_sync_at"] = active.last_synced_at if active is not None else None
    return {
        "configured": bool(settings.google_oauth_credentials_path),
        "accounts": [{"id": row.id, "email": row.email, "status": row.status, "last_synced_at": row.last_synced_at, "sync_after_at": row.sync_after_at} for row in accounts],
        "stored_authorisation": _token_path(settings).is_file(),
        "send_enabled": send_ready,
        "send_requested": settings.enable_gmail_send,
        "warning": ("This company mailbox connection is read-only." if settings.company_scope and not send_ready else
                    "Email sending is only permitted through an explicit human-confirmed Draft Review action."),
        "queue": queue_status(settings),
        **sync_status,
        "automatic_status": "running" if runtime.sync["automatic"] else "stopped",
    }


def _refresh_failure_message(error: Exception) -> str:
    detail = f"{getattr(error, 'error', '')} {getattr(error, 'error_description', '')} {error}".lower()
    if "invalid_grant" in detail or "invalid_client" in detail or "revoked" in detail:
        return "Google has retired this authorisation, so the Gmail account must be connected again."
    return f"Google did not accept the stored Gmail authorisation ({type(error).__name__}). Try again in a moment."


@_connection_operation
def gmail_reconnect(settings: Settings) -> dict:
    """Re-attach the mailbox from the stored OAuth token; the operator must not re-consent to Google."""
    token_path = _token_path(settings)
    if not token_path.is_file():
        raise ConfigurationError("No stored Gmail authorisation to reconnect with; authorize the account first.")
    credentials = _read_credentials(settings)
    if credentials.expired and credentials.refresh_token:
        failure: Exception | None = None
        for attempt in range(2):
            try:
                credentials.refresh(Request())
                failure = None
                break
            except Exception as exc:
                failure = exc
                logger.warning("Gmail token refresh attempt %d failed: %s", attempt + 1, type(exc).__name__)
                time.sleep(1.0)
        if failure is not None:
            raise ValidationFailureError(_refresh_failure_message(failure)) from failure
        _write_token_file(token_path, credentials.to_json(), settings=settings)

    service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    try:
        profile = service.users().getProfile(userId="me").execute()
    except Exception as exc:
        raise ValidationFailureError("Google refused the stored Gmail authorisation. Authorize the account again.") from exc
    email = str(profile.get("emailAddress") or "").strip()
    if settings.company_scope:
        email = email.casefold()
        with get_session(settings) as session:
            account = session.query(GmailAccountRow).filter(
                GmailAccountRow.status.in_(["connected", "needs_reconnect"])).first()
            if account is None or account.email != email:
                raise ValidationFailureError("The saved authorization does not match the connected company mailbox. Connect it again.")
    if not email:
        raise ValidationFailureError("Google returned no account address for the stored authorisation.")
    now = utcnow_iso()
    with get_session(settings) as session:
        account = session.query(GmailAccountRow).filter(GmailAccountRow.email == email).first()
        if account is None:
            account = GmailAccountRow(id=str(uuid4()), email=email, created_at=now)
            session.add(account)
        account.token_path = str(token_path)
        account.scopes_json = json.dumps(credentials.scopes or []) if settings.company_scope else json.dumps(_scopes(settings))
        account.status = "connected"
        account.updated_at = now
        session.commit()
        account_id = account.id
    if settings.company_scope:
        mailbox_runtime(settings).sync["error"] = None
    return {"account_id": account_id, "email": email, "status": "connected"}


def _message_sent_at(full: dict, headers: list) -> str | None:
    """The instant the mail was sent, not the instant it was imported."""
    raw = str(full.get("internalDate") or _header(headers, "date") or "").strip()
    if not raw:
        return None
    if raw.isdigit():
        try:
            return datetime.fromtimestamp(int(raw) / 1000, timezone.utc).replace(microsecond=0).isoformat()
        except (ValueError, OverflowError, OSError):
            return None
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _sent_at_is_the_import_stamp(sent_at: str | None, created_at: str | None) -> bool:
    """True when the stored send time is really the moment the sync job copied the email."""
    if not sent_at or not created_at:
        return False
    try:
        return abs((datetime.fromisoformat(sent_at) - datetime.fromisoformat(created_at)).total_seconds()) <= 5
    except ValueError:
        return False


def repair_message_timestamps(settings: Settings, service, limit: int = 40) -> int:
    """Ask Google again for the send time of rows that stored the import time instead."""
    with get_session(settings) as session:
        rows = session.query(GmailMessageRow).filter(
            GmailMessageRow.classification.in_(QUOTATION_CLASSIFICATIONS)).all()
        candidates = [(row.id, row.gmail_message_id) for row in rows
                      if _sent_at_is_the_import_stamp(row.sent_at, row.created_at)][:limit]
    repaired = 0
    for row_id, gmail_message_id in candidates:
        try:
            fetched = service.users().messages().get(userId="me", id=gmail_message_id, format="metadata").execute()
        except Exception:  # noqa: BLE001 — a missing stamp is a display detail, not a failed sync
            logger.debug("timestamp repair skipped for %s", row_id)
            continue
        sent_at = _message_sent_at(fetched, fetched.get("payload", {}).get("headers", []))
        if not sent_at:
            continue
        with get_session(settings) as session:
            row = session.get(GmailMessageRow, row_id)
            if row is not None:
                row.sent_at = sent_at
                session.commit()
                repaired += 1
    return repaired


def _classify_supplier_message(subject: str, body: str, attachments: list[str]) -> tuple[str, float, str]:
    text = " ".join([subject, body, *attachments]).lower()
    quotation_terms = ("quotation", "quote", "offer", "price", "pricing", "freight rate", "tariff", "incoterm", "valid until")
    reply_terms = ("re:", "clarification", "regarding your quotation", "our quotation", "in response to")
    from ..parsers.base import SUPPORTED_EXTENSIONS
    attachment_ext = any(Path(name).suffix.lower() in SUPPORTED_EXTENSIONS for name in attachments)
    matches = sum(term in text for term in quotation_terms)
    if any(term in text for term in reply_terms) and subject.lower().startswith(("re:", "clarification", "fw:")):
        return "SUPPLIER_QUOTATION_REPLY", 0.82, "Detected a supplier reply to an existing quotation conversation"
    if matches >= 2 or attachment_ext and matches >= 1:
        return "NEW_QUOTATION", 0.82 if matches >= 3 else 0.68, "Detected quotation language or a quotation document attachment"
    if attachment_ext or re.search(r"(?:[$€£¥]\s*\d|\b\d[\d,.]*\s*(?:USD|EUR|GBP|CNY|dollars)\b)", text, re.I):
        return "UNCERTAIN", 0.55, "Possible quotation document or price found; local semantic classification is required"
    return "NON_QUOTATION", 0.8, "No reliable quotation evidence found"


def _sender_address(sender: str) -> str | None:
    _, address = parseaddr(sender)
    if not address:
        return None
    address = address.strip()
    return address if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", address) else None


def gmail_authorization_url(settings: Settings, redirect_uri: str, code_verifier: str) -> dict:
    credentials = _credential_path(settings)
    flow = Flow.from_client_secrets_file(str(credentials), scopes=_scopes(settings), redirect_uri=redirect_uri,
                                         code_verifier=code_verifier)
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="false" if settings.company_scope else "true",
        prompt="consent",
    )
    return {"authorization_url": authorization_url, "state": state}


@_connection_operation
def gmail_oauth_callback(settings: Settings, code: str, redirect_uri: str, code_verifier: str,
                        *, sync_after_at: str | None = None) -> dict:
    credentials = _credential_path(settings)
    flow = Flow.from_client_secrets_file(str(credentials), scopes=_scopes(settings), redirect_uri=redirect_uri,
                                         code_verifier=code_verifier)
    try:
        flow.fetch_token(code=code, timeout=20)
    except Exception:
        raise ValidationFailureError("Gmail authorization failed or expired. Please start the connection again.")
    credential = flow.credentials
    if settings.company_scope and (not credential.refresh_token
            or (credential.granted_scopes is not None and set(credential.granted_scopes) != set(_scopes(settings)))):
        raise ValidationFailureError("Grant the requested offline Gmail permissions to connect this mailbox.")

    try:
        service = build("gmail", "v1", credentials=credential, cache_discovery=False)
        profile = service.users().getProfile(userId="me").execute()
    except Exception as exc:
        raise ValidationFailureError("Gmail authorization succeeded but account verification failed. Please try again.") from exc
    email = profile.get("emailAddress", "")
    if not email:
        raise ValidationFailureError("Gmail authorization did not return an account email address. Please try again.")

    if settings.company_scope:
        email = email.strip().casefold()
        with get_session(settings) as session:
            active = session.query(GmailAccountRow).filter(
                GmailAccountRow.status.in_(["connected", "needs_reconnect"])).first()
            if active is not None and active.email != email:
                raise ValidationFailureError("Disconnect the current mailbox before connecting a different one.")
    token_path = _token_path(settings)
    _write_token_file(token_path, credential.to_json(), settings=settings)
    now = utcnow_iso()
    with get_session(settings) as session:
        existing = session.query(GmailAccountRow).filter(GmailAccountRow.email == email).first()
        if existing:
            account = existing
            account.token_path = str(token_path)
            account.scopes_json = json.dumps(_scopes(settings))
            account.status = "connected"
            account.updated_at = now
            account_id = account.id
        else:
            account_id = str(uuid4())
            session.add(GmailAccountRow(id=account_id, email=email, token_path=str(token_path),
                scopes_json=json.dumps(_scopes(settings)), status="connected", created_at=now, updated_at=now,
                sync_after_at=(sync_after_at or (datetime.fromisoformat(now) + timedelta(seconds=1)).isoformat())
                if settings.company_scope else None))
        session.commit()
    if settings.company_scope:
        mailbox_runtime(settings).sync["error"] = None
    return {"account_id": account_id, "email": email, "status": "connected"}


def _read_credentials(settings: Settings) -> Credentials:
    token_path = _token_path(settings)
    if not token_path.is_file():
        raise ConfigurationError("Gmail is not connected. Complete OAuth authorization first.")
    if settings.company_scope:
        from .company_gmail import decrypt_token
        info = json.loads(decrypt_token(settings, token_path))
        return Credentials.from_authorized_user_info(info, info.get("scopes") or SCOPES[:1])
    return Credentials.from_authorized_user_file(str(token_path), _scopes(settings))


def _header(headers: list[dict], name: str) -> str:
    target = name.lower()
    return next((str(item.get("value", "")) for item in headers if str(item.get("name", "")).lower() == target), "")


def _automated_header(headers: list[dict]) -> bool:
    submitted = _header(headers, "Auto-Submitted").split(";", 1)[0].strip().casefold()
    precedence = _header(headers, "Precedence").strip().casefold()
    return submitted == "auto-replied" or precedence in {"bulk", "junk", "list"}


def _body(payload: dict) -> str:
    if payload.get("body", {}).get("data"):
        content = base64.urlsafe_b64decode(payload["body"]["data"] + "==").decode("utf-8", errors="replace")
        if payload.get("mimeType") == "text/html":
            from ..parsers.eml_parser import _strip_html
            # Keep inline text on one line, but never import quoted history as a fresh answer.
            content = re.split(r"""(?is)<(?:blockquote\b|(?:div|span)\b[^>]*\bclass=["'][^"']*\bgmail_(?:quote|signature)\b)""",
                               content, maxsplit=1)[0]
            content = _strip_html(re.sub(r"(?is)</?(?:b|i|strong|em|span|a|font)\b[^>]*>", "", content))
        return content
    parts = payload.get("parts", []) or []
    plain = []
    for part in parts:
        mime = part.get("mimeType", "")
        if mime == "text/plain" and part.get("body", {}).get("data"):
            plain.append(base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", errors="replace"))
    if plain:
        return "\n".join(plain)
    for part in parts:
        child = _body(part)
        if child:
            return child
    return ""


def _attachment_parts(payload: dict) -> list[dict]:
    found: list[dict] = []
    mime = payload.get("mimeType", "").lower()
    image = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
             "image/heic": ".heic", "image/tiff": ".tiff"}.get(mime)
    filename = payload.get("filename") or ""
    if image:
        disposition = next((h.get("value", "") for h in payload.get("headers", [])
                            if h.get("name", "").lower() == "content-disposition"), "")
        if (disposition.lower().startswith("inline") and payload.get("body", {}).get("size", 0) < 16000
                and re.search(r"logo|signature|icon|spacer", filename, re.I)):
            return []
        if not Path(filename).suffix:
            filename = (filename or "Photo") + image
    if filename:
        found.append({**payload, "filename": filename})
    for child in payload.get("parts", []) or []:
        found.extend(_attachment_parts(child))
    return found


def _process_quotation_message(settings: Settings, message_id: str, text_content: str, sender: str, subject: str, attachment_paths: list[Path]) -> str | None:
    from ..db.models import IntakeItemRow, utcnow_iso
    from ..parsers.base import parse_file, SUPPORTED_EXTENSIONS

    with get_session(settings) as session:
        message = session.get(GmailMessageRow, message_id)
        received_at = message.sent_at if message else None
        attachment_labels = {Path(row.stored_path).name: row.filename for row in session.query(GmailAttachmentRow).filter(GmailAttachmentRow.message_id == message_id).all() if row.stored_path}
    parsed_text = text_content.strip()
    source_parts = [("Email body", "email", parsed_text, None, None)]
    parsed_text = "[SOURCE: Email body]\n" + parsed_text
    evidence_path = attachment_paths[0] if attachment_paths else None
    for attachment in attachment_paths:
        attachment_label = attachment_labels.get(attachment.name, attachment.name)
        if attachment.suffix.lower() in SUPPORTED_EXTENSIONS:
            try:
                if attachment.stat().st_size > settings.max_file_size_mb * 1024 * 1024:
                    raise ValidationFailureError("Attachment exceeds the configured file size limit")
                parsed = parse_file(attachment)
                parsed_text += "\n[SOURCE: " + attachment_label + "]\n" + parsed.text
                source_parts.append((attachment_label, "attachment", parsed.text, parsed.page_or_sheet_info, None))
                evidence_path = evidence_path or attachment
            except Exception as exc:
                source_parts.append((attachment_label, "attachment", "", None, str(exc)[:500]))
        else:
            source_parts.append((attachment_label, "attachment", "", "Unsupported attachment: not used as extraction evidence",
                                 "Unsupported document format"))
    if not parsed_text.strip() or (not parsed_text.replace("[SOURCE: Email body]", "").strip()
            and not any(text.strip() for _, kind, text, _, error in source_parts if kind == "attachment" and not error)
            and not attachment_paths):
        return None

    now = utcnow_iso()
    filename = attachment_labels.get(evidence_path.name, evidence_path.name) if evidence_path else f"gmail-{message_id[:8]}-quotation.txt"
    stored_path = evidence_path if evidence_path else settings.workspace_dir.resolve() / "gmail_quotations" / filename
    if evidence_path is None:
        stored_path.parent.mkdir(parents=True, exist_ok=True)
        stored_path.write_text(parsed_text, encoding="utf-8")
    digest = hashlib.sha256(parsed_text.encode("utf-8")).hexdigest()
    with get_session(settings) as session:
        prior = session.query(IntakeItemRow)
        if settings.company_scope:
            # Equal offer text can come from different suppliers or mailboxes.
            prior = prior.filter(IntakeItemRow.gmail_message_id == message_id)
        else:
            prior = prior.filter(IntakeItemRow.content_sha256 == digest)
        existing = prior.first()
        if existing:
            intake_id = existing.id
            if (existing.source_type in {"gmail_body", "gmail_attachment"}
                    and existing.classification_status == "quotation"):
                existing.classification_status = "pending"
                existing.classification_reason = "Gmail quotation waiting for classification"
                existing.classification_confidence = None
                existing.classification_json = None
                existing.processing_status = "pending"
            if existing.gmail_message_id is None:
                existing.gmail_message_id = message_id
                existing.received_at = received_at or existing.received_at
            session.commit()
        else:
            row = IntakeItemRow(id=str(uuid4()), shipment_id=None, source_type="gmail_attachment" if evidence_path else "gmail_body",
                                original_filename=filename, stored_path=str(stored_path.resolve()), content_sha256=digest,
                                sender=sender, subject=subject, received_at=received_at or now, raw_text=parsed_text,
                                file_size_bytes=stored_path.stat().st_size if stored_path.is_file() else len(parsed_text.encode()),
                                classification_status="pending", classification_reason="Gmail quotation waiting for classification",
                                classification_confidence=None, classification_json=None, processing_status="pending",
                                gmail_message_id=message_id, created_at=now)
            session.add(row)
            session.flush()
            intake_id = row.id
            session.commit()
    from ..db.models import SourceDocumentRow
    with get_session(settings) as session:
        if not session.query(SourceDocumentRow).filter_by(intake_item_id=intake_id).first():
            for filename, kind, source_text, location, error in source_parts:
                session.add(SourceDocumentRow(id=str(uuid4()), intake_item_id=intake_id,
                    filename=filename, source_kind=kind, text=source_text, location=location, parse_error=error))
            session.commit()
    return intake_id


def analyze_inbound_quotation(settings: Settings, message_row_id: str, intake_id: str) -> str:
    """Run the inbound-quote path through to the draft; a person still approves and sends it."""
    from .supplier_workflow import run_quotation_pipeline

    action: dict | None = None
    outcome: dict | None = None
    try:
        outcome = run_quotation_pipeline(settings, intake_id)
    except Exception as exc:  # noqa: BLE001 — one bad email must not stop the mailbox
        logger.warning("automatic analysis failed for %s: %s", intake_id, type(exc).__name__, exc_info=True)
        status = "extraction_failed"
    else:
        action = outcome["action"]
        if "proposals" in outcome:
            proposals = outcome["proposals"]
            if proposals:
                status = proposals[0]["status"]
                if status == "failed":
                    status = "extraction_failed"
            else:
                status = action["status"]
        elif action.get("id") is None:
            with get_session(settings) as session:
                from ..db.models import IntakeItemRow
                item = session.get(IntakeItemRow, intake_id)
                status = "not_a_quotation" if item and item.classification_status == "irrelevant" else "needs_review"
        elif outcome.get("draft"):
            status = "draft_ready"
        elif not action.get("database_id"):
            status = "needs_database"
        elif action["status"] == "ready_for_approval":
            status = "ready_for_approval"
        elif action["status"] == "needs_clarification":
            status = "needs_clarification"
        else:
            status = "needs_human_review"
    with get_session(settings) as session:
        row = session.get(GmailMessageRow, message_row_id)
        if row is not None:
            row.processing_status = status
            session.commit()
    if not outcome or "proposals" not in outcome:
        _record_pipeline_notes(settings, (action or {}).get("id"), outcome)
    return status


def _record_pipeline_notes(settings: Settings, action_id: str | None, outcome: dict | None) -> None:
    """Leave the pipeline's own sentences on the supplier action so the email page can explain a short reading."""
    if action_id is None or not outcome:
        return
    notes = [str(note) for note in (outcome.get("notes") or []) if str(note).strip()]
    if not notes:
        return
    from ..db.models import SupplierQuotationActionRow

    with get_session(settings) as session:
        action = session.get(SupplierQuotationActionRow, action_id)
        if action is None:
            return
        already = action.notes or ""
        extra = [note for note in notes if note not in already]
        if extra:
            action.notes = " ".join([part for part in (already, *extra) if part]).strip()
            action.updated_at = utcnow_iso()
            session.commit()


def _reply_file(settings: Settings, digest: str, text: str) -> Path:
    """The reply body as a local text file, so the tested reply pipeline reads it unchanged."""
    directory = settings.workspace_dir.resolve() / "gmail_replies"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"reply-{digest[:12]}.txt"
    if not path.is_file():
        path.write_text(text, encoding="utf-8")
    return path


def process_inbound_reply(settings: Settings, message_row_id: str,
                          quotation_id: str | None = None, *, proposal_id: str | None = None,
                          retry_unresolved: bool = False) -> str:
    """Resolve the reply first and merge it into the selected current quotation."""
    from .reply_matching import match_reply, reply_targets
    from ..db.models import GmailAttachmentRow

    if quotation_id and proposal_id:
        raise ValidationFailureError("Choose a single quotation for this reply")
    manual_link = bool(quotation_id or proposal_id)
    with get_session(settings) as session:
        message = session.get(GmailMessageRow, message_row_id)
        if message is None:
            raise ValidationFailureError("Gmail message not found")
        if message.classification != "SUPPLIER_QUOTATION_REPLY":
            if quotation_id or proposal_id:
                raise ValidationFailureError("Only supplier replies can be linked to a quotation")
            return str(message.processing_status)
        retrying = retry_unresolved and message.processing_status == "needs_information" and not manual_link
        if not retrying and message.processing_status in {"reply_processed", "ready_for_approval", "needs_information",
                                          "reply_merged", "draft_ready", "reply_needs_review"}:
            return str(message.processing_status)
        if settings.company_scope and not manual_link and not retrying:
            from .comparison_followup import receive_followup
            if receive_followup(session,message,settings):
                session.commit()
                return "reply_processed"
        candidates = reply_targets(session, message)
        if quotation_id or proposal_id:
            target = next((item for item in candidates if item.linkable and (
                (quotation_id and item.quotation_id == quotation_id)
                or (proposal_id and item.proposal_id == proposal_id))), None)
            if target is None:
                raise ValidationFailureError("The selected quotation is no longer available in this mailbox")
        else:
            target = match_reply(message, candidates)
        if retrying and (target is None or not target.proposal_id):
            return str(message.processing_status)  # A retry must not relink an ambiguous historical answer.
        if target is None:
            message.processing_status = "reply_needs_linking"
            session.commit()
            return "reply_needs_linking"
    proposal_id = target.proposal_id
    if proposal_id:
        from .replies import _new_reply_text
        from ..parsers.base import parse_file
        with get_session(settings) as session:
            reply = session.get(GmailMessageRow, message_row_id)
            attachments = session.query(GmailAttachmentRow).filter(
                GmailAttachmentRow.message_id == message_row_id).all()
            parts = [_new_reply_text(reply.body_text or "")]
            source_names = ["Supplier reply"]
            for attachment in attachments:
                if not attachment.stored_path or not Path(attachment.stored_path).is_file():
                    continue
                try:
                    parsed = parse_file(Path(attachment.stored_path))
                    if parsed.text.strip():
                        parts.append(f"[Attachment: {attachment.filename}]\n{parsed.text}")
                        source_names.append(attachment.filename)
                except Exception as exc:  # noqa: BLE001 — retain readable reply text if an attachment fails
                    logger.warning("supplier reply attachment %s could not be parsed: %s",
                                   attachment.filename, type(exc).__name__)
        reply_text = "\n\n".join(part for part in parts if part.strip())
        from .destination_proposals import process_reply
        outcome = process_reply(settings, proposal_id, message_row_id, reply_text,
                                source_name=", ".join(source_names), manual_link=manual_link,
                                retry_unresolved=retrying)
        return str(outcome.get("status") or "needs_information")

    from .replies import import_supplier_reply
    from .supplier_workflow import run_quotation_pipeline

    with get_session(settings) as session:
        message = session.get(GmailMessageRow, message_row_id)
        shipment_id, target_quote_id, intake_id = target.shipment_id, target.quotation_id, target.intake_id
        assert shipment_id and target_quote_id  # legacy quotation target
        from .replies import _new_reply_text
        text = _new_reply_text(message.body_text or "")
        attachment_sources = []
        from ..parsers.base import parse_file
        for attachment in session.query(GmailAttachmentRow).filter(GmailAttachmentRow.message_id == message_row_id).all():
            try:
                parsed = parse_file(Path(attachment.stored_path))
                text += "\n" + parsed.text
                attachment_sources.append((attachment.filename, parsed.text, parsed.page_or_sheet_info, None))
            except Exception as exc:
                attachment_sources.append((attachment.filename, "", None, str(exc)[:500]))
        digest = message.source_hash or hashlib.sha256(text.encode()).hexdigest()

    try:
        from ..db.models import ClarificationTurnRow, SupplierEmailDraftRow
        with get_session(settings) as session:
            sent = session.query(SupplierEmailDraftRow).filter(
                SupplierEmailDraftRow.quotation_id == target_quote_id,
                SupplierEmailDraftRow.status == "sent").order_by(SupplierEmailDraftRow.sent_at.desc()).first()
            turn_id = sent.clarification_turn_id if sent else None
            turn = session.get(ClarificationTurnRow, turn_id) if turn_id else None
            if turn and turn.reply_text is not None and turn.reply_text.strip() != text.strip():
                turn_id = None  # Additional correspondence must not overwrite or replay a completed turn.
        if turn_id:
            from .workspace import answer
            result = answer(settings, target_quote_id, turn_id, text)
            if result["status"] == "needs_clarification":
                with get_session(settings) as session:
                    session.get(GmailMessageRow, message_row_id).processing_status = "reply_needs_review"
                    session.commit()
                return "reply_needs_review"
            if result.get("intake_id"):
                from ..db.models import SourceDocumentRow, IntakeItemRow
                with get_session(settings) as session:
                    session.get(IntakeItemRow, result["intake_id"]).gmail_message_id = message_row_id
                    original_message = session.get(GmailMessageRow, message_row_id)
                    session.add(SourceDocumentRow(id=str(uuid4()), intake_item_id=result["intake_id"], filename="Original supplier email", source_kind="email", text=original_message.body_text))
                    for filename, content, location, error in attachment_sources:
                        session.add(SourceDocumentRow(id=str(uuid4()), intake_item_id=result["intake_id"],
                            filename=filename, source_kind="attachment", text=content, location=location, parse_error=error))
                    session.commit()
        else:
            import_supplier_reply(settings, shipment_id, _reply_file(settings, digest, text),
                                  quote_id=target_quote_id, on_duplicate="skip")
        outcome = run_quotation_pipeline(settings, intake_id)
    except Exception as exc:  # noqa: BLE001 — one unreadable reply must not stop the mailbox
        logger.warning("supplier reply %s could not be merged: %s", message_row_id,
                       type(exc).__name__, exc_info=True)
        status = "reply_failed"
    else:
        status = "draft_ready" if outcome.get("draft") else "reply_merged"
    with get_session(settings) as session:
        row = session.get(GmailMessageRow, message_row_id)
        if row is not None:
            row.processing_status = status
            session.commit()
    return status


def ensure_message_quotation(settings: Settings, message_row_id: str) -> str | None:
    with get_session(settings) as session:
        message = session.get(GmailMessageRow, message_row_id)
        if message is None:
            raise ValidationFailureError("Gmail message not found")
        if message.classification not in {"NEW_QUOTATION", "SUPPLIER_QUOTATION_REPLY", "UNCERTAIN"}:
            return None
        attachments = session.query(GmailAttachmentRow).filter(GmailAttachmentRow.message_id == message_row_id).all()
        attachment_paths = [Path(attachment.stored_path) for attachment in attachments if attachment.stored_path and Path(attachment.stored_path).is_file()]
        from .replies import _new_reply_text
        text_content = "\n".join(part for part in (message.subject, _new_reply_text(message.body_text or "")) if part)
    return _process_quotation_message(settings, message_row_id, text_content, message.sender, message.subject, attachment_paths)


def _message_quotation_view(session, settings: Settings, quote) -> dict | None:
    """Everything the agent understood about this email's offer, in original currency and USD."""
    if quote is None:
        return None
    from . import money
    from .quotation_naming import name_for_quotation
    from ..db.models import CarrierRow

    carrier = session.get(CarrierRow, quote.carrier_id) if quote.carrier_id else None
    total = money.money_view(quote.total_known_cost, quote.currency, settings)
    base = money.money_view(quote.base_price, quote.currency, settings)
    return {
        "id": quote.id, "name": name_for_quotation(session, quote.id), "version": quote.version,
        "supplier": carrier.name if carrier else None, "quote_reference": quote.quote_reference,
        "origin": quote.origin, "destination": quote.destination,
        "transit_days_min": quote.transit_days_min, "transit_days_max": quote.transit_days_max,
        "valid_until": quote.valid_until, "delivery_scope": quote.delivery_scope,
        "insurance_included": None if quote.insurance_included is None else bool(quote.insurance_included),
        "customs_included": None if quote.customs_included is None else bool(quote.customs_included),
        "currency": quote.currency, "base_price": quote.base_price, "total_known_cost": quote.total_known_cost,
        "base_usd": base, "total_usd": total,
        "comparison_status": quote.comparison_status, "review_status": quote.review_status,
    }


def _queue_position(session, message) -> dict | None:
    """How many emails the reader will work through before this one, so the page can say so."""
    if message is None or message.processing_status not in QUEUE_STATUSES:
        return None
    waiting = tuple(QUEUE_STATUSES) + ("analyzing",)
    ahead = session.query(GmailMessageRow).filter(
        GmailMessageRow.classification.in_(QUOTATION_CLASSIFICATIONS),
        GmailMessageRow.processing_status.in_(waiting),
        ((GmailMessageRow.sent_at < message.sent_at) if message.sent_at else GmailMessageRow.sent_at.is_not(None)),
    ).count()
    total = session.query(GmailMessageRow).filter(
        GmailMessageRow.classification.in_(QUOTATION_CLASSIFICATIONS),
        GmailMessageRow.processing_status.in_(waiting)).count()
    return {"ahead": int(ahead), "in_queue": int(total)}


def gmail_message_detail(settings: Settings, message_row_id: str) -> dict:
    """Read the message as it stands; opening an email must never restart or destroy its analysis."""
    with get_session(settings) as session:
        message = session.get(GmailMessageRow, message_row_id)
        if message is None:
            raise ValidationFailureError("Gmail message not found")
        from ..db.models import IntakeItemRow, QuotationRow
        intake = session.query(IntakeItemRow).filter(IntakeItemRow.gmail_message_id == message_row_id).first()
        quote = session.query(QuotationRow).filter(QuotationRow.intake_item_id == intake.id).first() if intake else None
        attachments = session.query(GmailAttachmentRow).filter(GmailAttachmentRow.message_id == message_row_id).order_by(GmailAttachmentRow.created_at).all()
        from .quotation_naming import name_for_message
        payload = {
            "id": message.id,
            "name": name_for_message(session, message_row_id),
            "gmail_message_id": message.gmail_message_id,
            "gmail_thread_id": message.gmail_thread_id,
            "sender": message.sender, "recipients": json.loads(message.recipients_json or "[]"),
            "subject": message.subject,
            "body_text": message.body_text,
            "classification": message.classification,
            "processing_status": message.processing_status,
            "sent_at": message.sent_at,
            "created_at": message.created_at,
            "intake_id": intake.id if intake else None,
            "quotation_id": quote.id if quote else None,
            "quotation": _message_quotation_view(session, settings, quote),
            "queue": _queue_position(session, message),
            "attachments": [{"id": attachment.id, "filename": attachment.filename, "mime_type": attachment.mime_type,
                             "size_bytes": attachment.size_bytes, "stored_path": attachment.stored_path,
                             "created_at": attachment.created_at} for attachment in attachments],
        }
    action = None
    if payload["intake_id"]:
        from .supplier_workflow import action_for_intake
        action = action_for_intake(settings, payload["intake_id"])
    draft = None
    if action:
        from .gmail_drafts import draft_for_action
        draft = draft_for_action(settings, action["id"])
    payload["analysis"] = action
    payload["draft"] = None if draft is None else {
        "id": draft["id"], "subject": draft["subject"], "body": draft["body"],
        "status": draft["status"], "recipient": draft["recipient"],
        "bound_recipient": draft["bound_recipient"], "recipient_locked": draft["recipient_locked"],
        "approved_recipient": draft.get("approved_recipient"), "sent_at": draft["sent_at"],
    }
    return payload


def _company_message_key(account_id: str, provider_id: str) -> str:
    return f"{account_id}:{provider_id}"


def _sync_messages(service, settings: Settings, limit: int, query: str | None, account_id: str):
    """Skip imported IDs across pages so a full first page cannot stall company intake."""
    messages = service.users().messages()
    params = {"userId": "me", "maxResults": limit, "labelIds": ["INBOX"]}
    if query:
        params["q"] = query
    while True:
        response = messages.list(**params).execute()
        batch = response.get("messages", [])
        if not settings.company_scope:
            yield from batch
            return
        with get_session(settings) as session:
            seen = {row[0] for row in session.query(GmailMessageRow.gmail_message_id).filter(
                GmailMessageRow.gmail_message_id.in_([_company_message_key(account_id, item["id"]) for item in batch])).all()}
        yield from (item for item in batch if _company_message_key(account_id, item["id"]) not in seen)
        if not response.get("nextPageToken"):
            return
        params["pageToken"] = response["nextPageToken"]


def gmail_sync(settings: Settings, limit: int = 100, backfill_days: int | None = None) -> dict:
    runtime = mailbox_runtime(settings)
    sync = runtime.sync
    if not runtime.lock.acquire(blocking=False):
        return {**sync, "status": "sync_already_running", "imported": 0, "discovered": 0}
    sync["running"] = True
    try:
        credentials = _read_credentials(settings)
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            if settings.company_scope:
                _write_token_file(_token_path(settings), credentials.to_json(), settings=settings)
        service = build("gmail", "v1", credentials=credentials, cache_discovery=False)
        _ensure_receive_cutoffs(settings)
        with get_session(settings) as session:
            account = session.query(GmailAccountRow).filter(GmailAccountRow.status == "connected").first()
            if account is None:
                raise ConfigurationError("No connected Gmail account found")
            account_id = account.id
            expected_mailbox = account.email

        profile = None
        if settings.company_scope:
            profile = service.users().getProfile(userId="me").execute()
            if str(profile.get("emailAddress") or "").strip().casefold() != expected_mailbox:
                raise ValidationFailureError("Gmail credentials do not match the connected company mailbox.")

        with get_session(settings) as session:
            account_row = session.get(GmailAccountRow, account_id)
            sync_after_at = account_row.sync_after_at
            account_history_id = account_row.history_id

        window_days = backfill_days if backfill_days is not None else settings.gmail_backfill_days
        if sync_after_at:
            cutoff = datetime.fromisoformat(sync_after_at).timestamp()
            # Gmail applies a strict lower bound. Company intake rechecks the
            # inclusive boundary on each received message.
            query = f"after:{int(cutoff) - int(bool(settings.company_scope))}"
        else:
            query = f"newer_than:{window_days}d" if not account_history_id else None
        page_size = max(1, min(limit, 100))
        summaries = list(islice(_sync_messages(service, settings, page_size, query, account_id), page_size))
        imported = 0
        quotation_count = 0
        ignored_count = 0
        discovered = len(summaries)
        now = utcnow_iso()
        attachment_dir = settings.workspace_dir.resolve() / "gmail_attachments"
        attachment_dir.mkdir(parents=True, exist_ok=True)

        for summary in summaries:
            gmail_message_id = summary["id"]
            local_message_key = _company_message_key(account_id, gmail_message_id) if settings.company_scope else gmail_message_id
            with get_session(settings) as session:
                if session.query(GmailMessageRow).filter(GmailMessageRow.gmail_message_id == local_message_key).first():
                    continue
            full = service.users().messages().get(userId="me", id=gmail_message_id, format="full").execute()
            headers = full.get("payload", {}).get("headers", [])
            if (_header(headers, "X-Freight-Account") == "password-reset"
                    or _header(headers, "subject") == RESET_SUBJECT):
                continue
            body_text = _body(full.get("payload", {}))
            sender = _header(headers, "from")
            recipients_json = json.dumps([value for value in (_header(headers, "to"), _header(headers, "cc")) if value])
            subject = _header(headers, "subject")
            attachment_paths: list[Path] = []
            attachment_names: list[str] = []
            attachment_meta = []
            sent_at = _message_sent_at(full, headers)
            if settings.company_scope and sync_after_at:
                if not sent_at or datetime.fromisoformat(sent_at) < datetime.fromisoformat(sync_after_at):
                    continue

            for part in _attachment_parts(full.get("payload", {})):
                filename = part.get("filename")
                attachment_id = part.get("body", {}).get("attachmentId")
                data = part.get("body", {}).get("data")
                if not data and attachment_id:
                    attachment = service.users().messages().attachments().get(
                        userId="me", messageId=gmail_message_id, id=attachment_id).execute()
                    data = attachment.get("data")
                if not data:
                    continue
                bytes_value = base64.urlsafe_b64decode(data + "==")
                stored_hash = hashlib.sha256(bytes_value).hexdigest()
                safe_name = Path(filename).name
                stored_path = attachment_dir / f"{stored_hash}-{safe_name}"
                stored_path.write_bytes(bytes_value)
                attachment_paths.append(stored_path)
                attachment_names.append(safe_name)
                attachment_meta.append((attachment_id or "", part.get("mimeType") or "application/octet-stream"))

            classification, _, _ = _classify_supplier_message(subject, body_text, attachment_names)
            with get_session(settings) as session:
                thread_id = full.get("threadId")
                prior_thread = session.query(GmailMessageRow).filter(GmailMessageRow.gmail_thread_id == thread_id,
                    GmailMessageRow.account_id == account_id,
                    GmailMessageRow.classification.in_(QUOTATION_CLASSIFICATIONS)).first() if thread_id else None
                from .comparison_followup import followup_target
                if settings.company_scope and followup_target(session,account_id,thread_id,sender):
                    classification = "SUPPLIER_QUOTATION_REPLY"
                elif prior_thread and subject.casefold().startswith("re:"):
                    classification = "SUPPLIER_QUOTATION_REPLY"
            automated = _automated_header(headers)
            if automated:
                classification = "NON_QUOTATION"
            source_hash = hashlib.sha256((sender + "\n" + subject + "\n" + body_text).encode("utf-8")).hexdigest()
            row_id = str(uuid4())
            with get_session(settings) as session:
                message = GmailMessageRow(id=row_id, gmail_message_id=local_message_key,
                    gmail_thread_id=full.get("threadId"), account_id=account_id,
                    sender=sender, recipients_json=recipients_json, subject=subject,
                    body_text=body_text if classification != "NON_QUOTATION" else "",
                    sent_at=sent_at, classification=classification,
                    processing_status="received" if classification != "NON_QUOTATION" else "ignored",
                    source_hash=source_hash, created_at=now)
                session.add(message)
                session.flush()
                if automated:
                    from . import draft_policy
                    draft_policy.audit(session, message.id, draft_policy.skip("automated_header"))
                for stored_path, attachment_name, (part_id, mime) in zip(attachment_paths, attachment_names, attachment_meta):
                    stored_hash = hashlib.sha256(stored_path.read_bytes()).hexdigest()
                    session.add(GmailAttachmentRow(id=str(uuid4()), message_id=row_id,
                        gmail_attachment_id=part_id, filename=attachment_name, mime_type=mime, size_bytes=stored_path.stat().st_size,
                        source_hash=stored_hash, stored_path=str(stored_path.resolve()), created_at=now))
                session.commit()
            imported += 1
            if classification != "NON_QUOTATION":
                quotation_count += 1
            else:
                ignored_count += 1
                # Keep only synchronization identity and minimum state for unrelated mail; body was deliberately omitted above.

        if not settings.company_scope:
            try:
                repair_message_timestamps(settings, service)
            except Exception as exc:  # noqa: BLE001 — display stamps must never fail a sync
                logger.warning("timestamp repair skipped: %s", type(exc).__name__)
        profile = profile or service.users().getProfile(userId="me").execute()
        with get_session(settings) as session:
            account_row = session.get(GmailAccountRow, account_id)
            account_row.last_synced_at = now
            account_row.history_id = str(profile.get("historyId") or account_row.history_id or "") or None
            session.commit()
        sync.update({"running": False, "last_successful_sync_at": now, "new_messages": imported,
                             "quotation_messages": quotation_count, "ignored_messages": ignored_count,
                             "error": None})
        if discovered == 0:
            sync["error"] = None
        return {"status": "succeeded", "imported": imported, "discovered": discovered,
                "quotation_messages": quotation_count, "ignored_messages": ignored_count,
                "message": "No new quotation emails found" if quotation_count == 0 else f"{quotation_count} quotation email(s) found"}
    except Exception as exc:
        sync["running"] = False
        if settings.company_scope:
            if (isinstance(exc, RefreshError) and "invalid_grant" in str(exc).casefold()) or (
                    isinstance(exc, HttpError) and exc.resp.status == 401):
                with get_session(settings) as session:
                    session.query(GmailAccountRow).filter_by(status="connected").update({"status": "needs_reconnect"})
                    session.commit()
                sync["error"] = "Gmail authorization expired or was revoked. Reconnect the mailbox."
            else:
                sync["error"] = "Gmail sync failed. Try again or check the mailbox connection."
            raise ValidationFailureError(sync["error"]) from None
        sync["error"] = str(exc)[:500]
        raise
    finally:
        runtime.lock.release()


def sync_and_read_gmail(settings: Settings, limit: int) -> dict:
    """A manual sync also processes the queue when automatic polling is paused."""
    limit = max(1, min(limit, 100))
    result = gmail_sync(settings, limit)
    if not settings.gmail_background_enabled and result["status"] == "succeeded":
        for _ in range(limit):
            if read_one_queued_message(settings) is None:
                break
    return result

def gmail_inbox(settings: Settings, limit: int = 100) -> list[dict]:
    cutoffs = _ensure_receive_cutoffs(settings)
    with get_session(settings) as session:
        query = session.query(GmailMessageRow).filter(
            GmailMessageRow.classification.in_(["NEW_QUOTATION", "SUPPLIER_QUOTATION_REPLY", "UNCERTAIN"]))
        cutoff_filter = _receive_cutoff_filter(cutoffs, inclusive=bool(settings.company_scope))
        if cutoff_filter is not None:
            query = query.filter(cutoff_filter)
        rows = query.order_by(GmailMessageRow.created_at.desc()).limit(max(1, min(limit, 100))).all()
        if not rows:
            return []
        from ..db.models import IntakeItemRow, QuotationRow
        from .quotation_naming import names_for_intakes, quotation_name, sender_label

        message_ids = [row.id for row in rows]
        attachments = session.query(GmailAttachmentRow.message_id, GmailAttachmentRow.filename).filter(
            GmailAttachmentRow.message_id.in_(message_ids)).all()
        intake_by_message = {}
        for item in session.query(IntakeItemRow.id, IntakeItemRow.gmail_message_id,
                                  IntakeItemRow.classification_reason).filter(
                IntakeItemRow.gmail_message_id.in_(message_ids)).order_by(IntakeItemRow.created_at, IntakeItemRow.id):
            intake_by_message.setdefault(item.gmail_message_id, item)
        intake_ids = [item.id for item in intake_by_message.values()]
        quote_ids = {}
        if intake_ids:
            for intake_id, quote_id in session.query(QuotationRow.intake_item_id, QuotationRow.id).filter(
                    QuotationRow.intake_item_id.in_(intake_ids)).order_by(QuotationRow.created_at, QuotationRow.id):
                quote_ids.setdefault(intake_id, quote_id)
        labels = names_for_intakes(session, intake_ids)
        from .reply_matching import reply_targets
        link_options = {
            row.id: [{"proposal_id": target.proposal_id, "quotation_id": target.quotation_id,
                      "supplier": target.supplier, "quote_reference": target.reference, "route": target.route}
                     for target in reply_targets(session, row) if target.linkable]
            for row in rows if row.processing_status == "reply_needs_linking"
        }
    names: dict[str, list[str]] = {}
    for attachment in attachments:
        names.setdefault(attachment.message_id, []).append(attachment.filename)
    messages = []
    for row in rows:
        intake = intake_by_message.get(row.id)
        intake_id = intake.id if intake else None
        label = labels.get(intake_id) or quotation_name(
            supplier=sender_label(row.sender), fallback=row.subject or "Quotation email")
        files = names.get(row.id, [])
        messages.append({
            "id": row.id, "name": label, "gmail_message_id": row.gmail_message_id,
            "gmail_thread_id": row.gmail_thread_id, "sender": row.sender, "subject": row.subject,
            "classification": row.classification, "processing_status": row.processing_status,
            "sent_at": row.sent_at, "body_preview": row.body_text[:300],
            "intake_id": intake_id, "quotation_id": quote_ids.get(intake_id),
            "attachment_count": len(files), "attachment_names": files,
            "reply_link_options": link_options.get(row.id, []),
            "diagnostic": intake.classification_reason if intake else None, "created_at": row.created_at,
        })
    return messages


QUEUE_STATUSES = ("received", "pending", "queued", "supplier_reply_pending")
QUOTATION_CLASSIFICATIONS = ("NEW_QUOTATION", "SUPPLIER_QUOTATION_REPLY", "UNCERTAIN")
QUEUE_IDLE_POLL_SECONDS = 4



def _set_message_status(settings: Settings, message_row_id: str, status: str) -> None:
    with get_session(settings) as session:
        row = session.get(GmailMessageRow, message_row_id)
        if row is not None:
            row.processing_status = status
            session.commit()


def _claim_next_queued(settings: Settings) -> str | None:
    """Atomically take the email that arrived earliest and mark it as being read; newest must not jump the queue."""
    cutoffs = _ensure_receive_cutoffs(settings)
    with get_session(settings) as session:
        query = session.query(GmailMessageRow).filter(
            GmailMessageRow.classification.in_(QUOTATION_CLASSIFICATIONS),
            GmailMessageRow.processing_status.in_(QUEUE_STATUSES))
        cutoff_filter = _receive_cutoff_filter(cutoffs, inclusive=bool(settings.company_scope))
        if cutoff_filter is not None:
            query = query.filter(cutoff_filter)
        if settings.company_scope:
            query = query.join(GmailAccountRow, GmailAccountRow.id == GmailMessageRow.account_id).filter(
                GmailAccountRow.status == "connected")
        row = query.order_by(GmailMessageRow.sent_at.is_(None), GmailMessageRow.sent_at.asc(),
                   GmailMessageRow.created_at.asc(), GmailMessageRow.id.asc()).first()
        if row is None:
            return None
        message_row_id = row.id
        claimed = session.query(GmailMessageRow).filter(
            GmailMessageRow.id == message_row_id,
            GmailMessageRow.processing_status.in_(QUEUE_STATUSES),
        ).update({GmailMessageRow.processing_status: "analyzing"}, synchronize_session=False)
        session.commit()
    return message_row_id if claimed else None


def _read_queued_message(settings: Settings, message_row_id: str) -> str:
    with get_session(settings) as session:
        message = session.get(GmailMessageRow, message_row_id)
        classification = message.classification if message else None
        if message:
            from . import draft_policy
            from .replies import _new_reply_text
            reason = draft_policy.routine_reason(message.sender or "", message.subject or "",
                _new_reply_text(message.body_text or ""),
                attachment=session.query(GmailAttachmentRow).filter_by(message_id=message_row_id).first() is not None)
            if reason:
                message.processing_status = "ignored"
                draft_policy.audit(session, message.id, draft_policy.skip(reason))
                session.commit()
                return "ignored"
    if classification == "SUPPLIER_QUOTATION_REPLY":
        return process_inbound_reply(settings, message_row_id)
    intake_id = ensure_message_quotation(settings, message_row_id)
    if intake_id is None:
        _set_message_status(settings, message_row_id, "not_a_quotation")
        return "not_a_quotation"
    return analyze_inbound_quotation(settings, message_row_id, intake_id)


def read_one_queued_message(settings: Settings) -> str | None:
    """Read one queued email using the configured model."""
    message_row_id = _claim_next_queued(settings)
    if message_row_id is None:
        return None
    queue = mailbox_runtime(settings).queue
    queue["reading_message_id"] = message_row_id
    try:
        status = _read_queued_message(settings, message_row_id)
        queue.update({"last_read_message_id": message_row_id, "last_read_at": utcnow_iso(), "error": None})
        logger.info("background reader completed %s: %s", message_row_id, status)
    except Exception as exc:  # noqa: BLE001 — one unreadable email must not stall the queue
        logger.warning("background reader failed for %s: %s", message_row_id, type(exc).__name__,
                       exc_info=not settings.company_scope)
        _set_message_status(settings, message_row_id, "extraction_failed")
        queue["error"] = (f"{type(exc).__name__}: the reading stopped before it finished.")
    finally:
        queue["reading_message_id"] = None
    return message_row_id


def queue_status(settings: Settings) -> dict:
    """How much still waits to be read and what the reader is busy with right now."""
    cutoffs = _ensure_receive_cutoffs(settings)
    with get_session(settings) as session:
        queued_query = session.query(GmailMessageRow).filter(
            GmailMessageRow.classification.in_(QUOTATION_CLASSIFICATIONS),
            GmailMessageRow.processing_status.in_(QUEUE_STATUSES))
        reading_query = session.query(GmailMessageRow).filter(GmailMessageRow.processing_status == "analyzing")
        cutoff_filter = _receive_cutoff_filter(cutoffs, inclusive=bool(settings.company_scope))
        if cutoff_filter is not None:
            queued_query = queued_query.filter(cutoff_filter)
            reading_query = reading_query.filter(cutoff_filter)
        queued = queued_query.count()
        reading = reading_query.count()
    return {**mailbox_runtime(settings).queue, "queued": queued, "reading": reading}


def _requeue_interrupted(settings: Settings) -> None:
    """A run killed mid-read leaves its email stuck as 'analyzing'; put it back in the queue."""
    with get_session(settings) as session:
        session.query(GmailMessageRow).filter(
            GmailMessageRow.processing_status == "analyzing").update(
            {GmailMessageRow.processing_status: "received"}, synchronize_session=False)
        session.commit()


def start_background_reader(settings: Settings, stop_event: threading.Event) -> threading.Thread:
    _requeue_interrupted(settings)
    queue = mailbox_runtime(settings).queue

    def reader() -> None:
        queue["running"] = True
        while not stop_event.is_set():
            try:
                handled = read_one_queued_message(settings)
            except Exception as exc:  # noqa: BLE001 — the queue survives a database hiccup
                logger.warning("background reader cycle failed: %s", type(exc).__name__, exc_info=True)
                handled = None
            if handled is None:
                stop_event.wait(QUEUE_IDLE_POLL_SECONDS)
        queue["running"] = False

    thread = threading.Thread(target=reader, name="gmail-background-reader", daemon=True)
    thread.start()
    return thread


def start_background_monitor(settings: Settings, stop_event: threading.Event) -> threading.Thread:
    sync = mailbox_runtime(settings).sync
    sync["automatic"] = True
    sync["next_sync_at"] = utcnow_iso()
    start_background_reader(settings, stop_event)

    def monitor() -> None:
        while not stop_event.is_set():
            try:
                with get_session(settings) as session:
                    connected = session.query(GmailAccountRow).filter(GmailAccountRow.status == "connected").count() > 0
            except Exception as exc:
                logger.warning("Gmail mailbox status unavailable: %s", type(exc).__name__)
                sync["error"] = "Mailbox status unavailable. Retrying automatically."
                stop_event.wait(settings.gmail_sync_interval_seconds)
                continue
            if not settings.company_scope and not connected and settings.project_oauth_token_path.is_file():
                try:
                    gmail_reconnect(settings)
                    connected = True
                except Exception as exc:
                    logger.warning("automatic Gmail reconnect failed: %s", type(exc).__name__)
            if connected and settings.project_oauth_token_path.is_file():
                try:
                    gmail_sync(settings)
                except Exception as exc:
                    if settings.company_scope:
                        sync["error"] = sync.get("error") or "Gmail sync failed. Retrying automatically."
                    else:
                        sync["error"] = str(exc)[:500]
            next_sync = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=settings.gmail_sync_interval_seconds)
            sync["next_sync_at"] = next_sync.isoformat()
            stop_event.wait(settings.gmail_sync_interval_seconds)
        sync["automatic"] = False
        sync["next_sync_at"] = None

    thread = threading.Thread(target=monitor, name="gmail-background-monitor", daemon=True)
    thread.start()
    return thread


@_connection_operation
def gmail_disconnect(settings: Settings, account_id: str) -> dict:
    token_path = _token_path(settings)
    now = utcnow_iso()
    with get_session(settings) as session:
        account = session.get(GmailAccountRow, account_id)
        if account is None:
            raise ValidationFailureError("Gmail account not found")
        remove_token = not settings.company_scope or account.status in {"connected", "needs_reconnect"}
        account.status = "disconnected"
        if settings.company_scope:
            account.token_path = None
        account.updated_at = now
        session.commit()
    if remove_token:
        token_path.unlink(missing_ok=True)
        if settings.company_scope:
            runtime = mailbox_runtime(settings)
            runtime.sync.update(error=None, last_successful_sync_at=None, new_messages=0,
                                quotation_messages=0, ignored_messages=0)
    return {"status": "disconnected", "account_id": account_id}
