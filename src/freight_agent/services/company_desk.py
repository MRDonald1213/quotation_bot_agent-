"""Company-specific review controls. Never relax validation or authorize delivery."""
import hashlib
import json

from pydantic import BaseModel, Field
from sqlalchemy import text

from ..config import Settings
from ..db.engine import get_session
from ..db.models import DestinationProposalRow
from ..domain.exceptions import ValidationFailureError
from .comparison_decisions import _audit
from .destination_proposals import list_proposals
from .gmail_drafts import list_drafts


class ReviewNote(BaseModel):
    reason: str = Field(min_length=5, max_length=500, pattern=r"\S")


def strict_review_needed(result: dict) -> bool:
    return (str(result.get("supplier_verification")).casefold() not in {"approved", "preferred"}
            or bool(result.get("model_notes")) or bool(result.get("issues")))


def review_key(result: dict) -> str:
    return hashlib.sha256(json.dumps(result["values"], sort_keys=True).encode()).hexdigest()


def review(settings: Settings, identifier: str, actor: str, note: ReviewNote) -> None:
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        row = session.get(DestinationProposalRow, identifier)
        if not row or row.status not in {"ready_for_approval", "approved"}:
            raise ValidationFailureError("Only complete offers can be reviewed.")
        result = json.loads(row.result_json)
        result["strict_review"] = review_key(result)
        row.result_json = json.dumps(result, ensure_ascii=False)
        _audit(session, "destination_proposal", identifier, "strict_review",
               {"actor": actor, "reason": note.reason, "revision": result["strict_review"]})
        session.commit()


def approvals(settings: Settings, level: str) -> dict:
    from .company_requirements import active_requirements
    version = active_requirements(settings)[0]
    queue = []
    for item in list_proposals(settings):
        status = item["status"]
        if status in {"rejected", "imported"}:
            continue
        provisional = level == "flexible" and status == "needs_information"
        fields = ("Origin_City", "Destination_City", "Quoted_Price", "Currency", "Pricing_Basis")
        values = item.get("values", {})
        queue.append(dict(id=item["id"], source_name=item["source_name"], exceptions=exceptions(item), status=status, supplier=values.get("Supplier_Name") or item["source_name"],
                          issues=item.get("issues", []) + item.get("missing", []) + item.get("uncertain", []),
                          stale=not item["schema_current"] or version != item.get("requirements_version", ""),
                          review_required=level == "strict" and status in {"ready_for_approval", "approved"}
                          and strict_review_needed(item) and item.get("strict_review") != review_key(item),
                          preview={key: values.get(key) for key in fields} if provisional else None))
    return {"level": level, "queue": queue,
            "drafts": [{key: d.get(key) for key in ("id", "subject", "status", "updated_at", "resolution_status")}
                       for d in list_drafts(settings) if d.get("can_review") and d["status"] in {"draft", "approved", "send_failed", "pending_confirmation", "sending"}]}


class ExceptionNote(ReviewNote):
    field: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")


def exceptions(item: dict) -> list[str]:
    result = []
    for column in item.get("requirements_schema", []):
        key = column["name"]
        issue = "Value is outside the company’s allowed list: " + key
        if (column.get("company_rule", {}).get("override_allowed") == "true"
                and issue in item.get("issues", []) and key in item["uncertain"]
                and item.get("evidence", {}).get(key) and (item["confidence"].get(key) or 0) >= .70
                and not any(i != issue and i.endswith(": " + key) for i in item["issues"])):
            result.append(key)
    return result


def allow_exception(settings: Settings, identifier: str, actor: str, note: ExceptionNote) -> None:
    from .company_requirements import active_requirements
    from ..db.models import utcnow_iso
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        row = session.get(DestinationProposalRow, identifier)
        if not row or row.status != "needs_information":
            raise ValidationFailureError("No open warning.")
        result = json.loads(row.result_json)
        if note.field not in exceptions(result) or result.get("requirements_version") != active_requirements(settings)[0]:
            raise ValidationFailureError("Only explicitly permitted, evidenced allowlist exceptions can be reviewed.")
        result["issues"].remove("Value is outside the company’s allowed list: " + note.field)
        result["uncertain"].remove(note.field)
        result["field_status"][note.field] = "high_confidence"
        result.setdefault("reviewed_exceptions", {})[note.field] = note.reason
        result["values"]["Extraction_Notes"] = "; ".join(result["issues"])
        if not result["missing"] and not result["issues"] and not result["uncertain"]:
            row.status = "ready_for_approval"
        row.updated_at = utcnow_iso()
        row.result_json = json.dumps(result, ensure_ascii=False)
        _audit(session, "destination_proposal", identifier, "allowlist_exception",
               {"actor": actor, "field": note.field, "reason": note.reason, "value": result["values"][note.field]})
        session.commit()
    from .supplier_workflow import generate_proposal_clarification_drafts
    from .destination_proposals import get_proposal
    generate_proposal_clarification_drafts(settings, identifier, get_proposal(settings, identifier))
