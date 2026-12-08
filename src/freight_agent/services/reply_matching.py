"""Resolve Gmail replies against local quotation records using explicit signals."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from email.utils import parseaddr

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import (CarrierRow, DestinationProposalRow, GmailMessageRow, IntakeItemRow,
                         QuotationRow, SupplierDatabaseRow)
from .replies import _contains_reference, _new_reply_text
from .supplier_workflow import supplier_name_key


@dataclass(frozen=True)
class ReplyTarget:
    intake_id: str
    supplier: str
    reference: str
    thread_id: str | None
    sender: str
    proposal_id: str | None = None
    quotation_id: str | None = None
    shipment_id: str | None = None
    route: str = ""
    linkable: bool = True


def _mail_identity(sender: str) -> tuple[str, str]:
    name, address = parseaddr(sender or "")
    return supplier_name_key(name), address.strip().casefold()


def _same_supplier(sender: str, target: ReplyTarget) -> bool:
    name, address = _mail_identity(sender)
    original_name, original_address = _mail_identity(target.sender)
    if address and address == original_address:
        return True
    # Sender names are useful review clues, but a different address cannot establish identity
    # on its own. A reference or thread is still required by the automatic matching rules.
    return bool(name and name in {original_name, supplier_name_key(target.supplier)})


def reply_targets(session: Session, message: GmailMessageRow) -> list[ReplyTarget]:
    """List current offers from the same mailbox, with one candidate per source offer."""
    proposals = session.execute(
        select(DestinationProposalRow, IntakeItemRow, GmailMessageRow)
        .join(IntakeItemRow, DestinationProposalRow.intake_id == IntakeItemRow.id)
        .join(GmailMessageRow, IntakeItemRow.gmail_message_id == GmailMessageRow.id)
        .join(SupplierDatabaseRow, DestinationProposalRow.database_id == SupplierDatabaseRow.id)
        .where(GmailMessageRow.account_id == message.account_id, GmailMessageRow.id != message.id,
               GmailMessageRow.classification.in_(("NEW_QUOTATION", "UNCERTAIN")),
               SupplierDatabaseRow.status == "active")
        .order_by(DestinationProposalRow.created_at.desc(), DestinationProposalRow.id.desc())
    ).all()
    targets = []
    proposal_sources: set[str] = set()
    for proposal, intake, original in proposals:
        if intake.id in proposal_sources:
            continue
        proposal_sources.add(intake.id)
        if proposal.status not in {"needs_information", "ready_for_approval", "approved", "imported"}:
            continue
        values = json.loads(proposal.result_json or "{}").get("values", {})
        supplier = str(values.get("Supplier_Name") or "")
        reference = str(values.get("Quotation_Reference") or "").strip()
        origin, destination = values.get("Origin_City"), values.get("Destination_City")
        route = f"{origin} → {destination}" if origin and destination else ""
        targets.append(ReplyTarget(intake.id, supplier, reference, original.gmail_thread_id,
                                   original.sender, proposal_id=proposal.id, route=route,
                                   linkable=proposal.status != "imported"))
    legacy = session.execute(
        select(QuotationRow, IntakeItemRow, GmailMessageRow, CarrierRow)
        .join(IntakeItemRow, QuotationRow.intake_item_id == IntakeItemRow.id)
        .join(GmailMessageRow, IntakeItemRow.gmail_message_id == GmailMessageRow.id)
        .outerjoin(CarrierRow, QuotationRow.carrier_id == CarrierRow.id)
        .where(GmailMessageRow.account_id == message.account_id, GmailMessageRow.id != message.id,
               GmailMessageRow.classification.in_(("NEW_QUOTATION", "UNCERTAIN")),
               QuotationRow.disposition.is_(None),
               QuotationRow.review_status.in_(("extracted", "approved", "imported")))
        .order_by(QuotationRow.version.desc(), QuotationRow.id)
    ).all()
    seen = proposal_sources.copy()
    for quote, intake, original, carrier in legacy:
        if intake.id in seen:
            continue
        seen.add(intake.id)
        route = f"{quote.origin} → {quote.destination}" if quote.origin and quote.destination else ""
        targets.append(ReplyTarget(intake.id, carrier.name if carrier else "", quote.quote_reference or "",
                                   original.gmail_thread_id, original.sender,
                                   quotation_id=quote.id, shipment_id=quote.shipment_id, route=route))
    return targets


def match_reply(message: GmailMessageRow, targets: list[ReplyTarget]) -> ReplyTarget | None:
    sender_matches = [target for target in targets if _same_supplier(message.sender, target)]
    if not sender_matches:
        return None
    supplier_keys = {supplier_name_key(target.supplier) for target in sender_matches if target.supplier}
    supplier_targets = [target for target in targets if target in sender_matches
                        or supplier_name_key(target.supplier) in supplier_keys]
    # The reply subject can preserve the reference. Do not use older quoted body text as a signal.
    text = (message.subject or "") + "\n" + _new_reply_text(message.body_text or "")
    referenced = [target for target in targets if _contains_reference(target.reference, text)]
    threaded = [target for target in targets if message.gmail_thread_id
                and target.thread_id == message.gmail_thread_id]
    if referenced:
        if len({target.reference.casefold() for target in referenced}) > 1:
            return None
        matches = [target for target in referenced if target in sender_matches]
        if len(matches) == 1 and matches[0].linkable and (not threaded or matches[0] in threaded):
            match = matches[0]
            if match in threaded or _mail_identity(message.sender)[1] == _mail_identity(match.sender)[1]:
                return match
        return None
    if re.search(r"(?im)\b(?:quotation|quote)\s+(?:ref(?:erence)?\b|number\b|no\.|#)\s*[:#]?\s*[\w/-]+", text):
        return None
    # A supplier with several open quotations must explicitly identify the offer.
    if len(supplier_targets) == 1 and threaded == supplier_targets:
        supplier = supplier_targets[0]
        if supplier.linkable and _mail_identity(message.sender)[1] == _mail_identity(supplier.sender)[1]:
            return supplier
    return None
