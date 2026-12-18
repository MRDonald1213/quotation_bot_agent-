"""Local supplier correspondence about an already imported quotation."""

import json
import re
from datetime import date
from sqlalchemy.orm import Session
from uuid import uuid4

from sqlalchemy import select, text, literal_column

from ..config import Settings
from ..db.engine import get_session
from ..db.models import (
    AuditEventRow,
    DestinationProposalRow,
    GmailAccountRow,
    GmailMessageRow,
    IntakeItemRow,
    SupplierEmailDraftRow,
    utcnow_iso,
)
from ..domain.exceptions import ValidationFailureError
from .comparison import compare_supplier_master_quotes
from .draft_language import language_for
from .gmail_drafts import _address, _validate_content


def preview(quote: dict, language: str) -> dict | None:
    if quote.get("supplier_reply"):
        return None
    reasons = quote["ranking_blockers"]
    if (
        quote["review_stage"] != "imported"
        or quote["availability_status"] != "active"
        or not {"cost", "request"}.intersection(reasons)
        or "synthetic" in quote["Record_Data_Status"].lower()
    ):
        return None
    i = {"ru": 1, "az": 2}.get(language, 0)
    ref = quote["Quotation_Reference"]
    route = " → ".join(filter(None, [quote["Origin_City"], quote["Destination_City"]]))
    title = ("Quotation details", "Уточнение по ставке", "Tariflə bağlı dəqiqləşdirmə")[
        i
    ]
    subject = " ".join(f"{title} {ref} · {route}".split())
    lines = [("Hello,", "Здравствуйте!", "Salam!")[i], "", subject, ""]
    if "request" in reasons:
        lines.append(
            (
                "If this quote was in response to a request from us, could you include our original request number in your reply on a separate line (RFQ: followed by the number)? If it was a standalone quote, please let us know.",
                "Если вы отвечали на нашу заявку, укажите, пожалуйста, её номер отдельной строкой после «RFQ:». Если ставку вы прислали без заявки, просто сообщите об этом.",
                "Təklif bizim sorğuya cavabdırsa, zəhmət olmasa, cavabda sorğumuzun nömrəsini ayrıca sətirdə «RFQ:» qeydindən sonra yazın. Təklifi sorğu olmadan göndərmisinizsə, bunu bildirin.",
            )[i]
        )
    if "cost" in reasons:
        rate = " ".join(
            filter(
                None, [quote["Currency"], quote["Quoted_Price"], quote["Pricing_Basis"]]
            )
        )
        if rate:
            lines.extend(
                [
                    "",
                    ("Quoted rate", "Указанная ставка", "Göstərilən tarif")[i]
                    + ": "
                    + rate,
                ]
            )
        lines.append(
            (
                "Could you confirm the total for this shipment, the currency and the unit the rate applies to? Please list fuel and other charges, indicating which are included, which are extra and whether any can change.",
                "Уточните, пожалуйста, итоговую стоимость перевозки, валюту и единицу расчёта. Какие надбавки, включая топливную, входят в ставку, какие оплачиваются отдельно и какие могут измениться?",
                "Daşımanın yekun məbləğini, valyutanı və tarifin hansı vahidə görə hesablandığını dəqiqləşdirə bilərsiniz? Yanacaq və digər əlavə haqlardan hansıları tarifə daxildir, hansıları ayrıca ödənilir və hansıları dəyişə bilər?",
            )[i]
        )
    lines.extend(["", ("Thank you.", "Спасибо!", "Təşəkkür edirəm!")[i]])
    return {"subject": subject, "body": "\n".join(lines)}


