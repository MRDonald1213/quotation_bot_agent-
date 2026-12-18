"""Shipment-scoped decisions over imported Gmail quotation proposals."""
from __future__ import annotations

import json
import re
from datetime import date
from email.utils import parseaddr
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import Settings
from ..db.engine import get_session
from ..db.models import AuditEventRow, DestinationProposalRow, GmailMessageRow, IntakeItemRow, ShipmentRow, utcnow_iso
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


def archived_offer_ids(session: Session) -> set[str]:
    """Project recorded decisions onto the archive without altering imported data."""
    latest = {}
    daily = set()
    winners = set()
    events = session.scalars(select(AuditEventRow).where(
        AuditEventRow.entity_type.in_(("daily_offer", "comparison_decision"))
    ).order_by(text("audit_events.rowid")))
    for event in events:
        if event.entity_type == "comparison_decision":
            latest[event.entity_id] = _decision(event)
        elif event.action.startswith("accepted/"):
            winners.add(event.entity_id)
            daily.update(json.loads(event.details_json).get("compared", []))
    for decision in latest.values():
        if decision:
            winners.add(decision["selected_id"])
            daily.update(decision["archived"])
    return daily - winners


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


def _route_matches(shipment: ShipmentRow, values: dict) -> bool:
    def normalize(value: str | None) -> str:
        return " ".join(re.findall(r"\w+", str(value or "").casefold()))

    if shipment.notes:
        from .company_requirements import transport_mode
        try:
            request = json.loads(shipment.notes)
        except ValueError:
            request = {}
        if isinstance(request, dict) and request.get("reference") == shipment.reference and request.get("mode"):
            if transport_mode(request["mode"]) != transport_mode(values.get("Transport_Mode") or ""):
                return False
    candidate = (values.get("Origin_City"), values.get("Destination_City"), values.get("Cargo_Type"))
    expected = (shipment.origin, shipment.destination, shipment.cargo_description)
    return tuple(map(normalize, candidate)) == tuple(map(normalize, expected))


def _request_is_decided(session: Session, shipment_id: str, arrival: date) -> bool:
    if _decision(_last_event(session, _group_id(shipment_id, arrival))):
        return True
    events = session.scalars(select(AuditEventRow).where(
        AuditEventRow.entity_type == "daily_offer", AuditEventRow.action == f"accepted/{arrival}",
    ))
    return any(json.loads(event.details_json).get("request_id") == shipment_id for event in events)


def _thread_requests(session: Session, message: GmailMessageRow) -> set[str]:
    if not message.account_id or not message.gmail_thread_id:
        return set()
    sender = parseaddr(message.sender or "")[1].casefold()
    if not sender:
        return set()
    prior = session.execute(
        select(IntakeItemRow.shipment_id, GmailMessageRow.sender)
        .join(GmailMessageRow, GmailMessageRow.id == IntakeItemRow.gmail_message_id)
        .join(DestinationProposalRow, DestinationProposalRow.intake_id == IntakeItemRow.id)
        .where(GmailMessageRow.account_id == message.account_id,
               GmailMessageRow.gmail_thread_id == message.gmail_thread_id,
               GmailMessageRow.id != message.id, IntakeItemRow.shipment_id.is_not(None),
               DestinationProposalRow.status == "imported")
    )
    return {shipment_id for shipment_id, address in prior if parseaddr(address or "")[1].casefold() == sender}


def assign_pilot_request(session: Session, intake: IntakeItemRow, result: dict, actor: str) -> None:
    """Link an explicit reference or a corroborated supplier thread, then check scope."""
    from .replies import _new_reply_text

    source = intake.raw_text
    message = session.get(GmailMessageRow, intake.gmail_message_id) if intake.gmail_message_id else None
    if message:
        source = (message.subject or "") + "\n" + _new_reply_text(message.body_text or "")
    references = set(re.findall(
        r"(?im)^\s*(?:RFQ|Shipment Request|Shipment Reference)\s*[:#]\s*([\w/-]{1,120})\s*$", source,
    ))
    shipment = None
    matching = "explicit reference, route and cargo"
    if len(references) == 1:
        shipment = session.scalar(select(ShipmentRow).where(ShipmentRow.reference == next(iter(references))))
    elif not references and message:
        linked_requests = _thread_requests(session, message)
        if len(linked_requests) == 1:
            shipment = session.get(ShipmentRow, next(iter(linked_requests)))
            matching = "supplier thread, route and cargo"
    if shipment is None or shipment.status != "open":
        if references or message:
            result["request_attention"] = "No single open freight request was found. Review the source before assigning it."
        return
    fields = ("Origin_City", "Destination_City", "Cargo_Type")
    if any(result["field_status"].get(field) != "high_confidence" for field in fields):
        return
    if not _route_matches(shipment, result["values"]):
        result["request_attention"] = "The matched request has different route or cargo details. Check the transport mode as well."
        return
    arrival = result["values"].get("Quotation_Received_Date")
    if arrival and _request_is_decided(session, shipment.id, date.fromisoformat(arrival)):
        result["request_attention"] = "The matched request already has a recorded decision for this arrival date."
        return
    if intake.shipment_id is None:
        intake.shipment_id = shipment.id
        _audit(session, "intake_item", intake.id, "shipment_linked",
               {"shipment_id": shipment.id, "actor": actor, "matching": matching})


