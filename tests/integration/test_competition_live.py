from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from freight_agent.api.app import create_app
from freight_agent.db.engine import get_session
from freight_agent.db.models import AuditEventRow, SchemaVersionRow, SupplierDatabaseRow, utcnow_iso
from freight_agent.domain.enums import DraftStatus, GapSeverity, QuestionSetStatus, ReviewStatus
from freight_agent.domain.models import (
    Carrier, ClarificationDraft, ClarificationQuestion, IntakeItem, QuestionSet, Quotation, Shipment,
)
from freight_agent.services import clarification
from freight_agent.services.common import with_session
from freight_agent.services.review import reject_review


def _quote(settings):
    with with_session(settings) as repos, repos.atomic():
        shipment = Shipment(
            reference=f"TEST-{uuid4().hex[:8]}", name="Synthetic test lane", origin="Demo Origin",
            destination="Demo Destination", cargo_description="Demo cargo", target_currency="USD",
        )
        repos.add_shipment(shipment)
        intake = IntakeItem(
            original_filename="[DEMO] quotation.pdf", stored_path="/tmp/demo/quotation.pdf",
            content_sha256="a" * 64, raw_text="Synthetic test quotation.", shipment_id=shipment.id,
        )
        repos.add_intake(intake)
        carrier = repos.get_or_create_carrier("Demo Carrier")
        quote = Quotation(
            shipment_id=shipment.id, intake_item_id=intake.id, carrier_id=carrier.id,
            origin="Demo Origin", destination="Demo Destination", currency="USD",
            base_price=Decimal("100"), total_known_cost=Decimal("100"), valid_until=date(2099, 1, 1),
            delivery_scope="port_to_port", details={"pricing_unit": "per container"},
        )
        repos.add_quotation(quote)
        return quote


def _approved_clarification(settings, quote):
    now = datetime.now(timezone.utc)
    question_set = QuestionSet(
        shipment_id=quote.shipment_id, quotation_id=quote.id, carrier_id=quote.carrier_id,
        quotation_version=quote.version,
        questions=[ClarificationQuestion(
            field_name="valid_until", why_it_matters="Offer validity must be known.",
            question_text="Please confirm validity.", priority=GapSeverity.important,
            source_context="Not stated in the source.",
        )], status=QuestionSetStatus.approved, approved_at=now,
    )
    draft = ClarificationDraft(
        shipment_id=quote.shipment_id, quotation_id=quote.id, carrier_id=quote.carrier_id,
        question_set_id=question_set.id, quotation_version=quote.version,
        subject="[DEMO] Confirm validity", body="Please confirm the offer validity.",
        status=DraftStatus.approved, approved_at=now,
    )
    with with_session(settings) as repos, repos.atomic():
        repos.add_question_set(question_set)
        repos.session.flush()
        repos.add_draft(draft)
    return draft


def _reviewer_client(settings, *, public_demo_mode: bool = False):
    configured = settings.model_copy(update={
        "demo_login_enabled": True,
        "public_demo_mode": public_demo_mode,
        "reviewer_username": "demo-reviewer",
        "reviewer_password": "temporary-reviewer-password",
        "enable_gmail_send": False,
    })
    client = TestClient(create_app(configured))
    result = client.post("/api/login", json={
        "username": "demo-reviewer", "password": "temporary-reviewer-password",
    })
    assert result.status_code == 200
    assert result.json()["role"] == "reviewer"
    return client


def test_additive_v16_migration_and_fields(settings):
    with get_session(settings) as session:
        versions = session.scalars(select(SchemaVersionRow.version)).all()
        quotation_columns = {column["name"] for column in inspect(session.connection()).get_columns("quotations")}
    assert 16 in versions and max(versions) == 17
    assert "archived_at" in quotation_columns
    assert "reject_reason_code" in quotation_columns
    assert ReviewStatus.archived.value == "archived"


def test_rejection_requires_reason_code_and_free_text_and_audits_both(settings):
    quote = _quote(settings)
    from freight_agent.domain.exceptions import ValidationFailureError
    import pytest

    with pytest.raises(ValidationFailureError, match="rejection reason code"):
        reject_review(settings, str(quote.id), "Offer is not suitable", None)
    rejected = reject_review(settings, str(quote.id), "Synthetic offer is no longer valid", "expired")
    assert rejected.review_status == ReviewStatus.rejected
    assert rejected.reject_reason_code == "expired"
    with get_session(settings) as session:
        event = session.scalar(select(AuditEventRow).where(AuditEventRow.action == "review_rejected"))
        details = json.loads(event.details_json)
    assert details == {"reason": "Synthetic offer is no longer valid", "reason_code": "expired"}


def test_mark_sent_is_audited_confirmation_only(settings, monkeypatch):
    quote = _quote(settings)
    draft = _approved_clarification(settings, quote)
    monkeypatch.setattr(
        "freight_agent.services.gmail_send._read_credentials",
        lambda *_: (_ for _ in ()).throw(AssertionError("mark-as-sent must never read Gmail credentials")),
    )
    marked = clarification.mark_draft_as_sent(settings, str(draft.id))
    assert marked.status == DraftStatus.sent_external
    with get_session(settings) as session:
        event = session.scalar(select(AuditEventRow).where(AuditEventRow.action == "user_marked_sent"))
        details = json.loads(event.details_json)
    assert details == {"delivery_verified": False}
    assert not hasattr(marked, "sent_at")


