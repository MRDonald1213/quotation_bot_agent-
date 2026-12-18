"""One anonymized-style freight route, exercised through mailbox, review and comparison."""
from __future__ import annotations

import csv
import hashlib
import json
from io import BytesIO
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter, sleep

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from freight_agent.api.app import create_app
from freight_agent.config import Settings
from freight_agent.db.engine import get_session
from freight_agent.db.models import (AuditEventRow, GmailAccountRow, GmailAttachmentRow, GmailMessageRow,
                                     SupplierEmailDraftRow, utcnow_iso)
from freight_agent.domain.exceptions import ValidationFailureError
from freight_agent.services import destination_proposals as proposals
from freight_agent.services.comparison import compare_supplier_master_quotes
from freight_agent.services.gmail_drafts import approve_draft, list_drafts
from freight_agent.services.gmail_sync import gmail_inbox, process_inbound_reply, read_one_queued_message


PILOT_QUOTES = {
    "NORTH-01": ("North Transit", "north", "1200", "5 days", "None"),
    "COAST-01": ("Coastal Freight", "coastal", "1100", None,
                 "Only additional charges: Documentation: USD 200 per 40HC container"),
    "BUDGET-01": ("Budget Cargo", "budget", "800", "7 days", "Destination fees to be advised"),
    "COAST-02": ("Coastal Freight", "coastal", "1350", None, "None"),
}


def _mail(settings, identifier, thread, sender, subject, body, *, reply=False, attachment=None):
    now = utcnow_iso()
    with get_session(settings) as session:
        if session.get(GmailAccountRow, "pilot") is None:
            session.add(GmailAccountRow(id="pilot", email="ops@example.test", status="connected",
                                       sync_after_at="2000-01-01", created_at=now, updated_at=now))
            session.flush()
        session.add(GmailMessageRow(id=identifier, gmail_message_id=identifier, gmail_thread_id=thread,
            account_id="pilot", sender=sender, subject=subject, body_text=body, sent_at=now,
            source_hash=identifier, created_at=now,
            classification="SUPPLIER_QUOTATION_REPLY" if reply else "NEW_QUOTATION",
            processing_status="queued"))
        session.flush()
        if attachment:
            name, content = attachment
            folder = settings.workspace_dir / "pilot_attachments"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / name
            path.write_text(content, encoding="utf-8")
            session.add(GmailAttachmentRow(id=f"attachment-{identifier}", message_id=identifier,
                gmail_attachment_id=identifier, filename=name, mime_type="text/plain",
                size_bytes=path.stat().st_size, source_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                stored_path=str(path), created_at=now))
        session.commit()


def _offer(reference, validity):
    supplier, _, price, delivery, charges = PILOT_QUOTES[reference]
    return "\n".join([
        f"Supplier Name: {supplier}", f"Quotation Reference: {reference}", "Origin City: Shenzhen",
        "Origin Country: China", "Destination City: Hamburg", "Destination Country: Germany",
        "Transport Mode: Ocean", "Cargo Type: General cargo", "Equipment Type: 40HC container",
        "Fuel Type: Marine fuel", "Service Type: Port to port", f"Quoted Price: {price}",
        "Currency: USD", "Pricing Basis: per 40HC container", f"Valid Until: {validity}",
        "Fuel Surcharge: Included in quoted price", f"Additional Charges: {charges}",
        "Payment Terms: Net 30", *([f"Delivery Time: {delivery}"] if delivery else []),
    ])


