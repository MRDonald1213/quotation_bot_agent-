"""Continue unresolved supplier correspondence without editing imported prices."""

import json
import re
from uuid import uuid4

from sqlalchemy import select, literal_column
from sqlalchemy.orm import Session

from ..config import Settings
from ..db.models import (
    AuditEventRow,
    GmailMessageRow,
    SupplierEmailDraftRow,
    utcnow_iso,
)
from .gmail_drafts import _validate_content
from .replies import _new_reply_text
from .reply_cost import analyze


def total_evidence(body: str, currency: str) -> str | None:
    return (analyze(body, currency) or {}).get("total_evidence")


def round_body(values: dict, info: dict, lang: str) -> str:
    i = {"ru": 1, "az": 2}.get(lang, 0)
    ref = values["Quotation_Reference"]
    route = " → ".join(
        filter(None, [values.get("Origin_City"), values.get("Destination_City")])
    )
    context = " · ".join(
        filter(
            None,
            [
                ref,
                info.get("rfq"),
                route,
                values.get("Service_Type"),
                values.get("Equipment_Type") or values.get("Container_Type"),
            ],
        )
    )
    lines = [
        ("Hello,", "Здравствуйте!", "Salam!")[i],
        "",
        (
            "Thank you for your reply regarding",
            "Спасибо за ответ по предложению",
            "Cavabınız üçün təşəkkür edirik",
        )[i]
        + " "
        + context
        + ".",
        "",
    ]
    if "request" in info["pending"]:
        lines.append(
            (
                "Could you include our original request number on a separate line starting with RFQ: or confirm this was a standalone quote?",
                "Укажите номер нашей заявки отдельной строкой после RFQ: или подтвердите, что ставка предложена без заявки.",
                "Sorğumuzun nömrəsini RFQ: qeydindən sonra ayrıca sətirdə yazın və ya təklifin sorğusuz verildiyini təsdiqləyin.",
            )[i]
        )
    if "cost" in info["pending"]:
        rate = " ".join(
            filter(
                None,
                [
                    values.get("Currency"),
                    values.get("Quoted_Price"),
                    values.get("Pricing_Basis"),
                ],
            )
        )
        if rate:
            lines.append(
                ("Your quoted rate was ", "Ваша ставка — ", "Göstərdiyiniz tarif ")[i]
                + rate
                + "."
            )
        if info.get("alternatives"):
            lines.append(
                (
                    "Your reply lists several options. Which charges apply to the shipment described above?",
                    "В ответе указано несколько вариантов. Какие сборы применяются к этой отправке?",
                    "Cavabınızda bir neçə variant var. Bu daşımaya hansı əlavə haqlar tətbiq olunur?",
                )[i]
            )
        lines.append(
            (
                "Please confirm one final all-in total for the entire shipment above, including applicable surcharges. Please state the currency, list any exclusions and identify any charges that can still change.",
                "Уточните итоговую сумму за всю указанную отправку с учётом надбавок. Укажите валюту, какие расходы не включены и какие сборы ещё могут измениться.",
                "Zəhmət olmasa, bütün yük üzrə əlavə haqlar daxil olmaqla yekun məbləği və valyutanı təsdiqləyin. Hansı xərclər daxil deyil və hansı haqlar dəyişə bilər?",
            )[i]
        )
    return "\n".join([*lines, "", ("Thank you.", "Спасибо!", "Təşəkkür edirik!")[i]])


def continue_round(
    session: Session,
    pid: str,
    values: dict,
    draft: SupplierEmailDraftRow,
    message: GmailMessageRow,
    info: dict,
    requested: list[str],
    language: str,
    settings: Settings | None = None,
) -> None:
    from .comparison_decisions import _audit

    source = _new_reply_text(message.body_text or "")
    if "cost" in requested:
        cost = analyze(source, values.get("Currency") or "", settings)
        info["total_evidence"] = None
        if cost:
            info.update(cost)
    if re.search(r"(?i)\b(?:standalone quote|no RFQ|без заявки|sorğusuz)\b", source):
        info["standalone"] = True
    info["pending"] = [
        k
        for k in requested
        if (k == "request" and not (info.get("rfq") or info.get("standalone")))
        or (k == "cost" and not info.get("total_evidence"))
    ]
    info["alternatives"] = bool(
        re.search(
            r"(?i)\b(?:alternatives?|examples?|вариант\w*|пример\w*|nümunə|(?:or|или|və ya)\s+\**(?:[€$£]|\d|[A-Z]{3}\s*\d))\b|e\.g\.",
            source,
        )
    )
    links = session.scalars(
        select(AuditEventRow)
        .where(
            AuditEventRow.entity_id == pid,
            AuditEventRow.action == "comparison_followup",
        )
        .order_by(literal_column("rowid").desc())
    )
    for link in links:
        meta = json.loads(link.details_json)
        existing = session.get(SupplierEmailDraftRow, meta["draft_id"])
        if not existing or existing.id == draft.id:
            continue
        if meta.get("reply_id") == message.id and info["pending"]:
            return
        if existing.status in {
            "draft",
            "approved",
            "send_failed",
            "sending",
            "pending_confirmation",
        }:
            if (
                existing.status == "draft"
                and meta.get("round")
                and meta.get("generated_at") == existing.updated_at
                and not existing.cc
                and existing.subject == meta.get("subject")
                and existing.body == round_body(values, meta["round"], meta["language"])
            ):
                existing.status = "cancelled"
                existing.updated_at = utcnow_iso()
                _audit(
                    session,
                    "supplier_email_draft",
                    existing.id,
                    "superseded_after_supplier_reply",
                    {"message_id": message.id},
                )
            else:
                info["followup_id"] = existing.id
                return
    if not info["pending"]:
        return
    subject = (
        draft.subject
        if draft.subject.lower().startswith("re:")
        else "Re: " + draft.subject
    )
    body = round_body(values, info, language)
    _validate_content(draft.recipient, "", subject, body)
    now = utcnow_iso()
    new = SupplierEmailDraftRow(
        id=str(uuid4()),
        recipient=draft.recipient,
        bound_recipient=draft.recipient,
        gmail_account_id=draft.gmail_account_id,
        gmail_thread_id=message.gmail_thread_id,
        subject=subject,
        body=body,
        status="draft",
        draft_type="correspondence",
        requested_fields_json=json.dumps(info["pending"]),
        created_at=now,
        updated_at=now,
    )
    session.add(new)
    info["followup_id"] = new.id
    _audit(
        session,
        "destination_proposal",
        pid,
        "comparison_followup",
        {
            "draft_id": new.id,
            "reply_id": message.id,
            "generated_at": now,
            "subject": subject,
            "language": language,
            "round": info,
        },
    )