def test_mark_sent_api_records_status_without_delivery(settings):
    quote = _quote(settings)
    draft = _approved_clarification(settings, quote)
    with TestClient(create_app(settings)) as client:
        response = client.post(f"/api/drafts/{draft.id}/mark-sent", json={})
        saved = client.get("/api/drafts").json()
    assert response.status_code == 200
    assert response.json()["status"] == "sent_external"
    assert response.json()["message"] == "Marked sent by the user. Delivery was not verified."
    assert next(item for item in saved if item["id"] == str(draft.id))["status"] == "sent_external"


def test_gmail_send_api_is_disabled_by_default(settings):
    with TestClient(create_app(settings)) as client:
        response = client.post("/api/supplier-email-drafts/not-a-real-draft/send", json={
            "confirmation": "SEND", "idempotency_key": "demo",
        })
    assert response.status_code == 403
    assert response.json()["error"] == "Email sending is disabled for this deployment."


def test_reviewer_is_server_side_read_only_but_can_compare(settings):
    quote = _quote(settings)
    with _reviewer_client(settings) as client:
        session = client.get("/api/session").json()
        assert session["role"] == "reviewer"
        assert client.get(f"/api/workspace/quotes/{quote.id}").status_code == 200
        assert client.post("/api/workspace/comparison", json={
            "shipment_id": str(quote.shipment_id), "question": "Compare the demo quotation",
        }).status_code == 200
        assert client.post("/api/supplier-intelligence/query", json={
            "question": "Find demo suppliers",
        }).status_code == 200
        denied = [
            client.delete("/api/workspace/quotation-data"),
            client.post("/api/gmail/sync", json={"limit": 1}),
            client.post("/api/gmail/authorize", json={}),
            client.post(f"/api/quotes/{quote.id}/import", json={}),
            client.delete("/api/supplier-databases/demo-database"),
            client.post("/api/supplier-email-drafts/demo-draft/send", json={"confirmation": "SEND"}),
        ]
    assert all(response.status_code == 403 for response in denied)


def test_reviewer_read_routes_do_not_autoregister_supplier_database(settings):
    from freight_agent.db.models import SupplierDatabaseRow

    with _reviewer_client(settings) as client:
        with get_session(settings) as session:
            before = session.query(SupplierDatabaseRow).count()
        assert client.get("/api/supplier-databases").status_code == 200
        assert client.get("/api/destination-proposals").status_code == 200
        with get_session(settings) as session:
            after = session.query(SupplierDatabaseRow).count()
    assert after == before


def test_public_demo_disables_legacy_admin_and_all_gmail_reads(settings, monkeypatch):
    client = _reviewer_client(settings, public_demo_mode=True)
    with client:
        assert client.get("/api/session").json()["public_demo_mode"] is True
        rejected_admin = client.post("/api/login", json={"username": "admin", "password": "1234"})
        assert rejected_admin.status_code == 401
        assert client.get("/api/gmail/status").status_code == 403
        assert client.get("/api/gmail/inbox").status_code == 200
        assert client.get("/api/gmail/messages/demo-id").status_code == 403
        def should_not_read_mail(*_args, **_kwargs):
            raise AssertionError("public demo notifications must not read a connected mailbox")

        monkeypatch.setattr("freight_agent.services.gmail_sync.gmail_inbox", should_not_read_mail)
        assert client.get("/api/notifications").status_code == 200
        assert client.get("/api/gmail/inbox").json() == []


def test_local_admin_login_remains_available_outside_public_demo(settings):
    configured = settings.model_copy(update={"demo_login_enabled": True, "public_demo_mode": False})
    with TestClient(create_app(configured)) as client:
        response = client.post("/api/login", json={"username": "admin", "password": "1234"})
    assert response.status_code == 200
    assert response.json()["role"] == "admin"


def test_api_masks_absolute_document_paths(settings, tmp_path):
    quote = _quote(settings)
    private_path = str((tmp_path / "identity" / "synthetic.pdf").resolve())
    now = utcnow_iso()
    with get_session(settings) as session:
        from freight_agent.db.models import IntakeItemRow
        intake = session.get(IntakeItemRow, str(quote.intake_item_id))
        intake.stored_path = private_path
        session.add(SupplierDatabaseRow(
            id="demo-path-database", name="Synthetic demo database", description="Synthetic demo record",
            category="demo", routing_aliases_json="[]", csv_filename="demo.csv", csv_path=private_path,
            schema_json="[]", record_count=0, status="active", created_at=now, updated_at=now,
        ))
        session.commit()
    with TestClient(create_app(settings)) as client:
        response = client.get(f"/api/documents/{quote.intake_item_id}")
        database_response = client.get("/api/supplier-databases/demo-path-database")
    assert response.status_code == 200
    assert private_path not in response.text
    assert "[local path hidden]" in response.text
    assert database_response.status_code == 200
    assert private_path not in database_response.text
    assert "[local path hidden]" in database_response.text
