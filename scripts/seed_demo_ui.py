"""Reset and seed only the dedicated, filesystem-copied live-demo database."""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import text

from freight_agent.config import Settings
from freight_agent.db.engine import get_session, reset_engines
from freight_agent.db.migrations import init_schema
from freight_agent.db.models import (
    AuditEventRow, Base, CarrierRow, ClarificationDraftRow, DestinationProposalRow,
    FieldEvidenceRow, GapRow, GmailAccountRow, GmailAttachmentRow, GmailMessageRow,
    IntakeItemRow, QuestionSetRow, QuotationRegisterRow, QuotationRow,
    QuotationVersionRow, SchemaVersionRow, ShipmentRow, SourceDocumentRow,
    SupplierDatabaseRow, SupplierMasterRow, utcnow_iso,
)


ROOT = Path(__file__).resolve().parents[1]
DB_FILE = ROOT / "data" / "freight_demo_ui.db"
CSV_FILE = ROOT / "data" / "freight_demo_ui_master.csv"
WORKSPACE = ROOT / "data" / "freight_demo_ui_workspace"
SYNTHETIC_NOTE = "Synthetic demo data; fictional record, not a real offer."


def uid(label: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"freight-demo-ui:{label}"))


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_master_csv() -> list[dict[str, str]]:
    fields = [
        "Supplier_ID", "Supplier_Name", "Quotation_ID", "Quotation_Reference",
        "Origin_Country", "Origin_City", "Origin_Port", "Destination_Country",
        "Destination_City", "Destination_Port", "Transport_Mode", "Service_Type",
        "Cargo_Type", "Fuel_Type", "Equipment_Type", "Container_Type", "Quoted_Price",
        "Currency", "Pricing_Basis", "Transit_Time_Min_Days", "Transit_Time_Max_Days",
        "Delivery_Time", "Quotation_Valid_Until", "Payment_Terms", "Fuel_Surcharge",
        "Additional_Charges", "Included_Charges", "Excluded_Charges", "Incoterms",
        "Insurance_Included", "Record_Data_Status", "Data_Source",
        "Extraction_Confidence_JSON", "Extraction_Evidence_JSON", "Extraction_Notes",
    ]
    records: list[dict[str, str]] = []
    prices = ["2400", "2550", "2310"]
    transit = ["28", "25", "31"]
    payments = ["Net 30", "Net 15", "Prepayment"]
    for index in range(3):
        supplier_id = f"DEMO-SUP-{index + 1:02d}"
        quote_id = f"DEMO-QUOTE-{index + 1:02d}"
        evidence = {
            "Supplier_Name": [{"status": "synthetic", "snippet": f"Synthetic demo source names {supplier_id}."}],
            "Quoted_Price": [{"status": "synthetic", "snippet": f"Quoted Price: {prices[index]} USD per 40HC container."}],
            "Origin_City": [{"status": "synthetic", "snippet": "Origin City: Demo Origin."}],
            "Destination_City": [{"status": "synthetic", "snippet": "Destination City: Demo Destination."}],
        }
        records.append({
            "Supplier_ID": supplier_id,
            "Supplier_Name": f"Demo Freight Provider {index + 1:02d}",
            "Quotation_ID": quote_id,
            "Quotation_Reference": f"DEMO-REF-{index + 1:02d}",
            "Origin_Country": "DM", "Origin_City": "Demo Origin", "Origin_Port": "Demo Origin Port",
            "Destination_Country": "DM", "Destination_City": "Demo Destination",
            "Destination_Port": "Demo Destination Port", "Transport_Mode": "Ocean",
            "Service_Type": "Fictional port-to-port freight", "Cargo_Type": "Demo general cargo",
            "Fuel_Type": "Demo marine fuel", "Equipment_Type": "Container", "Container_Type": "40HC",
            "Quoted_Price": prices[index], "Currency": "USD", "Pricing_Basis": "per 40HC container",
            "Transit_Time_Min_Days": transit[index], "Transit_Time_Max_Days": transit[index],
            "Delivery_Time": f"{transit[index]} days", "Quotation_Valid_Until": (date.today() + timedelta(days=180)).isoformat(),
            "Payment_Terms": payments[index], "Fuel_Surcharge": "Included in demo price",
            "Additional_Charges": "Demo documentation fee", "Included_Charges": "Demo origin handling; demo ocean freight",
            "Excluded_Charges": "Demo customs charges", "Incoterms": "Demo terms",
            "Insurance_Included": "No", "Record_Data_Status": SYNTHETIC_NOTE,
            "Data_Source": "Synthetic demo source document",
            "Extraction_Confidence_JSON": json.dumps({"Supplier_Name": 0.99, "Quoted_Price": 0.99,
                                                       "Origin_City": 0.99, "Destination_City": 0.99}),
            "Extraction_Evidence_JSON": json.dumps(evidence),
            "Extraction_Notes": "All values are fictional test data.",
        })
    CSV_FILE.parent.mkdir(parents=True, exist_ok=True)
    if CSV_FILE.exists() and "Synthetic demo data" not in CSV_FILE.read_text(errors="replace"):
        raise SystemExit("Refusing to overwrite an existing non-demo supplier file.")
    with CSV_FILE.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    return records