def run_pilot(settings: Settings, *, send_draft=None, link_reply=None) -> dict:
    """Run with the selected model in a fresh SQLite database and isolated supplier master."""
    validity = (date.today() + timedelta(days=60)).isoformat()
    original_master = Path(__file__).parents[2] / "mock_data" / "Supplier_Master_Database.csv"
    with original_master.open(encoding="utf-8-sig") as handle:
        headers = next(csv.reader(handle))
    with settings.project_supplier_master_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=headers)
        writer.writeheader()
        suppliers = {short: supplier for supplier, short, *_ in PILOT_QUOTES.values()}
        for short, supplier in suppliers.items():
            writer.writerow({"Supplier_ID": f"pilot-{short}", "Supplier_Name": supplier})
    start = perf_counter()
    for reference, (supplier, short, *_) in PILOT_QUOTES.items():
        thread = f"thread-{short}"
        offer = _offer(reference, validity)
        attachment = (f"{reference}.txt", offer) if reference == "COAST-01" else None
        body = "Please see our attached freight offer." if attachment else offer
        _mail(settings, reference, thread, f"{supplier} <{short}@example.test>",
              f"Freight quotation {reference}", body, attachment=attachment)
        assert read_one_queued_message(settings) == reference
    intake_seconds = perf_counter() - start
    extracted = {p.get("values", {}).get("Quotation_Reference"): p for p in proposals.list_proposals(settings)}
    assert set(extracted) == set(PILOT_QUOTES), [(p["status"], p.get("issues")) for p in extracted.values()]
    expected_required = {
        "Origin_City": "Shenzhen", "Origin_Country": "China", "Destination_City": "Hamburg",
        "Destination_Country": "Germany", "Transport_Mode": "Ocean", "Cargo_Type": "General cargo",
        "Currency": "USD", "Pricing_Basis": "per 40HC container", "Quotation_Valid_Until": validity,
        "Payment_Terms": "Net 30",
    }
    checks = 0
    for reference, (supplier, short, price, delivery, _) in PILOT_QUOTES.items():
        values = extracted[reference]["values"]
        expected = {**expected_required, "Quotation_Reference": reference, "Supplier_Name": supplier,
                    "Supplier_ID": f"pilot-{short}", "Quoted_Price": price, "Delivery_Time": delivery}
        for key, value in expected.items():
            assert values.get(key) == value, (reference, key, values.get(key), value)
            checks += 1
    initial = compare_supplier_master_quotes(settings, include_ready=True)
    assert {q["Quotation_Reference"] for q in initial["quotes"]} == {"NORTH-01", "BUDGET-01"}
    assert extracted["COAST-01"]["missing"] == ["Delivery_Time"]
    with get_session(settings) as session:
        draft = session.query(SupplierEmailDraftRow).filter_by(
            destination_proposal_id=extracted["COAST-01"]["id"]).one()
        assert json.loads(draft.requested_fields_json) == ["Delivery_Time"]
        assert draft.recipient == "coastal@example.test"
        draft_id = draft.id
    assert approve_draft(settings, draft_id)["status"] == "approved"
    if send_draft is not None:
        send_draft(draft_id)

    start = perf_counter()
    _mail(settings, "wrong-thread", "thread-north", "coastal@example.test",
          "Re: COAST-01", "Delivery Time: 2 days", reply=True)
    assert read_one_queued_message(settings) == "wrong-thread"
    _mail(settings, "ambiguous", "thread-coastal", "coastal@example.test",
          "Re: clarification", "Delivery Time: 8 days\n> Old quotation COAST-01", reply=True)
    assert read_one_queued_message(settings) == "ambiguous"
    inbox = {item["id"]: item for item in gmail_inbox(settings)}
    assert inbox["wrong-thread"]["processing_status"] == "reply_needs_linking"
    assert inbox["ambiguous"]["processing_status"] == "reply_needs_linking"
    assert {item["quote_reference"] for item in inbox["ambiguous"]["reply_link_options"]} >= {"COAST-01", "COAST-02"}
    assert proposals.get_proposal(settings, extracted["COAST-01"]["id"])["missing"] == ["Delivery_Time"]
    _mail(settings, "numbered", "thread-coastal", "Coastal Freight <coastal@example.test>",
          "Re: COAST-01", "The crossing for this offer takes 6 days.", reply=True)
    assert read_one_queued_message(settings) == "numbered"
    fixed = proposals.get_proposal(settings, extracted["COAST-01"]["id"])
    assert fixed["values"]["Delivery_Time"] == "6 days"
    assert fixed["reply_history"][0]["gmail_message_id"] == "numbered"
    if send_draft is not None:
        draft = next(item for item in list_drafts(settings) if item["id"] == draft_id)
        assert draft["resolution_status"] == "solved"
    assert process_inbound_reply(settings, "numbered") == "ready_for_approval"
    second_id = extracted["COAST-02"]["id"]
    assert proposals.get_proposal(settings, second_id)["missing"] == ["Delivery_Time"]
    status = (link_reply("ambiguous", second_id) if link_reply else
              process_inbound_reply(settings, "ambiguous", proposal_id=second_id))
    assert status == "ready_for_approval"
    assert proposals.get_proposal(settings, second_id)["values"]["Delivery_Time"] == "8 days"
    assert proposals.get_proposal(settings, fixed["id"])["values"]["Delivery_Time"] == "6 days"
    reply_seconds = perf_counter() - start
    with get_session(settings) as session:
        entries = session.query(AuditEventRow).filter_by(entity_id=fixed["id"], action="supplier_reply_processed").all()
        assert len(entries) == 1
        assert json.loads(entries[0].details_json)["gmail_message_id"] == "numbered"
        manual = session.query(AuditEventRow).filter_by(entity_id=second_id, action="supplier_reply_processed").one()
        assert json.loads(manual.details_json)["association"] == "manual"
    with pytest.raises(ValidationFailureError, match="Approve"):
        proposals.decide(settings, fixed["id"], "import")
    assert compare_supplier_master_quotes(settings)["quotes"] == []
    arrival = date.fromisoformat(fixed["values"]["Quotation_Received_Date"])
    ready = compare_supplier_master_quotes(settings, arrival, include_ready=True)
    assert len(ready["quotes"]) == 4
    assert {q["review_stage"] for q in ready["quotes"]} == {"ready_for_approval"}
    start = perf_counter()
    for item in extracted.values():
        assert proposals.decide(settings, item["id"], "approve")["status"] == "approved"
        assert proposals.decide(settings, item["id"], "import")["status"] == "imported"
        assert proposals.decide(settings, item["id"], "import")["status"] == "imported"
    report = compare_supplier_master_quotes(settings)
    quote_by_ref = {quote["Quotation_Reference"]: quote for quote in report["quotes"]}
    assert len(report["quotes"]) == 4
    manual_totals = {"NORTH-01": "1200", "COAST-01": "1300", "COAST-02": "1350", "BUDGET-01": None}
    assert {ref: quote["confirmed_total"] for ref, quote in quote_by_ref.items()} == manual_totals
    group, = report["groups"]
    assert group["lowest_price_quote_id"] == quote_by_ref["BUDGET-01"]["Quotation_ID"]
    assert group["lowest_confirmed_total_quote_id"] == quote_by_ref["NORTH-01"]["Quotation_ID"]
    assert group["recommended_quote_id"] == quote_by_ref["NORTH-01"]["Quotation_ID"]
    assert group["quotes_with_unknown_total"] == 1
    from freight_agent.services.daily_comparison import accept_offer, accepted_offers, findings
    daily = compare_supplier_master_quotes(settings, arrival, include_ready=True)
    assert len(daily["quotes"]) == 4
    assert "North Transit" in findings(daily)[0]
    winner = group["lowest_confirmed_total_quote_id"]
    accept_offer(settings, arrival, winner, "test operator")
    accept_offer(settings, arrival, winner, "test operator")
    assert accepted_offers(settings, arrival) == {winner}
    assert accepted_offers(settings, None) == {winner}
    with pytest.raises(ValidationFailureError):
        accept_offer(settings, arrival, quote_by_ref["COAST-01"]["Quotation_ID"], "test operator")
    return {"field_checks": checks, "confirmed_totals": manual_totals,
            "gmail_delivery": "simulated" if send_draft is not None else "skipped",
            "intake_seconds": round(intake_seconds, 2), "reply_seconds": round(reply_seconds, 2),
            "review_import_comparison_seconds": round(perf_counter() - start, 2)}


