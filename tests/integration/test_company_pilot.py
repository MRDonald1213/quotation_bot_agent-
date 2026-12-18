import csv
import sqlite3
from decimal import Decimal
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from pypdf import PdfReader

from freight_agent.api.app import create_app
from freight_agent.api.company import COOKIE
from freight_agent.services.commercial_pricing import PricingInput, calculate_price
from freight_agent.services.company_imports import TEMPLATES

PASSWORD = "Pilot passwords are unique"
DAY = "2026-12-13"


@pytest.fixture()
def pilot(settings, tmp_path):
    return create_app(settings.model_copy(update={
        "company_pilot_enabled": True,
        "company_pilot_dir": tmp_path / "companies",
        "demo_login_enabled": True,
    }))


def register(client, name, address):
    result = client.post("/api/company/register", json={
        "name": name, "administrator": "Test Owner", "email": address, "country": "Azerbaijan",
        "timezone": "Asia/Baku", "language": "en", "currency": "AZN",
        "business_type": "procurement", "password": PASSWORD,
    })
    assert result.status_code == 201, result.text
    assert "HttpOnly" in result.headers["set-cookie"]
    return client.get("/api/company/status").json()["identity"]


def upload(client, kind, data, *, apply=False, extension="csv"):
    return client.post(f"/api/company/imports/{kind}", params={"apply": str(apply).lower()},
                       files={"file": (f"setup.{extension}", data)})


def test_workspace_data_and_import_boundaries(pilot):
    with TestClient(pilot) as alpha, TestClient(pilot) as beta, TestClient(pilot) as guest:
        assert guest.get("/api/documents").status_code == 401
        a = register(alpha, "Alpha Logistics", "owner@alpha.test")
        b = register(beta, "Beta Logistics", "owner@beta.test")
        assert a["company_id"] != b["company_id"]
        assert alpha.get("/api/session").json()["company"] == "Alpha Logistics"
        assert beta.get("/api/session").json()["company"] == "Beta Logistics"
        assert beta.get("/app").status_code == 200

        result = alpha.post("/api/documents", files={"files": ("offer.txt", b"Alpha private source.")})
        assert result.status_code == 200, result.text
        identifier = result.json()["results"][0]["intake_id"]
        assert alpha.get(f"/api/documents/{identifier}/source").content == b"Alpha private source."
        assert beta.get("/api/documents").json() == []
        assert beta.get(f"/api/documents/{identifier}").status_code == 404
        assert beta.get(f"/api/documents/{identifier}/source").status_code == 404
        assert beta.get(f"/api/workspace/quotes/{identifier}/sources/{identifier}/download").status_code == 404
        report_url = f"/api/comparison/supplier-master/export.xlsx?arrival_date={DAY}"
        assert beta.get(report_url).status_code == 404
        master = pilot.state.settings.company_pilot_dir / a["company_id"] / "Supplier_Master_Database.csv"
        with master.open(encoding="utf-8") as source:
            fields = next(csv.reader(source))
        with master.open("a", newline="", encoding="utf-8") as target:
            csv.DictWriter(target, fieldnames=fields).writerow({
                "Supplier_Name": "Private export fixture",
                "Quotation_ID": "ALPHA-1",
                "Quoted_Price": "2500",
                "Currency": "USD",
                "Quotation_Received_Date": DAY,
            })
        report = alpha.get(report_url)
        assert report.status_code == 200, report.text
        with BytesIO(report.content) as data:
            assert load_workbook(data)["Summary"]["C9"].value == "Private export fixture"
        assert beta.get(report_url).status_code == 404
        pdf_url = report_url.replace(".xlsx", ".pdf")
        pdf = alpha.get(pdf_url)
        assert pdf.status_code == 200, pdf.text
        pdf_text = "".join(page.extract_text() for page in PdfReader(BytesIO(pdf.content)).pages)
        assert "Private export fixture" in pdf_text and "Unconfirmed" in pdf_text
        assert beta.get(pdf_url).status_code == 404
        from freight_agent.services import gmail_sync
        with pytest.MonkeyPatch.context() as patch:
            patch.setitem(gmail_sync._QUEUE_STATUS, "reading_message_id", "legacy-private-id")
            assert alpha.get("/api/gmail/status").json()["queue"]["reading_message_id"] is None
            assert beta.get("/api/notifications").json()["queue"]["reading_message_id"] is None
        assert alpha.post("/api/gmail/sync").status_code == 403
        assert alpha.post("/api/supplier-databases/from-path", json={"path": "host.csv"}).status_code == 403
        assert alpha.post("/api/action", json={}).status_code == 403
        assert alpha.post("/api/documents", headers={"Origin": "https://another.test"}).status_code == 403

        suppliers = "supplier_id,name,email,status\nSUP001,Alpha Private Supplier,rates@alpha.test,approved\n"
        invalid = suppliers + "SUP002,Wrong address,not-an-email,approved\n"
        assert upload(alpha, "suppliers", suppliers).json()["count"] == 1
        assert "Alpha Private Supplier" not in alpha.get("/api/supplier-intelligence").text
        assert upload(alpha, "suppliers", suppliers, apply=True).status_code == 200
        assert "Alpha Private Supplier" in alpha.get("/api/supplier-intelligence").text
        assert "Alpha Private Supplier" not in beta.get("/api/supplier-intelligence").text
        assert upload(alpha, "suppliers", invalid).json()["errors"] == ["Row 3: Enter a valid email address"]
        assert upload(alpha, "suppliers", invalid, apply=True).status_code == 400
        workbook = Workbook()
        for raw in TEMPLATES["requirements"].splitlines():
            workbook.active.append(raw.split(","))
        with BytesIO() as buffer:
            workbook.save(buffer)
            assert upload(alpha, "requirements", buffer.getvalue(), extension="xlsx").json()["count"] == 1
            assert upload(alpha, "requirements", buffer.getvalue(), apply=True, extension="xlsx").status_code == 200
        assert {item["kind"] for item in alpha.get("/api/company/imports").json()} == {"suppliers", "requirements"}
        assert beta.get("/api/company/imports").json() == []
        assert alpha.put("/api/company/setup", json={"strictness": "strict", "complete": True}).status_code == 200
        assert alpha.post("/api/logout").status_code == 200
        assert alpha.post("/api/company/login", json={"email": a["email"], "password": PASSWORD}).status_code == 200
        saved = alpha.get("/api/company/status").json()["identity"]
        assert (saved["strictness"], saved["step"]) == ("strict", 4)


def test_owner_only_workspace(pilot):
    from freight_agent.services.company_accounts import digest
    from freight_agent.domain.exceptions import NotFoundError
    with TestClient(pilot) as client:
        owner = register(client, "Private Freight", "owner@example.test")
        registry = pilot.state.company_registry
        for method, path in (("GET", "team"), ("POST", "invitations"), ("POST", "invitations/details"),
                             ("POST", "join"), ("PUT", "members/old"), ("DELETE", "members/old"),
                             ("DELETE", "invitations/old"), ("POST", "invitations/old/replace")):
            assert client.request(method, "/api/company/"+path).status_code == 404
        with registry.transaction(write=True) as db:
            db.execute("INSERT INTO user_accounts SELECT 'former','former@example.test',name,salt,password FROM user_accounts")
            db.execute("INSERT INTO company_memberships VALUES ('old','former',?,'member','[]')", (owner["company_id"],))
            db.execute("INSERT INTO member_sessions VALUES (?, 'old', 4000000000)", (digest("old-cookie"),))
        assert registry.identity("old-cookie") is None
        with pytest.raises(NotFoundError):
            registry.issue_session("old")
        assert client.post("/api/company/login", json={"email":"former@example.test","password":PASSWORD}).status_code == 401
        with TestClient(pilot) as former:
            former.cookies.set("freight_company", "old-cookie")
            assert former.get("/api/documents").status_code == 401
            assert former.get("/api/company/desk").status_code == 401
        assert client.get("/api/company/desk").is_success


def test_company_mode_requires_auth_without_development_login(settings, tmp_path):
    configured = settings.model_copy(update={
        "company_pilot_enabled": True, "company_pilot_dir": tmp_path / "registry",
        "demo_login_enabled": False, "admin_username": "local-owner",
        "admin_password": "Fixture password supplied by operator",
    })
    with TestClient(create_app(configured)) as client:
        assert client.get("/api/documents").status_code == 401
        assert client.get("/api/session").json()["authenticated"] is False
        assert client.post("/api/login", json={"username":"admin", "password":"1234"}).status_code == 401
        assert client.post("/api/login", json={"username":configured.admin_username,
                          "password":configured.admin_password}).status_code == 200
        assert client.get("/api/documents").status_code == 200