def prepare(settings: Settings, quotation_id: str) -> dict:
    if not settings.company_scope or settings.public_demo_mode:
        raise ValidationFailureError(
            "Sign in to your own workspace to prepare supplier mail."
        )
    report = compare_supplier_master_quotes(settings, quotation_ids={quotation_id})
    if len(report["quotes"]) != 1:
        raise ValidationFailureError("Choose one imported offer.")
    quote = report["quotes"][0]
    if (quote.get("supplier_reply") or {}).get("followup_id"):
        with get_session(settings) as session:
            draft = session.get(
                SupplierEmailDraftRow, quote["supplier_reply"]["followup_id"]
            )
            if draft and draft.status != "cancelled":
                return {"id": draft.id, "status": draft.status}
    content = preview(quote, language_for(settings))
    if not content:
        raise ValidationFailureError(
            "There are no open supplier questions for this offer."
        )
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        sources = [
            (proposal, intake)
            for proposal, intake in session.execute(
                select(DestinationProposalRow, IntakeItemRow)
                .join(
                    IntakeItemRow, IntakeItemRow.id == DestinationProposalRow.intake_id
                )
                .where(DestinationProposalRow.status == "imported")
            )
            if json.loads(proposal.result_json)["values"].get("Quotation_ID")
            == quotation_id
        ]
        if len(sources) != 1:
            raise ValidationFailureError(
                "Check the original quotation before contacting the supplier."
            )
        proposal, intake = sources[0]
        data = json.loads(proposal.result_json)
        if data.get("supplier_match", {}).get("status") == "conflict" or (
            "request" in quote["ranking_blockers"] and intake.shipment_id
        ):
            raise ValidationFailureError(
                "Review the supplier and refresh the comparison."
            )
        message = (
            session.get(GmailMessageRow, intake.gmail_message_id)
            if intake.gmail_message_id
            else None
        )
        if message:
            account = session.get(GmailAccountRow, message.account_id)
            recipient = _address(message.sender)
        else:
            accounts = session.scalars(
                select(GmailAccountRow).where(GmailAccountRow.status == "connected")
            ).all()
            account = accounts[0] if len(accounts) == 1 else None
            recipient = _address(
                data["values"].get("Supplier_Contact_Email")
                or data.get("supplier_match", {}).get("contact")
            )
        if (
            not account
            or account.status != "connected"
            or not recipient
            or recipient == _address(account.email)
        ):
            raise ValidationFailureError(
                "Check your connected mailbox and supplier address. You can copy the preview instead."
            )
        _validate_content(recipient, "", content["subject"], content["body"])
        events = session.scalars(
            select(AuditEventRow).where(
                AuditEventRow.entity_type == "destination_proposal",
                AuditEventRow.entity_id == proposal.id,
                AuditEventRow.action == "comparison_followup",
            )
        )
        for event in events:
            existing = session.get(
                SupplierEmailDraftRow, json.loads(event.details_json)["draft_id"]
            )
            if existing and existing.status != "cancelled":
                return {"id": existing.id, "status": existing.status}
        now = utcnow_iso()
        draft = SupplierEmailDraftRow(
            id=str(uuid4()),
            recipient=recipient,
            bound_recipient=recipient,
            gmail_account_id=account.id,
            draft_type="correspondence",
            requested_fields_json=json.dumps(
                [k for k in ("request", "cost") if k in quote["ranking_blockers"]]
            ),
            status="draft",
            created_at=now,
            updated_at=now,
            **content,
        )
        session.add(draft)
        session.add(
            AuditEventRow(
                id=str(uuid4()),
                entity_type="destination_proposal",
                entity_id=proposal.id,
                action="comparison_followup",
                details_json=json.dumps({"draft_id": draft.id}),
                created_at=now,
            )
        )
        session.commit()
        return {"id": draft.id, "status": "draft"}


def reply_reference(body: str) -> str | None:
    from .replies import _new_reply_text

    lines = _new_reply_text(body).splitlines()
    matches = []
    for line in lines:
        cleaned = line.replace("*", "").strip()
        if not re.match(
            r"(?i)^(RFQ|Shipment Request|Shipment Reference)\s*[:#]", cleaned
        ):
            continue
        value = re.split(r"[:#]", cleaned, maxsplit=1)[1].strip()
        if value.startswith("[") and value.endswith("]"):
            value = value[1:-1].strip()
        if not re.fullmatch(r"[\w/-]{1,120}", value) or value.lower() in {
            "none",
            "unknown",
            "reference",
            "n/a",
            "no",
            "tbd",
        }:
            return None
        matches.append(value)
    return matches[0] if len(set(matches)) == 1 else None


def followup_target(session: Session, account: str, thread: str | None, sender: str):
    if not thread or not _address(sender):
        return None
    sent = session.scalars(
        select(SupplierEmailDraftRow).where(
            SupplierEmailDraftRow.gmail_account_id == account,
            SupplierEmailDraftRow.gmail_thread_id == thread,
            SupplierEmailDraftRow.status == "sent",
        )
    ).all()
    if not sent or any(_address(d.recipient) != _address(sender) for d in sent):
        return None
    by_id = {d.id: d for d in sent}
    links = [
        (e.entity_id, json.loads(e.details_json)["draft_id"])
        for e in session.scalars(
            select(AuditEventRow)
            .where(
                AuditEventRow.entity_type == "destination_proposal",
                AuditEventRow.action == "comparison_followup",
            )
            .order_by(literal_column("rowid").desc())
        )
        if json.loads(e.details_json)["draft_id"] in by_id
    ]
    if len(links) != len(sent) or len({pid for pid, _ in links}) != 1:
        return None
    return by_id[links[0][1]], links[0][0]