def reset_demo_tables() -> None:
    # Keep schema_version; this copy must retain its full migration history.
    with sqlite3.connect(DB_FILE) as connection:
        connection.execute("PRAGMA foreign_keys=OFF")
        for table in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall():
            if table[0] != "schema_version":
                connection.execute(f'DELETE FROM "{table[0]}"')
        connection.commit()


def seed() -> dict[str, int]:
    if not DB_FILE.is_file() or DB_FILE.name != "freight_demo_ui.db":
        raise SystemExit("The dedicated freight_demo_ui.db filesystem copy is required.")
    settings = Settings(
        _env_file=None,
        database_url=f"sqlite:///{DB_FILE}",
        supplier_master_csv_path=CSV_FILE,
        workspace_dir=WORKSPACE,
        demo_login_enabled=True,
        gmail_background_enabled=False,
        enable_gmail_send=False,
        reviewer_username="reviewer",
        reviewer_password="temporary-demo-reviewer-password",
        ollama_model="",
    )
    with get_session(settings) as session:
        init_schema(session)
        session.commit()
    reset_engines()
    rows = build_master_csv()
    reset_demo_tables()

    now = utcnow_iso()
    day = date.today().isoformat()
    source_texts = [
        "Synthetic quotation for product demonstration.\nSupplier: Demo Freight Provider 01\nOrigin City: Demo Origin\nDestination City: Demo Destination\nQuoted Price: 2400 USD per 40HC container\nTransit Time: 28 days\nPayment Terms: Net 30\nMissing: offer validity date.",
        "Synthetic quotation for product demonstration.\nSupplier: Demo Freight Provider 02\nOrigin City: Demo Origin\nDestination City: Demo Destination\nQuoted Price: 2550 USD per 40HC container\nTransit Time: 25 days\nPayment Terms: Net 15\nQuotation Valid Until: 2027-05-01.",
        "Synthetic quotation for product demonstration.\nSupplier: Demo Freight Provider 03\nOrigin City: Demo Origin\nDestination City: Demo Destination\nQuoted Price: 2310 USD per 40HC container\nTransit Time: 31 days\nPayment Terms: Prepayment\nQuotation Valid Until: 2027-05-01.",
        "Synthetic archived quotation for product demonstration.\nSupplier: Demo Freight Provider 04\nQuoted Price: 2680 USD.",
        "Synthetic rejected quotation for product demonstration.\nSupplier: Demo Freight Provider 05\nQuoted Price: 2750 USD.",
    ]
    schema = [
        {"name": "Supplier_Name", "label": "Supplier name", "required": True, "scope": "supplier_master"},
        {"name": "Origin_City", "label": "Origin city", "required": True, "scope": "quotation"},
        {"name": "Destination_City", "label": "Destination city", "required": True, "scope": "quotation"},
        {"name": "Quoted_Price", "label": "Quoted price", "required": True, "scope": "quotation"},
        {"name": "Currency", "label": "Currency", "required": True, "scope": "quotation"},
        {"name": "Payment_Terms", "label": "Payment terms", "required": False, "scope": "quotation"},
    ]
    db_id = uid("supplier-database")
    shipment_id = uid("shipment")
    account_id = uid("gmail-account")
    quote_ids = [uid(f"quote-{index}") for index in range(1, 6)]
    intake_ids = [uid(f"intake-{index}") for index in range(1, 6)]
    message_quote_id, message_reply_id = uid("message-quote"), uid("message-reply")
    schema_json = json.dumps(schema)
    evidence_map = json.loads(rows[0]["Extraction_Evidence_JSON"])

    with get_session(settings) as session:
        session.add(SupplierDatabaseRow(
            id=db_id, name="Supplier Master Database · Demo", description=SYNTHETIC_NOTE,
            category="Synthetic demo", routing_aliases_json="[]", csv_filename=CSV_FILE.name,
            csv_path=str(CSV_FILE), schema_json=schema_json, record_count=len(rows),
            status="active", created_at=now, updated_at=now,
        ))
        session.add(ShipmentRow(
            id=shipment_id, reference="DEMO-LANE-01", name="[DEMO] Origin to destination",
            origin="Demo Origin", destination="Demo Destination", origin_country="DM",
            destination_country="DM", route_category="INT", source_intake_item_id=intake_ids[0],
            route_evidence_json="[]", approved_at=now, cargo_description="Synthetic demo general cargo",
            weight_kg="1000", volume_m3="2", required_delivery_scope="port_to_port",
            target_currency="USD", notes=SYNTHETIC_NOTE, status="open", created_at=now, updated_at=now,
        ))
        session.add(GmailAccountRow(
            id=account_id, email="Synthetic demo mailbox", token_path=None, scopes_json="[]",
            status="disconnected", history_id=None, last_synced_at=None, sync_after_at=None,
            created_at=now, updated_at=now,
        ))
        session.add_all([
            GmailMessageRow(
                id=message_quote_id, gmail_message_id="DEMO-MSG-QUOTE-01", gmail_thread_id="DEMO-THREAD-01",
                account_id=account_id, sender="Synthetic demo supplier", recipients_json="[]",
                subject="[DEMO] Freight quotation received", body_text="Synthetic demo email with a fictional quotation attachment.",
                sent_at=now, classification="NEW_QUOTATION", processing_status="processed",
                source_hash=sha("demo quotation email"), created_at=now,
            ),
            GmailMessageRow(
                id=message_reply_id, gmail_message_id="DEMO-MSG-REPLY-01", gmail_thread_id="DEMO-THREAD-02",
                account_id=account_id, sender="Synthetic demo supplier", recipients_json="[]",
                subject="[DEMO] Supplier reply needs linking", body_text="Synthetic supplier reply awaiting quotation association.",
                sent_at=now, classification="SUPPLIER_REPLY", processing_status="reply_needs_linking",
                source_hash=sha("demo supplier reply"), created_at=now,
            ),
        ])
        session.flush()
        carrier_ids = [uid(f"carrier-{index}") for index in range(1, 6)]
        session.add_all([
            CarrierRow(id=carrier_ids[index], name=f"Demo Freight Provider {index + 1:02d}",
                       portal_url=None, contact_email=None, notes=SYNTHETIC_NOTE)
            for index in range(5)
        ])
        session.add(GmailAttachmentRow(
            id=uid("attachment-quote"), message_id=message_quote_id,
            gmail_attachment_id="DEMO-ATTACHMENT-01", filename="[DEMO] freight-quotation.pdf",
            mime_type="application/pdf", size_bytes=4096, source_hash=sha("synthetic pdf"),
            stored_path=str(WORKSPACE / "[DEMO] freight-quotation.pdf"), created_at=now,
        ))
        for index, raw_text in enumerate(source_texts):
            item_status = "extracted" if index == 0 else "approved" if index == 1 else "imported" if index == 2 else "processed"
            disposition = "archived" if index == 3 else "rejected" if index == 4 else None
            review_status = item_status if index < 3 else "archived" if index == 3 else "rejected"
            source_id = uid(f"source-{index}")
            filename = f"[DEMO] freight-quotation-{index + 1:02d}.pdf"
            session.add(IntakeItemRow(
                id=intake_ids[index], shipment_id=shipment_id, source_type="gmail_attachment" if index == 0 else "upload",
                original_filename=filename, stored_path=str(WORKSPACE / filename), content_sha256=sha(raw_text),
                sender="Synthetic demo supplier", subject=f"[DEMO] Quotation {index + 1:02d}",
                received_at=now, raw_text=raw_text, file_size_bytes=4096, page_or_sheet_info="Page 1",
                classification_status="relevant", classification_reason=SYNTHETIC_NOTE,
                classification_confidence=0.99, classification_json=json.dumps({"synthetic_demo": True}),
                processing_status="processed", gmail_message_id=message_quote_id if index == 0 else None,
                created_at=now,
            ))
            session.add(SourceDocumentRow(
                id=source_id, intake_item_id=intake_ids[index], filename=filename,
                source_kind="attachment" if index == 0 else "upload", text=raw_text,
                location=str(WORKSPACE / filename), parse_error=None,
            ))
            quote_date = (date.today() + timedelta(days=180)).isoformat()
            price = str([2400, 2550, 2310, 2680, 2750][index])
            complete = index in {1, 2}
            quote = QuotationRow(
                id=quote_ids[index], shipment_id=shipment_id, carrier_id=carrier_ids[index],
                intake_item_id=intake_ids[index], quote_reference=f"DEMO-REF-{index + 1:02d}",
                details_json=json.dumps({
                    "origin_city": "Demo Origin", "destination_city": "Demo Destination",
                    "supplier_id": f"DEMO-SUP-{index + 1:02d}", "pricing_unit": "per 40HC container",
                    "transport_type": "Ocean", "service_type": "Fictional port-to-port freight",
                    "cargo_type": "Demo general cargo", "fuel_type": "Demo marine fuel",
                    "equipment_type": "Container", "container_type": "40HC",
                    "payment_terms": ["Net 30", "Net 15", "Prepayment", None, None][index],
                }),
                disposition=disposition,
                disposition_reason="Synthetic demo archive decision" if disposition else None,
                reject_reason_code="other" if disposition == "rejected" else None,
                archived_at=now if disposition else None,
                currency="USD", base_price=price, charges_json="[]",
                included_services_json=json.dumps(["Synthetic origin handling", "Synthetic freight"]),
                excluded_services_json=json.dumps(["Synthetic customs charges"]), assumptions_json="[]",
                origin="Demo Origin", destination="Demo Destination", transit_days_min=[28, 25, 31, None, None][index],
                transit_days_max=[28, 25, 31, None, None][index], valid_until=quote_date if complete else None,
                delivery_scope="port_to_port", insurance_included=0, customs_included=0,
                total_known_cost=price, comparison_status="comparable" if complete else "incomplete",
                review_status=review_status, reviewed_at=now if review_status in {"approved", "imported", "rejected"} else None,
                imported_at=now if review_status == "imported" else None,
                review_notes=SYNTHETIC_NOTE, model_name="synthetic-demo", prompt_version="demo-seed",
                processed_at=now, created_at=now, updated_at=now, version=1,
            )
            session.add(quote)
            session.flush()
            session.add(QuotationVersionRow(
                id=uid(f"quote-version-{index}"), quotation_id=quote_ids[index], version=1,
                source_intake_item_id=intake_ids[index], snapshot_json="{}", evidence_json="[]", created_at=now,
            ))
            if index < len(rows):
                session.add(QuotationRegisterRow(
                    id=f"DEMO-REGISTER-{index + 1:02d}", supplier_master_id=None, database_id=db_id,
                    intake_id=intake_ids[index], gmail_message_id="DEMO-MSG-QUOTE-01" if index == 0 else None,
                    gmail_thread_id="DEMO-THREAD-01" if index == 0 else None, revision=1,
                    status=review_status, data_json=json.dumps(rows[index]), evidence_json=json.dumps(evidence_map),
                    source_hash=sha(raw_text), approved_at=now if review_status in {"approved", "imported"} else None,
                    imported_at=now if review_status == "imported" else None, created_at=now, updated_at=now,
                ))
            if index == 0:
                session.add(GapRow(
                    id=uid("open-gap-validity"), shipment_id=shipment_id, quotation_id=quote_ids[index],
                    field_name="valid_until", gap_type="missing", severity="important",
                    description="Synthetic demo gap: offer validity was not stated in the source.",
                    question_text="Please state the validity date for this synthetic demo quotation.",
                    status="open", created_at=now, resolved_at=None,
                ))
                session.add(FieldEvidenceRow(
                    id=uid("evidence-price"), quotation_id=quote_ids[index], field_name="base_price",
                    value_as_extracted=price, source_filename=filename, page_or_sheet="Page 1",
                    snippet="Quoted Price: 2400 USD per 40HC container.", confidence=0.99,
                    explanation="Synthetic demo evidence used to show field provenance.",
                    validation_status="accepted", created_at=now,
                ))
                question_set_id, draft_id = uid("question-set"), uid("clarification-draft")
                session.add(QuestionSetRow(
                    id=question_set_id, shipment_id=shipment_id, quotation_id=quote_ids[index],
                    carrier_id=carrier_ids[index], quotation_version=1,
                    questions_json=json.dumps([{"field_name": "valid_until",
                                                "why_it_matters": "Confirm the offer is still valid before comparison.",
                                                "question_text": "Please state the validity date for this synthetic demo quotation.",
                                                "priority": "important", "source_context": "Not stated in synthetic demo source."}]),
                    status="approved", model_name="synthetic-demo", prompt_version="demo-seed",
                    created_at=now, updated_at=now, approved_at=now,
                ))
                session.flush()
                session.add(ClarificationDraftRow(
                    id=draft_id, shipment_id=shipment_id, quotation_id=quote_ids[index],
                    carrier_id=carrier_ids[index], question_set_id=question_set_id, quotation_version=1,
                    recipient=None, subject="[DEMO] Clarify quotation validity",
                    body="Hello,\n\nPlease provide the validity date for this synthetic demo quotation.\n\nThank you.",
                    status="approved", created_at=now, updated_at=now, approved_at=now,
                ))
                session.add(DestinationProposalRow(
                    id=uid("proposal-extracted"), intake_id=intake_ids[index], database_id=db_id,
                    status="ready_for_approval", schema_json=schema_json, revision_key=sha(raw_text),
                    source_hash=sha(raw_text), result_json=json.dumps({
                        "values": {"Supplier_Name": "Demo Freight Provider 01", "Origin_City": "Demo Origin",
                                   "Destination_City": "Demo Destination", "Quoted_Price": price, "Currency": "USD"},
                        "confidence": {"Supplier_Name": 0.99, "Origin_City": 0.99, "Destination_City": 0.99, "Quoted_Price": 0.99},
                        "evidence": evidence_map, "missing": ["Quotation_Valid_Until"], "uncertain": [],
                        "issues": ["Synthetic demo record; validity is intentionally missing."],
                    }), created_at=now, updated_at=now,
                ))

        supplier_ids = []
        for index, record in enumerate(rows):
            master_id = uid(f"supplier-master-{index}")
            supplier_ids.append(master_id)
            session.add(SupplierMasterRow(
                id=master_id, database_id=db_id, source_row=index + 2,
                supplier_identity=f"{record['Supplier_ID']}:{record['Quotation_ID']}",
                record_json=json.dumps(record), source_sha256=sha(json.dumps(record, sort_keys=True)),
                created_at=now, updated_at=now,
            ))
        session.add(AuditEventRow(
            id=uid("audit-demo-seed"), entity_type="quotation", entity_id=quote_ids[0],
            action="synthetic_demo_seeded", details_json=json.dumps({"label": "synthetic demo data"}),
            created_at=now,
        ))
        session.commit()
        version = session.query(SchemaVersionRow).order_by(SchemaVersionRow.version.desc()).first()
        if version is None or version.version != 16:
            raise RuntimeError("Demo database migration did not reach schema v16.")

    return {"quotations": 5, "supplier_quotes": len(rows), "open_gaps": 1,
            "drafts": 1, "reply_needs_linking": 1}


if __name__ == "__main__":
    counts = seed()
    print("Synthetic demo database seeded:", json.dumps(counts, sort_keys=True))