def test_professor_pilot(settings, tmp_path, fake_llm, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    settings = settings.model_copy(update={"supplier_master_csv_path": tmp_path / "Supplier_Master_Database.csv",
                                          "enable_gmail_send": True, "legacy_auth_required": True, "admin_username":"pilot","admin_password":"fixture-secret"})
    fake_llm.responses["You are a document classifier"] = {
        "is_freight_quote": True, "confidence": 0.99, "reason": "Pilot fixture",
        "document_type": "carrier_quote", "needs_human_review": False,
    }
    fake_llm.responses["The crossing for this offer takes 6 days."] = {"fields": [{
        "field": "Delivery_Time", "value": "6 days", "snippet": "The crossing for this offer takes 6 days.",
        "confidence": 0.99,
    }], "issues": []}
    fake_llm.responses["DESTINATION_SCHEMA"] = {"fields": [], "issues": []}
    gmail = MagicMock()
    drafts = gmail.users.return_value.drafts.return_value
    drafts.create.return_value.execute.return_value = {"id": "fake-draft"}
    drafts.send.return_value.execute.return_value = {"id": "fake-delivery"}
    gmail.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "payload": {"headers": [{"name": "Message-ID", "value": "<offer@example.test>"}]},
    }
    monkeypatch.setattr("freight_agent.services.gmail_send._read_credentials",
                        lambda _: SimpleNamespace(expired=False))
    monkeypatch.setattr("freight_agent.services.gmail_send.build", lambda *args, **kwargs: gmail)
    with TestClient(create_app(settings)) as client:
        assert client.post("/api/login",json={"username":"pilot","password":"fixture-secret"}).is_success
        def send_draft(draft_id):
            path = f"/api/supplier-email-drafts/{draft_id}/send"
            payload = {"password": "fixture-secret", "revision":client.get(path[:-5]).json()["revision"], "idempotency_key": "pilot-draft"}
            assert client.post(path, json={**payload, "password": ""}).status_code == 400
            result = client.post(path, json=payload)
            assert result.status_code == 200, result.text
            assert result.json()["sent_message_id"] == "fake-delivery"
            assert client.post(path, json=payload).json()["idempotent"] is True
            drafts.send.assert_called_once()
            from base64 import urlsafe_b64decode
            from email import message_from_bytes
            sent = drafts.create.call_args.kwargs["body"]["message"]
            mime = message_from_bytes(urlsafe_b64decode(sent["raw"]))
            assert sent["threadId"] == "thread-coastal"
            assert mime["Subject"] == "Re: Freight quotation COAST-01"
            assert mime["In-Reply-To"] == "<offer@example.test>"
            assert mime["References"] == "<offer@example.test>"

        def link_reply(message_id, proposal_id):
            result = client.post(f"/api/gmail/messages/{message_id}/process-reply",
                                 json={"proposal_id": proposal_id})
            assert result.status_code == 200, result.text
            path = f"/api/jobs/{result.json()['job']['id']}"
            deadline = perf_counter() + 5
            while perf_counter() < deadline:
                job = client.get(path).json()
                if job["status"] not in {"queued", "running"}:
                    assert job["status"] == "succeeded", job
                    return job["result"]["status"]
                sleep(0.01)
            pytest.fail("Reply analysis job did not complete")

        print(json.dumps(run_pilot(settings, send_draft=send_draft, link_reply=link_reply), sort_keys=True))
        report = client.get("/api/comparison/supplier-master")
        assert report.status_code == 200
        assert report.json()["groups"][0]["quotes_with_unknown_total"] == 1
        arrival = report.json()["quotes"][0]["Quotation_Received_Date"]
        daily = client.get("/api/comparison/supplier-master", params={"arrival_date": arrival})
        assert daily.status_code == 200
        assert daily.json()["quotes"]
        assert all(quote["Quotation_Received_Date"] == arrival for quote in daily.json()["quotes"])
        assert client.get("/api/comparison/supplier-master?arrival_date=2000-01-01").json()["groups"] == []
        exported = client.get("/api/comparison/supplier-master/export.xlsx", params={"arrival_date": arrival})
        assert exported.status_code == 200
        assert "Freight_Comparison_" in exported.headers["content-disposition"]
        budget = next(quote for quote in daily.json()["quotes"] if quote["Quotation_Reference"] == "BUDGET-01")
        filtered_params = {"arrival_date": arrival, "quotation_id": budget["Quotation_ID"]}
        filtered = client.get("/api/comparison/supplier-master", params=filtered_params)
        assert filtered.status_code == 200
        assert [quote["Quotation_Reference"] for quote in filtered.json()["quotes"]] == ["BUDGET-01"]
        assert filtered.json()["groups"] == []
        filtered_export = client.get("/api/comparison/supplier-master/export.xlsx", params=filtered_params)
        assert filtered_export.status_code == 200
        filtered_book = load_workbook(BytesIO(filtered_export.content))
        assert filtered_book["Summary"]["C9"].value == "Budget Cargo"
        assert filtered_book["Summary"]["D9"].value is None
        filtered_brief = client.get("/api/comparison/daily/briefing", params=filtered_params)
        assert filtered_brief.status_code == 200
        assert "No compatible pair" in filtered_brief.json()["lines"][0]
        workbook = load_workbook(BytesIO(exported.content))
        assert workbook.sheetnames == ["Summary", "Price Breakdown", "AI Recommendation", "Quotations"]
        summary = workbook["Summary"]
        assert summary["C5"].value.date().isoformat() == arrival
        assert summary["C5"].number_format == "dd.mm.yyyy"
        totals = next(row for row in summary.iter_rows(min_row=10) if row[1].value == "Confirmed total")
        assert [cell.value for cell in totals[2:]] == [
            float(offer["confirmed_total"]) if offer["confirmed_total"] is not None else None
            for offer in daily.json()["quotes"]
        ]
        assert all(cell.data_type == "n" for cell in totals[2:] if cell.value is not None)

        with get_session(settings) as session:
            completed = next(p for p in proposals.list_proposals(settings, refresh_routes=False)
                             if p["values"].get("Quotation_Reference") == "NORTH-01")
            now = utcnow_iso()
            session.add(SupplierEmailDraftRow(
                id="stale-draft", gmail_account_id="pilot", destination_proposal_id=completed["id"],
                draft_type="missing_information", requested_fields_json='["Delivery_Time"]',
                recipient="north@example.test", subject="Old transit question", body="Please confirm transit.",
                status="draft", created_at=now, updated_at=now,
            ))
            session.commit()
        draft = client.get("/api/supplier-email-drafts/stale-draft").json()
        assert draft["can_review"] is False
        assert client.post("/api/supplier-email-drafts/stale-draft/approve").status_code == 400

        def ask(question):
            response = client.post("/api/supplier-intelligence/query", json={"question": question})
            assert response.status_code == 200, response.text
            return response.json()

        assert ask("Hello")["answer"].startswith("Hello!")
        assert {row["reference"]: row["value"] for row in ask("Show payment terms")["details"]} == {
            reference: "Net 30" for reference in PILOT_QUOTES
        }
        comparison, = ask("Compare matching suppliers")["details"]
        assert "North Transit, USD 1200" in comparison["value"]
        assert "Budget Cargo, USD 800" in comparison["value"]
        assert "Offers with an unconfirmed total: 1" in comparison["value"]
        gap, = ask("Find missing supplier information")["details"]
        assert gap["reference"] == "BUDGET-01"
        assert "Total cost unconfirmed" in gap["value"]


