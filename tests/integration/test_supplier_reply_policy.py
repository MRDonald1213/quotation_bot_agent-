"""Exercise the actual Gmail reader, but with a temporary database and the fake model."""
import base64
import json

import pytest

from freight_agent.db.engine import get_session
from freight_agent.db.models import AuditEventRow, GmailAccountRow, GmailMessageRow, SupplierEmailDraftRow, utcnow_iso
from freight_agent.services import destination_proposals, gmail_drafts, gmail_sync

NUMBERED = """Hello,

Sorry we didn't list these details separately. For quotation NBL-9416 from Osaka to Hamburg:

1. Freight rate: 3,040.00
2. Currency: EUR
3. Pricing unit: Per ULD LD3 container

Kind regards,
Nami Bridge Logistics"""
REQUIRED = {"should_create_draft": True, "category": "DRAFT_REQUIRED", "confidence": .96,
            "reason": "The offer still needs a delivery time."}


def read(settings, body, key="answer", subject="Re: NBL-9416"):
    now = utcnow_iso()
    with get_session(settings) as session:
        if not session.get(GmailAccountRow, "account"):
            session.add(GmailAccountRow(id="account", email="buyer@example.test", status="connected",
                        sync_after_at="2000-01-01", created_at=now, updated_at=now))
            session.flush()
        classification, _, _ = gmail_sync._classify_supplier_message(subject, body, [])
        session.add(GmailMessageRow(id=key, gmail_message_id=key, gmail_thread_id="thread",
            account_id="account", sender="sales@example.test", subject=subject, body_text=body,
            sent_at=now, source_hash=key, created_at=now, classification=classification,
            processing_status="queued" if classification != "NON_QUOTATION" else "ignored"))
        session.commit()
    if classification != "NON_QUOTATION":
        assert gmail_sync.read_one_queued_message(settings) == key
    with get_session(settings) as session:
        return session.get(GmailMessageRow, key).processing_status


def start(settings, master_quote_file, *, all_fields=False, partial=False, sent=True):
    body = master_quote_file.read_text().replace("BALTIC-001", "NBL-9416").replace("Baku", "Osaka")
    body = body.replace("Quoted Price: 1200\n", "").replace("USD", "EUR")
    if all_fields:
        body = body.replace("Currency: EUR\nPricing Basis: per 40HC container\n", "")
    if partial:
        body = body.replace("Delivery Time: 12 days\n", "")
    assert read(settings, body, "quote", "Freight quotation NBL-9416") == "needs_information"
    with get_session(settings) as session:
        draft = session.query(SupplierEmailDraftRow).one()
        assert "freight rate" in draft.body
        if sent:
            draft.status, draft.sent_at, draft.sent_message_id = "sent", utcnow_iso(), "outbound"
            draft.approved_recipient, draft.immutable_approved_body = draft.recipient, draft.body
        key = draft.id
        session.commit()
        return key


@pytest.mark.parametrize("body,all_fields", [
    (NUMBERED, True), (NUMBERED, False),
    ("Freight Rate (NBL-9416, Osaka to Hamburg): EUR 3,040.00 per ULD LD3 container unit, excluding surcharges.", True),
    ("Freight Rate: EUR 3,040.00 per LD3 ULD container.", True),
])
def test_supplier_answers_rate_only_once(settings, master_quote_file, body, all_fields):
    key = start(settings, master_quote_file, all_fields=all_fields)
    assert read(settings, body + "\n> Freight rate: EUR 1,020 per kg") == "ready_for_approval"
    assert gmail_sync.process_inbound_reply(settings, "answer") == "ready_for_approval"
    proposal, = destination_proposals.list_proposals(settings)
    assert not proposal["missing"] and len(proposal["reply_history"]) == 1
    assert proposal["values"]["Quoted_Price"] == "3040.00"
    assert proposal["evidence"]["Quoted_Price"] in body
    assert proposal["values"]["Currency"] == "EUR"
    if all_fields:
        assert "ULD" in proposal["values"]["Pricing_Basis"]
    else:
        assert proposal["values"]["Pricing_Basis"] == "per 40HC container"
    draft, = gmail_drafts.list_drafts(settings)
    assert draft["id"] == key and draft["resolution_status"] == "solved"


@pytest.mark.parametrize("human", [True, False])
def test_only_untouched_followup_is_retired(settings, master_quote_file, human):
    key = start(settings, master_quote_file, sent=False)
    if human:
        draft = gmail_drafts.get_draft(settings, key)
        gmail_drafts.save_draft(settings, key, draft["recipient"], "", draft["subject"], "My own draft")
    assert read(settings, NUMBERED) == "ready_for_approval"
    draft, = gmail_drafts.list_drafts(settings)
    assert draft["status"] == ("draft" if human else "cancelled")
    if human:
        assert draft["body"] == "My own draft"


