"""Configuration and encrypted token storage for company Gmail intake."""
from __future__ import annotations

import base64
import hmac
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from ..config import Settings
from ..domain.exceptions import ConfigurationError

CALLBACK_PATH = "/api/gmail/oauth/callback"


def _cipher(settings: Settings) -> Fernet:
    try:
        master = base64.urlsafe_b64decode(settings.company_gmail_token_key.get_secret_value())
        if len(master) != 32 or not settings.company_scope:
            raise ValueError
    except ValueError:
        raise ConfigurationError("Set a valid COMPANY_GMAIL_TOKEN_KEY before connecting company Gmail.") from None
    derived = hmac.digest(master, b"company-gmail/" + settings.company_scope.encode(), "sha256")
    return Fernet(base64.urlsafe_b64encode(derived))


def validate_configuration(settings: Settings) -> None:
    _cipher(settings)
    try:
        uri = urlsplit(settings.company_gmail_redirect_uri)
        valid_scheme = uri.scheme == "https" or (uri.scheme == "http" and uri.hostname in {"127.0.0.1", "localhost", "::1"})
        if not (valid_scheme and uri.hostname and not uri.username and not uri.password
                and uri.path == CALLBACK_PATH and not uri.query and not uri.fragment):
            raise ValueError
    except ValueError:
        raise ConfigurationError("Set COMPANY_GMAIL_REDIRECT_URI to the registered Gmail callback URL.") from None
    if not settings.google_oauth_credentials_path or not settings.project_credentials_path.is_file():
        raise ConfigurationError("Set GOOGLE_OAUTH_CREDENTIALS_PATH to the Google OAuth client credentials file.")


def encrypt_token(settings: Settings, payload: str) -> bytes:
    return _cipher(settings).encrypt(payload.encode())


def decrypt_token(settings: Settings, token_path: Path) -> str:
    try:
        return _cipher(settings).decrypt(token_path.read_bytes()).decode()
    except (InvalidToken, UnicodeError):
        raise ConfigurationError("The saved company Gmail credentials cannot be decrypted. Reconnect the mailbox.") from None
