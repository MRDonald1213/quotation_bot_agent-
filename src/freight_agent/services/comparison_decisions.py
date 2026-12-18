"""Shipment-scoped decisions over imported Gmail quotation proposals."""
from __future__ import annotations

import json
import re
from datetime import date
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import Settings
from ..db.engine import get_session
from ..db.models import AuditEventRow, DestinationProposalRow, IntakeItemRow, ShipmentRow, utcnow_iso
from ..domain.exceptions import NotFoundError, ValidationFailureError
from .comparison import compare_supplier_master_quotes


def _audit(session: Session, entity: str, identifier: str, action: str, details: dict) -> None:
    session.add(AuditEventRow(id=str(uuid4()), entity_type=entity, entity_id=identifier,
                              action=action, details_json=json.dumps(details), created_at=utcnow_iso()))


def _group_id(shipment_id: str, arrival: date) -> str:
    return str(uuid5(NAMESPACE_URL, f"freight-comparison/{shipment_id}/{arrival.isoformat()}"))


def _last_event(session: Session, group_id: str) -> AuditEventRow | None:
    return session.scalar(select(AuditEventRow).where(
        AuditEventRow.entity_type == "comparison_decision", AuditEventRow.entity_id == group_id,
    ).order_by(text("audit_events.rowid DESC")).limit(1))


def _decision(event: AuditEventRow | None) -> dict | None:
    return json.loads(event.details_json) if event and event.action == "selected" else None


def match_explicit_shipment(session: Session, intake: IntakeItemRow) -> None:
    """Resolve a labelled request reference from the original Gmail message."""
    from ..db.models import GmailMessageRow
    from .replies import _new_reply_text

    if intake.shipment_id or not intake.gmail_message_id:
        return
    message = session.get(GmailMessageRow, intake.gmail_message_id)
    if not message:
        return
    references = set(re.findall(
        r"(?im)^\s*(?:RFQ|Shipment Request|Shipment Reference)\s*[:#]\s*([\w/-]+)\s*$",
        message.subject + "\n" + _new_reply_text(message.body_text),
    ))
    if len(references) == 1:
        shipment = session.scalar(select(ShipmentRow).where(ShipmentRow.reference == references.pop()))
        if shipment:
            intake.shipment_id = shipment.id
            _audit(session, "intake_item", intake.id, "shipment_linked",
                   {"shipment_id": shipment.id, "actor": "Explicit Gmail request reference"})


def link_shipment(settings: Settings, proposal_id: str, shipment_id: str, actor: str) -> None:
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        proposal = session.get(DestinationProposalRow, proposal_id)
        shipment = session.get(ShipmentRow, shipment_id)
        if proposal is None or shipment is None:
            raise NotFoundError("Quotation or shipment request not found")
        intake = session.get(IntakeItemRow, proposal.intake_id)
        if not intake.gmail_message_id or proposal.status != "imported":
            raise ValidationFailureError("Choose an imported Gmail quotation")
        if intake.shipment_id is not None:
            if intake.shipment_id != shipment_id:
                raise ValidationFailureError("This quotation already belongs to another shipment request")
            return
        values = json.loads(proposal.result_json).get("values", {})
        try:
            arrival = date.fromisoformat(values.get("Quotation_Received_Date") or "")
        except ValueError:
            raise ValidationFailureError("The quotation needs a valid arrival date") from None
        if _decision(_last_event(session, _group_id(shipment_id, arrival))):
            raise ValidationFailureError("Reopen the comparison before linking more offers")
        intake.shipment_id = shipment_id
        _audit(session, "destination_proposal", proposal_id, "shipment_linked",
               {"shipment_id": shipment_id, "actor": actor})
        session.commit()


