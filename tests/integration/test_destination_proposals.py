import csv
import json
from pathlib import Path

import pytest
from freight_agent.db.engine import get_session
from freight_agent.db.models import SupplierDatabaseRow, utcnow_iso, QuotationRow
from freight_agent.services.intake import register_intake
from freight_agent.services.supplier_databases import list_supplier_databases
from freight_agent.services import destination_proposals as proposals
from freight_agent.services.supplier_workflow import run_quotation_pipeline
from freight_agent.domain.exceptions import ValidationFailureError


def classify_as_quote(fake_llm, *, relevant=True):
    fake_llm.responses['You are a document classifier'] = {
        'is_freight_quote': relevant,
        'reason': 'Deterministic test classification',
        'confidence': 0.99,
        'needs_human_review': False,
        'document_type': 'carrier_quote' if relevant else 'unrelated',
    }


def register_quote(settings, source: Path) -> str:
    intake, _ = register_intake(settings, None, source)
    return str(intake.id)


def master_rows(settings) -> list[dict[str, str]]:
    with settings.project_supplier_master_csv_path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_extracts_against_only_the_supplier_master(settings, master_quote_file):
    intake_id = register_quote(settings, master_quote_file)
    master, = list_supplier_databases(settings)
    legacy_file = master_quote_file.with_name("legacy.csv")
    legacy_file.write_text("Supplier_Name\n", encoding="utf-8")
    with get_session(settings) as session:
        session.add(SupplierDatabaseRow(
            id="legacy", name="Old supplier file", csv_filename=legacy_file.name,
            csv_path=str(legacy_file), schema_json="[]", routing_aliases_json="[]",
            record_count=0, status="active", created_at=utcnow_iso(), updated_at=utcnow_iso(),
        ))
        session.commit()

    row, = run_quotation_pipeline(settings, intake_id)["proposals"]
    assert row["database_id"] == master["id"]
    assert row["status"] == "ready_for_approval"
    assert row["values"]["Quoted_Price"] == "1200"
    assert row["evidence"]["Quoted_Price"] == "Quoted Price: 1200"
    repeated, = proposals.process(settings, intake_id)["proposals"]
    assert repeated["id"] == row["id"]
    assert [p["id"] for p in proposals.list_proposals(settings)] == [row["id"]]
    with get_session(settings) as session:
        assert session.query(QuotationRow).count() == 0
        assert session.get(SupplierDatabaseRow, "legacy").status == "disconnected"
    assert master_rows(settings) == []


def test_approval_is_separate_from_idempotent_master_import(settings, master_quote_file):
    intake_id = register_quote(settings, master_quote_file)
    row, = proposals.process(settings, intake_id)["proposals"]
    proposal_id = row["id"]
    with pytest.raises(ValidationFailureError, match="Approve"):
        proposals.decide(settings, proposal_id, "import")
    assert master_rows(settings) == []

    assert proposals.decide(settings, proposal_id, "approve")["status"] == "approved"
    assert master_rows(settings) == []
    assert proposals.decide(settings, proposal_id, "import")["status"] == "imported"
    assert proposals.decide(settings, proposal_id, "import")["status"] == "imported"
    record, = master_rows(settings)
    assert record["Quotation_ID"] == row["values"]["Quotation_ID"]
    assert record["Quotation_Reference"] == "BALTIC-001"
    assert record["Quoted_Price"] == "1200"


def test_unrelated_document_is_classified_without_running_destination_extraction(settings, tmp_path, fake_llm):
    source = tmp_path/'other.txt'; source.write_text('Unrelated document')
    intake, _ = register_intake(settings, None, source)
    classify_as_quote(fake_llm, relevant=False)
    assert proposals.process(settings, str(intake.id))['proposals'] == []
    assert len(fake_llm.prompts) == 1
    assert 'You are a document classifier' in fake_llm.prompts[0]


def test_schema_change_invalidates_approval(settings, master_quote_file):
    intake_id = register_quote(settings, master_quote_file)
    row, = proposals.process(settings, intake_id)["proposals"]
    assert row["status"] == "ready_for_approval"
    with get_session(settings) as session:
        database = session.get(SupplierDatabaseRow, row["database_id"])
        database.schema_json = "[]"
        session.commit()
    with pytest.raises(ValidationFailureError, match="schema changed"):
        proposals.decide(settings, row["id"], "approve")


