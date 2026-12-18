import secrets
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from datetime import date, timedelta
from time import monotonic, sleep

import httpx

PASSWORD = secrets.token_urlsafe(24)
PORT = 8773
BASE = f"http://127.0.0.1:{PORT}"
SERVER = r"""
import sys
from pathlib import Path
import uvicorn
from pydantic_ai import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from freight_agent.api.app import create_app
from freight_agent.config import Settings
from freight_agent.agents import model

def respond(messages, _info):
    if "DESTINATION_SCHEMA" in str(messages):
        text = '{"fields":[],"issues":[]}'
    else:
        text = '{"is_freight_quote":true,"reason":"Fictional test","confidence":0.99,"needs_human_review":false,"document_type":"carrier_quote"}'
    return ModelResponse(parts=[TextPart(text)])

root = Path(sys.argv[1])
s = Settings(_env_file=None, database_url=f"sqlite:///{root/'legacy.db'}", company_pilot_dir=root/"companies",
             workspace_dir=root/"legacy-files", company_pilot_enabled=True, company_gmail_enabled=False,
             gmail_background_enabled=False, enable_gmail_send=False, demo_login_enabled=False)
assert not s.company_gmail_enabled
model.build_ollama_model = lambda _settings: FunctionModel(respond)
uvicorn.run(create_app(s), host="127.0.0.1", port=int(sys.argv[2]), log_level="error")
"""

def start(root):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("GOOGLE_", "GMAIL_", "COMPANY_", "OPENAI_", "LLM_", "OLLAMA_", "ADMIN_", "REVIEWER_"))}
    log = (root / "server.log").open("ab")
    try:
        process = subprocess.Popen([sys.executable, "-c", SERVER, str(root), str(PORT)], env=env, stdout=log, stderr=log)
    finally:
        log.close()
    deadline = monotonic() + 15
    while process.poll() is None and monotonic() < deadline:
        try:
            if httpx.get(BASE + "/health", timeout=.4).status_code == 200:
                return process
        except httpx.RequestError:
            pass
        sleep(.1)
    stop(process)
    raise RuntimeError("Synthetic audit server did not start")

def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

def checked(response, code=200):
    assert response.status == code, (response.status, response.url.split("?")[0])
    return response.json()

def register(page, name, email):
    page.goto(BASE + "/company")
    page.get_by_role("link", name="Create workspace").click()
    for field, value in {"Company name":name, "Administrator name":"Synthetic Owner", "Work email":email,
                         "New password":PASSWORD}.items():
        page.get_by_label(field, exact=True).fill(value)
    page.get_by_role("button",name="Continue",exact=True).click()
    page.get_by_role("heading",name="AI setup",exact=True).wait_for()
    scope = checked(page.request.get(BASE + "/api/company/status"))["identity"]["company_id"]
    assert scope
    return scope

def seed(page, label):
    name = label + " Freight Supplier"
    suppliers = f"supplier_id,name,email,status\n{label},{name},rates@{label.lower()}.example.test,approved\n"
    node = page.locator("#import-suppliers")
    node.locator("input[type=file]").set_input_files({"name":"suppliers.csv", "mimeType":"text/csv", "buffer":suppliers.encode()})
    node.get_by_role("button", name="Preview").click()
    node.get_by_text("1 valid rows", exact=False).wait_for()
    node.get_by_role("button", name="Apply reviewed import").click()
    page.get_by_text("Saved Supplier directory.",exact=True).wait_for()
    quote = (f"Supplier Name: {name}\nQuotation Reference: {label}-001\n"
             "Origin City: Baku\nOrigin Country: Azerbaijan\nDestination City: Hamburg\nDestination Country: Germany\n"
             "Transport Mode: Ocean\nCargo Type: General cargo\nQuoted Price: 1200\nCurrency: USD\n"
             "Pricing Basis: per 40HC container\nDelivery Time: 12 days\nAdditional Charges: None\n"
             f"Quotation Valid Until: {date.today() + timedelta(days=60)}\nPayment Terms: Net 30\n")
    source = checked(page.request.post(BASE + "/api/documents", multipart={
        "files":{"name":label+".txt", "mimeType":"text/plain", "buffer":quote.encode()}}))["results"][0]["intake_id"]
    proposal = checked(page.request.post(BASE+f"/api/supplier-quotations/{source}/process"))["proposals"][0]["id"]
    checked(page.request.post(BASE+f"/api/destination-proposals/{proposal}/approve"))
    checked(page.request.post(BASE+f"/api/destination-proposals/{proposal}/import"))
    return (source, proposal, name)