def _offers(session: Session, arrival: date) -> list[dict]:
    rows = session.execute(select(DestinationProposalRow, IntakeItemRow).join(
        IntakeItemRow, DestinationProposalRow.intake_id == IntakeItemRow.id,
    ).where(DestinationProposalRow.status == "imported", IntakeItemRow.gmail_message_id.is_not(None))
        .order_by(*DestinationProposalRow.newest_first())).all()
    by_quote = {}
    for proposal, intake in rows:
        values = json.loads(proposal.result_json).get("values", {})
        quote_id = values.get("Quotation_ID")
        if quote_id and values.get("Quotation_Received_Date") == arrival.isoformat():
            by_quote.setdefault(quote_id, {"proposal_id": proposal.id, "id": quote_id,
                "shipment_id": intake.shipment_id, "supplier": values.get("Supplier_Name"),
                "reference": values.get("Quotation_Reference"),
                "valid_until": values.get("Quotation_Valid_Until")})
    return list(by_quote.values())


def comparison_decisions(settings: Settings, arrival: date) -> dict:
    with get_session(settings) as session:
        offers = _offers(session, arrival)
        shipments = session.scalars(select(ShipmentRow).order_by(ShipmentRow.reference)).all()
        groups = []
        for shipment in shipments:
            members = [offer for offer in offers if offer["shipment_id"] == shipment.id]
            if members:
                event = _last_event(session, _group_id(shipment.id, arrival))
                report = compare_supplier_master_quotes(settings, arrival, {offer["id"] for offer in members})
                groups.append({"shipment_id": shipment.id, "route": f"{shipment.origin} → {shipment.destination}",
                               "offers": members, "decision": _decision(event), "revision": event.id if event else None,
                               "recommendations": _recommendations(report)})
        return {"groups": groups, "unlinked": [offer for offer in offers if offer["shipment_id"] is None],
                "shipments": [{"id": s.id, "label": f"{s.reference} · {s.origin} → {s.destination}"} for s in shipments]}


def _recommendations(report: dict) -> list[dict]:
    by_id = {quote["Quotation_ID"]: quote for quote in report["quotes"]}
    results = []
    for group in report["groups"]:
        winner = by_id.get(group["lowest_confirmed_total_quote_id"])
        if not winner:
            continue
        results.append({
            "id": winner["Quotation_ID"],
            "supplier": winner["Supplier_Name"],
            "reference": winner["Quotation_Reference"],
            "total": winner["confirmed_total"],
            "currency": winner["Currency"],
            "basis": winner["Pricing_Basis"],
            "compatible_count": len(group["quotation_ids"]),
            "unknown_totals": group["quotes_with_unknown_total"],
        })
    return results


def decide_comparison(settings: Settings, arrival: date, shipment_id: str, actor: str,
                      quote_id: str | None, revision: str | None,
                      expected_ids: list[str] | None = None, note: str = "",
                      allow_expired: bool = False) -> None:
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        identifier = _group_id(shipment_id, arrival)
        event = _last_event(session, identifier)
        current = _decision(event)
        if revision != (event.id if event else None):
            raise ValidationFailureError("This comparison changed. Reload it and try again.")
        if quote_id is None:
            if current is None:
                raise ValidationFailureError("This comparison has no selection to reopen")
            _audit(session, "comparison_decision", identifier, "reopened",
                   {"actor": actor, "selection": current})
        else:
            if current is not None:
                raise ValidationFailureError("Reopen the comparison before changing the selection")
            members = {offer["id"]: offer for offer in _offers(session, arrival)
                       if offer["shipment_id"] == shipment_id}
            if len(members) < 2 or quote_id not in members:
                raise ValidationFailureError("Select an offer from a shipment with at least two imported offers")
            if set(expected_ids or []) != members.keys():
                raise ValidationFailureError("The offers changed. Reload the comparison before selecting.")
            winner = members[quote_id]
            validity = winner["valid_until"]
            try:
                expired = bool(validity and date.fromisoformat(validity[:10]) < date.today())
            except ValueError:
                raise ValidationFailureError("Verify the offer validity before selecting") from None
            if expired and not allow_expired:
                raise ValidationFailureError("Confirm that you want to select an expired offer")
            reason = f"Not selected · {winner['supplier'] or winner['reference'] or 'Offer'} chosen on {date.today():%d.%m.%Y} by {actor}"
            _audit(session, "comparison_decision", identifier, "selected", {
                "selected_id": quote_id, "archived": {key: reason for key in members if key != quote_id},
                "actor": actor, "selected_at": utcnow_iso(), "note": note,
            })
        session.commit()
