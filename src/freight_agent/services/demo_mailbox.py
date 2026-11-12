"""Read-only synthetic mailbox records for the public competition preview."""
from __future__ import annotations

from ..config import Settings
from ..db.engine import get_session
from ..db.models import (
    DestinationProposalRow,
    GmailAttachmentRow,
    GmailMessageRow,
    IntakeItemRow,
    QuotationRow,
)


def list_public_demo_mailbox(settings: Settings, limit: int = 100) -> list[dict[str, object]]:
    """Return demo-only message summaries without contacting Gmail or exposing addresses."""
    if not settings.public_demo_mode or settings.database_path.name != "freight_demo_ui.db":
        return []

    with get_session(settings) as session:
        rows = (
            session.query(GmailMessageRow)
            .filter(GmailMessageRow.gmail_message_id.like("DEMO-%"))
            .order_by(GmailMessageRow.created_at.desc())
            .limit(max(1, min(limit, 100)))
            .all()
        )
        message_ids = [row.id for row in rows]
        attachments = session.query(GmailAttachmentRow).filter(
            GmailAttachmentRow.message_id.in_(message_ids)
        ).all() if message_ids else []
        attachment_names: dict[str, list[str]] = {}
        for attachment in attachments:
            attachment_names.setdefault(attachment.message_id, []).append(attachment.filename)

        intakes = session.query(IntakeItemRow).filter(
            IntakeItemRow.gmail_message_id.in_(message_ids)
        ).all() if message_ids else []
        intake_by_message = {intake.gmail_message_id: intake for intake in intakes}
        intake_ids = [intake.id for intake in intakes]
        quotations = session.query(QuotationRow).filter(
            QuotationRow.intake_item_id.in_(intake_ids)
        ).all() if intake_ids else []
        quote_by_intake = {quote.intake_item_id: quote for quote in quotations}
        proposals = session.query(DestinationProposalRow).filter(
            DestinationProposalRow.intake_id.in_(intake_ids)
        ).all() if intake_ids else []
        proposal_by_intake = {proposal.intake_id: proposal for proposal in proposals}

        result: list[dict[str, object]] = []
        for row in rows:
            intake = intake_by_message.get(row.id)
            quotation = quote_by_intake.get(intake.id) if intake else None
            proposal = proposal_by_intake.get(intake.id) if intake else None
            result.append({
                "id": row.id,
                "sender": "Synthetic demo supplier",
                "subject": row.subject if row.subject.startswith("[DEMO]") else "[DEMO] Synthetic message",
                "classification": row.classification,
                "processing_status": row.processing_status,
                "sent_at": row.sent_at,
                "created_at": row.created_at,
                "attachment_count": len(attachment_names.get(row.id, [])),
                "attachment_names": attachment_names.get(row.id, []),
                "intake_id": intake.id if intake else None,
                "quotation_id": quotation.id if quotation else None,
                "proposal_id": proposal.id if proposal else None,
                "diagnostic": "Synthetic demo message · live Gmail is disabled.",
            })
        return result