def login(page,email):
    page.goto(BASE+"/company")
    form=page.locator("#company-login")
    form.get_by_label("Work email").fill(email)
    form.get_by_label("Password",exact=True).fill(PASSWORD)
    form.get_by_role("button",name="Sign in",exact=True).click()
    page.wait_for_url("**/app")

def assert_workspace(page, own, other):
    source, proposal, supplier = own
    actual = page.request.get(BASE+f"/api/documents/{source}/source").status
    assert actual == 200, (actual, checked(page.request.get(BASE+"/api/session")).get("company"))
    assert page.request.get(BASE+f"/api/destination-proposals/{proposal}").status == 200
    assert supplier in page.request.get(BASE+"/api/supplier-intelligence").text()
    assert other[2] not in page.request.get(BASE+"/api/supplier-intelligence").text()
    assert page.request.get(BASE+f"/api/documents/{other[0]}/source").status == 404
    assert page.request.get(BASE+f"/api/destination-proposals/{other[1]}").status == 404

def main(root):
    from playwright.sync_api import sync_playwright
    root.mkdir(parents=True, mode=0o700)
    first = start(root)
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch()
            alpha=browser.new_page()
            scope_a=register(alpha,"Aster Audit Freight","owner@aster.example.test")
            codes = alpha.evaluate("""async () => Promise.all(Array.from({length: 24}, async (_,i) => {
                const path = ["/api/gmail/inbox","/api/supplier-email-drafts","/api/drafts"][i%3];
                return (await fetch(path)).status;
            }))""")
            assert set(codes)=={200}, codes
            print("Concurrent first-load inbox and draft requests passed:", len(codes))
            a=seed(alpha,"ASTER")
            alpha.get_by_text("Strict",exact=True).click()
            alpha.get_by_role("button",name="Finish setup").click()
            alpha.wait_for_url("**/app")
            beta=browser.new_page()
            scope_b=register(beta,"Boreal Audit Freight","owner@boreal.example.test")
            b=seed(beta,"BOREAL")
            beta.get_by_role("button",name="Finish setup").click()
            beta.wait_for_url("**/app")
            browser.close()
    finally:
        stop(first)
    registry_path = root / "companies/registry.sqlite3"
    assert registry_path.stat().st_size > 0
    with sqlite3.connect(registry_path.as_uri()+"?mode=ro", uri=True) as con:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert con.execute("SELECT count(*) FROM user_accounts").fetchone() == (2,)
        assert con.execute("SELECT count(*) FROM company_memberships").fetchone() == (2,)
        assert all(password != PASSWORD and len(salt) == 32 for password,salt in con.execute("SELECT password,salt FROM user_accounts"))
    second=start(root)
    try:
        assert first.pid != second.pid
        with sync_playwright() as p:
            browser=p.chromium.launch()

            for email, own, other in [("owner@aster.example.test", a, b), ("owner@boreal.example.test", b, a)]:
                page = browser.new_page()
                login(page, email)
                assert_workspace(page, own, other)
                assert page.request.get(BASE+"/api/company/team").status == 404
                page.close()
            browser.close()
    finally:
        stop(second)
    print("Owner sign-in, restart persistence and workspace isolation passed.")

if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
