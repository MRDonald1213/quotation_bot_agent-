"""One anonymized-style freight route, exercised through mailbox, review and comparison."""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from time import perf_counter, sleep

import pytest
from fastapi.testclient import TestClient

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
    assert group["quotes_with_unknown_total"] == 1
    return {"field_checks": checks, "confirmed_totals": manual_totals,
            "gmail_delivery": "simulated" if send_draft is not None else "skipped",
            "intake_seconds": round(intake_seconds, 2), "reply_seconds": round(reply_seconds, 2),
            "review_import_comparison_seconds": round(perf_counter() - start, 2)}


def test_professor_pilot(settings, tmp_path, fake_llm, monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    settings = settings.model_copy(update={"supplier_master_csv_path": tmp_path / "Supplier_Master_Database.csv",
                                          "enable_gmail_send": True})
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
    monkeypatch.setattr("freight_agent.services.gmail_send._read_credentials",
                        lambda _: SimpleNamespace(expired=False))
    monkeypatch.setattr("freight_agent.services.gmail_send.build", lambda *args, **kwargs: gmail)
    with TestClient(create_app(settings)) as client:
        def send_draft(draft_id):
            path = f"/api/supplier-email-drafts/{draft_id}/send"
            payload = {"confirmation": "SEND", "idempotency_key": "pilot-draft"}
            assert client.post(path, json={**payload, "confirmation": "NO"}).status_code == 400
            result = client.post(path, json=payload)
            assert result.status_code == 200, result.text
            assert result.json()["sent_message_id"] == "fake-delivery"
            assert client.post(path, json=payload).json()["idempotent"] is True
            drafts.send.assert_called_once()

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
