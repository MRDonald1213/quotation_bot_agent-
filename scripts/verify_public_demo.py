"""Check public demo access controls and identity/path leakage without printing data."""
from __future__ import annotations

import http.cookiejar
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from freight_agent.config import Settings


ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8766"
API_PATHS = [
    "/api/session", "/api/status", "/api/dashboard", "/api/notifications",
    "/api/workspace/quotes?include_intake=true", "/api/destination-proposals",
    "/api/supplier-intelligence", "/api/supplier-databases", "/api/review",
    "/api/documents", "/api/shipments", "/api/drafts", "/api/supplier-email-drafts",
    "/api/supplier-agent/history", "/api/supplier-master", "/api/comparison/supplier-master",
    "/api/quotation-register", "/api/jobs",
]
EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
LOCAL_PATH = re.compile(r"(?:/Users/|/private/|/tmp/|/home/)[^\s\"'<>]+")
IDENTITY_TERMS = re.compile(r"\b(?:university|BIT)\b", re.IGNORECASE)


def fetch(opener: urllib.request.OpenerDirector, path: str, *, body: bytes | None = None) -> tuple[int, str]:
    request = urllib.request.Request(
        BASE_URL + path,
        data=body,
        headers={"Content-Type": "application/json"} if body is not None else {},
        method="POST" if body is not None else "GET",
    )
    try:
        with opener.open(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", errors="replace")


def main() -> int:
    settings = Settings()
    if not settings.reviewer_username or not settings.reviewer_password:
        raise SystemExit("Reviewer credentials are not configured in the local .env.")
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    status, _ = fetch(opener, "/api/login", body=json.dumps({
        "username": settings.reviewer_username,
        "password": settings.reviewer_password,
    }).encode())
    if status != 200:
        raise SystemExit("Reviewer login failed; no protected routes were scanned.")

    status, session_text = fetch(opener, "/api/session")
    session = json.loads(session_text) if status == 200 else {}
    api_statuses: dict[str, int] = {}
    response_texts: list[str] = []
    for path in API_PATHS:
        code, text = fetch(opener, path)
        api_statuses[path.split("?", 1)[0]] = code
        response_texts.append(text)
    gmail_statuses = {"/api/gmail/status": fetch(opener, "/api/gmail/status")[0]}
    mailbox_status, mailbox_text = fetch(opener, "/api/gmail/inbox")
    gmail_statuses["/api/gmail/inbox"] = mailbox_status
    mailbox = json.loads(mailbox_text) if mailbox_status == 200 else []
    response_texts.extend([fetch(opener, "/api/gmail/status")[1], mailbox_text])
    admin_status, _ = fetch(opener, "/api/login", body=b'{"username":"admin","password":"1234"}')

    forbidden_assets: dict[str, int] = {}
    for path in ("/survey/responses.csv", "/deck.html", "/PLAN.md"):
        code, body = fetch(opener, path)
        forbidden_assets[path] = code
        response_texts.append(body)

    static_texts = [path.read_text(encoding="utf-8", errors="replace")
                    for path in (ROOT / "src" / "freight_agent" / "web" / "static").rglob("*")
                    if path.is_file() and path.suffix.lower() in {".html", ".js", ".css", ".json", ".svg"}]
    all_text = "\n".join([*response_texts, *static_texts])
    findings = {
        "email_addresses": len(EMAIL.findall(all_text)),
        "absolute_local_paths": len(LOCAL_PATH.findall(all_text)),
        "identity_terms": len(IDENTITY_TERMS.findall(all_text)),
    }
    route_failures = {path: code for path, code in api_statuses.items() if code != 200}
    hidden_asset_failures = {path: code for path, code in forbidden_assets.items() if code != 404}
    result = {
        "reviewer_role": session.get("role"),
        "public_demo_mode": session.get("public_demo_mode"),
        "api_route_statuses": api_statuses,
        "gmail_route_statuses": gmail_statuses,
        "synthetic_mailbox_messages": len(mailbox),
        "synthetic_reply_needs_linking": any(
            item.get("processing_status") == "reply_needs_linking" for item in mailbox
        ),
        "legacy_admin_login_status": admin_status,
        "excluded_assets_status": forbidden_assets,
        "static_assets_scanned": len(static_texts),
        "leak_findings": findings,
        "route_failures": route_failures,
        "excluded_asset_failures": hidden_asset_failures,
    }
    print(json.dumps(result, sort_keys=True))
    okay = (
        session.get("role") == "reviewer"
        and session.get("public_demo_mode") is True
        and not route_failures
        and gmail_statuses["/api/gmail/status"] == 403
        and gmail_statuses["/api/gmail/inbox"] == 200
        and len(mailbox) >= 2
        and any(item.get("processing_status") == "reply_needs_linking" for item in mailbox)
        and all(str(item.get("subject", "")).startswith("[DEMO]")
                and item.get("sender") == "Synthetic demo supplier" for item in mailbox)
        and admin_status == 401
        and not hidden_asset_failures
        and not any(findings.values())
    )
    return 0 if okay else 1


if __name__ == "__main__":
    raise SystemExit(main())