def test_failed_extraction_can_be_retried(settings, master_quote_file, monkeypatch):
    intake_id = register_quote(settings, master_quote_file)

    def fail_extraction(*args):
        raise RuntimeError("test extraction failure")

    with monkeypatch.context() as patch:
        patch.setattr(proposals, "extract", fail_extraction)
        failed, = proposals.process(settings, intake_id)["proposals"]
    assert failed["status"] == "failed"
    assert failed["issues"] == ["Extraction failed: RuntimeError"]
    assert master_rows(settings) == []
    with pytest.raises(ValidationFailureError, match="validated, complete"):
        proposals.decide(settings, failed["id"], "approve")

    retried, = proposals.process(settings, intake_id)["proposals"]
    assert retried["id"] == failed["id"]
    assert retried["status"] == "ready_for_approval"
    assert [p["id"] for p in proposals.list_proposals(settings)] == [retried["id"]]


def test_model_values_require_exact_grounded_evidence(settings, fake_llm):
    fake_llm.responses = {'DESTINATION_SCHEMA': {'fields': [{'field':'Price','value':'999','snippet':'Price is 1200'}]}}
    result = proposals.extract(settings, [{'name':'Price', 'type':'currency', 'required':True}], 'Price is 1200')
    assert result['values']['Price'] is None
    assert result['missing'] == ['Price']
    assert result['issues']


def test_invalid_types_are_not_importable():
    assert proposals.validated({'name':'Price','type':'currency'}, '1200 per shipment') is None
    assert proposals.validated({'name':'Expiry','type':'date'}, '2026-02-30') is None
    assert proposals.validated({'name':'Insurance','type':'boolean'}, 'maybe') is None


def test_single_thread_reply_updates_the_original_proposal(settings, master_quote_file):
    from freight_agent.db.models import GmailAccountRow, GmailMessageRow, IntakeItemRow
    from freight_agent.services.gmail_sync import process_inbound_reply

    original_body = master_quote_file.read_text().replace("Delivery Time: 12 days\n", "")
    master_quote_file.write_text(original_body)
    intake_id = register_quote(settings, master_quote_file)
    now = utcnow_iso()
    reply_body = "Delivery Time: 12 days"
    with get_session(settings) as session:
        session.add(GmailAccountRow(id="account", email="buyer@example.test", status="connected",
                                    created_at=now, updated_at=now))
        session.flush()
        for key, classification, body in (
            ("original", "NEW_QUOTATION", original_body),
            ("reply", "SUPPLIER_QUOTATION_REPLY", reply_body),
        ):
            session.add(GmailMessageRow(
                id=key, gmail_message_id=key, gmail_thread_id="thread", account_id="account",
                sender="sales@example.test", recipients_json="[]", subject="Baltic freight quote",
                body_text=body, classification=classification, processing_status="received",
                source_hash=key, created_at=now,
            ))
        session.flush()
        session.get(IntakeItemRow, intake_id).gmail_message_id = "original"
        session.commit()

    original, = proposals.process(settings, intake_id)["proposals"]
    assert original["missing"] == ["Delivery_Time"]
    assert process_inbound_reply(settings, "reply") == "ready_for_approval"
    assert process_inbound_reply(settings, "reply") == "ready_for_approval"
    updated, = proposals.list_proposals(settings)
    assert updated["id"] == original["id"]
    assert updated["intake_id"] == intake_id
    assert updated["missing"] == []
    assert updated["values"]["Delivery_Time"] == "12 days"
    reply, = updated["reply_history"]
    assert reply["updated_fields"] == ["Delivery_Time"]
    evidence = updated["evidence_history"]["Delivery_Time"][-1]
    assert evidence["source_type"] == "supplier_reply"
    assert evidence["snippet"] == reply_body