@pytest.mark.parametrize("reply", [
    "Thanks, noted.\n\nOn Monday, the buyer wrote:\nFreight rate: EUR 520.00 per kg",
    "Hello, thanks for the update.",
    "Automatic reply: I am out of the office.\nFreight rate: EUR 500.00 per kg",
    "FYI only: no action needed.",
    "Your payment receipt: EUR 3,040.00",
    "Get our exclusive offer now! Unsubscribe",
    "Our weekly newsletter on freight rate changes",
    "This is an automated notification.",
    "Thanks!\n-- \nFreight rate: EUR 1,020 per kg",
])
def test_routine_reply_never_reopens_sent_question(settings, master_quote_file, reply, fake_llm):
    start(settings, master_quote_file)
    fake_llm.responses["FREIGHT_DRAFT_DECISION"] = REQUIRED
    read(settings, reply)
    proposal, = destination_proposals.list_proposals(settings)
    assert proposal["missing"] == ["Quoted_Price"]
    draft, = gmail_drafts.list_drafts(settings)
    assert draft["resolution_status"] == "awaiting_reply"
    with get_session(settings) as session:
        assert session.query(AuditEventRow).filter_by(action="draft_decision").count()


@pytest.mark.parametrize("decision,allow", [
    (REQUIRED, True),
    ({**REQUIRED, "should_create_draft": "true"}, False),
    ({**REQUIRED, "category": "NO_DRAFT"}, False),
    ({**REQUIRED, "confidence": .25}, False),
    ({"unexpected": 1}, False),
    (TimeoutError(), False),
])
def test_partial_answer_gate(settings, master_quote_file, fake_llm, decision, allow):
    start(settings, master_quote_file, partial=True)
    fake_llm.responses["FREIGHT_DRAFT_DECISION"] = decision
    assert read(settings, NUMBERED) == "needs_information"
    proposal, = destination_proposals.list_proposals(settings)
    assert proposal["missing"] == ["Delivery_Time"]
    assert proposal["values"]["Quoted_Price"] == "3040.00"
    drafts = [d for d in gmail_drafts.list_drafts(settings) if d["status"] == "draft"]
    assert len(drafts) == int(allow)
    if allow:
        assert "transit" in drafts[0]["body"] and "freight rate" not in drafts[0]["body"]
    destination_proposals.process(settings, proposal["intake_id"])
    assert len([d for d in gmail_drafts.list_drafts(settings) if d["status"] == "draft"]) == int(allow)


def test_html_only_message_uses_new_body_not_history(settings, master_quote_file):
    start(settings, master_quote_file, all_fields=True)
    html = ('<div>1. <strong>Freight rate:</strong> 3,040.00</div><div>2. Currency: EUR</div>'
            '<div>3. Pricing unit: Per ULD LD3 container</div>'
            '<div class="gmail_quote">Freight rate: USD 120 per kg</div>')
    body = gmail_sync._body({"mimeType": "text/html", "body": {"data": base64.urlsafe_b64encode(html.encode()).decode()}})
    assert "USD" not in body
    assert read(settings, body) == "ready_for_approval"


@pytest.mark.parametrize("reply", [
    "Freight rate: EUR 1,500 per kg\nFreight rate: EUR 2,500 per kg",
    "Fuel surcharge: EUR 220 per ULD\nEquipment: 2 ULD\nShipment total: EUR 6,080",
    "We will send you the details tomorrow.",
    "Please check our earlier message.",
])
def test_no_progress_or_conflicting_answer_is_not_a_followup(settings, master_quote_file, reply, fake_llm):
    start(settings, master_quote_file)
    fake_llm.responses["FREIGHT_DRAFT_DECISION"] = REQUIRED
    assert read(settings, reply) == "needs_information"
    proposal, = destination_proposals.list_proposals(settings)
    assert "Quoted_Price" in proposal["missing"] + proposal["uncertain"]
    assert not proposal["draft_decision"]["should_create_draft"]
    assert len(gmail_drafts.list_drafts(settings)) == 1


@pytest.mark.parametrize("decision,allow", [
    (REQUIRED, True), ({"should_create_draft": True}, False),
    ({**REQUIRED, "should_create_draft": False, "category": "NO_DRAFT"}, False),
])
def test_nonstandard_new_message_has_its_own_gate(settings, master_quote_file, fake_llm, decision, allow):
    fake_llm.responses["FREIGHT_DRAFT_DECISION"] = decision
    body = master_quote_file.read_text().replace("Origin City: Baku\n", "")
    assert read(settings, body, "offer", "Freight quotation BALTIC-001") == "needs_information"
    assert len(gmail_drafts.list_drafts(settings)) == int(allow)


