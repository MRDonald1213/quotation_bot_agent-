"""Exercise workspace recovery through the public API without sending mail."""
import base64
import json
import re
from email import message_from_bytes
from unittest.mock import MagicMock
import httpx2

import pytest
from fastapi.testclient import TestClient

from freight_agent.api.app import create_app
from freight_agent.config import Settings
from freight_agent.services import password_reset

EMAIL = "owner@example.test"
REQUEST = "/api/company/password/request"
RESET = "/api/company/password/reset"
ORIGIN = "https://pilot.test"


@pytest.fixture(autouse=True)
def isolated_provider_settings(monkeypatch):
    # Disabling dotenv alone still loads real provider variables from the process.
    for key in ("BREVO_API_KEY", "PASSWORD_RESET_FROM_EMAIL", "PASSWORD_RESET_SCRIPT_URL",
                "PASSWORD_RESET_SCRIPT_SECRET", "PASSWORD_RESET_GMAIL_REFRESH_TOKEN",
                "PUBLIC_DEMO_MODE", "COMPANY_GMAIL_BACKGROUND_ENABLED"):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def pilot(tmp_path, request):
    settings = Settings(_env_file=None, COMPANY_PILOT_ENABLED=True,
                        COMPANY_GMAIL_ENABLED=False, COMPANY_GMAIL_SEND_ENABLED=False,
                        COMPANY_PILOT_DIR=tmp_path / "companies",
                        BREVO_API_KEY="fake-secret", PASSWORD_RESET_FROM_EMAIL="sender@example.test",
                        COMPANY_GMAIL_BACKGROUND_ENABLED=False, GMAIL_BACKGROUND_ENABLED=False,
                        DATABASE_URL=f"sqlite:///{tmp_path}/bootstrap.db")
    if getattr(request, "param", "") == "gmail":
        settings = Settings(_env_file=None, COMPANY_PILOT_ENABLED=True, COMPANY_GMAIL_ENABLED=True,
                            COMPANY_GMAIL_SEND_ENABLED=True, COMPANY_PILOT_DIR=tmp_path / "companies",
                            GMAIL_BACKGROUND_ENABLED=False, BREVO_API_KEY="", PASSWORD_RESET_FROM_EMAIL="",
                            DATABASE_URL=f"sqlite:///{tmp_path}/bootstrap.db")
    app = create_app(settings)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        assert client.post("/api/company/register", json={
            "name": "North Cargo", "administrator": "Test Owner", "email": EMAIL, "country": "Azerbaijan",
            "timezone": "Asia/Baku", "language": "en", "currency": "AZN",
            "business_type": "procurement", "password": "Old pilot password",
        }).status_code == 201
        client.cookies.clear()
        yield client


@pytest.mark.parametrize("pilot", ["gmail"], indirect=True)
def test_regular_recovery_with_connected_gmail(pilot, monkeypatch):
    from freight_agent.db.engine import get_session
    from freight_agent.db.models import GmailAccountRow
    from freight_agent.db.migrations import init_schema
    registry = pilot.app.state.company_registry
    with registry.transaction() as db:
        company = db.execute("SELECT id FROM companies").fetchone()[0]
    folder = registry.root / company
    folder.mkdir(exist_ok=True)
    settings = pilot.app.state.settings.model_copy(update={
        "database_url": f"sqlite:///{folder / 'workspace.db'}", "company_scope": company,
    })
    with get_session(settings) as session:
        init_schema(session)
        session.add(GmailAccountRow(id="a", email=EMAIL, scopes_json=json.dumps([password_reset.SEND_SCOPE]),
                                    status="connected", created_at="2026-12-18", updated_at="2026-12-18"))
        session.commit()
    monkeypatch.setattr(password_reset, "build", MagicMock())
    send = password_reset.build.return_value.users().messages().send
    send.return_value.execute.return_value = {"id": "accepted"}
    users = password_reset.build.return_value.users.return_value
    users.getProfile.return_value.execute.return_value = {"emailAddress": EMAIL}
    monkeypatch.setattr(password_reset, "_read_credentials", lambda settings: object())
    for address in ["unknown@example.test", EMAIL.upper(), EMAIL]:
        response = pilot.post(REQUEST, json={"email": address})
        assert response.status_code == 202 and response.json() == {"ok": True}
    send.assert_called_once()
    raw = send.call_args.kwargs["body"]["raw"]
    message = message_from_bytes(base64.urlsafe_b64decode(raw))
    assert message["From"] == message["To"] == EMAIL
    otp = re.search(r"\b\d{8}\b", message.get_payload()).group()
    assert pilot.post(RESET, json=dict(email=EMAIL, code=otp, password="My replacement password")).status_code == 200