def test_supplier_reply_creates_detailed_follow_up_and_original_message_becomes_solved(
    settings, master_quote_file,
):
    from freight_agent.db.models import (
        DestinationProposalRow, GmailAccountRow, GmailMessageRow,
        IntakeItemRow, SupplierEmailDraftRow,
    )
    from freight_agent.services.gmail_drafts import list_drafts
    from freight_agent.services.supplier_workflow import generate_proposal_clarification_drafts

    intake_id = register_quote(settings, master_quote_file)
    master, = list_supplier_databases(settings)
    proposal_id = "proposal-for-follow-up"
    schema = [
        {"name": "Supplier_Name", "label": "Supplier name", "type": "text", "required": True,
         "scope": "supplier_master"},
        {"name": "Price", "label": "Quoted price", "type": "currency", "required": True,
         "scope": "quotation"},
    ]
    result = {
        "values": {"Supplier_Name": "Baltic", "Price": "1200 per shipment"},
        "missing": [], "uncertain": ["Price"], "reply_history": [],
        "questions": ["Please confirm the quoted price."],
    }
    now = utcnow_iso()
    with get_session(settings) as session:
        intake = session.get(IntakeItemRow, intake_id)
        session.add(GmailAccountRow(
            id="follow-up-account", email="agent@example.test", status="connected",
            created_at=now, updated_at=now,
        ))
        session.flush()
        session.add(GmailMessageRow(
            id="follow-up-source", gmail_message_id="follow-up-source",
            gmail_thread_id="follow-up-thread", account_id="follow-up-account",
            sender="sales@example.test", recipients_json="[]", subject="Baltic quote",
            body_text="Please see our offer", classification="NEW_QUOTATION",
            processing_status="processed", source_hash="follow-up-source", created_at=now,
        ))
        intake.gmail_message_id = "follow-up-source"
        session.add(DestinationProposalRow(
            id=proposal_id, intake_id=intake_id, database_id=master["id"], status="needs_information",
            schema_json=json.dumps(schema), revision_key="follow-up-revision",
            source_hash="follow-up-source", result_json=json.dumps(result),
            created_at=now, updated_at=now,
        ))
        session.commit()

    first = generate_proposal_clarification_drafts(settings, proposal_id, {
        **result, "schema": schema,
    })
    first_id = first[0]["id"]
    with get_session(settings) as session:
        draft = session.get(SupplierEmailDraftRow, first_id)
        assert "we read this as 1200 per shipment" in draft.body
        draft.status = "sent"
        draft.sent_at = utcnow_iso()
        reply_result = {
            **result, "missing": ["Price"], "uncertain": [],
            "reply_history": [{"text": "It is our standard price."}],
        }
        proposal = session.get(DestinationProposalRow, proposal_id)
        proposal.result_json = json.dumps(reply_result)
        proposal.updated_at = utcnow_iso()
        session.commit()

    follow_up = generate_proposal_clarification_drafts(settings, proposal_id, {
        **reply_result, "schema": schema,
    })
    assert follow_up
    with get_session(settings) as session:
        follow_up_row = session.get(SupplierEmailDraftRow, follow_up[0]["id"])
        assert follow_up_row.subject == "Re: Baltic quote"
        assert "still missing" in follow_up_row.body
        assert "Could you specify the quoted price?" in follow_up_row.body
        assert json.loads(session.get(SupplierEmailDraftRow, first_id).requested_fields_json) == ["Price"]

    statuses = {draft["id"]: draft["resolution_status"] for draft in list_drafts(settings)}
    assert statuses[first_id] == "follow_up_required"

    resolved_result = {
        **reply_result,
        "values": {"Supplier_Name": "Baltic", "Price": "1200 USD"},
        "missing": [], "uncertain": [],
    }
    with get_session(settings) as session:
        proposal = session.get(DestinationProposalRow, proposal_id)
        proposal.result_json = json.dumps(resolved_result)
        proposal.updated_at = utcnow_iso()
        session.commit()
    generate_proposal_clarification_drafts(settings, proposal_id, {
        **resolved_result, "schema": schema,
    })
    statuses = {draft["id"]: draft["resolution_status"] for draft in list_drafts(settings)}
    assert statuses[first_id] == "solved"

    with get_session(settings) as session:
        # Reanalysis finds the answer without changing the previously sent message.
        row = session.get(DestinationProposalRow, proposal_id)
        row.result_json = json.dumps(result)
        session.add(DestinationProposalRow(
            id="corrected", intake_id=intake_id, database_id=master["id"],
            status="ready_for_approval", schema_json=json.dumps(schema),
            revision_key="new-extraction", source_hash=row.source_hash,
            result_json=json.dumps({**resolved_result, "reply_history":[]}),
            created_at=utcnow_iso(), updated_at=utcnow_iso()))
        session.commit()
    sent = next(d for d in list_drafts(settings) if d["id"] == first_id)
    assert sent["status"] == "sent" and sent["resolution_status"] == "solved"
    assert sent["destination_proposal_id"] == "corrected"


