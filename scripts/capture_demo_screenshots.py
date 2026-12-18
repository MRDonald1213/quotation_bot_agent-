"""Capture reviewer screenshots from the isolated local demo server."""
from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

from freight_agent.config import Settings


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "artifacts" / "demo-screenshots"
BASE_URL = "http://127.0.0.1:8766"
PAGES = [
    ("01-overview.png", "/app"),
    ("02-quotations.png", "/app#/quotations"),
    ("03-drafts.png", "/app#/drafts"),
    ("04-comparison.png", "/app#/comparison"),
    ("05-suppliers.png", "/app#/suppliers"),
    ("06-archived.png", "/app#/archived"),
    ("07-notifications.png", "/app#/notifications"),
    ("08-settings.png", "/app#/settings"),
    ("09-connections.png", "/app#/supplier"),
    ("10-demo-mailbox.png", "/app#/inbox"),
]


def main() -> int:
    settings = Settings()
    if not settings.reviewer_username or not settings.reviewer_password:
        raise SystemExit("Set reviewer credentials in the local .env before capturing screenshots.")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, str]] = []
    page_errors: list[str] = []
    console_errors: list[str] = []
    forbidden_controls: list[str] = []
    identity_findings = {"email_addresses": 0, "absolute_local_paths": 0, "identity_terms": 0}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.on("pageerror", lambda error: page_errors.append(f"{error}\n{error.stack or ''}"))
        page.on("console", lambda message: console_errors.append(
            f"{message.text} @ {message.location}" if message.type == "error" else ""
        ) if message.type == "error" else None)
        page.goto(f"{BASE_URL}/login", wait_until="domcontentloaded")
        page.locator("input[name=username]").fill(settings.reviewer_username)
        page.locator("input[name=password]").fill(settings.reviewer_password)
        page.locator("#login-form button[type=submit]").click()
        page.wait_for_url(f"{BASE_URL}/app")
        page.wait_for_function("document.body.dataset.role === 'reviewer'")

        for filename, route in PAGES:
            page.goto(f"{BASE_URL}{route}", wait_until="domcontentloaded")
            page.wait_for_function("document.querySelector('#page-title')?.textContent.trim().length > 0")
            page.wait_for_timeout(800)
            title = page.locator("#page-title").inner_text().strip()
            visible_text = page.locator("body").inner_text()
            identity_findings["email_addresses"] += len(re.findall(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b", visible_text))
            identity_findings["absolute_local_paths"] += len(re.findall(r"(?:/Users/|/private/|/tmp/|/home/)[^\s<>]+", visible_text))
            identity_findings["identity_terms"] += len(re.findall(r"\b(?:university|BIT)\b", visible_text, re.IGNORECASE))
            forbidden_controls.extend(page.locator("#view button:visible, #view a.btn:visible").evaluate_all(
                "nodes => nodes.map(node => node.innerText.trim()).filter(text => /^\\s*(?:approve\\b|import\\b|reject\\b|send\\b|connect\\b|disconnect\\b|clear\\b|delete\\b|archive\\b|re-?analy[sz]e\\b|mark as sent\\b|save and approve\\b)/i.test(text))"
            ))
            if page.locator("#view [data-reply-quotation]:visible").count():
                forbidden_controls.append("reply linkage selector")
            page.screenshot(path=str(OUTPUT / filename), full_page=False)
            results.append({"file": filename, "title": title})


        browser.close()

    print(json.dumps({
        "viewport": "1920x1080",
        "role": "reviewer",
        "screenshots": results,
        "browser_page_errors": len(page_errors),
        "browser_console_errors": [
            re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email hidden]", error)
            .replace(str(ROOT), "[project path]")[:300]
            for error in console_errors
        ],
        "forbidden_visible_reviewer_controls": forbidden_controls,
        "visible_identity_findings": identity_findings,
        "sanitized_page_errors": [
            re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email hidden]", error)
            .replace(str(ROOT), "[project path]")[:240]
            for error in page_errors
        ],
    }))
    return 1 if page_errors or console_errors or forbidden_controls or any(identity_findings.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
