"""Owner-initiated recovery. Never send to an address supplied in place of the stored owner."""
import base64
import hmac
import json
import logging
import re
import secrets
import time
from collections.abc import Callable
from email.headerregistry import Address
from email.message import EmailMessage
from typing import Literal
from urllib.parse import urlsplit

import httpx2
from googleapiclient.discovery import build

from ..config import Settings
from ..db.engine import get_session
from ..db.models import GmailAccountRow
from ..domain.exceptions import ConfigurationError, FreightAgentError, ValidationFailureError
from .company_accounts import CompanyRegistry, normal_email, password_hash
from .gmail_sync import RESET_SUBJECT, SEND_SCOPE, _connection_operation, _read_credentials

logger = logging.getLogger(__name__)

DeliveryMode = Literal["apps_script", "brevo", "service_gmail", "gmail", "disabled"]


def delivery_mode(settings: Settings) -> DeliveryMode:
    if settings.public_demo_mode:
        return "disabled"
    key = settings.brevo_api_key.get_secret_value().strip()
    sender = settings.password_reset_from_email.strip()
    token = settings.password_reset_gmail_refresh_token.get_secret_value().strip()
    url = settings.password_reset_script_url.get_secret_value().strip()
    secret = settings.password_reset_script_secret.get_secret_value().strip()
    if key or sender or token or url or secret:
        if not sender or sum(map(bool, [key, token, url or secret])) != 1:
            return "disabled"
        try:
            normal_email(sender)
        except ValueError:
            return "disabled"
        if url or secret:
            if (not re.fullmatch(r"https://script\.google\.com/macros/s/[a-zA-Z0-9_-]{20,256}/exec", url)
                    or not re.fullmatch(r"[a-f0-9]{64}", secret)):
                return "disabled"
            return "apps_script"
        if token:
            if not settings.project_credentials_path.is_file():
                return "disabled"
            return "service_gmail"
        return "brevo"
    return "gmail" if settings.company_gmail_enabled and settings.company_gmail_send_enabled else "disabled"


def _text(code: str) -> str:
    return (f"Your Freight AI Agent password reset code is {code}.\n\n"
            "This code expires in 10 minutes. Never share it. If you did not request a reset, "
            "ignore this email. Your password has not changed.")


def _send_brevo(settings: Settings, address: str, code: str) -> None:
    response = httpx2.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={"api-key": settings.brevo_api_key.get_secret_value().strip()},
        json={"sender": {"email": settings.password_reset_from_email.strip(), "name": "Freight AI"},
              "to": [{"email": address}], "subject": RESET_SUBJECT, "textContent": _text(code)},
        timeout=10, follow_redirects=False,
    )
    if response.status_code != 201:
        raise DeliveryRejected(response.status_code)
    receipt = response.json().get("messageId")
    if not isinstance(receipt, str) or not receipt.strip():
        raise InvalidDelivery("Missing mail receipt")


class InvalidDelivery(ValidationFailureError, ValueError):
    """Keep the ValueError contract for callers validating the connected mailbox."""


class DeliveryRejected(FreightAgentError):
    def __init__(self, status: int):
        self.status = status
        super().__init__("Recovery email rejected")