def test_first_reset_without_connected_mailbox(pilot, monkeypatch):
    send = MagicMock(return_value=httpx2.Response(201, json={"messageId": "accepted"}))
    monkeypatch.setattr(httpx2, "post", send)
    for address in ["unregistered@example.test", EMAIL.upper(), EMAIL]:
        response = pilot.post(REQUEST, json={"email": address})
        assert response.status_code == 202 and response.json() == {"ok": True}
    send.assert_called_once()
    assert send.call_args.args == ("https://api.brevo.com/v3/smtp/email",)
    args = send.call_args.kwargs
    assert args["headers"]["api-key"] == "fake-secret"
    assert args["json"]["sender"]["email"] == "sender@example.test"
    assert args["json"]["to"] == [{"email": EMAIL}]
    otp = re.search(r"\b\d{8}\b", args["json"]["textContent"]).group()
    assert otp not in response.text
    assert not list(pilot.app.state.company_registry.root.glob("*/workspace.db"))
    body = dict(email=EMAIL, code=otp, password="My new secret password")
    assert pilot.post(RESET, json=body).status_code == 200
    assert pilot.post(RESET, json=body).status_code == 400
    assert pilot.post("/api/company/login", json={"email": EMAIL, "password": body["password"]}).status_code == 200


@pytest.mark.parametrize("status", [201, 401, 429, 503, None])
def test_failure_never_activates_code_or_logs_secrets(pilot, monkeypatch, status, caplog):
    send = MagicMock()
    if status:
        send.return_value = httpx2.Response(status, json={"error": "fake-secret"})
    else:
        send.side_effect = TimeoutError("fake-secret")
    monkeypatch.setattr(httpx2, "post", send)
    gmail = MagicMock()
    monkeypatch.setattr(password_reset, "build", gmail)
    assert pilot.post(REQUEST, json={"email": EMAIL}).status_code == 202
    send.assert_called_once()
    gmail.assert_not_called()
    with pilot.app.state.company_registry.transaction() as db:
        assert not db.execute("SELECT verifier FROM password_resets").fetchone()[0]
    assert EMAIL not in caplog.text and "fake-secret" not in caplog.text
    assert "Password reset delivery failed" in caplog.text


@pytest.mark.parametrize("key,sender", [("fake-secret", ""), ("", "sender@example.test"), ("test", "bad")])
def test_partial_configuration_fails_closed(monkeypatch, key, sender):
    monkeypatch.setenv("BREVO_API_KEY", key)
    monkeypatch.setenv("PASSWORD_RESET_FROM_EMAIL", sender)
    config = Settings(_env_file=None, COMPANY_GMAIL_ENABLED=True, COMPANY_GMAIL_SEND_ENABLED=True)
    assert password_reset.delivery_mode(config) == "disabled"
    assert "brevo_api_key" not in config.model_dump()


def test_service_config_from_environment(monkeypatch):
    monkeypatch.setenv("BREVO_API_KEY", "test-only-secret")
    monkeypatch.setenv("PASSWORD_RESET_FROM_EMAIL", "sender@example.test")
    config = Settings(_env_file=None)
    assert password_reset.delivery_mode(config) == "brevo"
    assert "test-only-secret" not in repr(config)
    assert password_reset.delivery_mode(config.model_copy(update={"public_demo_mode": True})) == "disabled"


@pytest.fixture
def reset_mailbox(pilot, tmp_path, monkeypatch):
    config = tmp_path / "google.json"
    config.write_text(json.dumps({"web": {"client_id": "client-id", "client_secret": "client-secret"}}))
    settings = pilot.app.state.settings
    from pydantic import SecretStr
    monkeypatch.setattr(settings, "google_oauth_credentials_path", str(config))
    monkeypatch.setattr(settings, "password_reset_gmail_refresh_token", SecretStr("fake-refresh"))
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr(""))
    refresh = httpx2.Response(200, json={"access_token": "fake-access", "scope": password_reset.SEND_SCOPE})
    identity = httpx2.Response(200, json={"email": "sender@example.test", "email_verified": True})
    send = httpx2.Response(200, json={"id": "gmail-accepted"})
    post = MagicMock(side_effect=[refresh, send])
    get = MagicMock(return_value=identity)
    monkeypatch.setattr(httpx2, "post", post)
    monkeypatch.setattr(httpx2, "get", get)
    monkeypatch.setattr(password_reset, "deliver", MagicMock())
    return post, get