def receive_followup(
    session: Session, message: GmailMessageRow, settings: Settings
) -> bool:
    """Record evidence separately so imported values and past decisions stay immutable."""
    from .comparison_decisions import _audit, _request_is_decided, _route_matches
    from ..db.models import ShipmentRow
    from .replies import _new_reply_text, _contains_reference

    match = followup_target(
        session, message.account_id, message.gmail_thread_id, message.sender
    )
    if not match:
        return False
    draft, pid = match
    proposal = session.get(DestinationProposalRow, pid)
    if (
        not proposal
        or proposal.status != "imported"
        or not message.sent_at
        or not draft.sent_at
        or message.sent_at < draft.sent_at
        or not draft.sent_message_id
    ):
        return False
    result = json.loads(proposal.result_json)
    values = result["values"]
    source = _new_reply_text(message.body_text or "")
    ref = values.get("Quotation_Reference")
    if not ref or not _contains_reference(ref, message.subject + "\n" + source):
        return False
    if result.get("supplier_match", {}).get("status") == "conflict":
        return False
    for other in session.scalars(
        select(DestinationProposalRow).where(DestinationProposalRow.id != pid)
    ):
        other_ref = (
            json.loads(other.result_json).get("values", {}).get("Quotation_Reference")
        )
        if (
            other_ref
            and other_ref != ref
            and _contains_reference(other_ref, source + "\n" + message.subject)
        ):
            return False
    rfq = reply_reference(source)
    intake = session.get(IntakeItemRow, proposal.intake_id)
    previous = reply_index(session).get(pid, {})
    if previous.get("rfq") and not rfq and not re.search(r"(?i)\bRFQ\s*[:#]", source):
        rfq = previous["rfq"]
    if rfq and not intake.shipment_id and previous.get("rfq", rfq) == rfq:
        shipment = session.scalar(
            select(ShipmentRow).where(
                ShipmentRow.reference == rfq, ShipmentRow.status == "open"
            )
        )
        arrival = values.get("Quotation_Received_Date", "")[:10]
        if (
            shipment
            and re.fullmatch(r"\d{4}-\d\d-\d\d", arrival)
            and all(
                result["field_status"].get(k) == "high_confidence"
                for k in ("Origin_City", "Destination_City", "Cargo_Type")
            )
            and _route_matches(shipment, values)
            and not _request_is_decided(
                session, shipment.id, date.fromisoformat(arrival)
            )
        ):
            intake.shipment_id = shipment.id
            _audit(
                session,
                "intake_item",
                intake.id,
                "shipment_linked",
                {
                    "shipment_id": shipment.id,
                    "actor": "Supplier RFQ reply",
                    "message_id": message.id,
                },
            )
    from .comparison_rounds import continue_round

    info = {
        "message_id": message.id,
        "draft_id": draft.id,
        "rfq": rfq,
        "received_at": message.sent_at,
    }
    requested = json.loads(draft.requested_fields_json or "[]")
    if not requested:
        requested = legacy_questions(settings, values)
    if intake.shipment_id and "request" in requested:
        requested.remove("request")
    if previous.get("received_at", "") <= message.sent_at:
        if ("cost" not in requested and previous.get("shipment_total")
                and previous.get("rfq") in (None, rfq)):
            for key in ("total_evidence", "shipment_total", "currency", "variable_charges", "exclusions"):
                info[key] = previous.get(key)
            info["cost_message_id"] = previous.get("cost_message_id", previous["message_id"])
        continue_round(
            session,
            pid,
            values,
            draft,
            message,
            info,
            requested,
            language_for(settings),
            settings,
        )
    _audit(session, "destination_proposal", pid, "comparison_reply", info)
    message.processing_status = "reply_processed"
    return True


def reply_index(session: Session) -> dict[str, dict]:
    rows = session.scalars(
        select(AuditEventRow)
        .where(
            AuditEventRow.entity_type == "destination_proposal",
            AuditEventRow.action.in_(("comparison_reply", "comparison_reply_review")),
        )
        .order_by(AuditEventRow.created_at, literal_column("rowid"))
    )
    latest = {}
    for row in rows:
        info = json.loads(row.details_json)
        if info["received_at"] >= latest.get(row.entity_id, {}).get("received_at", ""):
            latest[row.entity_id] = info
    return latest


def legacy_questions(settings: Settings, values: dict) -> list[str]:
    rows = compare_supplier_master_quotes(
        settings, quotation_ids={values["Quotation_ID"]}
    )["quotes"]
    if len(rows) != 1:
        return []
    return [k for k in ("request", "cost") if k in rows[0]["ranking_blockers"]]
