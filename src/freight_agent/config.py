from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Configuration via environment or .env (spec §8)."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    demo_login_enabled: bool = Field(default=False, validation_alias="DEMO_LOGIN_ENABLED")
    legacy_auth_required: bool = Field(default=True, exclude=True)
    company_pilot_enabled: bool = Field(default=False, validation_alias="COMPANY_PILOT_ENABLED")
    company_pilot_dir: Path = Field(default=Path("./data/companies"), validation_alias="COMPANY_PILOT_DIR")
    company_scope: str | None = Field(default=None, exclude=True)
    public_demo_mode: bool = Field(default=False, validation_alias="PUBLIC_DEMO_MODE")
    gmail_background_enabled: bool = Field(default=True, validation_alias="GMAIL_BACKGROUND_ENABLED")
    app_timezone: str = Field(default="UTC", validation_alias="APP_TIMEZONE")

    @field_validator("app_timezone")
    @classmethod
    def validate_app_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("APP_TIMEZONE must be an IANA time zone") from None
        return value

    admin_username: str = Field(default="", validation_alias="ADMIN_USERNAME")
    admin_password: str = Field(default="", validation_alias="ADMIN_PASSWORD")
    reviewer_username: str = Field(default="", validation_alias="REVIEWER_USERNAME")
    reviewer_password: str = Field(default="", validation_alias="REVIEWER_PASSWORD")
    company_gmail_send_enabled: bool = Field(default=False, validation_alias="COMPANY_GMAIL_SEND_ENABLED")
    enable_gmail_send: bool = Field(default=False, validation_alias="ENABLE_GMAIL_SEND")
    ngrok_authtoken: str = Field(default="", validation_alias="NGROK_AUTHTOKEN")
    ngrok_domain: str = Field(default="", validation_alias="NGROK_DOMAIN")

    llm_model: str = Field(
        default="",
        validation_alias="LLM_MODEL",
        description="OpenAI-compatible model identifier used when a model API key is present.",
    )
    openai_model: str = Field(default="", validation_alias="OPENAI_MODEL")
    llm_base_url: str = Field(
        default="",
        validation_alias="LLM_BASE_URL",
        description="OpenAI-compatible API base URL, used when a model API key is present.",
    )
    openai_base_url: str = Field(default="", validation_alias="OPENAI_BASE_URL")
    llm_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="LLM_API_KEY",
        description="Server-side API key for an OpenAI-compatible provider. Never returned by the API.",
    )
    openai_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENAI_API_KEY")

    ollama_base_url: str = Field(
        default="http://localhost:11434/v1",
        validation_alias="OLLAMA_BASE_URL",
        description="Local Ollama OpenAI-compatible endpoint.",
    )
    ollama_model: str = Field(
        default="", validation_alias="OLLAMA_MODEL",
        description="Required; user-selected model from `ollama list`. Never hard-coded.",
    )
    classification_confidence_threshold: float = Field(
        default=0.75, ge=0.0, le=1.0,
        validation_alias="CLASSIFICATION_CONFIDENCE_THRESHOLD",
    )
    wait_window_minutes: int = Field(default=30, validation_alias="WAIT_WINDOW_MINUTES")
    max_file_size_mb: int = Field(default=10, gt=0, validation_alias="MAX_FILE_SIZE_MB")
    max_text_chars: int = Field(default=40000, gt=0, validation_alias="MAX_TEXT_CHARS")
    llm_timeout_seconds: float = Field(default=120.0, gt=0, validation_alias="LLM_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=2, ge=0, le=5, validation_alias="LLM_MAX_RETRIES")
    workspace_dir: Path = Field(default=Path("./data/workspace"), validation_alias="WORKSPACE_DIR")
    database_url: str = Field(default="sqlite:///./data/freight.db", validation_alias="DATABASE_URL")
    supplier_master_csv_path: Path = Field(
        default=Path("mock_data/Supplier_Master_Database.csv"),
        validation_alias="SUPPLIER_MASTER_CSV_PATH",
    )
    fx_rates_json: str = Field(
        default="{}", validation_alias="FX_RATES_JSON",
        description='Explicit FX rates for comparison only, e.g. '
                    '{"USD->EUR": {"rate": 0.92, "as_of": "2026-10-28"}}. '
                    "Without an entry, foreign-currency quotes are never summed or ranked.",
    )
    google_oauth_credentials_path: str = Field(
        default="", validation_alias="GOOGLE_OAUTH_CREDENTIALS_PATH",
        description="Protected local path to an OAuth 2.0 client-secrets JSON file.",
    )
    google_oauth_token_path: str = Field(
        default="data/google-oauth-token.json", validation_alias="GOOGLE_OAUTH_TOKEN_PATH",
        description="Protected local path for Gmail refresh-token metadata. Never browser-visible.",
    )
    password_reset_script_url: SecretStr = Field(
        default=SecretStr(""), validation_alias="PASSWORD_RESET_SCRIPT_URL", exclude=True, repr=False
    )
    password_reset_script_secret: SecretStr = Field(
        default=SecretStr(""), validation_alias="PASSWORD_RESET_SCRIPT_SECRET", exclude=True, repr=False
    )
    password_reset_gmail_refresh_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="PASSWORD_RESET_GMAIL_REFRESH_TOKEN", exclude=True, repr=False
    )
    brevo_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="BREVO_API_KEY", exclude=True)
    password_reset_from_email: str = Field(default="", validation_alias="PASSWORD_RESET_FROM_EMAIL", exclude=True)
    company_gmail_enabled: bool = Field(default=False, validation_alias="COMPANY_GMAIL_ENABLED")
    company_gmail_background_enabled: bool = Field(default=False, validation_alias="COMPANY_GMAIL_BACKGROUND_ENABLED")
    company_gmail_redirect_uri: str = Field(default="", validation_alias="COMPANY_GMAIL_REDIRECT_URI")
    company_gmail_token_key: SecretStr = Field(default=SecretStr(""), validation_alias="COMPANY_GMAIL_TOKEN_KEY")

    gmail_sync_interval_seconds: int = Field(
        default=30, ge=5, validation_alias="GMAIL_SYNC_INTERVAL_SECONDS",
        description="Automatic Gmail polling interval in seconds.",
    )
    gmail_backfill_days: int = Field(
        default=30, ge=1, validation_alias="GMAIL_BACKFILL_DAYS",
        description="Initial Gmail historical backfill window in days.",
    )

    @property
    def active_llm_provider(self) -> Literal["ollama", "openai_compatible"]:
        """Use remote mode only when an OpenAI-compatible API key is configured."""
        return "openai_compatible" if self.active_llm_api_key else "ollama"

    @property
    def active_llm_api_key(self) -> str:
        return (self.llm_api_key.get_secret_value().strip()
                or self.openai_api_key.get_secret_value().strip())

    @property
    def active_llm_model(self) -> str:
        """Select remote model settings only when a remote model API key is present."""
        if self.active_llm_provider == "openai_compatible":
            return self.llm_model.strip() or self.openai_model.strip()
        return self.ollama_model.strip()

    @property
    def active_llm_base_url(self) -> str:
        """Select remote endpoint settings only when a remote model API key is present."""
        if self.active_llm_provider == "openai_compatible":
            return (self.llm_base_url.strip() or self.openai_base_url.strip()).rstrip("/")
        return self.ollama_base_url.strip().rstrip("/")

    @property
    def project_credentials_path(self) -> Path:
        if not self.google_oauth_credentials_path:
            return Path("").resolve()
        path = Path(self.google_oauth_credentials_path).expanduser()
        return (path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve())

    @property
    def project_oauth_token_path(self) -> Path:
        path = Path(self.google_oauth_token_path).expanduser()
        return (path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve())

    @property
    def ollama_root_url(self) -> str:
        """Base URL without the /v1 OpenAI-compatible suffix, for /api/tags health checks."""
        url = self.ollama_base_url.rstrip("/")
        return url[: -len("/v1")] if url.endswith("/v1") else url

    @property
    def database_path(self) -> Path:
        """Absolute path to the SQLite database file."""
        if self.database_url.startswith("sqlite:///"):
            raw = self.database_url[len("sqlite:///"):]
            return Path(raw).resolve()
        return Path(self.database_url).resolve()

    @property
    def project_supplier_master_csv_path(self) -> Path:
        path = self.supplier_master_csv_path.expanduser()
        return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def is_local_endpoint(base_url: str) -> bool:
    """Return whether a model endpoint host is a local network alias used by Ollama."""
    from urllib.parse import urlparse

    host = (urlparse(base_url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1", "host.docker.internal", "ollama"}


def validate_llm_settings(settings: Settings) -> None:
    """Validate only the selected provider's settings; never include secrets in errors."""
    model = settings.active_llm_model
    base_url = settings.active_llm_base_url
    if not model:
        if settings.active_llm_provider == "ollama":
            raise ValueError("No model API key is configured; set OLLAMA_MODEL for local Ollama mode.")
        raise ValueError("A model API key is configured; set LLM_MODEL or OPENAI_MODEL for remote mode.")

    if not base_url:
        if settings.active_llm_provider == "ollama":
            raise ValueError("Set OLLAMA_BASE_URL for local Ollama mode.")
        raise ValueError("A model API key is configured; set LLM_BASE_URL or OPENAI_BASE_URL for remote mode.")

    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("The configured model endpoint must be an absolute HTTP(S) URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Do not put credentials, query parameters, or fragments in the model endpoint URL.")

    if settings.active_llm_provider == "ollama" and not is_local_endpoint(base_url):
        raise ValueError("OLLAMA_BASE_URL must be local. Set a model API key and remote endpoint settings to use a remote provider.")
    if settings.active_llm_provider == "openai_compatible" and not is_local_endpoint(base_url) and parsed.scheme != "https":
        raise ValueError("Remote OpenAI-compatible endpoints must use HTTPS to protect document contents and credentials.")
