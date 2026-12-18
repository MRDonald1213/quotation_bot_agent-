"""Company-scoped commercial drafts. Delivery here is strictly local simulation."""
from ..db import company_records
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field
from .company_accounts import CompanyRegistry

from ..config import Settings
from ..domain.exceptions import NotFoundError, ValidationFailureError


class Decision(BaseModel):
    action: Literal["approve", "reject", "simulate", "edit"]
    revision: int
    body: str | None = Field(default=None, min_length=5, max_length=3000)


def visible(user: dict, draft: dict) -> dict:
    private = {"internal", "source", "signature", "cost_digest"}
    if user["role"] == "owner":
        private.discard("internal")
    return {k: v for k, v in draft.items() if k not in private}


def save(db, registry: CompanyRegistry, user: dict, item: dict) -> dict:
    item["revision"] = item.get("revision", 0) + 1
    company = user["company_id"]
    company_records.store(db, company, item)
    registry._audit(db, company, user["id"], item["kind"] + "_" + item["status"],
                    f"{item['id']}/{item['revision']}")
    return visible(user, item)


def documents(db, user: dict) -> list[dict]:
    return [d for d in company_records.drafts(db, user["company_id"]) if d["kind"] == "rfq"]


def lookup(db, user: dict, identifier: str) -> dict:
    item = company_records.find(db, user["company_id"], identifier)
    if not item or item["kind"] != "rfq":
        raise NotFoundError("Draft unavailable.")
    return item


def change(registry: CompanyRegistry, user: dict, settings: Settings, identifier: str, decision: Decision) -> dict:
    with registry.transaction(write=True) as db:
        item = lookup(db, user, identifier)
        if item["revision"] != decision.revision or item["status"] in {"rejected", "simulated"}:
            raise ValidationFailureError("This draft changed or is closed. Refresh before reviewing.")
        if decision.action == "edit":
            if not decision.body or not decision.body.strip():
                raise ValidationFailureError("Write the message first.")
            item.update(body=decision.body, status="draft")
        elif decision.action == "simulate":
            if item["status"] != "approved":
                raise ValidationFailureError("Approve the current version before simulated delivery.")
            item["status"] = "simulated"
        else:
            item["status"] = "approved" if decision.action == "approve" else "rejected"
        return save(db, registry, user, item)


def report_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    font = next((p for p in ("/Library/Fonts/Arial Unicode.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                             "C:/Windows/Fonts/arial.ttf") if Path(p).is_file()), None)
    if font:
        pdfmetrics.registerFont(TTFont("FreightUnicode", font))
    return "FreightUnicode" if font else "Helvetica"



def pending(registry: CompanyRegistry, user: dict) -> list[dict]:
    with registry.transaction() as db:
        return [{key: item[key] for key in ("id", "subject", "recipient", "status")}
                for item in documents(db, user) if item["status"] in {"draft", "approved"}]