def test_schema_revision_keeps_imported_history_and_creates_new_extraction(
    settings, master_quote_file, monkeypatch,
):
    from freight_agent.services import workspace

    timestamp = utcnow_iso()
    monkeypatch.setattr(proposals, "utcnow_iso", lambda: timestamp)
    intake_id = register_quote(settings, master_quote_file)
    first, = proposals.process(settings, intake_id)["proposals"]
    proposals.decide(settings, first["id"], "approve")
    proposals.decide(settings, first["id"], "import")

    path = settings.project_supplier_master_csv_path
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    rows[0].append("Operator_Notes")
    rows[1].append("")
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)

    assert proposals.list_proposals(settings)[0]["schema_current"] is False
    revised, = proposals.reanalyze(settings, first["id"])["proposals"]
    assert revised["id"] != first["id"]
    assert revised["status"] == "ready_for_approval"
    assert revised["schema_current"] is True
    assert revised["created_at"] == first["created_at"]
    assert "Operator_Notes" in revised["values"]
    assert revised["values"]["Quotation_ID"] == first["values"]["Quotation_ID"]
    assert [p["id"] for p in proposals.list_proposals(settings)] == [revised["id"]]
    listed, = workspace.list_quotes(settings, include_intake=True)
    assert listed["proposal_id"] == revised["id"]
    previous, = proposals.get_proposal(settings, revised["id"])["previous_versions"]
    assert previous["id"] == first["id"]
    assert previous["status"] == "imported"
    assert len(master_rows(settings)) == 1


def test_wrapped_freight_table_preserves_original_evidence(settings):
    source = ("Supplier Name Meridian Global Cargo\nTransport Mode Air\nCargo Type Industrial components\n"
              "Currency EUR\nPricing Basis per ULD LD3 container\n"
              "Destination Rotterdam, Netherlands (Destination City: Rotterdam; Destination\n"
              "Country: Netherlands)\nTransit Duration 6 days\n"
              "Quoted Price 2450 EUR (per ULD LD3 container)\n"
              "Additional Charges Only additional charges: Customs Clearance & Handling: EUR 150\n"
              "per ULD LD3 container\nPayment Terms Net 45")
    expected = {"Supplier_Name": "Meridian Global Cargo", "Transport_Mode": "Air",
                "Cargo_Type": "Industrial components", "Currency": "EUR", "Payment_Terms": "Net 45",
                "Pricing_Basis": "per ULD LD3 container", "Destination_Country": "Netherlands", "Destination_City": "Rotterdam",
                "Delivery_Time": "6 days", "Quoted_Price": "2450",
                "Additional_Charges": "Only additional charges: Customs Clearance & Handling: EUR 150 per ULD LD3 container"}
    schema = [dict(name=name, required=True) for name in expected]
    result = proposals.extract(settings, schema, source)
    assert result["values"] == expected
    assert not result["missing"] and not result["uncertain"]
    assert all(result["evidence"][key] in source for key in expected)


def test_conflicting_transit_times_require_confirmation(settings):
    result = proposals.extract(settings, [{"name":"Delivery_Time","required":True}],
                               "Transit time: 6 days\nDelivery time: 9 days")
    assert result["uncertain"] == ["Delivery_Time"]


def test_photo_table_preserves_route_duration_fees_and_conflicting_reference(settings):
    source = ("Supplier Name  West Freight\nQuotation Reference  WF-1 / A\n"
              "[Origin City: Osaka, Country: Japan]\n[Destination City: Hamburg, Country: Germany]\n"
              "Transit Duration  5-7 Business Days (estimated)\nQuoted Price  €3,120.00 EUR (per ULD)\n"
              "Currency  EUR (€)\nAdditional Charges  Handling €195.00 per unit\nTerminal Security Fee: €75.00\n"
              "Payment Terms  Net 30 Days\nQuotation Reference:\nWF-1")
    keys = ["Supplier_Name","Quotation_Reference","Origin_City","Destination_Country","Delivery_Time",
            "Quoted_Price","Currency","Additional_Charges","Payment_Terms"]
    result = proposals.extract(settings, [dict(name=k, required=True) for k in keys], source)
    assert not result["missing"] and result["uncertain"] == ["Quotation_Reference"]
    assert result["values"]["Currency"] == "EUR"
    assert "€75.00" in result["values"]["Additional_Charges"]
    assert all(v in source for v in result["evidence"].values())