def test_unrecognized_previous_analysis_can_be_requeued(settings, master_quote_file):
    start(settings, master_quote_file)
    from freight_agent.db.models import DestinationProposalRow
    with get_session(settings) as session:
        row = session.query(DestinationProposalRow).one()
        data = json.loads(row.result_json)
        data["reply_history"] = [{"gmail_message_id": "answer", "text": NUMBERED.split("Kind regards")[0].rstrip("\n") + "\n", "updated_fields": []}]
        row.result_json = json.dumps(data)
        session.commit()
    assert read(settings, NUMBERED.rstrip()) == "ready_for_approval"
    proposal, = destination_proposals.list_proposals(settings)
    event, = proposal["reply_history"]
    assert event["previous_analysis"]["updated_fields"] == []
    assert event["updated_fields"] == ["Quoted_Price"]


def test_partial_deterministic_answer_survives_unavailable_model(settings, master_quote_file, fake_llm):
    start(settings, master_quote_file, partial=True)
    fake_llm.responses["DESTINATION_SCHEMA"] = TimeoutError()
    fake_llm.responses["FREIGHT_DRAFT_DECISION"] = REQUIRED
    assert read(settings, NUMBERED) == "needs_information"
    proposal, = destination_proposals.list_proposals(settings)
    assert proposal["values"]["Quoted_Price"] == "3040.00"
    assert proposal["missing"] == ["Delivery_Time"]
    assert proposal["draft_decision"]["reason"] == "extraction_failed:TimeoutError"
    assert len(gmail_drafts.list_drafts(settings)) == 1


def test_combined_rate_and_matching_detailed_basis_are_not_a_conflict(settings, master_quote_file):
    start(settings, master_quote_file, all_fields=True)
    body = ("Freight Rate: EUR 3,040.00 per LD3 ULD container\n"
            "Pricing Basis: Per LD3 ULD container; 2 units, with a base freight total of EUR 6,080.00 before surcharges.")
    assert read(settings, body) == "ready_for_approval"
    proposal, = destination_proposals.list_proposals(settings)
    assert proposal["values"]["Quoted_Price"] == "3040.00"
    assert not proposal["uncertain"]


def test_machine_generated_headers_are_additional_negative_signals():
    assert gmail_sync._automated_header([{"name": "Auto-Submitted", "value": "auto-replied"}])
    assert gmail_sync._automated_header([{"name": "Precedence", "value": "bulk"}])
    assert not gmail_sync._automated_header([{"name": "Auto-Submitted", "value": "no"}])
    assert not gmail_sync._automated_header([])


def test_manual_discard_not_undone_by_cached_read(settings, master_quote_file):
    key = start(settings, master_quote_file, sent=False)
    gmail_drafts.discard_draft(settings, key)
    proposal, = destination_proposals.list_proposals(settings)
    destination_proposals.process(settings, proposal["intake_id"])
    draft, = gmail_drafts.list_drafts(settings)
    assert draft["status"] == "cancelled"


def test_explicit_analyze_retires_only_latest_failed_reply_draft(settings, master_quote_file, fake_llm):
    from freight_agent.db.models import DestinationProposalRow

    start(settings, master_quote_file, sent=False)
    # Simulate the old server recording no extracted values before a restart.
    for message_id in ("old-answer", "latest-answer"):
        with get_session(settings) as session:
            row = session.query(DestinationProposalRow).one()
            data = json.loads(row.result_json)
            data.setdefault("reply_history", []).append({"gmail_message_id": message_id,
                "text": NUMBERED, "updated_fields": []})
            row.result_json = json.dumps(data)
            sent = utcnow_iso()
            session.add(GmailMessageRow(id=message_id, gmail_message_id=message_id, gmail_thread_id="thread",
                account_id="account", sender="sales@example.test", subject="Re: NBL-9416", body_text=NUMBERED,
                sent_at=sent, source_hash=message_id, created_at=sent, classification="SUPPLIER_QUOTATION_REPLY",
                processing_status="needs_information"))
            session.commit()

    fake_llm.responses["DESTINATION_SCHEMA"] = AssertionError("Rate should parse without a model call")
    assert gmail_sync.process_inbound_reply(settings, "latest-answer") == "needs_information"
    assert gmail_sync.process_inbound_reply(settings, "old-answer", retry_unresolved=True) == "needs_information"
    assert gmail_sync.process_inbound_reply(settings, "latest-answer", retry_unresolved=True) == "ready_for_approval"
    assert gmail_sync.process_inbound_reply(settings, "latest-answer", retry_unresolved=True) == "ready_for_approval"

    proposal, = destination_proposals.list_proposals(settings)
    first, replay = proposal["reply_history"]
    assert first["gmail_message_id"] == "old-answer" and not first["updated_fields"]
    assert replay["gmail_message_id"] == "latest-answer" and replay["previous_analysis"]["text"] == NUMBERED
    assert replay["updated_fields"] == ["Quoted_Price"]
    assert proposal["values"]["Quoted_Price"] == "3040.00"
    draft, = gmail_drafts.list_drafts(settings)
    assert draft["status"] == "cancelled"
    with get_session(settings) as session:
        assert session.query(AuditEventRow).filter_by(action="draft_decision", entity_id="latest-answer").count() == 1