def _script_request(settings: Settings, address: str | None = None, code: str | None = None) -> None:
    """Send one signed request. Fetch the ContentService receipt without forwarding the body."""
    if delivery_mode(settings) != "apps_script":
        raise ConfigurationError("Recovery unavailable")
    payload = {"action": "check" if address is None else "reset",
               "sender": normal_email(settings.password_reset_from_email),
               "timestamp": int(time.time()), "nonce": secrets.token_hex(16)}
    if address is not None:
        recipient = normal_email(address)
        if not code or not re.fullmatch(r"[0-9]{8}", code) or re.search(r'[,;<>:"]', recipient):
            raise InvalidDelivery("Invalid recovery request")
        payload.update(to=recipient, code=code)
    raw = json.dumps(payload, separators=(",", ":"))
    secret = settings.password_reset_script_secret.get_secret_value().encode("ascii").strip()
    signature = hmac.digest(secret, raw.encode(), "sha256").hex()
    response = httpx2.post(settings.password_reset_script_url.get_secret_value().strip(),
                           json={"payload": raw, "signature": signature}, timeout=20, follow_redirects=False)
    if response.status_code in (302, 303):
        location = response.headers.get("location", "")
        target = urlsplit(location)
        if (target.scheme, target.netloc, target.path) != ("https", "script.googleusercontent.com", "/macros/echo"):
            raise InvalidDelivery("Invalid script redirect")
        response = httpx2.get(location, timeout=10, follow_redirects=False)
    if response.status_code != 200:
        raise DeliveryRejected(response.status_code)
    receipt = response.json().get("receipt")
    expected = hmac.digest(secret, ("accepted:" + signature).encode(), "sha256").hex()
    if not isinstance(receipt, str) or not hmac.compare_digest(receipt, expected):
        raise InvalidDelivery("Invalid script receipt")


def _gmail_message(sender: str, recipient: str, code: str) -> str:
    message = EmailMessage()
    message["From"] = Address(addr_spec=normal_email(sender))
    message["To"] = Address(addr_spec=normal_email(recipient))
    message["Subject"] = RESET_SUBJECT
    message["X-Freight-Account"] = "password-reset"
    message.set_content(_text(code))
    return base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")


def _send_service_gmail(settings: Settings, address: str, code: str) -> None:
    """Use a dedicated send-only Gmail grant, never a workspace mailbox."""
    sender = normal_email(settings.password_reset_from_email)
    raw = _gmail_message(sender, address, code)
    oauth = json.loads(settings.project_credentials_path.read_text(encoding="utf-8"))["web"]
    refresh = httpx2.post(
        "https://oauth2.googleapis.com/token",
        data={"grant_type": "refresh_token", "client_id": oauth["client_id"],
              "client_secret": oauth["client_secret"],
              "refresh_token": settings.password_reset_gmail_refresh_token.get_secret_value().strip()},
        timeout=10, follow_redirects=False,
    )
    if refresh.status_code != 200:
        raise DeliveryRejected(refresh.status_code)
    grant = refresh.json()
    token = grant.get("access_token")
    if not isinstance(token, str) or not token.strip() or SEND_SCOPE not in grant.get("scope", "").split():
        raise InvalidDelivery("Missing send grant")
    headers = {"Authorization": f"Bearer {token}"}
    identity = httpx2.get("https://openidconnect.googleapis.com/v1/userinfo",
                          headers=headers, timeout=10, follow_redirects=False)
    if identity.status_code != 200:
        raise DeliveryRejected(identity.status_code)
    profile = identity.json()
    if profile.get("email_verified") is not True or normal_email(profile.get("email", "")) != sender:
        raise InvalidDelivery("Mailbox mismatch")
    sent = httpx2.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                       headers=headers, json={"raw": raw}, timeout=10, follow_redirects=False)
    if sent.status_code != 200:
        raise DeliveryRejected(sent.status_code)
    receipt = sent.json().get("id")
    if not isinstance(receipt, str) or not receipt.strip():
        raise InvalidDelivery("Missing Gmail receipt")


@_connection_operation
def deliver(settings: Settings, address: str, code: str) -> None:
    if not settings.enable_gmail_send or not settings.company_scope or settings.public_demo_mode:
        raise ConfigurationError("Recovery unavailable")
    # A newly registered workspace may not have a database yet. Avoid
    # creating an empty SQLite file on an unauthenticated recovery request.
    credentials = _read_credentials(settings)
    with get_session(settings) as session:
        account = session.query(GmailAccountRow).filter_by(status="connected").first()
        if (not account or account.email.casefold() != address or
                SEND_SCOPE not in json.loads(account.scopes_json)):
            raise ConfigurationError("Recovery unavailable")
    users = build("gmail", "v1", credentials=credentials, cache_discovery=False).users()
    if users.getProfile(userId="me").execute()["emailAddress"].casefold() != address:
        raise InvalidDelivery("Mailbox mismatch")
    raw = _gmail_message(address, address, code)
    result = users.messages().send(userId="me", body={"raw": raw}).execute(num_retries=0)
    if not result.get("id"):
        raise InvalidDelivery("Missing Gmail receipt")