@pytest.mark.parametrize("reply,expected", [("Salam, bəli","ready_for_approval"), ("Нет","needs_information"),
                                             ("Да, подтверждаю","ready_for_approval"), ("是的","ready_for_approval")])
def test_confirmation_in_thread(settings, master_quote_file, reply, expected):
    from freight_agent.db.models import GmailAccountRow, GmailMessageRow, IntakeItemRow, SupplierEmailDraftRow
    from freight_agent.services.gmail_sync import process_inbound_reply
    from freight_agent.services.supplier_workflow import generate_proposal_clarification_drafts

    master_quote_file.write_text(master_quote_file.read_text()+"\nQuotation Reference: ALT-02\n")
    intake_id = register_quote(settings, master_quote_file)
    now = utcnow_iso()
    with get_session(settings) as session:
        session.add(GmailAccountRow(id="account", email="buyer@example.test", status="connected",
                                    created_at=now, updated_at=now))
        session.flush()
        for key, classification, body in (("original", "NEW_QUOTATION", master_quote_file.read_text()),
                                           ("reply", "SUPPLIER_QUOTATION_REPLY", reply)):
            session.add(GmailMessageRow(id=key, gmail_message_id=key, gmail_thread_id="thread", account_id="account",
                sender="sales@example.test", recipients_json="[]", subject="Baltic freight quote", sent_at=now,
                body_text=body, classification=classification, processing_status="analyzing",
                source_hash=key, created_at=now))
        session.flush()
        session.get(IntakeItemRow, intake_id).gmail_message_id = "original"
        session.commit()
    original, = proposals.process(settings, intake_id)["proposals"]
    generate_proposal_clarification_drafts(settings,original["id"],original)
    from freight_agent.services.supplier_workflow import localize_pending_drafts
    assert localize_pending_drafts(settings, "ru") == 1
    assert localize_pending_drafts(settings, "az") == 1
    assert localize_pending_drafts(settings, "az") == 0
    with get_session(settings) as session:
        draft = session.query(SupplierEmailDraftRow).filter_by(draft_type="supplier_confirmation").one()
        assert "Təklif nömrəsi" in draft.body and "Düzdür?" in draft.body
        draft.status, draft.sent_at, draft.sent_message_id = "sent", now, "outbound"
        draft.approved_recipient, draft.immutable_approved_body = draft.recipient, draft.body
        session.commit()
    assert process_inbound_reply(settings, "reply") == expected
    assert process_inbound_reply(settings, "reply") == expected
    with get_session(settings) as session:
        assert session.get(GmailMessageRow,"reply").processing_status == expected
    updated, = proposals.list_proposals(settings)
    assert len(updated["reply_history"]) == 1
    assert updated["evidence"]["Quotation_Reference"] == original["evidence"]["Quotation_Reference"]
    if expected == "ready_for_approval":
        assert updated["evidence_history"]["Quotation_Reference"][-1]["snippet"] == reply


def test_confirmation_requires_whole_grounded_reply(settings, fake_llm):
    from freight_agent.services.reply_confirmation import confirmation_score
    context = {"question": "Reference ABC. Is that correct?"}
    assert confirmation_score(settings, None, "Salam, bəli") == 0
    reply = "はい、その通りです。"
    result = {"intent":"affirm", "full_reply":reply, "confidence":0.98}
    fake_llm.responses["SUPPLIER_CONFIRMATION"] = result
    assert confirmation_score(settings, context, reply) == 0.98
    assert confirmation_score(settings, context, reply + " ただし変更があります") == 0
    fake_llm.responses["SUPPLIER_CONFIRMATION"] = {"intent":"affirm"}
    assert confirmation_score(settings, context, reply) == 0