def test_existing_registry_migrates_with_backup_and_keeps_sessions(tmp_path):
    from freight_agent.services.company_accounts import CompanyRegistry, digest, password_hash

    path = tmp_path / "registry.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.executescript("""
            CREATE TABLE companies (id TEXT PRIMARY KEY, name_key TEXT UNIQUE, profile TEXT,
                                    strictness TEXT, step INTEGER);
            CREATE TABLE members (id TEXT PRIMARY KEY, email TEXT UNIQUE, company_id TEXT,
                                  name TEXT, role TEXT, permissions TEXT, salt TEXT, password TEXT);
            CREATE TABLE sessions (digest TEXT PRIMARY KEY, member_id TEXT, expires REAL);
            INSERT INTO companies VALUES ('old-company','old freight','{"name":"Old Freight"}','strict',4);
        """)
        salt = "0123456789abcdef" * 2
        connection.execute("INSERT INTO members VALUES (?,?,?,?,?,?,?,?)", (
            "old-member", "owner@old.test", "old-company", "Original Owner", "owner",
            "[]", salt, password_hash(PASSWORD, salt),
        ))
        connection.execute("INSERT INTO sessions VALUES (?,?,?)", (digest("original-session"), "old-member", 4e9))
    registry = CompanyRegistry(tmp_path)
    assert registry.identity("original-session")["step"] == 4
    assert registry.login("owner@old.test", PASSWORD) == [
        {"membership_id":"old-member", "id":"old-company", "name":"Old Freight"},
    ]
    backup, = tmp_path.glob("registry-before-memberships-*.sqlite3")
    assert backup.stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(backup) as connection:
        assert connection.execute("SELECT count(*) FROM members").fetchone()[0] == 1
        assert not connection.execute("SELECT name FROM sqlite_master WHERE name='user_accounts'").fetchone()
    assert CompanyRegistry(tmp_path).identity("original-session")["company_id"] == "old-company"
    assert list(tmp_path.glob("registry-before-memberships-*.sqlite3")) == [backup]


def test_guided_demo_replays_without_company_or_provider(pilot):
    with TestClient(pilot) as demo, TestClient(pilot) as other:
        assert demo.get("/demo").status_code == 200
        path = "/api/guided-demo"
        start = demo.get(path).json()
        assert start["selected"] is None and start["recommended"] == "C"
        assert next(row for row in start["rows"] if row["id"] == "B")["total"] is None
        assert demo.get(path + "/export/xlsx").status_code == 400
        assert demo.post(path, json={"action": "reply"}).status_code == 400
        for action, stage in (("approve", "approved"), ("send", "simulated_sent"), ("reply", "reply_received")):
            result = demo.post(path, json={"action": action})
            assert result.status_code == 200, result.text
            assert result.json()["stage"] == stage
        assert demo.get(path).json()["difference"] == 400
        assert other.get(path).json() == start
        assert demo.post(path, json={"action": "accept", "offer": "A"}).json()["selected"] == "A"
        customer = demo.post(path + "/customer-offer", json={"method": "gross_margin", "value": 20})
        assert not customer.is_success
        excel = demo.get(path + "/export/xlsx")
        assert excel.status_code == 200
        with BytesIO(excel.content) as buffer:
            book = load_workbook(buffer, data_only=True)
            assert [book["Summary"].cell(19, column).value for column in (3, 4, 5)] == [2500, 2850, 2450]
        pdf = demo.get(path + "/export/pdf")
        assert pdf.status_code == 200
        assert pdf.content.startswith(b"%PDF-")
        assert demo.post(path, json={"action": "reset"}).json() == start
        assert demo.get(path + "/export/pdf").status_code == 400


@pytest.mark.parametrize(("method", "value", "expected"), [
    ("markup", "20", "3240.00"),
    ("gross_margin", "20", "3375.00"),
    ("fixed_profit", "125", "2825.00"),
])
def test_pricing_example(method, value, expected):
    result = calculate_price(Decimal("2700"), PricingInput(method=method, value=value))
    assert result.selling_price == Decimal(expected)
    assert result.gross_profit == Decimal(expected) - 2700


def test_requirements_are_versioned_and_used_before_approval(pilot, master_quote_file):
    with TestClient(pilot) as first, TestClient(pilot) as second:
        register(first, "Rules Forwarding", "owner@rules.test")
        register(second, "Other Forwarding", "owner@other.test")

        def process(client):
            upload_result = client.post("/api/documents", files={
                "files": (master_quote_file.name, master_quote_file.read_bytes())
            })
            intake = upload_result.json()["results"][0]["intake_id"]
            url = f"/api/supplier-quotations/{intake}/process"
            response = client.post(url)
            assert response.status_code == 200, response.text
            return response.json()["proposals"][0], url

        original, url = process(first)
        other, _ = process(second)
        assert original["status"] == other["status"] == "ready_for_approval"
        requirements = (
            "field_key,label,data_type,applies_to,required,request_if_missing,override_allowed\n"
            "destination_fee,Destination handling,money,all,true,true,false\n"
            "air_waybill,Air waybill,text,air,true,true,false\n"
        )
        uploaded = upload(first, "requirements", requirements, apply=True)
        assert uploaded.status_code == 200, uploaded.text
        assert first.post(f"/api/destination-proposals/{original['id']}/approve").status_code == 400
        changed = first.post(url).json()["proposals"][0]
        assert changed["id"] != original["id"]
        assert changed["requirements_version"] == uploaded.json()["version"]
        assert changed["status"] == "needs_information"
        assert changed["missing"] == ["Destination_Handling_Fee"]
        assert changed["questions"] == ["Please provide Destination handling."]
        assert second.post(f"/api/destination-proposals/{other['id']}/approve").status_code == 200


def test_automatic_request_link_uses_reference_and_route(pilot, master_quote_file):
    with TestClient(pilot) as company, TestClient(pilot) as outsider:
        register(company, "Request Pilot", "owner@request.test")
        register(outsider, "Outside Requests", "owner@outside.test")
        path = f"/api/comparison/decisions?arrival_date={DAY}"
        source = master_quote_file.read_text()
        import re

        def field(name):
            return re.search(fr"(?mi)^{name}:\s*([^\n]+)", source)[1].strip()

        expected = {"origin": field("Origin City"), "destination": field("Destination City"),
                    "cargo_description": field("Cargo Type")}
        for ref in ("REQUEST-A", "REQUEST-B"):
            result = company.post(path, json={"action": "create_shipment", "reference": ref, **expected})
            assert result.status_code == 200, result.text
        assert len(company.get("/api/shipments").json()) == 2
        assert outsider.get("/api/shipments").json() == []
        observed = {}
        proposals_by_ref = {}
        for ref in ("REQUEST-A", "REQUEST-B", None):
            message = source + (f"\nRFQ: {ref}\n" if ref else "")
            result = company.post("/api/documents", files={"files": (master_quote_file.name, message)})
            intake = result.json()["results"][0]["intake_id"]
            proposal = company.post(f"/api/supplier-quotations/{intake}/process").json()["proposals"][0]
            assert proposal["status"] == "ready_for_approval"
            assert proposal["supplier_verification"] == "Unverified"
            assert proposal["values"]["Data_Status"] == "Unverified"
            assert company.post(f"/api/destination-proposals/{proposal['id']}/approve").status_code == 200
            imported = company.post(f"/api/destination-proposals/{proposal['id']}/import")
            assert imported.status_code == 200, imported.text
            observed[ref] = proposal["values"]["Quotation_ID"]
            proposals_by_ref[ref] = proposal["id"]
        quotes = {quote["Quotation_ID"]: quote for quote in company.get("/api/comparison/supplier-master").json()["quotes"]}
        requests = {row["reference"]: row["id"] for row in company.get("/api/shipments").json()}
        assert quotes[observed["REQUEST-A"]]["request_id"] == requests["REQUEST-A"]
        assert quotes[observed["REQUEST-B"]]["request_id"] == requests["REQUEST-B"]
        assert quotes[observed[None]]["request_id"] is None
        assert "request" in quotes[observed[None]]["ranking_blockers"]
        assert "request" not in quotes[observed["REQUEST-A"]]["ranking_blockers"]
        third = company.post(path, json={"action": "create_shipment", "reference": "REQUEST-C",
                                         **expected, "destination": "Rotterdam"}).json()["created_shipment_id"]
        move = {"action": "reassign", "proposal_id": proposals_by_ref["REQUEST-A"],
                "previous_shipment_id": requests["REQUEST-A"], "shipment_id": requests["REQUEST-B"]}
        assert outsider.post(path, json=move).status_code == 404
        assert company.post(path, json={**move, "shipment_id": third}).status_code == 400
        assert company.post(path, json=move).status_code == 200
        assert company.post(path, json=move).status_code == 400
        moved = company.get("/api/comparison/supplier-master").json()["quotes"]
        assert next(q for q in moved if q["Quotation_ID"] == observed["REQUEST-A"])["request_id"] == requests["REQUEST-B"]


def test_acceptance_checks_comparison_revision_and_keeps_requests_separate(pilot, master_quote_file):
    with TestClient(pilot) as client:
        register(client, "Controlled Procurement", "owner@offers.test")
        path = f"/api/comparison/decisions?arrival_date={DAY}"
        source = master_quote_file.read_text()
        common = {"origin": "Baku", "destination": "Hamburg", "cargo_description": "General cargo"}
        for reference in ("FIRST", "SECOND"):
            response = client.post(path, json={"action": "create_shipment", "reference": reference, **common})
            assert response.status_code == 200, response.text
        arrivals = set()
        records = {}
        for ref, amount in (("FIRST", 2500), ("FIRST", 2450), ("SECOND", 2000), ("SECOND", 2100)):
            data = source.replace("Quoted Price: 1200", f"Quoted Price: {amount}")
            data += f"\nRFQ: {ref}\nEquipment Type: 40HC\nFuel Type: Marine\n"
            data += "Fuel Surcharge: None\nAdditional Charges: None\n"
            result = client.post("/api/documents", files={"files": (master_quote_file.name, data)})
            intake = result.json()["results"][0]["intake_id"]
            proposal = client.post(f"/api/supplier-quotations/{intake}/process").json()["proposals"][0]
            assert proposal["status"] == "ready_for_approval", proposal["issues"]
            arrivals.add(proposal["values"]["Quotation_Received_Date"])
            records[proposal["values"]["Quotation_ID"]] = proposal["id"]
            assert client.post(f"/api/destination-proposals/{proposal['id']}/approve").status_code == 200
            assert client.post(f"/api/destination-proposals/{proposal['id']}/import").status_code == 200
        arrival, = arrivals
        report_path = f"/api/comparison/supplier-master?arrival_date={arrival}"
        report = client.get(report_path).json()
        assert len(report["groups"]) == 2
        group = next(group for group in report["groups"] if {q["confirmed_total"] for q in group["quotes"]} == {"2450", "2500"})
        assert group["recommended_quote_id"] is None
        assert all("pool" in q["ranking_blockers"] and "supplier" in q["ranking_blockers"] for q in report["quotes"])
        assert set(report["ranking_notes"]["pool"]) == {"en", "ru", "az"}
        id_a, id_b = group["quotation_ids"]
        accept = f"/api/comparison/daily/accept?arrival_date={arrival}"
        assert client.post(accept, json={"quotation_id": id_a, "revision": "stale"}).status_code == 400
        assert client.post(accept, json={"quotation_id": id_a, "revision": group["revision"]}).status_code == 200
        assert client.post(accept, json={"quotation_id": id_b, "revision": group["revision"]}).status_code == 400
        archive_path = "/api/workspace/quotes?archived=true&include_intake=true"
        after = client.get(report_path).json()
        assert [q["Quotation_ID"] for q in after["quotes"] if q["not_selected"]] == [id_b]
        archived = client.get(archive_path).json()
        assert [r["proposal_id"] for r in archived] == [records[id_b]]
        assert archived[0]["stage"] == "Not selected"
        active = client.get("/api/workspace/quotes?include_intake=true").json()
        assert {r["proposal_id"] for r in active} == set(records.values()) - {records[id_b]}
        requests = {row["reference"]: row["id"] for row in client.get("/api/shipments").json()}
        locked = client.post(path, json={"action": "reassign", "proposal_id": records[id_b],
                                       "previous_shipment_id": requests["FIRST"], "shipment_id": requests["SECOND"]})
        assert locked.status_code == 400
        assert "recorded comparison decision" in locked.json()["error"]
        other = next(item for item in report["groups"] if item["id"] != group["id"])
        assert client.post(accept, json={"quotation_id": other["quotation_ids"][0],
                                         "revision": other["revision"]}).status_code == 200


@pytest.mark.parametrize("sender", [None, "owner"])
def test_company_gmail_oauth_and_ingestion_are_isolated(settings, tmp_path, monkeypatch, master_quote_file, sender):
    import base64
    import json
    import stat
    import time
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from cryptography.fernet import Fernet
    from google.auth.exceptions import RefreshError
    from google.oauth2.credentials import Credentials
    from pydantic import SecretStr
    from freight_agent.services import gmail_sync
    from freight_agent.services.company_gmail import decrypt_token

    from freight_agent.domain.exceptions import ConfigurationError

    oauth_file = tmp_path / "client.json"
    oauth_file.write_text("{}")
    redirect = "https://testserver.invalid/api/gmail/oauth/callback"
    settings = settings.model_copy(update={
        "company_pilot_enabled": True, "company_gmail_enabled": True,
        "company_pilot_dir": tmp_path / "companies", "demo_login_enabled": True,
        "company_gmail_redirect_uri": redirect,
        "company_gmail_token_key": SecretStr(Fernet.generate_key().decode()),
        "google_oauth_credentials_path": str(oauth_file),
        "google_oauth_token_path": str(tmp_path / "legacy.json"),
    })
    settings = settings.model_copy(update={"company_gmail_send_enabled": bool(sender)})
    settings.project_oauth_token_path.write_text("Existing legacy token fixture")
    readonly = "https://www.googleapis.com/auth/gmail.readonly"
    expected_scopes = [readonly] + (["https://www.googleapis.com/auth/gmail.send"] if sender else [])
    deliveries = []
    fail_lookup = False
    stages = {}
    exchange_log = []
    revoked = set()
    include_reply = set()
    include_thread_offer = set()
    refresh_log = []
    email_time = datetime.now(timezone.utc).replace(microsecond=0)
    start_date = (email_time.date() - timedelta(days=1)).isoformat()

    class GoogleFlow:
        @classmethod
        def from_client_secrets_file(cls, path, scopes, redirect_uri, code_verifier):
            assert path == str(oauth_file)
            assert scopes == expected_scopes
            assert redirect_uri == redirect
            flow = cls()
            flow.verifier = code_verifier
            return flow

        def authorization_url(self, **params):
            state = f"state-{len(stages)}"
            assert len(self.verifier) >= 43
            assert params["include_granted_scopes"] == "false"
            stages[state] = self.verifier
            return "https://accounts.example.test/authorize", state

        def fetch_token(self, *, code, timeout):
            exchange_log.append(code)
            assert self.verifier in stages.values()
            assert timeout == 20
            self.credentials = Credentials(
                token=f"access-{code}", refresh_token=f"refresh-{code}",
                client_id="fixture-client", client_secret="fixture-secret",
                token_uri="https://oauth2.example.test/token", scopes=expected_scopes, granted_scopes=expected_scopes,
                expiry=email_time.replace(tzinfo=None) - timedelta(hours=1),
            )

    class GoogleMailbox:
        def __init__(self, mailbox):
            self.mailbox = mailbox

        def users(self):
            return self

        def messages(self):
            return self

        def send(self, *, userId, body):
            assert userId == "me" and self.mailbox == "alpha@example.test"
            assert body["threadId"] == "shared-id"
            assert b"rates@carrier-a.test" in base64.urlsafe_b64decode(body["raw"])
            assert b"In-Reply-To: <parent@carrier.test>" in base64.urlsafe_b64decode(body["raw"])
            deliveries.append(body)
            return SimpleNamespace(execute=lambda num_retries: {"id": "ack"})

        def getProfile(self, **_):
            return SimpleNamespace(execute=lambda: {"emailAddress": self.mailbox, "historyId": "1"})

        def list(self, **query):
            assert query["q"].startswith("after:")
            if query.get("pageToken"):
                next_id = "reply" if self.mailbox in include_reply else "page-2"
                ids = [next_id]
                if self.mailbox in include_thread_offer:
                    ids.append("thread-offer")
                return SimpleNamespace(execute=lambda: {"messages": [{"id": value} for value in ids]})
            return SimpleNamespace(execute=lambda: {"messages": [{"id": "shared-id"}], "nextPageToken": "next"})

        def get(self, *, id, **_):
            # Gmail accepts provider IDs only, never account-prefixed storage keys.
            if fail_lookup or ":" in id:
                raise ValueError("Invalid Gmail message ID")
            sender = {"alpha@example.test": "rates@carrier-a.test", "beta@example.test": "rates@carrier-b.test"}[self.mailbox]
            quote = master_quote_file.read_text().replace("Payment Terms: Net 30", "") + "\nAdditional Charges: None\n"
            if id == "reply":
                body = "Payment Terms: Net 30"
            elif id == "thread-offer":
                body = master_quote_file.read_text().replace("BALTIC-001", "BALTIC-002")
            else:
                body = quote + ("\nRFQ: TEST-GMAIL\n" if self.mailbox == "alpha@example.test" else "")
            subject = "Re: Freight quotation BALTIC-001" if id == "reply" else f"Freight quotation {self.mailbox}"
            data = base64.urlsafe_b64encode(body.encode()).decode()
            payload = {"threadId": "shared-id" if id in {"reply", "thread-offer"} else id, "internalDate": str(int(email_time.timestamp()*1000)),
                       "payload": {"mimeType": "text/plain", "headers": [
                           {"name": "From", "value": sender}, {"name": "Subject", "value": subject},
                           {"name": "Message-ID", "value": "<parent@carrier.test>"},
                       ], "body": {"data": data}}}
            return SimpleNamespace(execute=lambda: payload)

    def refresh(credentials, request):
        mailbox = credentials.refresh_token.removeprefix("refresh-")
        if mailbox in revoked:
            raise RefreshError("invalid_grant: secret diagnostics")
        refresh_log.append(mailbox)
        credentials.token = f"renewed-{mailbox}"
        credentials.expiry = email_time.replace(tzinfo=None) + timedelta(hours=1)

    monkeypatch.setattr(gmail_sync, "Flow", GoogleFlow)
    monkeypatch.setattr(Credentials, "refresh", refresh)
    monkeypatch.setattr(gmail_sync, "build", lambda *a, credentials, **kw:
                        GoogleMailbox(credentials.refresh_token.removeprefix("refresh-")))

    app = create_app(settings)
    with TestClient(app, base_url="https://testserver.invalid") as alpha, \
         TestClient(app, base_url="https://testserver.invalid") as beta, \
         TestClient(app, base_url="https://testserver.invalid") as same_owner:
        a = register(alpha, "Company Gmail Alpha", "alpha-owner@example.test")
        b = register(beta, "Company Gmail Beta", "beta-owner@example.test")
        login = same_owner.post("/api/company/login", json={"email": a["email"], "password": PASSWORD})
        assert login.is_success
        assert alpha.post("/api/gmail/authorize", json={"start_date": "2999-01-01"}).status_code == 400

        callback_path = "/api/gmail/oauth/callback"
        def begin(client):
            response = client.post("/api/gmail/authorize", json={"start_date": start_date})
            assert response.status_code == 200, response.text
            return response.json()["state"]

        def finish(client, state, code):
            return client.get(callback_path, params={"state": state, "code": code}, follow_redirects=False)

        alpha_state = begin(alpha)
        assert "invalid_state" in finish(beta, alpha_state, "alpha@example.test").headers["location"]
        assert "invalid_state" in finish(same_owner, alpha_state, "alpha@example.test").headers["location"]
        assert exchange_log == []
        assert "gmail_connected=1" in finish(alpha, alpha_state, "alpha@example.test").headers["location"]
        assert "invalid_state" in finish(alpha, alpha_state, "alpha@example.test").headers["location"]
        assert "gmail_connected=1" in finish(beta, begin(beta), "beta@example.test").headers["location"]
        assert "authorization_failed" in finish(alpha, begin(alpha), "beta@example.test").headers["location"]
        status = alpha.get("/api/gmail/status").json()
        assert [account["email"] for account in status["accounts"]] == ["alpha@example.test"]
        assert status["accounts"][0]["sync_after_at"][:10] <= start_date
        assert "refresh-alpha" not in json.dumps(status)

        a_file = settings.company_pilot_dir / a["company_id"] / "gmail.json"
        b_file = settings.company_pilot_dir / b["company_id"] / "gmail.json"
        assert stat.S_IMODE(a_file.stat().st_mode) == 0o600
        assert b"refresh-alpha" not in a_file.read_bytes()
        a_scoped = settings.model_copy(update={"company_scope": a["company_id"]})
        with pytest.raises(ConfigurationError, match="cannot be decrypted"):
            decrypt_token(a_scoped, b_file)

        def sync(client, *, success=True):
            response = client.post("/api/gmail/sync", json={"limit": 1})
            assert response.status_code == 200, response.text
            identifier = response.json()["job"]["id"]
            deadline = time.monotonic()+6
            while time.monotonic() < deadline:
                job = client.get(f"/api/jobs/{identifier}").json()
                if job["status"] in {"succeeded", "failed"}:
                    assert (job["status"] == "succeeded") is success, job
                    return job
                time.sleep(.02)
            raise AssertionError("Mailbox job did not finish")

        request_response = alpha.post(f"/api/comparison/decisions?arrival_date={DAY}", json={
            "action": "create_shipment", "reference": "TEST-GMAIL", "origin": "Baku",
            "destination": "Hamburg", "cargo_description": "General cargo"})
        assert request_response.status_code == 200
        freight_request = request_response.json()["created_shipment_id"]
        assert sync(alpha)["result"]["imported"] == 1
        assert "renewed-alpha" in decrypt_token(a_scoped, a_file)
        assert refresh_log == ["alpha@example.test"]
        alpha_mail = alpha.get("/api/gmail/inbox").json()
        assert len(alpha_mail) == 1
        assert alpha_mail[0]["subject"] == "Freight quotation alpha@example.test"
        proposals = alpha.get("/api/destination-proposals").json()
        assert proposals[0]["values"]["Quoted_Price"] == "1200"
        assert "Payment_Terms" in proposals[0]["missing"]
        draft=alpha.get("/api/supplier-email-drafts").json()[0]
        assert draft["status"] == "draft"
        approve_url=f"/api/supplier-email-drafts/{draft['id']}/approve"
        from freight_agent.services import gmail_send
        monkeypatch.setattr(gmail_send, "build", gmail_sync.build)
        url = approve_url.replace("/approve", "/send")
        payload = {"password":PASSWORD, "idempotency_key":draft["id"]}
        assert alpha.post(approve_url).is_success
        if sender:
            actor = alpha
            assert actor.post(url,json={}).status_code == 400
            payload["revision"] = actor.get(url.removesuffix("/send")).json()["revision"]
            assert actor.post(url,json={**payload,"password":"SEND"}).status_code == 403
            assert actor.post(url,json={**payload,"revision":"old"}).status_code == 400
            assert not deliveries
            fail_lookup = True
            assert not actor.post(url,json=payload).is_success
            failed = actor.get(url.removesuffix("/send")).json()
            assert failed["status"] == "send_failed" and failed["failure_stage"] == "parent_lookup"
            assert not deliveries
            fail_lookup = False
            assert actor.post(approve_url).is_success
            payload["revision"] = actor.get(url.removesuffix("/send")).json()["revision"]
            assert actor.post(url,json=payload).json()["status"] == "sent"
            receipt = same_owner.get(url.removesuffix("/send")).json()
            assert receipt["sent_at"] and receipt["sent_message_id"]
            assert actor.post(url,json=payload).json()["idempotent"]
            assert len(deliveries) == 1
        else:
            assert alpha.post(url,json=payload).status_code == 403
        assert beta.get("/api/gmail/inbox").json() == []
        assert beta.get(f"/api/gmail/messages/{alpha_mail[0]['id']}").status_code in {400, 404}
        assert "alpha@example.test" not in beta.get("/api/notifications").text
        include_reply.add("alpha@example.test")
        assert sync(alpha)["result"]["imported"] == 1
        assert sync(alpha)["result"]["imported"] == 0
        updated = alpha.get("/api/destination-proposals").json()[0]
        assert updated["values"]["Payment_Terms"] == "Net 30"
        assert updated["status"] == "ready_for_approval"
        assert updated["reply_history"]
        if sender:
            linked = alpha.get(url.removesuffix("/send")).json()
            assert linked["sent_at"] == receipt["sent_at"] and linked["sent_message_id"] == "ack"
            assert linked["resolution_status"] == "solved"
        assert alpha.post(f"/api/destination-proposals/{updated['id']}/approve").is_success
        assert alpha.post(f"/api/destination-proposals/{updated['id']}/import").is_success
        include_thread_offer.add("alpha@example.test")
        assert sync(alpha)["result"]["imported"] == 1
        thread_offer = next(item for item in alpha.get("/api/destination-proposals").json()
                            if item["values"]["Quotation_Reference"] == "BALTIC-002")
        assert alpha.post(f"/api/destination-proposals/{thread_offer['id']}/approve").is_success
        assert alpha.post(f"/api/destination-proposals/{thread_offer['id']}/import").is_success
        company_quotes = alpha.get("/api/comparison/supplier-master").json()["quotes"]
        assert len(company_quotes) == 2
        assert {quote["request_id"] for quote in company_quotes} == {freight_request}
        assert sync(beta)["result"]["imported"] == 1
        assert beta.get("/api/gmail/inbox").json()[0]["subject"] == "Freight quotation beta@example.test"
        assert len(alpha.get("/api/gmail/inbox").json()) == 3

        # Simulate a revoked refresh token following a fresh authorization.
        assert "gmail_connected=1" in finish(alpha, begin(alpha), "alpha@example.test").headers["location"]
        revoked.add("alpha@example.test")
        failure = sync(alpha, success=False)
        assert "secret diagnostics" not in str(failure)
        assert alpha.get("/api/gmail/status").json()["accounts"][0]["status"] == "needs_reconnect"
        assert beta.get("/api/gmail/status").json()["error"] is None
        account_id = status["accounts"][0]["id"]
        assert alpha.delete(f"/api/gmail/accounts/{account_id}").is_success
        assert not a_file.exists() and b_file.exists()
        assert len(alpha.get("/api/gmail/inbox").json()) == 3
        assert alpha.post("/api/supplier-email-drafts/anything/send").status_code in {400,403,404}
        assert settings.project_oauth_token_path.read_text() == "Existing legacy token fixture"

    starts = []
    class RunningMonitor:
        def is_alive(self):
            return True

    def fake_monitor(scoped, stop):
        starts.append((scoped.company_scope, stop))
        return RunningMonitor()

    monkeypatch.setattr(gmail_sync, "start_background_monitor", fake_monitor)
    restarted_settings = settings.model_copy(update={"company_gmail_background_enabled": True})
    with TestClient(create_app(restarted_settings), base_url="https://testserver.invalid") as restarted:
        response = restarted.post("/api/company/login", json={"email": b["email"], "password": PASSWORD})
        assert response.is_success
        assert restarted.get("/api/gmail/status").json()["accounts"][0]["email"] == "beta@example.test"
        assert [company for company, _ in starts] == [b["company_id"]]
        assert not starts[-1][1].is_set()
    assert starts[-1][1].is_set()



def submit_offer(client, source, *, publish=False):
    response = client.post("/api/documents", files={"files": ("freight.txt", source)})
    intake = response.json()["results"][0]["intake_id"]
    proposal = client.post(f"/api/supplier-quotations/{intake}/process").json()["proposals"][0]
    if publish:
        for operation in ("approve", "import"):
            result = client.post(f"/api/destination-proposals/{proposal['id']}/{operation}")
            assert result.status_code == 200, result.text
    return proposal


def test_approval_queue_changes_with_policy(pilot, master_quote_file):
    with TestClient(pilot) as client:
        register(client, "Policy Pilot", "test@policy.test")
        text = master_quote_file.read_text()
        incomplete = submit_offer(client, text.replace("Payment Terms: Net 30", ""))
        assert incomplete["status"] == "needs_information"
        ready = submit_offer(client, text)
        def queue(level):
            assert client.put("/api/company/setup", json={"strictness": level}).is_success
            response = client.get("/api/company/desk")
            assert response.is_success, response.text
            return {row["id"]: row for row in response.json()["queue"]}
        assert queue("standard")[incomplete["id"]]["source_name"] == incomplete["source_name"]
        assert queue("standard")[incomplete["id"]]["preview"] is None
        assert queue("flexible")[incomplete["id"]]["preview"]["Quoted_Price"] == "1200"
        assert client.post(f"/api/destination-proposals/{incomplete['id']}/approve").status_code == 400
        assert queue("strict")[ready["id"]]["review_required"]
        url = f"/api/destination-proposals/{ready['id']}/approve"
        assert client.post(url).status_code == 400
        assert client.post("/api/company/reviews/"+ready["id"], json={"reason":"Verified against rate sheet"}).is_success
        assert client.post(url).is_success
        assert queue("strict")[ready["id"]]["status"] == "approved"


def test_supplier_history_is_scoped_and_explains_sample(pilot, master_quote_file):
    with TestClient(pilot) as owner, TestClient(pilot) as outsider:
        register(owner, "History Labs", "owner@history.test")
        register(outsider, "Other History", "other@history.test")
        proposal = submit_offer(owner, master_quote_file.read_text())
        url = "/api/company/performance"
        assert owner.get(url).is_success
        info = owner.get(url+"?country=Azerbaijan&route=Baku%20%E2%86%92%20Hamburg").json()
        row, = info["suppliers"]
        assert row["history"][0]["id"] == proposal["id"]
        assert row["score"] is None and row["name"] == "Baltic Freight"
        assert not outsider.get(url).json()["suppliers"]
        assert not owner.get(url+"?country=France").json()["suppliers"]
        assert owner.post(url, json={"weights":[10]*5}).status_code == 422
        assert owner.post(url, json={"weights":[30,30,0,20,20]}).is_success
        assert owner.get(url).json()["weights"] == [30,30,0,20,20]
        assert outsider.get(url).json()["weights"] == [25,25,20,15,15]


def test_history_score_requires_measured_samples():
    from freight_agent.services.performance import scores
    samples = [dict(completeness=100, price=80, speed=50, consistency=100, efficiency=100)] * 3
    assert scores(samples, [25,25,20,15,15])["score"] == 85
    assert scores(samples[:2], [25,25,20,15,15])["score"] is None


def test_rfq_grounding_and_private_revision(pilot, fake_llm):
    with TestClient(pilot) as owner:
        register(owner, "Baku Cargo", "office@baku.test")
        data = ("supplier_id,name,email,origin,destination,mode,status\n"
                "A,Carrier A,a@a.test,Baku,Hamburg,rail,approved\n"
                "B,Carrier B,b@b.test,Baku,Hamburg,rail,preferred\n"
                "C,Carrier C,c@c.test,Baku,Hamburg,rail,restricted\n")
        assert upload(owner, "suppliers", data, apply=True).is_success
        url = "/api/company/commercial"
        fields = dict(origin="Baku", destination="Hamburg", cargo="steel", mode="rail", quantity="12 tonnes")
        fake_llm.responses["RFQ_FIELDS"] = fields
        response = owner.post(url+"/extract",json={"text":"rail from Baku to Hamburg for steel"})
        assert response.is_success
        assert response.json()["missing"] == ["quantity"]
        result = owner.post(url+"/rfq",json=dict(**fields, reference="TEST-2026"))
        assert result.is_success, result.text
        a,b = sorted(result.json()["drafts"], key=lambda x:x["recipient"])
        assert a["recipient"] == "a@a.test" and "RFQ: TEST-2026" in a["body"]
        assert "Carrier B" not in str(a) and "a@a.test" not in str(b)
        assert not owner.post(url+"/rfq",json=dict(**fields,reference="TEST-2026")).is_success
        assert len(owner.get(url).json()["drafts"]) == 2
        assert len(owner.get("/api/company/desk").json()["commercial"]) == 2
        path = url+"/"+a["id"]
        assert owner.post(path,json=dict(action="approve",revision=1)).json()["status"] == "approved"
        assert owner.post(path,json=dict(action="edit",revision=2,body="Changed cargo terms")).json()["status"] == "draft"
        assert owner.post(path,json=dict(action="simulate",revision=3)).status_code == 400


def test_export_calculates_only_known_charge_difference(pilot, master_quote_file):
    with TestClient(pilot) as user:
        register(user,"Harbour Freight","sales@harbour.test")
        offer = submit_offer(user, master_quote_file.read_text(), publish=True)
        url = "/api/comparison/supplier-master/export.{}?arrival_date="+offer["values"]["Quotation_Received_Date"]
        book = load_workbook(BytesIO(user.get(url.format("xlsx")).content))
        assert book["Quotations"].auto_filter.ref
        assert book["Summary"]["C24"].value == '=IF(COUNT(C16,C19)=2,C19-C16,"Unconfirmed")'
        assert "Harbour Freight" in PdfReader(BytesIO(user.get(url.format("pdf")).content)).pages[0].extract_text()


def test_stricter_policy_after_approval_does_not_deadlock(pilot, master_quote_file):
    with TestClient(pilot) as user:
        register(user,"Strict Pilot","manager@strict.test")
        p = submit_offer(user, master_quote_file.read_text())
        url = "/api/destination-proposals/"+p["id"]
        assert user.post(url+"/approve").is_success
        assert user.put("/api/company/setup", json={"strictness":"strict"}).is_success
        assert user.post(url+"/import").status_code == 400
        assert user.post("/api/company/reviews/"+p["id"], json={"reason":"Identity checked"}).is_success
        assert user.post(url+"/import").is_success


def test_history_speed_uses_only_observed_reply_times():
    from freight_agent.services.performance import reply_speed
    reply = [{"received_at":"2026-12-10T12:00:00+00:00"}]
    assert reply_speed([], reply) is None
    assert reply_speed(["2026-12-10T00:00:00+00:00"],reply) == 75
    assert reply_speed(["2026-12-11T00:00:00+00:00"],reply) is None


def test_partial_history_reports_coverage_without_fabricating_speed():
    from freight_agent.services.performance import scores, DEFAULT
    result = scores([dict(completeness=100,price=80,consistency=100,efficiency=100)]*3, DEFAULT)
    assert result["score"] == 93.75
    assert result["coverage"] == 80 and result["metrics"]["speed"]["value"] is None


def test_only_explicitly_permitted_company_warnings_can_be_reviewed(pilot, master_quote_file):
    with TestClient(pilot) as owner:
        register(owner,"Exceptions","desk@buyer.test")
        base = "field_key,label,data_type,applies_to,required,request_if_missing,override_allowed,allowed_values\n"
        for allowed in ("false","true"):
            rules = base+f"payment_terms,Payment terms,text,all,true,true,{allowed},Net 60\n"
            assert upload(owner,"requirements",rules,apply=True).is_success
            p = submit_offer(owner,master_quote_file.read_text().replace("BALTIC-001", "REF-"+allowed))
            assert "Payment_Terms" in p["uncertain"]
            path="/api/company/exceptions/"+p["id"]
            result = owner.post(path,json=dict(reason="Net 30 contract checked",field="Payment_Terms"))
            assert result.status_code == (200 if allowed=="true" else 400)
            if allowed=="true":
                assert owner.post("/api/destination-proposals/"+p["id"]+"/approve").is_success


def test_demo_history_changes_with_supplier_selection(pilot):
    with TestClient(pilot) as demo:
        data = demo.get("/api/guided-demo").json()
        assert len(data["history"]) == 3
        assert data["history"][0]["rows"][0]["amount"] == 2520
        assert data["history"][0]["score"] is not None
        assert data["history"][1]["score"] < data["history"][0]["score"]


def test_ai_rfq_uses_only_approved_questions(pilot, fake_llm):
    with TestClient(pilot) as user:
        register(user,"AI Requests","worker@rate.test")
        assert upload(user,"suppliers","supplier_id,name,email,origin,destination,mode,status\n"
            "S1,Sol Rail,rfq@sol.test,Baku,Hamburg,rail,approved\n",apply=True).is_success
        fake_llm.responses["RFQ_DRAFT"] = {"questions":["equipment","pickup"]}
        result=user.post("/api/company/commercial/rfq",json=dict(reference="RAIL1",origin="Baku",
            destination="Hamburg",cargo="Steel",quantity="5 tonnes",mode="rail"))
        draft=result.json()["drafts"][0]
        assert "available equipment" in draft["body"] and draft["generation"]=="AI-assisted"


def test_rfq_reference_does_not_link_a_different_mode(pilot, master_quote_file):
    with TestClient(pilot) as owner:
        register(owner, "Mode Matching", "owner@mode.test")
        suppliers="supplier_id,name,email,origin,destination,mode,status\nA,Air One,a@air.test,Baku,Hamburg,air,approved\n"
        assert upload(owner,"suppliers",suppliers,apply=True).is_success
        request = dict(reference="AIR-100", origin="Baku", destination="Hamburg", mode="air",
                       quantity="1 tonne",cargo="General cargo")
        assert owner.post("/api/company/commercial/rfq",json=request).is_success
        p = submit_offer(owner,master_quote_file.read_text()+"\nRFQ: AIR-100\n",publish=True)
        report = owner.get("/api/comparison/supplier-master").json()
        assert report["quotes"][0]["request_id"] is None
        assert "transport" in p["request_attention"]


def test_three_rounds_of_verified_mail_yield_reproducible_rankings(pilot, master_quote_file, fake_llm):
    from test_professor_pilot import _mail
    from freight_agent.services.gmail_sync import read_one_queued_message
    with TestClient(pilot) as user:
        identity=register(user,"Performance Pilot","audit@performance.test")
        folder=pilot.state.settings.company_pilot_dir/identity["company_id"]
        settings=pilot.state.settings.model_copy(update=dict(company_scope=identity["company_id"],
            database_url=f"sqlite:///{folder/'workspace.db'}",workspace_dir=folder/"files",
            supplier_master_csv_path=folder/"Supplier_Master_Database.csv"))
        suppliers=("supplier_id,name,email,origin,destination,mode,status\n"
                   "A,Aster Freight,a@a.test,Baku,Hamburg,ocean,approved\n"
                   "B,Boreal Freight,b@b.test,Baku,Hamburg,ocean,approved\n")
        assert upload(user,"suppliers",suppliers,apply=True).is_success
        for sequence in range(3):
            ref=f"SAMPLE-{sequence}"
            assert user.post(f"/api/comparison/decisions?arrival_date={DAY}",json=dict(action="create_shipment",
                reference=ref,origin="Baku",destination="Hamburg",cargo_description="General cargo")).is_success
            for carrier,amount,address in (("Aster",1200,"a@a.test"),("Boreal",1500,"b@b.test")):
                key=f"{carrier}-{sequence}"
                quote=master_quote_file.read_text().replace("Baltic",carrier).replace("BALTIC-001",key).replace("1200",str(amount))
                quote+="\nEquipment Type: 40HC\nFuel Type: Marine\nFuel Surcharge: None\nAdditional Charges: None\n"
                _mail(settings,key,key,address,"RFQ: "+ref,quote)
                assert read_one_queued_message(settings)
                record=user.get("/api/destination-proposals").json()[0]
                assert record["supplier_verification"]=="approved"
                for operation in ("approve","import"):
                    assert user.post(f"/api/destination-proposals/{record['id']}/{operation}").is_success
        groups=user.get("/api/comparison/supplier-master").json()["groups"]
        assert len(groups)==3 and all(g["recommended_quote_id"] for g in groups)
        for question in ("Which offer should I choose?", "Compare matching suppliers"):
            answer = user.post("/api/supplier-intelligence/query",json={"question":question}).json()
            assert "Aster Freight" in answer["answer"] and "1200" in answer["answer"]
        result=user.get("/api/company/performance").json()
        assert [(r["name"],r["score"]) for r in result["suppliers"]] == [
            ("Aster Freight",100),("Boreal Freight",93.75)]
        fake_llm.responses["PERFORMANCE_FACTS"]={"observation_ids":[1,0,2,3]}
        detail=user.post("/api/company/performance/explain",json={"supplier_id":"B","country":"","route":""})
        assert detail.is_success
        assert detail.json()["source"]=="AI summary"
        assert "80" in detail.json()["lines"][0]


def test_history_counts_present_company_requirements_only_for_applicable_mode(pilot, master_quote_file):
    with TestClient(pilot) as owner:
        register(owner, "Intake Audit", "owner@intake.test")
        rules = (
            "field_key,label,data_type,applies_to,required,request_if_missing,override_allowed\n"
            "destination_fee,Destination handling,money,all,true,true,false\n"
            "additional_charges,Additional charges,text,ocean,true,true,false\n"
            "air_waybill,Air waybill,text,air,true,true,false\n"
        )
        assert upload(owner, "requirements", rules, apply=True).is_success
        proposal = submit_offer(owner, master_quote_file.read_text() + "Additional Charges: None\n")
        assert proposal["missing"] == ["Destination_Handling_Fee"]
        supplier, = owner.get("/api/company/performance").json()["suppliers"]
        # 14 default fields, one answered and one missing custom requirement.
        assert supplier["history"][0]["completeness"] == 100 * 15 / 16


def test_demo_archive_contains_separate_currency_and_unconfirmed_cases(pilot):
    with TestClient(pilot) as demo:
        report = demo.get("/api/guided-demo/archive").json()
        assert len(report["requests"]) == 30
        offers = [o for r in report["requests"] for o in r["offers"]]
        assert len(offers) == 120
        assert len({o["supplier"] for o in offers}) == 20
        assert sum(bool(o["question"]) for o in offers) == 45
        assert sum(bool(o["reply"]) for o in offers) == 35
        assert sum(bool(r["recommended"]) for r in report["requests"]) == 20
        for r in report["requests"]:
            for o in r["offers"]:
                if o["currency"] != r["currency"] or o["fee"] is None or o["issue"]:
                    assert o["total"] is None and r["recommended"] != o["supplier"]
            if r["recommended"]:
                rows = [o for o in r["offers"] if o["total"] is not None]
                assert len(rows) >= 2
                assert min(rows, key=lambda o: o["total"])["supplier"] == r["recommended"]
        assert demo.get("/api/guided-demo").json()["stage"] == "review"


def test_company_brand_in_unicode_workbook_and_pdf(pilot, master_quote_file):
    with TestClient(pilot) as user:
        name = "Əə Ğğ İı Öö Şş Üü Çç Перевозки"
        register(user, name, "test@unicode.test")
        offer = submit_offer(user, master_quote_file.read_text(), publish=True)
        url = "/api/comparison/supplier-master/export.{}?arrival_date=" + offer["values"]["Quotation_Received_Date"]
        book = load_workbook(BytesIO(user.get(url.format("xlsx")).content))
        assert book["Summary"]["B3"].value == name
        from freight_agent.services.commercial import report_font
        if report_font() != "Helvetica":
            pdf = PdfReader(BytesIO(user.get(url.format("pdf")).content))
            assert name in pdf.pages[0].extract_text()


def test_company_assistant_answers_with_recorded_terms(pilot, master_quote_file):
    with TestClient(pilot) as owner:
        register(owner, "Freight Answers", "owner@answers.test")
        submit_offer(owner, master_quote_file.read_text(), publish=True)
        for question in ("Show payment terms", "What are the payment terms for Baltic Freight?", "Какие условия оплаты?"):
            answer = owner.post("/api/supplier-intelligence/query", json={"question":question}).json()
            assert "Baltic Freight" in answer["answer"] and "Net 30" in answer["answer"]


def test_assistant_maps_indirect_questions_to_grounded_records(pilot, master_quote_file, fake_llm):
    with TestClient(pilot) as owner:
        register(owner, "Answer Routing", "owner@routing.test")
        submit_offer(owner, master_quote_file.read_text(), publish=True)
        fake_llm.responses["FREIGHT_QUESTION"] = {"intent":"price"}
        result = owner.post("/api/supplier-intelligence/query",json={"question":"How much did Baltic Freight ask for?"}).json()
        assert "1200" in result["answer"] and "USD" in result["answer"]
        assert "40HC" in result["answer"]
        assert "unconfirmed" in result["answer"].lower()


@pytest.fixture()
def recovery(settings, tmp_path, monkeypatch):
    from freight_agent.services import password_reset
    sent = []
    monkeypatch.setattr(password_reset, "deliver", lambda settings, address, code: sent.append((address, code)))
    app = create_app(settings.model_copy(update={
        "company_pilot_enabled": True, "company_pilot_dir": tmp_path / "companies",
        "company_gmail_enabled": True, "company_gmail_send_enabled": True,
        "company_gmail_background_enabled": False,
    }))
    with TestClient(app) as client:
        register(client, "North Cargo", "owner@example.test")
        yield client, sent, app.state.company_registry


def test_recovery(recovery):
    client, sent, registry = recovery
    email = {"email": "owner@example.test"}
    session = client.cookies.get(COOKIE)
    request = "/api/company/password/request"
    reset = "/api/company/password/reset"
    unknown = client.post(request, json={"email":"unknown@example.test"})
    assert not sent
    response = client.post(request, json=email)
    assert response.status_code == unknown.status_code == 202
    assert response.json() == unknown.json() == {"ok":True}
    client.post(request, json=email)
    assert len(sent) == 1 and sent[0][0] == email["email"]
    code = sent[0][1]
    body = dict(email, password="My replacement password", code=code)
    assert client.post(reset, json=dict(body, code=str((int(code)+1)%100000000).zfill(8))).status_code == 400
    assert client.post(reset, json=body).status_code == 200
    assert client.post(reset, json=body).status_code == 400
    client.cookies.set(COOKIE, session)
    assert not client.get("/api/company/status").json().get("identity")
    assert client.post("/api/company/login", json=dict(email,password=PASSWORD)).status_code >= 400
    assert client.post("/api/company/login", json=dict(email,password=body["password"])).status_code == 200


@pytest.mark.parametrize("condition", ["requested=requested-601", "attempts=5"])
def test_recovery_limits(recovery, condition):
    client, sent, registry = recovery
    email = {"email":"owner@example.test"}
    client.post("/api/company/password/request", json=email)
    with registry.transaction(write=True) as db:
        db.execute("UPDATE password_resets SET " + condition)
    body = dict(email, code=sent[0][1], password="New password for owner")
    assert client.post("/api/company/password/reset", json=body).status_code == 400


def test_recovery_delivery_failure(recovery, monkeypatch):
    from freight_agent.services import password_reset
    client, sent, registry = recovery

    def fail(settings, address, code):
        sent.append(code)
        raise TimeoutError()

    monkeypatch.setattr(password_reset, "deliver", fail)
    email = {"email": "owner@example.test"}
    assert client.post("/api/company/password/request", json=email).status_code == 202
    body = dict(email, code=sent[0], password="New password for owner")
    assert client.post("/api/company/password/reset", json=body).status_code == 400


def test_recovery_gmail(settings, monkeypatch):
    import base64
    import json
    from email import message_from_bytes
    from unittest.mock import MagicMock
    from freight_agent.services import password_reset as service
    config = settings.model_copy(update={"company_scope":"owner", "enable_gmail_send":True})
    address = "owner@example.test"
    db = MagicMock()
    account = db.__enter__().query().filter_by().first.return_value
    account.email = address
    account.scopes_json = json.dumps([service.SEND_SCOPE])
    monkeypatch.setattr(service, "get_session", lambda settings: db)
    monkeypatch.setattr(service, "_read_credentials", lambda settings: object())
    gmail = MagicMock()
    monkeypatch.setattr(service, "build", gmail)
    users = gmail().users()
    profile = users.getProfile(userId="me").execute
    profile.return_value = {"emailAddress":"different@example.test"}
    with pytest.raises(ValueError, match="Mailbox mismatch"):
        service.deliver(config, address, "01234567")
    users.messages().send.assert_not_called()
    profile.return_value = {"emailAddress":address}
    service.deliver(config, address, "01234567")
    raw = users.messages().send.call_args.kwargs["body"]["raw"]
    message = message_from_bytes(base64.urlsafe_b64decode(raw))
    assert message["To"] == address
    assert message["X-Freight-Account"] == "password-reset"
    assert "01234567" in message.get_payload()


def test_single_workspace_login(pilot):
    with TestClient(pilot) as client:
        entry = client.get("/login", follow_redirects=False)
        assert entry.status_code == 303 and entry.headers["location"] == "/company"
        assert entry.headers["cache-control"] == "no-store"
        assert client.get("/company").headers["cache-control"] == "no-store"
        for path in ("/static/login.html", "/static/pages/login.js"):
            assert client.get(path).status_code == 404


def test_supplier_directory_identity_and_clarifications(pilot, master_quote_file):
    import csv
    from test_professor_pilot import _mail
    from freight_agent.services.gmail_sync import read_one_queued_message

    with TestClient(pilot) as user:
        identity = register(user, "Match", "owner@match.test")
        folder = pilot.state.settings.company_pilot_dir / identity["company_id"]
        master = folder / "Supplier_Master_Database.csv"
        settings = pilot.state.settings.model_copy(update=dict(company_scope=identity["company_id"],
            database_url=f"sqlite:///{folder/'workspace.db'}", workspace_dir=folder/"files",
            supplier_master_csv_path=master))
        assert upload(user, "suppliers", "supplier_id,name,email,status,aliases,tax_id\n"
                      "A,Meridian Global Cargo,desk@mgc.test,approved,Meridian Global,12345\n"
                      "B,Other Transport,desk@other.test,approved,,456\n", apply=True).is_success
        base = master_quote_file.read_text().replace("Baltic Freight", "Meridian Global Cargo")
        for suffix in ("", " LLC", " Ltd."):
            p = submit_offer(user, base.replace("Global Cargo", "Global Cargo" + suffix))
            assert p["values"]["Supplier_ID"] == "A"
            assert p["supplier_verification"] == "Unverified"
            assert p["status"] == "ready_for_approval"
        for index, (name, sender, expected) in enumerate([
            ("Meridian Global Cargo", "new@mgc.test", "matched"),
            ("MGC Logistics", "desk@mgc.test", "matched"),
            ("Meridian Global Cargo", "desk@other.test", "conflict"),
        ]):
            key = f"MATCH-{index}"
            _mail(settings, key, key, sender, "Freight quotation " + key,
                  base.replace("Meridian Global Cargo", name).replace("BALTIC-001", key))
            assert read_one_queued_message(settings)
            p = user.get("/api/destination-proposals").json()[0]
            assert p["supplier_match"]["status"] == expected
            if expected == "matched":
                assert p["values"]["Supplier_ID"] == "A"
        assert p["status"] == "needs_information"
        assert not user.post(f"/api/destination-proposals/{p['id']}/approve").is_success
        ambiguous = submit_offer(user, base.replace("Meridian Global Cargo", "MGC Logistics"))
        assert ambiguous["supplier_match"]["status"] == "conflict"
        url = f"/api/destination-proposals/{ambiguous['id']}/supplier"
        assert not user.post(url, json={"supplier_id": "B"}).is_success
        response = user.post(url, json={"supplier_id": "A", "remember": True})
        assert response.is_success, response.text
        assert response.json()["status"] == "ready_for_approval"
        assert submit_offer(user, base.replace("Meridian Global Cargo", "MGC Logistics").replace(
            "BALTIC-001", "NEW-1"))["values"]["Supplier_ID"] == "A"
        rules = ("field_key,label,data_type,applies_to,required,request_if_missing,override_allowed,aliases\n"
                 "destination_fee,Destination handling,money,all,true,true,false,Arrival handling|Arrival fee\n"
                 "internal_code,Internal code,text,all,true,false,false,\n")
        assert upload(user, "requirements", rules, apply=True).is_success
        quote = base.replace("Meridian Global Cargo", "Caspian Logistics").replace(
            "Destination City: Hamburg\nDestination Country: Germany", "Place of delivery: Hamburg, Germany"
        ).replace("Delivery Time:", "Estimated transit time:")
        p = submit_offer(user, quote)
        assert p["supplier_match"]["status"] == "created"
        assert set(p["missing"]) == {"Destination_Handling_Fee", "internal_code"}
        preview = user.get(f"/api/destination-proposals/{p['id']}").json()["clarification_preview"]
        assert len(preview) == 1 and "internal" not in preview[0].lower()
        more = submit_offer(user, quote + "\nArrival fee: 90\n")
        assert more["missing"] == ["internal_code"]
        assert more["values"]["Supplier_ID"] == p["values"]["Supplier_ID"]
        with master.open() as source:
            rows = [r for r in csv.DictReader(source) if r["Supplier_Name"] == "Caspian Logistics"]
        assert len(rows) == 1 and not rows[0]["Quotation_ID"]

        manual = submit_offer(user, base.replace("BALTIC-001", "MANUAL-1"))
        assert len(manual["drafts"]) == 1
        assert manual["drafts"][0]["recipient"] == "desk@mgc.test"
        assert manual["drafts"][0]["status"] == "draft"
        mail = user.get("/api/destination-proposals/" + manual["id"]).json()
        assert "internal code" not in mail["clarification_preview"][0].lower()
        tax = submit_offer(user, base.replace("Meridian Global Cargo", "Different Trading Name") + "\nVÖEN: 12345")
        assert tax["values"]["Supplier_ID"] == "A"
        conflict = submit_offer(user, base + "\nTax ID: 456")
        assert conflict["supplier_match"]["status"] == "conflict" and not conflict["drafts"]

def test_procurement_workspace_excludes_resale_even_for_legacy_accounts(pilot):
    with TestClient(pilot) as user:
        profile = dict(name="Orchid Freight", administrator="Owner", email="office@orchid.test",
                       country="Azerbaijan", timezone="Asia/Baku", language="en", currency="USD",
                       business_type="forwarding", password=PASSWORD)
        assert user.post("/api/company/register", json=profile).is_success
        path = "/api/company/commercial"
        assert user.get(path).json() == {"drafts": [], "simulate": True}
        assert not user.post(path+"/offer", json={"recipient":"buyer@example.test"}).is_success
        assert not user.get(path+"/sold.pdf").is_success


def test_preferred_language_persists_for_new_requests(pilot, fake_llm):
    with TestClient(pilot) as user:
        register(user,"Localized","owner@localized.test")
        assert upload(user,"suppliers","supplier_id,name,email,origin,destination,mode,status\n"
            "S1,Sol Rail,rfq@sol.test,Baku,Hamburg,rail,approved\n",apply=True).is_success
        assert user.put("/api/company/language",json={"language":"xx"}).status_code == 422
        fake_llm.responses["RFQ_DRAFT"] = {"questions":["pickup"]}
        for lang, question in [("ru","Когда возможен"), ("az","Yükü ən tez")]:
            assert user.put("/api/company/language",json={"language":lang}).is_success
            assert user.get("/api/session").json()["language"] == lang
            result=user.post("/api/company/commercial/rfq",json=dict(reference="RAIL-"+lang,origin="Baku",
                destination="Hamburg",cargo="Steel",quantity="5 tonnes",mode="rail"))
            assert question in result.json()["drafts"][0]["body"]


@pytest.mark.parametrize("has_request", [False, True])
def test_comparison_followup_local_only(pilot, master_quote_file, has_request):
    from test_professor_pilot import _mail
    from freight_agent.services.gmail_sync import read_one_queued_message

    with TestClient(pilot) as user:
        identity = register(user, "Followup", "owner@followup.test")
        folder = pilot.state.settings.company_pilot_dir / identity["company_id"]
        settings = pilot.state.settings.model_copy(update=dict(company_scope=identity["company_id"],
            database_url=f"sqlite:///{folder/'workspace.db'}", workspace_dir=folder/"files",
            supplier_master_csv_path=folder/"Supplier_Master_Database.csv"))
        assert user.get("/api/destination-proposals").is_success
        _mail(settings,"q1","thread1","sales@freight.test","Quote",master_quote_file.read_text())
        assert read_one_queued_message(settings)
        p=user.get("/api/destination-proposals").json()[0]
        for operation in ("approve","import"):
            result=user.post(f"/api/destination-proposals/{p['id']}/{operation}")
            assert result.is_success,result.text
        row=user.get("/api/comparison/supplier-master").json()["quotes"][0]
        assert "RFQ:" in row["followup_preview"]["body"]
        assert "BALTIC-001" in row["followup_preview"]["body"]
        assert "total" in row["followup_preview"]["body"]
        url="/api/comparison/followup"
        payload={"quotation_id":row["Quotation_ID"]}
        res=user.post(url,json=payload)
        assert res.is_success,res.text
        assert user.post(url,json=payload).json()==res.json()
        draft=user.get("/api/supplier-email-drafts/"+res.json()["id"]).json()
        assert draft["recipient"]=="sales@freight.test" and draft["status"]=="draft"
        assert not draft["gmail_draft_id"] and not draft["sent_message_id"]
        assert not user.post(url,json={"quotation_id":"unknown"}).is_success
        from freight_agent.db.engine import get_session
        from freight_agent.db.models import SupplierEmailDraftRow, utcnow_iso
        with get_session(settings) as session:
            sent=session.get(SupplierEmailDraftRow,draft["id"])
            sent.status="sent"
            sent.sent_at=utcnow_iso()
            sent.gmail_thread_id="new-thread"
            sent.sent_message_id="outbound"
            session.commit()
        if has_request:
            result = user.post(f"/api/comparison/decisions?arrival_date={DAY}", json={
                "action":"create_shipment", "reference":"RFQ-2026-001", "origin":"Baku",
                "destination":"Hamburg", "cargo_description":"General cargo"})
            assert result.is_success,result.text
        _mail(settings,"reply1","new-thread","sales@freight.test","Re: "+draft["subject"],"Hello,\nRFQ: [RFQ-2026-001]\nThank you.",reply=True)
        assert read_one_queued_message(settings)
        offer=user.get("/api/comparison/supplier-master").json()["quotes"][0]
        assert offer["supplier_reply"]["rfq"]=="RFQ-2026-001"
        assert bool(offer["request_id"]) is has_request
        assert offer["confirmed_total"] is None
        assert user.get("/api/supplier-email-drafts/"+res.json()["id"]).json()["resolution_status"]=="follow_up_required"
        def pending():
            return [d for d in user.get("/api/supplier-email-drafts").json() if d["status"]=="draft"]
        follow, = pending()
        assert "RFQ-2026-001" in follow["body"] and "original request number" not in follow["body"]
        assert "total" in follow["body"] and follow["gmail_thread_id"]=="new-thread"
        assert user.post(url,json=payload).json()["id"]==follow["id"]
        from freight_agent.services.gmail_sync import process_inbound_reply
        assert process_inbound_reply(settings,"reply1")=="reply_processed"
        _mail(settings,"reply2","new-thread","another@freight.test","Re: "+draft["subject"],"RFQ: [WRONG]",reply=True)
        assert read_one_queued_message(settings)
        assert user.get("/api/comparison/supplier-master").json()["quotes"][0]["supplier_reply"]["rfq"]=="RFQ-2026-001"

        assert len(pending())==1
        for index,answer in enumerate(["Thanks, checking.", "- **Final all-in shipment total:** USD 1450.00\n- Fuel is subject to a weekly index.\n- Duties excluded."]):
            with get_session(settings) as session:
                sent=session.get(SupplierEmailDraftRow,follow["id"])
                sent.status="sent"
                sent.sent_at=utcnow_iso()
                sent.sent_message_id=f"outbound-{index}"
                session.commit()
            _mail(settings,f"more-{index}","new-thread","sales@freight.test",follow["subject"],answer,reply=True)
            assert read_one_queued_message(settings)
            if index==0:
                follow, = pending()
        assert not pending()
        row=user.get("/api/comparison/supplier-master").json()["quotes"][0]
        assert row["supplier_reply"]["shipment_total"]=="1450.00"
        assert row["supplier_reply"]["variable_charges"]==["Fuel is subject to a weekly index."]
        assert row["supplier_reply"]["exclusions"]==["Duties excluded."]
        assert "review_total" in row["ranking_blockers"]
        assert row["supplier_reply"]["total_evidence"]=="Final all-in shipment total: USD 1450.00"
        assert row["confirmed_total"] is None


def test_comparison_reference_ambiguity():
    from freight_agent.services.comparison_followup import reply_reference
    assert reply_reference("RFQ: A-1\nRFQ: B-2") is None
    assert reply_reference("Hello\n> RFQ: [OLDER]") is None
    assert reply_reference("RFQ: [missing bracket") is None
    assert reply_reference("RFQ: A-1")=="A-1"