def link_shipment(settings: Settings, proposal_id: str, shipment_id: str, actor: str,
                  *, previous_id: str | None = None, reassign: bool = False) -> None:
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        proposal = session.get(DestinationProposalRow, proposal_id)
        shipment = session.get(ShipmentRow, shipment_id)
        if proposal is None or shipment is None:
            raise NotFoundError("Quotation or shipment request not found")
        intake = session.get(IntakeItemRow, proposal.intake_id)
        if proposal.status != "imported" or (not settings.company_scope and not intake.gmail_message_id):
            raise ValidationFailureError("Choose an imported quotation")
        current_id = intake.shipment_id
        if reassign:
            if not settings.company_scope or not previous_id or current_id != previous_id:
                raise ValidationFailureError("The quotation's freight request has changed. Reload it before moving the offer.")
        elif current_id is not None:
            if current_id != shipment_id:
                raise ValidationFailureError("This quotation already belongs to another shipment request")
            return
        if shipment.status != "open":
            raise ValidationFailureError("Choose an open freight request.")
        if current_id == shipment_id:
            return
        values = json.loads(proposal.result_json).get("values", {})
        try:
            arrival = date.fromisoformat(values.get("Quotation_Received_Date") or "")
        except ValueError:
            raise ValidationFailureError("The quotation needs a valid arrival date") from None
        if _request_is_decided(session, shipment_id, arrival) or (
                current_id and _request_is_decided(session, current_id, arrival)):
            raise ValidationFailureError("This request already has a recorded comparison decision. Review the decision before moving offers.")
        if settings.company_scope and not _route_matches(shipment, values):
            raise ValidationFailureError("The freight request's origin, destination, cargo and requested transport mode must match the offer.")
        intake.shipment_id = shipment_id
        _audit(session, "destination_proposal", proposal_id, "shipment_reassigned" if reassign else "shipment_linked",
               {"shipment_id": shipment_id, "previous_shipment_id": current_id, "actor": actor})
        session.commit()


def _offers(session: Session, arrival: date, *, uploaded: bool = False) -> list[dict]:
    statement = select(DestinationProposalRow, IntakeItemRow).join(
        IntakeItemRow, DestinationProposalRow.intake_id == IntakeItemRow.id,
    ).where(DestinationProposalRow.status == "imported")
    if not uploaded:
        statement = statement.where(IntakeItemRow.gmail_message_id.is_not(None))
    rows = session.execute(statement.order_by(*DestinationProposalRow.newest_first())).all()
    by_quote = {}
    for proposal, intake in rows:
        result = json.loads(proposal.result_json)
        values = result.get("values", {})
        quote_id = values.get("Quotation_ID")
        if quote_id and values.get("Quotation_Received_Date") == arrival.isoformat():
            by_quote.setdefault(quote_id, {"proposal_id": proposal.id, "id": quote_id,
                "request_attention": result.get("request_attention"), "shipment_id": intake.shipment_id, "supplier": values.get("Supplier_Name"),
                "reference": values.get("Quotation_Reference"),
                "valid_until": values.get("Quotation_Valid_Until")})
    return list(by_quote.values())


def comparison_decisions(settings: Settings, arrival: date) -> dict:
    with get_session(settings) as session:
        offers = _offers(session, arrival, uploaded=bool(settings.company_scope))
        shipments = session.scalars(select(ShipmentRow).order_by(ShipmentRow.reference)).all()
        groups = []
        for shipment in shipments:
            members = [offer for offer in offers if offer["shipment_id"] == shipment.id]
            if members:
                event = _last_event(session, _group_id(shipment.id, arrival))
                report = compare_supplier_master_quotes(settings, arrival, {offer["id"] for offer in members})
                groups.append({"shipment_id": shipment.id, "route": f"{shipment.origin} → {shipment.destination}",
                               "offers": members, "decision": _decision(event), "revision": event.id if event else None,
                               "assignment_locked": _request_is_decided(session, shipment.id, arrival),
                               "recommendations": _recommendations(report, eligible_only=bool(settings.company_scope))})
        return {"groups": groups, "unlinked": [offer for offer in offers if offer["shipment_id"] is None],
                "request_details": {
                    s.id: {"reference": s.reference, "origin": s.origin, "destination": s.destination,
                           "cargo": s.cargo_description}
                    for s in shipments if s.status == "open"
                },
                "shipments": [{"id": s.id, "label": f"{s.reference} · {s.origin} → {s.destination}"} for s in shipments if s.status == "open"]}


def _recommendations(report: dict, *, eligible_only: bool = False) -> list[dict]:
    by_id = {quote["Quotation_ID"]: quote for quote in report["quotes"]}
    results = []
    for group in report["groups"]:
        key = "recommended_quote_id" if eligible_only else "lowest_confirmed_total_quote_id"
        winner = by_id.get(group[key])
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
            members = {offer["id"]: offer for offer in _offers(session, arrival, uploaded=bool(settings.company_scope))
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