def test_reply_matching_single_thread_and_unknown_explicit_reference():
    from freight_agent.services.reply_matching import ReplyTarget, match_reply

    target = ReplyTarget("intake", "Coastal Freight", "COAST-01", "thread",
                         "sales@example.test", proposal_id="proposal")
    sibling = ReplyTarget("other-intake", "Coastal Freight", "COAST-02", "old-thread",
                          "pricing@example.test", proposal_id="older", linkable=False)
    message = GmailMessageRow(sender="sales@example.test", gmail_thread_id="thread",
                              subject="Re: our offer", body_text="Delivery Time: 6 days")
    assert match_reply(message, [target]) == target
    assert match_reply(message, [target, sibling]) is None
    message.body_text = "Quotation Reference: COAST-99\nDelivery Time: 6 days"
    assert match_reply(message, [target]) is None
    message.subject = "Re: COAST-010"
    message.body_text = ""
    assert match_reply(message, [target, sibling]) is None


def test_optional_omissions_and_invented_values_do_not_block_review(settings, fake_llm):
    fake_llm.responses["DESTINATION_SCHEMA"] = {
        "fields": [{"field": "Origin_Port", "value": "Imaginary port",
                    "snippet": "Origin City: Shenzhen", "confidence": .99}],
        "issues": ["Cargo weight was not stated."],
    }
    result = proposals.extract(settings, [
        {"name": "Origin_City", "type": "text", "required": True},
        {"name": "Origin_Port", "type": "text", "required": False},
    ], "Origin City: Shenzhen")
    assert result["values"]["Origin_City"] == "Shenzhen"
    assert not result["values"].get("Origin_Port")
    assert not result["missing"]
    assert not result["issues"]
    assert "Ungrounded or invalid value: Origin_Port" in result["model_notes"]


def test_service_scope_cannot_fill_missing_delivery_time(settings, fake_llm):
    fake_llm.responses["DESTINATION_SCHEMA"] = {"fields": [
        {"field": "Delivery_Time", "value": "Port to port", "snippet": "Service Type: Port to port",
         "confidence": 0.99},
    ], "issues": []}
    result = proposals.extract(settings, [{"name": "Delivery_Time", "type": "text", "required": True}],
                               "Service Type: Port to port")
    assert result["values"]["Delivery_Time"] is None
    assert result["missing"] == ["Delivery_Time"]
    assert not result["issues"]
