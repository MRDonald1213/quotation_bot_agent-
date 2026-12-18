"""Human names for quotations: who quoted, and from where to where.

Filenames and email subjects are poor labels ("IMG_2874.pdf", "FW: quote"), so every list in
the app is titled from what the agent actually understood. This is display-only — the stored
filename and subject stay untouched for traceability.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

# A route endpoint on a document is a full delivery address; people only need the city.
_ADDRESS_NOISE = re.compile(
    r"(warehouse|terminal|depot|zone|street|str\.?|avenue|ave\.?|road|rd\.?|building|bldg\.?"
    r"|block|floor|industrial|logistics|office|no\.?)", re.I)
_EMAIL_PREFIX = re.compile(r"^\s*(?:(?:re|fw|fwd|aw)\s*:\s*)+", re.I)
_SYNTHETIC_NAME = re.compile(r"^gmail-[0-9a-z]+-(?:quotation|reply|body)\b", re.I)

MAX_NAME_LENGTH = 90


def place(value: str | None) -> str:
    """The shortest honest label for an endpoint: a city, not a warehouse address."""
    if not value:
        return ""
    text = str(value).strip()
    parts = [part.strip() for part in re.split(r"[,;]|\s{2,}", text) if part.strip()]
    for part in parts:
        if len(part) <= 30 and not _ADDRESS_NOISE.search(part):
            return part
    return (parts[0] if parts else text)[:30]


def supplier_label(value: str | None) -> str:
    """A supplier name people recognise, without the legal-form noise."""
    if not value:
        return ""
    cleaned = re.sub(r"\s+", " ", str(value)).strip().strip("-–—·,.;:")
    return cleaned[:60]


def email_subject_label(subject: str | None, fallback: str | None = None) -> str:
    text = _EMAIL_PREFIX.sub("", str(subject or "").strip())
    text = re.sub(r"\s+", " ", text)
    if not text:
        text = str(fallback or "").strip()
    return text[:MAX_NAME_LENGTH] if text else "Quotation"


def quotation_name(supplier: str | None = None, origin: str | None = None,
                   destination: str | None = None, fallback: str | None = None) -> str:
    """"Maersk Line — Shanghai to Los Angeles", degrading gracefully when a part is unknown."""
    who = supplier_label(supplier)
    from_place = place(origin)
    to_place = place(destination)
    route = f"{from_place} to {to_place}" if from_place and to_place else (from_place or to_place)
    if who and route:
        name = f"{who} — {route}"
    elif who or route:
        name = who or route
    else:
        name = ""
    if not name:
        name = email_subject_label(None, fallback) if fallback else "Quotation"
    elif len(name) < 12 and fallback:
        name = f"{name} — {email_subject_label(fallback)}"
    return name[:MAX_NAME_LENGTH].strip()


def sender_label(value: str | None) -> str:
    """The display name on someone's own mail, used until the supplier is confirmed by extraction."""
    from email.utils import parseaddr

    name, address = parseaddr(str(value or ""))
    cleaned = re.sub(r"\s+", " ", str(name or "")).strip()
    return cleaned or (address.split("@")[0] if address else "")


def _display_filename(value: str | None) -> str:
    """The workspace name the agent wrote for an email body ("gmail-38a54e88-quotation.txt") is a
    storage artifact, not something a person should read as a title."""
    text = str(value or "").strip()
    return "" if _SYNTHETIC_NAME.match(text) else text


def names_for_intakes(session: Session, intake_ids: Iterable[str]) -> dict[str, str]:
    """Load display fields in batches, without fetching document bodies or evidence."""
    from ..db.models import CarrierRow, IntakeItemRow as Intake, QuotationRow as Quote

    ids = list(dict.fromkeys(intake_ids))
    labels: dict[str, str] = {}
    # Leave room under SQLite's parameter limit even on older builds.
    for start in range(0, len(ids), 500):
        stmt = (
            select(Intake.id, Intake.subject, Intake.original_filename, Intake.sender, Intake.created_at,
                   Quote.id, Quote.origin, Quote.destination, CarrierRow.name)
            .outerjoin(Quote, Quote.intake_item_id == Intake.id)
            .outerjoin(CarrierRow, CarrierRow.id == Quote.carrier_id)
            .where(Intake.id.in_(ids[start:start + 500]))
            .order_by(Intake.id, Quote.created_at, Quote.id)
        )
        for key, subject, filename, sender, created, quote_id, origin, destination, carrier in session.execute(stmt):
            if key in labels:
                continue
            fallback = subject or _display_filename(filename)
            if quote_id is None and not fallback:
                labels[key] = unread_label(sender, created)
            else:
                labels[key] = quotation_name(
                    supplier=carrier if carrier is not None else sender_label(sender),
                    origin=origin, destination=destination, fallback=fallback,
                )
    return labels


def name_for_intake(session: Session, intake_id: str) -> str:
    return names_for_intakes(session, [intake_id]).get(intake_id, "Quotation")


def unread_label(sender: str | None, created_at: str | None) -> str:
    who = sender_label(sender)
    arrived = str(created_at or "")[:10]
    if who:
        return f"{who} — received {arrived}" if arrived else who
    return f"Quotation received {arrived}" if arrived else "Quotation"


def name_for_message(session, message_row_id: str) -> str:
    from ..db.models import GmailMessageRow, IntakeItemRow

    message = session.get(GmailMessageRow, message_row_id)
    if message is None:
        return "Quotation"
    intake = session.query(IntakeItemRow).filter(IntakeItemRow.gmail_message_id == message.id).first()
    if intake is not None:
        return name_for_intake(session, intake.id)
    return quotation_name(supplier=sender_label(message.sender),
                          fallback=message.subject or "Quotation email")


def name_for_quotation(session, quotation_id: str | None) -> str:
    """The same human label for a stored quote, used by drafts and comparison cards."""
    from ..db.models import QuotationRow

    if not quotation_id:
        return "Quotation"
    quote = session.get(QuotationRow, quotation_id)
    if quote is None:
        return "Quotation"
    if quote.intake_item_id:
        named = name_for_intake(session, str(quote.intake_item_id))
        if named != "Quotation":
            return named
    from ..db.models import CarrierRow

    carrier = session.get(CarrierRow, quote.carrier_id) if quote.carrier_id else None
    return quotation_name(supplier=carrier.name if carrier else quote.quote_reference,
                          origin=quote.origin, destination=quote.destination,
                          fallback=quote.quote_reference)


__all__ = ["email_subject_label", "place", "quotation_name", "sender_label", "supplier_label",
           "name_for_intake", "names_for_intakes", "name_for_message", "name_for_quotation", "unread_label"]