def test_separate_gmail_without_workspace_connection(pilot, reset_mailbox):
    post, get = reset_mailbox
    settings = pilot.app.state.settings
    assert password_reset.delivery_mode(settings) == "service_gmail"
    assert "fake-refresh" not in repr(settings) + settings.model_dump_json()
    assert pilot.post(REQUEST, json={"email": "unknown@example.test"}).status_code == 202
    post.assert_not_called()
    for _ in range(2):
        assert pilot.post(REQUEST, json={"email": EMAIL}).status_code == 202
    refresh, send = post.call_args_list
    assert refresh.args == ("https://oauth2.googleapis.com/token",)
    assert refresh.kwargs["data"]["refresh_token"] == "fake-refresh"
    assert get.call_args.args == ("https://openidconnect.googleapis.com/v1/userinfo",)
    assert send.args == ("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",)
    assert send.kwargs["headers"] == {"Authorization": "Bearer fake-access"}
    message = message_from_bytes(base64.urlsafe_b64decode(send.kwargs["json"]["raw"]))
    assert message["From"] == "sender@example.test" and message["To"] == EMAIL
    otp = re.search(r"\b\d{8}\b", message.get_payload()).group()
    body = dict(email=EMAIL, code=otp, password="A new test password")
    assert pilot.post(RESET, json=body).status_code == 200
    assert pilot.post(RESET, json=body).status_code == 400
    password_reset.deliver.assert_not_called()


@pytest.mark.parametrize("failure", ["revoked", "scope", "identity", "unverified", "quota", "receipt", "timeout"])
def test_separate_gmail_failure(pilot, reset_mailbox, failure, caplog):
    post, get = reset_mailbox
    grant = {"access_token": "fake-access", "scope": password_reset.SEND_SCOPE}
    if failure == "scope":
        grant["scope"] = "email"
    if failure in {"identity", "unverified"}:
        get.return_value = httpx2.Response(200, json={
            "email": EMAIL if failure == "identity" else "sender@example.test", "email_verified": failure == "identity"})
    post.side_effect = [
        httpx2.Response(400 if failure == "revoked" else 200, json=grant),
        TimeoutError("fake-refresh") if failure == "timeout" else httpx2.Response(
            429 if failure == "quota" else 200, json={"id": "" if failure == "receipt" else "accepted"}),
    ]
    assert pilot.post(REQUEST, json={"email": EMAIL}).status_code == 202
    assert post.call_count == (2 if failure in {"quota", "receipt", "timeout"} else 1)
    password_reset.deliver.assert_not_called()
    with pilot.app.state.company_registry.transaction() as db:
        assert not db.execute("SELECT verifier FROM password_resets").fetchone()[0]
    assert "provider=service_gmail" in caplog.text
    assert all(t not in caplog.text for t in ("fake-access", "fake-refresh", EMAIL, "client-secret"))


def test_dedicated_gmail_requires_one_provider_and_oauth_client(tmp_path):
    cfg = Settings(_env_file=None, PASSWORD_RESET_GMAIL_REFRESH_TOKEN="fake-refresh",
                   PASSWORD_RESET_FROM_EMAIL="sender@example.test", GOOGLE_OAUTH_CREDENTIALS_PATH=str(tmp_path / "missing"),
                   COMPANY_GMAIL_ENABLED=True, COMPANY_GMAIL_SEND_ENABLED=True, BREVO_API_KEY="")
    assert password_reset.delivery_mode(cfg) == "disabled"
    cfg.google_oauth_credentials_path = __file__
    assert password_reset.delivery_mode(cfg) == "service_gmail"
    from pydantic import SecretStr
    for change in ({"password_reset_from_email": ""}, {"brevo_api_key": SecretStr("two")}, {"public_demo_mode": True}):
        assert password_reset.delivery_mode(cfg.model_copy(update=change)) == "disabled"


SCRIPT_URL = "https://script.google.com/macros/s/" + "a" * 44 + "/exec"
SCRIPT_KEY = "5a" * 32


