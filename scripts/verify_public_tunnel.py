"""Smoke-test the live tunnel, same-origin reviewer requests, and read-only policy."""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from freight_agent.config import Settings


def main() -> int:
    settings = Settings()
    if not settings.ngrok_domain or not settings.reviewer_username or not settings.reviewer_password:
        raise SystemExit("The local .env must define the tunnel domain and reviewer credentials.")
    origin = f"https://{settings.ngrok_domain}"
    with tempfile.TemporaryDirectory(prefix="freight-public-smoke-") as directory:
        cookie_file = Path(directory) / "cookies.txt"

        def request(method: str, path: str, payload: dict[str, object] | None = None,
                    *, save_cookie: bool = False) -> tuple[int, str]:
            command = [
                "curl", "--silent", "--show-error", "--max-time", "25",
                "-X", method, "-H", f"Origin: {origin}",
                "-H", "Accept: application/json",
            ]
            if payload is not None:
                command.extend(["-H", "Content-Type: application/json", "--data-binary", "@-"])
            if save_cookie:
                command.extend(["-c", str(cookie_file)])
            elif cookie_file.exists():
                command.extend(["-b", str(cookie_file)])
            command.extend(["--write-out", "\n%{http_code}", f"{origin}{path}"])
            body = json.dumps(payload).encode() if payload is not None else None
            result = subprocess.run(command, input=body, capture_output=True, check=False)
            if result.returncode:
                return 0, ""
            output = result.stdout.decode("utf-8", errors="replace")
            text, _, status = output.rpartition("\n")
            return int(status or 0), text

        health_status, _ = request("GET", "/health")
        login_status, _ = request("POST", "/api/login", {
            "username": settings.reviewer_username,
            "password": settings.reviewer_password,
        }, save_cookie=True)
        session_status, session_text = request("GET", "/api/session")
        session = json.loads(session_text) if session_status == 200 else {}
        shipments_status, shipments_text = request("GET", "/api/shipments")
        shipments = json.loads(shipments_text) if shipments_status == 200 else []
        comparison_status = 0
        if shipments:
            comparison_status, _ = request("POST", "/api/workspace/comparison", {
                "shipment_id": shipments[0]["id"],
                "question": "Compare synthetic demo quotations",
            })
        destructive_status, _ = request("DELETE", "/api/workspace/quotation-data")
        gmail_status, _ = request("GET", "/api/gmail/inbox")

    result = {
        "health_status": health_status,
        "reviewer_login_status": login_status,
        "session_status": session_status,
        "session_role": session.get("role"),
        "public_demo_mode": session.get("public_demo_mode"),
        "shipment_list_status": shipments_status,
        "comparison_post_status": comparison_status,
        "destructive_delete_status": destructive_status,
        "synthetic_mailbox_read_status": gmail_status,
        "domain": settings.ngrok_domain,
    }
    print(json.dumps(result, sort_keys=True))
    okay = (
        health_status == 200 and login_status == 200 and session_status == 200
        and session.get("role") == "reviewer" and session.get("public_demo_mode") is True
        and shipments_status == 200 and comparison_status == 200
        and destructive_status == 403 and gmail_status == 200
    )
    return 0 if okay else 1


if __name__ == "__main__":
    raise SystemExit(main())
