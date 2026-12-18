import json
from datetime import date

from fastapi.testclient import TestClient

from freight_agent.api.app import create_app
from freight_agent.db.engine import get_session
from freight_agent.db.models import (
    AuditEventRow, DestinationProposalRow, GmailAccountRow, GmailMessageRow, IntakeItemRow, utcnow_iso,
)
from freight_agent.services.shipments import create_shipment
from freight_agent.services.supplier_databases import list_supplier_databases


def test_selection_and_reopen_are_scoped_to_the_linked_shipment(settings):
    arrival = date.today().isoformat()
    shipments = [str(create_shipment(settings, reference=ref, name=ref, origin="Baku",
                    destination="Hamburg", cargo_description="Parts").id) for ref in ("RFQ-1", "RFQ-2")]
    database, = list_supplier_databases(settings)
    now = utcnow_iso()
    with get_session(settings) as session:
        session.add(GmailAccountRow(id="mail", email="test@example.test", status="connected",
                                    created_at=now, updated_at=now))
        session.flush()
        for identifier, shipment in zip(("A", "B", "C", "D"), [shipments[0], shipments[0], shipments[1], None]):
            session.add(GmailMessageRow(id=identifier, gmail_message_id=identifier, account_id="mail",
                                       sender="vendor@example.test", source_hash=identifier, created_at=now))
            session.flush()
            session.add(IntakeItemRow(id=identifier, shipment_id=shipment, source_type="gmail_body",
                                      original_filename="quote.txt", stored_path="quote.txt", content_sha256=identifier,
                                      raw_text="", file_size_bytes=0, gmail_message_id=identifier,
                                      classification_status="relevant", processing_status="processed", created_at=now))
            session.flush()
            session.add(DestinationProposalRow(id=identifier, intake_id=identifier, database_id=database["id"],
                status="imported", schema_json="[]", revision_key=identifier, source_hash=identifier,
                result_json=json.dumps({"values": {"Quotation_ID": identifier, "Quotation_Received_Date": arrival,
                                                   "Supplier_Name": identifier}}), created_at=now, updated_at=now))
        session.commit()
    path = f"/api/comparison/decisions?arrival_date={arrival}"
    with TestClient(create_app(settings)) as client:
        payload = client.get(path).json()
        assert [offer["id"] for offer in payload["unlinked"]] == ["D"]
        selection = {"action": "select", "quotation_id": "A", "shipment_id": shipments[0],
                     "expected_ids": ["A", "B"], "revision": None}
        assert client.post(path, json={**selection, "expected_ids": ["A"]}).status_code == 400
        response = client.post(path, json=selection)
        assert response.status_code == 200, response.text
        chosen, unrelated = response.json()["groups"]
        assert chosen["decision"]["selected_id"] == "A"
        assert list(chosen["decision"]["archived"]) == ["B"]
        assert unrelated["decision"] is None
        from freight_agent.services.comparison_decisions import archived_offer_ids
        with get_session(settings) as session:
            assert archived_offer_ids(session) == {"B"}
        assert client.post(path, json=selection).status_code == 400
        link = {"action": "link", "proposal_id": "D", "shipment_id": shipments[0]}
        assert client.post(path, json=link).status_code == 400
        reopen = {"action": "reopen", "shipment_id": shipments[0], "revision": chosen["revision"]}
        assert client.post(path, json=reopen).json()["groups"][0]["decision"] is None
        with get_session(settings) as session:
            assert not archived_offer_ids(session)
        assert client.post(path, json=reopen).status_code == 400
        assert client.post(path, json=link).status_code == 200
        assert client.post(path, json=selection).status_code == 400
    with get_session(settings) as session:
        assert session.query(AuditEventRow).filter_by(entity_type="comparison_decision").count() == 2
        assert session.get(DestinationProposalRow, "B").status == "imported"


def test_comparison_can_create_a_request_and_explain_verified_recommendations(settings, monkeypatch):
    arrival = date.today().isoformat()
    path = f"/api/comparison/decisions?arrival_date={arrival}"
    with TestClient(create_app(settings)) as client:
        payload = {"action": "create_shipment", "reference": "RFQ-100", "origin": "Baku",
                   "destination": "Hamburg", "cargo_description": "Parts"}
        assert client.post(path, json={**payload, "cargo_description": ""}).status_code == 400
        response = client.post(path, json=payload)
        assert response.status_code == 200
        shipment_id = response.json()["created_shipment_id"]
        assert response.json()["request_details"][shipment_id] == {
            "reference": "RFQ-100", "origin": "Baku", "destination": "Hamburg", "cargo": "Parts",
        }
        assert response.json()["shipments"] == [{"id": shipment_id, "label": "RFQ-100 · Baku → Hamburg"}]
        assert client.post(path, json=payload).status_code == 400

        def groups(_settings, _arrival):
            return {"groups": [{"shipment_id": shipment_id, "recommendations": [
                {"id": "winner", "supplier": "Sample Freight", "total": "1200", "currency": "USD",
                 "basis": "per container", "compatible_count": 2, "unknown_totals": 1}
            ]}]}

        monkeypatch.setattr("freight_agent.services.comparison_decisions.comparison_decisions", groups)
        monkeypatch.setattr("freight_agent.agents.chat_agent.phrase",
                            lambda _settings, *, question, findings: findings)
        explain = f"/api/comparison/explain?arrival_date={arrival}"
        assert client.post(explain, json={"shipment_id": shipment_id, "quotation_id": "other"}).status_code == 404
        response = client.post(explain, json={"shipment_id": shipment_id, "quotation_id": "winner"})
        assert response.status_code == 200
        assert "USD 1200" in response.json()["explanation"]