@pytest.fixture
def script_sender(pilot, monkeypatch):
    from pydantic import SecretStr
    settings = pilot.app.state.settings
    for field, value in (("brevo_api_key", ""), ("password_reset_script_url", SCRIPT_URL),
                         ("password_reset_script_secret", SCRIPT_KEY)):
        monkeypatch.setattr(settings, field, SecretStr(value))
    monkeypatch.setattr(password_reset, "deliver", MagicMock())
    monkeypatch.setattr(password_reset, "_send_service_gmail", MagicMock())
    return settings


def test_script_roundtrip(pilot, script_sender, monkeypatch):
    import hmac
    assert password_reset.delivery_mode(script_sender) == "apps_script"
    assert SCRIPT_KEY not in repr(script_sender) + script_sender.model_dump_json()
    link = "https://script.googleusercontent.com/macros/echo?user_content_key=test"
    post = MagicMock(return_value=httpx2.Response(302, headers={"Location": link}))
    monkeypatch.setattr(httpx2, "post", post)

    def redirect(url, **kwargs):
        assert url == link and kwargs == {"timeout": 10, "follow_redirects": False}
        signed = post.call_args.kwargs["json"]
        expected = hmac.digest(SCRIPT_KEY.encode(), signed["payload"].encode(), "sha256").hex()
        assert signed["signature"] == expected
        receipt = hmac.digest(SCRIPT_KEY.encode(), ("accepted:" + expected).encode(), "sha256").hex()
        return httpx2.Response(200, json={"receipt": receipt})

    monkeypatch.setattr(httpx2, "get", redirect)
    for address in ["unknown@example.test", EMAIL.upper(), EMAIL]:
        assert pilot.post(REQUEST, json={"email": address}).status_code == 202
    post.assert_called_once()
    assert post.call_args.args == (SCRIPT_URL,)
    assert not post.call_args.kwargs["follow_redirects"]
    payload = json.loads(post.call_args.kwargs["json"]["payload"])
    assert payload["action"] == "reset" and payload["to"] == EMAIL
    assert payload["sender"] == "sender@example.test"
    assert re.fullmatch(r"[0-9a-f]{32}", payload["nonce"])
    body = dict(email=EMAIL, code=payload["code"], password="One time reset secret")
    assert pilot.post(RESET, json=body).status_code == 200
    assert pilot.post(RESET, json=body).status_code == 400


@pytest.mark.parametrize("response", [
    httpx2.Response(200, json={"receipt": "wrong"}),
    httpx2.Response(200, text="Login required"),
    httpx2.Response(200, json={"ok": False}),
    httpx2.Response(302, headers={"Location": "https://script.googleusercontent.com.invalid/macros/echo"}),
    httpx2.Response(307, headers={"Location": "https://script.googleusercontent.com/macros/echo"}),
    httpx2.Response(429), TimeoutError("secret"),
])
def test_script_rejection(pilot, script_sender, response, monkeypatch, caplog):
    post = MagicMock(side_effect=[response])
    monkeypatch.setattr(httpx2, "post", post)
    monkeypatch.setattr(httpx2, "get", MagicMock())
    assert pilot.post(REQUEST, json={"email": EMAIL}).status_code == 202
    post.assert_called_once()
    httpx2.get.assert_not_called()
    password_reset.deliver.assert_not_called()
    password_reset._send_service_gmail.assert_not_called()
    with pilot.app.state.company_registry.transaction() as db:
        assert not db.execute("SELECT verifier FROM password_resets").fetchone()[0]
    assert "provider=apps_script" in caplog.text
    assert all(t not in caplog.text for t in (EMAIL, SCRIPT_KEY, SCRIPT_URL))


def test_script_config_and_recipient_guard(script_sender, monkeypatch):
    from pydantic import SecretStr
    for key, value in [("password_reset_script_secret", "short"), ("password_reset_script_url", ""),
                       ("password_reset_script_url", SCRIPT_URL + "?x=1"), ("brevo_api_key", "other"),
                       ("password_reset_gmail_refresh_token", "other")]:
        assert password_reset.delivery_mode(script_sender.model_copy(update={key: SecretStr(value)})) == "disabled"
    monkeypatch.setattr(httpx2, "post", MagicMock())
    with pytest.raises(ValueError):
        password_reset._script_request(script_sender, "a,b@example.test", "01234567")
    httpx2.post.assert_not_called()