def request_code(registry: CompanyRegistry, email: str, workspace_settings: Callable[[dict], Settings],
                 *, sender: Settings, mode: DeliveryMode) -> bool:
    """Reserve a rate-limited attempt before delivery, then activate only the latest acknowledged code."""
    now = time.time()
    with registry.transaction(write=True) as db:
        owner = db.execute("""SELECT u.id,u.email,m.company_id,c.profile FROM user_accounts u
            JOIN company_memberships m ON m.user_id=u.id JOIN companies c ON c.id=m.company_id
            WHERE u.email=? AND m.role='owner'""", (email.strip().casefold(),)).fetchone()
        if not owner:
            return False
        old = db.execute("SELECT * FROM password_resets WHERE user_id=?", (owner["id"],)).fetchone()
        if old and now-old["requested"] < 60:
            return False
        window, count = (old["window_start"], old["requests"]) if old and now-old["window_start"] < 3600 else (now, 0)
        if count >= 5:
            return False
        code = f"{secrets.randbelow(100_000_000):08d}"
        salt = secrets.token_hex(16)
        verifier = password_hash(code, salt)
        db.execute("INSERT OR REPLACE INTO password_resets VALUES (?,?,?,?,?,?,?)",
                   (owner["id"], salt, "", now, 0, window, count+1))
    try:
        if mode == "gmail":
            settings = workspace_settings({"company_id": owner["company_id"], "profile": json.loads(owner["profile"])})
            deliver(settings, owner["email"], code)
        elif mode == "apps_script":
            _script_request(sender, owner["email"], code)
        elif mode == "service_gmail":
            _send_service_gmail(sender, owner["email"], code)
        elif mode == "brevo":
            _send_brevo(sender, owner["email"], code)
        else:
            raise ConfigurationError("Recovery unavailable")
    except Exception as exc:
        logger.warning("Password reset delivery failed provider=%s error=%s status=%s",
                       mode, type(exc).__name__,
                       exc.status if isinstance(exc, DeliveryRejected) else "-")
        return False
    # A stale or failed submission must never activate a code.
    with registry.transaction(write=True) as db:
        changed = db.execute("UPDATE password_resets SET verifier=? WHERE user_id=? AND salt=?",
                             (verifier, owner["id"], salt))
        return changed.rowcount == 1


def reset(registry: CompanyRegistry, email: str, code: str, password: str) -> bool:
    with registry.transaction(write=True) as db:
        row = db.execute("""SELECT r.*,m.id AS actor,m.company_id FROM password_resets r
            JOIN user_accounts u ON u.id=r.user_id JOIN company_memberships m ON m.user_id=u.id
            WHERE u.email=? AND m.role='owner'""", (email.strip().casefold(),)).fetchone()
        if not row or not row["verifier"] or row["attempts"] >= 5 or time.time()-row["requested"] >= 600:
            return False
        if not secrets.compare_digest(row["verifier"], password_hash(code, row["salt"])):
            db.execute("UPDATE password_resets SET attempts=attempts+1 WHERE user_id=?", (row["user_id"],))
            return False
        salt = secrets.token_hex(16)
        db.execute("UPDATE user_accounts SET salt=?,password=? WHERE id=?",
                   (salt, password_hash(password, salt), row["user_id"]))
        db.execute("DELETE FROM member_sessions WHERE member_id IN (SELECT id FROM company_memberships WHERE user_id=?)",
                   (row["user_id"],))
        db.execute("UPDATE password_resets SET verifier='' WHERE user_id=?", (row["user_id"],))
        registry._audit(db, row["company_id"], row["actor"], "password_reset", row["actor"])
        return True
