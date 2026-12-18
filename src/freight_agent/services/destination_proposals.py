"""Automatic routing and independent, evidence-grounded extraction per destination."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from pathlib import Path
from zoneinfo import ZoneInfo
from sqlalchemy import select, text
from ..agents.destination_extractor import run_extraction
from ..config import Settings
from ..db.engine import get_session
from ..db.models import DestinationProposalRow, SupplierDatabaseRow, IntakeItemRow, AuditEventRow, utcnow_iso
from ..domain.exceptions import NotFoundError, ValidationFailureError
from . import draft_policy
from .company_requirements import active_requirements, apply_validation, intake_checks, overlay

logger = logging.getLogger("freight_agent.destination_proposals")
DESTINATION_EXTRACTION_VERSION = "2026-12-16.1"
_DURATION_VALUE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:calendar\s+|business\s+|working\s+)?"
    r"(?:minutes?|mins?|hours?|hrs?|days?|weeks?|wks?|months?)\b", re.I,
)


def _explicit_not_applicable(value: str) -> bool:
    return bool(re.search(r"\b(?:not applicable|does not apply|doesn't apply|not relevant|n\s*/\s*a)\b", value, re.I))



def validated(field: dict, value: str) -> str | None:
    from .supplier_workflow import _validate_field
    value = value.strip()
    if field["name"] == "Delivery_Time" and not _DURATION_VALUE.search(value):
        return None
    kind = field.get("type", "text")
    if kind in {"number", "currency"}:
        if not re.fullmatch(r"[€£$¥]?\s*\d+(?:,\d{3})*(?:\.\d+)?", value):
            return None
        candidate = re.sub(r"^[€£$¥]\s*", "", value).replace(",", "")
        try:
            amount = Decimal(candidate)
        except InvalidOperation:
            return None
        return str(amount) if amount.is_finite() else None
    if kind == "date":
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            for pattern in ("%d %B %Y", "%B %d, %Y", "%d %b %Y", "%b %d, %Y"):
                try:
                    return datetime.strptime(value, pattern).date().isoformat()
                except ValueError:
                    continue
            return None
    if kind == "boolean":
        return {"yes": "yes", "true": "yes", "y": "yes", "no": "no", "false": "no", "n": "no"}.get(value.lower())
    if field["name"] in {"Additional_Charges", "Fuel_Surcharge"} and value.casefold() == "none":
        return value
    if "email" in field["name"].lower() and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        return None
    return _validate_field(field, value)


# Restrict numeric splitting to a labelled freight rate, never a surcharge,
# total, date, equipment quantity or unlabeled amount elsewhere in the email.
_LIST_PREFIX = r"^[ \t]*(?:(?:[-*•]|\d{1,2}[.)])[ \t]+)?"
_RATE_LINE = re.compile(
    _LIST_PREFIX + r"(?:freight (?:rate|price)|quoted price)(?:[ \t]*\([^()\n]{1,120}\))?"
    r"[ \t]*[:=][ \t]*(?P<Currency>[A-Z]{3})?[ \t]*"
    r"(?P<Quoted_Price>\d+(?:,\d{3})*(?:\.\d+)?)"
    r"(?:[ \t]+(?P<after>(?!per\b)[A-Z]{3}))?"
    r"(?:[ \t]+(?P<Pricing_Basis>per[ \t]+[\w/-]+(?:[ \t]+[\w/-]+){0,5}?))?"
    r"(?:,[ \t]*excluding surcharges)?[.]?[ \t]*\r?$", re.I | re.M,
)


def _rate_candidates(name: str, source: str) -> dict[str, str]:
    if name not in {"Quoted_Price", "Currency", "Pricing_Basis"}:
        return {}
    candidates = {}
    for row in _RATE_LINE.finditer(source):
        currency = row["Currency"] or row["after"]
        if currency:
            import pycountry
            if (row["Currency"] and row["after"]) or not pycountry.currencies.get(alpha_3=currency.upper()):
                continue
        value = row[name] or (row["after"] if name == "Currency" else None)
        if value:
            candidates[value] = row[0].strip()
    return candidates


def _table_candidates(name: str, source: str) -> dict[str, str]:
    """Read explicit freight table rows while keeping verbatim, possibly wrapped evidence."""
    location = re.fullmatch(r"(Origin|Destination)_(City|Country)", name)
    if location:
        side, part = location.groups()
        place = r"[^\W\d_][^\d,;:()\n\r|]{0,65}?"
        label = ("(?:origin|place of receipt|pickup location|dispatch location)" if side == "Origin"
                 else "(?:destination|final destination|place of delivery|delivery location|delivery destination)")
        pattern = (rf"(?im)^[ \t]*{label}(?:[ \t]*[:=][ \t]*|[ \t]+)"
                   rf"(?P<City>{place}),[ \t]*(?P<Country>{place})"
                   rf"(?:[ \t]*\({side}\s+City:\s*(?P<city>{place});\s*"
                   rf"{side}\s+Country:\s*(?P<country>{place})\))?[ \t]*$")
        candidates = {}
        for match in re.finditer(pattern, source):
            for key in (part, part.lower()):
                if match[key]:
                    candidates[match[key].strip()] = match[0].strip()
        for match in re.finditer(rf"(?im)^\[{side} City: (?P<City>[^,\n]+), Country: (?P<Country>[^\]\n]+)\]$", source):
            candidates[match[part].strip()] = match[0]
        return candidates
    table_labels = {
        "Transport_Mode": r"transport mode", "Cargo_Type": r"cargo type",
        "Pricing_Basis": r"(?:pricing basis|rate basis)",
        "Payment_Terms": r"(?:payment terms|payment conditions)",
        "Fuel_Surcharge": r"fuel surcharge", "Fuel_Type": r"fuel type",
        "Service_Type": r"service type", "Equipment_Type": r"equipment type",
        "Quotation_Reference": r"quotation reference", "Quotation_Valid_Until": r"valid until",
    }
    if name == "Currency":
        pattern = r"(?im)^[ \t]*currency[ \t]+([A-Z]{3})(?:[ \t]+\([€£$¥]\))?[ \t]*$"
    elif name in table_labels:
        pattern = rf"(?im)^[ \t]*{table_labels[name]}[ \t]+([^\s:=][^\n]*)$"
    elif name == "Supplier_Name":
        pattern = r"(?im)^[ \t]*(?:supplier|vendor|carrier) name[ \t]+([^\s:=][^\n]*)$"
    elif name == "Delivery_Time":
        pattern = (r"(?im)^[ \t]*(?:(?:estimated )?transit (?:duration|time|period)|delivery (?:time|duration|lead time)|shipping time|lead time)"
                   r"[ \t]+(\d+(?:\.\d+)?(?:[ \t]*[-–][ \t]*\d+)?[ \t]+"
                   r"(?:(?:calendar|business|working) )?(?:days?|hours?|hrs?|weeks?)(?:[ \t]+\(estimated\))?)[ \t]*$")
    elif name == "Quoted_Price":
        pattern = (r"(?im)^[ \t]*quoted price[ \t]+[€£$¥]?(\d+(?:,\d{3})*(?:\.\d+)?)"
                   r"[ \t]+[A-Z]{3}(?:[ \t]+\(per [^()\n]+\))?[ \t]*$")
    elif name == "Additional_Charges" and re.search(r"(?im)^additional charges[ \t]{2,}", source):
        pattern = (r"(?im)^additional charges[ \t]{2,}([^\n]+"
                   r"(?:\n[^\n:]{1,60}(?:fee|charge|surcharge):[ \t]+[^\n]+)*)")
    elif name == "Additional_Charges":
        pattern = (r"(?im)^[ \t]*additional charges[ \t]+(only additional charges:[^\n]+"
                   r"(?:\n[ \t]*per[ \t]+[^\n]+)?)$")
    else:
        return {}
    return {" ".join(m[1].split()): m[0].strip() for m in re.finditer(pattern, source)}


def _source_excerpt(source: str, snippet: str) -> str:
    if not snippet or snippet in source:
        return snippet
    # PDF line wrapping is insignificant, but words and punctuation must match.
    tokens = snippet.split()
    if not tokens or len(tokens) > 200:
        return ""
    match = re.search(r"\s+".join(map(re.escape, tokens)), source)
    return match[0] if match else ""


def extract(settings: Settings, schema: list[dict], source: str, *, reply: bool = False) -> dict:
    from .supplier_workflow import _normalize_aliases
    values, evidence, confidence, explanations, not_applicable = {}, {}, {}, {}, set()
    issues = []
    model_notes = []
    performance_fields = {"otd_rating_pct", "billing_accuracy_pct", "performance_rating",
                          "supplier_performance", "internal_risk_level"}
    normalize_label = lambda value: re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()
    source_lines = source.splitlines()
    labels = {normalize_label(alias) for field in schema for alias in _normalize_aliases(field)} | {"origin","destination","validity","specification","parameter","item","details"}
    # Explicit labelled values are deterministic. The configured model handles prose.
    for field in schema:
        name = field["name"]
        if name.casefold() in performance_fields or field.get("scope") in {"supplier_master", "system"}:
            continue
        matches = []
        for alias in _normalize_aliases(field):
            matches.extend(re.finditer(r"(?im)" + _LIST_PREFIX + re.escape(alias) + r"[ \t]*[:=][ \t]*([^\s\n][^\n]*)", source))
        candidates = {match.group(1).strip(): match.group(0).strip() for match in matches}
        candidates.update(_table_candidates(name, source))
        for value, snippet in _rate_candidates(name, source).items():
            # A label such as "Quoted price" can also be a schema alias.
            candidates = {key: text for key, text in candidates.items() if text != snippet}
            # An itemized basis can repeat the rate line's unit then add quantity/total details.
            if name == "Pricing_Basis" and any(
                    key.split(";", 1)[0].strip().casefold() == value.casefold() for key in candidates):
                continue
            candidates[value] = snippet
        # PDF parsers often preserve a form as a label line followed by a value
        # line. Accept that shape only when the next non-empty line validates for
        # this field, and retain both lines as the exact evidence excerpt.
        normalized_aliases = {normalize_label(alias) for alias in _normalize_aliases(field)}
        for line_index, line in enumerate(source_lines):
            if normalize_label(line.strip(" \t•*-")) not in normalized_aliases:
                continue
            for candidate_line in source_lines[line_index + 1:line_index + 5]:
                candidate = candidate_line.strip(" \t•*-:")
                if not candidate:
                    continue
                if candidate.startswith("[") and candidate.endswith("]"):
                    continue
                if normalize_label(re.split("[:=]", candidate, maxsplit=1)[0]) in labels:
                    break
                valid = validated(field, candidate)
                if valid is not None:
                    candidates.setdefault(candidate, line.strip() + "\n" + candidate)
                    break
        if len(candidates) > 1:
            issues.append("Conflicting source values: " + name)
            candidate, snippet = next(iter(candidates.items()))
            valid = validated(field, candidate)
            if valid is not None:
                values[name] = valid
                evidence[name] = snippet
                confidence[name] = 0.50
                explanations[name] = "The quotation contains conflicting labeled values, so this candidate needs supplier confirmation."
            continue
        if len(candidates) == 1:
            value, snippet = next(iter(candidates.items()))
            if _explicit_not_applicable(value):
                not_applicable.add(name)
                evidence[name] = snippet
                explanations[name] = "The quotation explicitly marks this field as not applicable."
                continue
            valid = validated(field, value)
            if valid is not None:
                values[name] = valid
                evidence[name] = snippet
                confidence[name] = 0.99
                explanations[name] = "Matched a value on an explicitly labeled source line."
    remaining = [field for field in schema if field["name"] not in values and field["name"] not in not_applicable]
    remaining = [field for field in remaining
                 if field.get("scope") not in {"supplier_master", "system"}
                 and field["name"].casefold() not in performance_fields]
    if remaining:
        try:
            output = run_extraction(settings, remaining, source)
        except Exception as exc:
            if not reply or not (values or not_applicable):
                raise
            # Retain explicit answers, but don't interpret an extraction failure
            # for the other fields as proof that they were left unanswered.
            from ..domain.destination import SchemaExtraction
            issues.append("extraction_failed:" + type(exc).__name__)
            output = SchemaExtraction(fields=[])
        allowed = {field["name"]: field for field in remaining}
        for note in output.issues:
            model_notes.append(note)
            if re.search(r"\b(?:conflict(?:ing)?|contradict\w*)\b", note, re.I):
                issues.extend("Conflicting source values: " + name for name in allowed
                              if re.search(rf"\b{re.escape(name)}\b", note, re.I))
        seen = set()
        for item in output.fields:
            if item.field not in allowed or item.field in seen:
                issues.append("Unexpected or repeated field: " + item.field)
                continue
            seen.add(item.field)
            if item.not_applicable:
                snippet = _source_excerpt(source, item.snippet or "")
                if item.value is None and snippet and snippet in source and _explicit_not_applicable(snippet):
                    not_applicable.add(item.field)
                    evidence[item.field] = snippet
                    explanations[item.field] = item.explanation or "This field does not apply to the quoted service."
                    continue
                (issues if allowed[item.field].get("required") else model_notes).append(
                    "Unsupported not-applicable result: " + item.field)
                continue
            if item.value is None:
                continue
            snippet = _source_excerpt(source, item.snippet or "")
            compact = lambda value: re.sub(r"[\s,]", "", value).casefold()
            valid = validated(allowed[item.field], item.value)
            if item.field == "Delivery_Time" and valid is None:
                model_notes.append("Delivery time candidate does not contain an explicit duration.")
                continue
            if not snippet or snippet not in source or compact(item.value) not in compact(snippet) or valid is None:
                (issues if allowed[item.field].get("required") else model_notes).append(
                    "Ungrounded or invalid value: " + item.field)
                explanations[item.field] = item.explanation or "The candidate could not be supported by an exact source excerpt."
                continue
            values[item.field] = valid
            evidence[item.field] = snippet
            score = 0.50 if item.confidence is None else float(item.confidence)
            confidence[item.field] = score
            explanations[item.field] = item.explanation or (
                "The value is grounded, but the extractor did not return a confidence score; supplier confirmation is required."
                if item.confidence is None else
                "Confidence is high and the value is grounded in source text." if score >= 0.70 else
                "The model marked this source interpretation as uncertain.")
    # Port fields do not apply to air/road services. Mark this deterministically from
    # the extracted transport mode, rather than presenting a false missing-data alert.
    transport_mode = str(values.get("Transport_Mode") or "").casefold()
    mode_aliases = {"road": ("road", "truck", "drayage"), "air": ("air",),
                    "ocean": ("ocean", "sea", "maritime"), "rail": ("rail", "train")}
    for field in schema:
        name = field["name"]
        not_applicable_for = {str(mode).casefold() for mode in field.get("not_applicable_for", [])}
        matching_modes = {mode for mode, aliases in mode_aliases.items()
                          if any(alias in transport_mode for alias in aliases)}
        if matching_modes & not_applicable_for and not values.get(name):
            not_applicable.add(name)
            explanations[name] = f"Not applicable to {transport_mode or 'this'} transport."
    conflicting = {issue.rsplit(": ", 1)[-1] for issue in issues if issue.startswith("Conflicting source values:")}
    uncertain = sorted(name for name, score in confidence.items()
                       if score is None or score < 0.70 or name in conflicting)
    missing = [field["name"] for field in schema if field.get("required")
               and field.get("scope") not in {"supplier_master", "system"}
               and not values.get(field["name"]) and field["name"] not in not_applicable]
    statuses = {}
    for field in schema:
        name = field["name"]
        if field.get("scope") == "supplier_master":
            statuses[name] = "supplier_master"
        elif field.get("scope") == "system":
            statuses[name] = "system_metadata"
        elif name in not_applicable:
            statuses[name] = "not_applicable"
        elif name in missing:
            statuses[name] = "missing"
        elif name in uncertain:
            statuses[name] = "uncertain"
        elif name in values:
            statuses[name] = "high_confidence"
        else:
            statuses[name] = "not_stated"
    return {"values": {field["name"]: values.get(field["name"]) for field in schema},
            "evidence": evidence, "confidence": confidence, "explanations": explanations,
            "field_status": statuses, "not_applicable": sorted(not_applicable),
            "missing": missing, "uncertain": uncertain, "issues": issues, "model_notes": model_notes,
            "questions": ["Please provide " + field.get("label", field["name"]) + "." for field in schema if field["name"] in missing]}


def payload(row: DestinationProposalRow, database: SupplierDatabaseRow, intake: IntakeItemRow) -> dict:
    result = json.loads(row.result_json)
    return {"id": row.id, "intake_id": row.intake_id, "database_id": row.database_id,
        "database_name": database.name.replace("Supplier Master Database", "Supplier Directory"), "source_name": intake.original_filename,
        "status": row.status, "schema": result.get("requirements_schema") or json.loads(row.schema_json),
        "database_active": database.status == "active",
        "schema_current": database.status == "active" and
                          json.loads(row.schema_json) == json.loads(database.schema_json),
        "created_at": row.created_at, "updated_at": row.updated_at,
        **result}


def list_proposals(settings: Settings, *, refresh_routes: bool = True) -> list[dict]:
    # Keep the dashboard's schema-current indicator honest even when the first
    # page opened after an upgrade is Quotations rather than Supplier settings.
    if refresh_routes:
        from .supplier_workflow import route_databases
        route_databases(settings, "")
    with get_session(settings) as session:
        rows = session.execute(
            select(DestinationProposalRow, SupplierDatabaseRow, IntakeItemRow)
            .join(SupplierDatabaseRow, DestinationProposalRow.database_id == SupplierDatabaseRow.id)
            .join(IntakeItemRow, DestinationProposalRow.intake_id == IntakeItemRow.id)
            .order_by(*DestinationProposalRow.newest_first())).all()
        latest = {}
        for row, database, intake in rows:
            latest.setdefault(row.intake_id, payload(row, database, intake))
        return list(latest.values())


def get_proposal(settings: Settings, proposal_id: str) -> dict:
    with get_session(settings) as session:
        row = session.get(DestinationProposalRow, proposal_id)
        if row is None:
            raise NotFoundError("Quotation proposal not found")
        database = session.get(SupplierDatabaseRow, row.database_id)
        intake = session.get(IntakeItemRow, row.intake_id)
        current = payload(row, database, intake)
        if settings.company_scope and not intake.gmail_message_id:
            from .supplier_workflow import clarification_preview
            from .draft_language import language_for
            current["clarification_preview"] = clarification_preview(current, language_for(settings))
        current["schema_current"] = (current["schema_current"]
                                     and current.get("extraction_version") == DESTINATION_EXTRACTION_VERSION
                                     and active_requirements(settings)[0] == current.get("requirements_version", ""))
        current["source"] = {"sender": intake.sender, "subject": intake.subject,
                             "message_id": intake.gmail_message_id, "received": intake.received_at or intake.created_at,
                             "size": intake.file_size_bytes, "text": intake.raw_text}
        previous = session.execute(select(DestinationProposalRow, SupplierDatabaseRow).join(
            SupplierDatabaseRow, DestinationProposalRow.database_id == SupplierDatabaseRow.id
        ).where(DestinationProposalRow.intake_id == row.intake_id,
                DestinationProposalRow.id != row.id
        ).order_by(*DestinationProposalRow.newest_first())).all()
        current["previous_versions"] = [{"id": item.id, "status": item.status,
            "database_name": old_database.name.replace("Supplier Master Database", "Supplier Directory"), "created_at": item.created_at,
            "updated_at": item.updated_at,
            "schema_current": old_database.status == "active" and
                              json.loads(item.schema_json) == json.loads(old_database.schema_json)}
            for item, old_database in previous]
        return current


def reanalyze(settings: Settings, proposal_id: str, progress=None) -> dict:
    """Re-run an old proposal against today's canonical schema; never approve/import it."""
    with get_session(settings) as session:
        row = session.get(DestinationProposalRow, proposal_id)
        if row is None:
            raise NotFoundError("Quotation proposal not found")
        database = session.get(SupplierDatabaseRow, row.database_id)
        intake_id = row.intake_id
        database_id = row.database_id if database and database.status == "active" else None
    return process(settings, intake_id, database_id, progress)


def process_reply(settings: Settings, proposal_id: str, message_id: str, reply_text: str,
                  source_name: str = "Supplier reply", *, manual_link: bool = False,
                  retry_unresolved: bool = False) -> dict:
    """Apply a supplier answer to its original proposal and retain reply evidence."""
    from ..db.models import GmailMessageRow

    with get_session(settings) as session:
        row = session.get(DestinationProposalRow, proposal_id)
        message = session.get(GmailMessageRow, message_id)
        if row is None or message is None:
            raise NotFoundError("Original quotation or supplier reply not found")
        original = json.loads(row.result_json or "{}")
        history_entries = original.get("reply_history", [])
        latest_unanswered = (history_entries and history_entries[-1].get("gmail_message_id") == message_id
                             and not history_entries[-1].get("updated_fields") and row.status == "needs_information")
        replay = bool(latest_unanswered and (
            (message.processing_status == "analyzing" and history_entries[-1].get("text") == reply_text)
            or (retry_unresolved and message.processing_status == "needs_information")))
        if not replay and (retry_unresolved or any(
                event.get("gmail_message_id") == message_id for event in history_entries)):
            return {"updated_fields": [], "status": row.status, "drafts": []}
        schema = original.get("requirements_schema") or json.loads(row.schema_json or "[]")
        if active_requirements(settings)[0] != original.get("requirements_version", ""):
            raise ValidationFailureError("Company requirements changed. Reanalyze this quotation before applying a reply.")
        awaiting = set(original.get("missing", [])) | set(original.get("uncertain", []))
        targets = [field for field in schema if field.get("name") in awaiting and
                   field.get("scope") not in {"supplier_master", "system"}]
        intake_id = row.intake_id
        current_status = row.status
        from .reply_confirmation import question_context, confirmation_score
        context = question_context(session, message, proposal_id, original, targets)
        routine = draft_policy.routine_reason(message.sender or "", message.subject or "", reply_text,
                                               attachment="[Attachment: " in reply_text)
    if routine or not targets or not reply_text.strip():
        status = "ignored" if routine else "reply_needs_review" if targets else "reply_merged"
        with get_session(settings) as session:
            message = session.get(GmailMessageRow, message_id)
            message.processing_status = status
            draft_policy.audit(session, message_id, draft_policy.skip(routine or "no_targets_or_empty_reply"), proposal_id)
            session.add(AuditEventRow(id=str(uuid4()), entity_type="destination_proposal", entity_id=proposal_id,
                action="supplier_reply_linked", details_json=json.dumps({"gmail_message_id": message_id,
                    "status": status, "proposal_status": current_status,
                    "association": "manual" if manual_link else "automatic"}), created_at=utcnow_iso()))
            session.commit()
        outcome = {"updated_fields": [], "status": status, "drafts": []}
    else:
        score = confirmation_score(settings, context, reply_text)
        confirmed = context if score else None
        if confirmed:
            name = confirmed["field"]
            reply_result = {"values": {name: confirmed["confirmed_value"]}, "confidence": {name: score},
                            "evidence": {name: reply_text.strip()},
                            "explanations": {name: "Supplier confirmed the value in the sent question."}}
        else:
            try:
                reply_result = {} if score == 0 else extract(settings, targets, reply_text, reply=True)
            except Exception as exc:
                with get_session(settings) as session:
                    draft_policy.audit(session, message_id,
                        draft_policy.skip("extraction_failed:" + type(exc).__name__, 0.0), proposal_id)
                    session.commit()
                raise
        # Decide outside the write transaction. Only grounded, unambiguous
        # progress can justify following up about the remaining requested fields.
        requested = {f["name"] for f in targets
                     if f.get("company_rule", {}).get("request_if_missing", "true") == "true"}
        answers = {name for name, value in reply_result.get("values", {}).items()
                   if value and (reply_result["confidence"].get(name) or 0) >= .70
                   and name not in reply_result.get("uncertain", [])}
        answers.update(reply_result.get("not_applicable", []))
        if replay and not answers:
            return {"updated_fields": [], "status": current_status, "drafts": []}
        failure = next((issue for issue in reply_result.get("issues", []) if issue.startswith("extraction_failed:")), None)
        decision = (draft_policy.skip(failure, 0.0) if failure else
                    draft_policy.decide(settings, reply_text, requested - answers, answered=answers))
        now = utcnow_iso()
        updated_fields: list[str] = []
        with get_session(settings) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            row = session.get(DestinationProposalRow, proposal_id)
            if row is None:
                raise NotFoundError("Original quotation proposal not found")
            if row.status not in {"needs_information", "ready_for_approval", "approved"}:
                raise ValidationFailureError("The quotation changed while the reply was being analyzed")
            current = json.loads(row.result_json or "{}")
            message = session.get(GmailMessageRow, message_id)
            if not message:
                raise NotFoundError("Supplier reply not found")
            if not replay and any(event.get("gmail_message_id") == message_id for event in current.get("reply_history", [])):
                return {"updated_fields": [], "status": row.status, "drafts": []}
            if not replay and message.processing_status in {"ready_for_approval", "needs_information", "imported", "approved"}:
                return {"updated_fields": [], "status": message.processing_status, "drafts": []}
            if current != original:
                raise ValidationFailureError("The quotation changed while the reply was being analyzed. Retry the reply.")
            if confirmed and question_context(session, message, proposal_id, current, targets) != confirmed:
                raise ValidationFailureError("The confirmation question changed. Review the supplier reply.")
            if replay:
                current["reply_history"].pop()
            values = current.setdefault("values", {})
            evidence = current.setdefault("evidence", {})
            confidence = current.setdefault("confidence", {})
            explanations = current.setdefault("explanations", {})
            statuses = current.setdefault("field_status", {})
            history = current.setdefault("evidence_history", {})
            for name, value in reply_result.get("values", {}).items():
                if value is None:
                    continue
                snippet = reply_result.get("evidence", {}).get(name)
                score = reply_result.get("confidence", {}).get(name)
                if not snippet or snippet not in reply_text:
                    continue
                score = 0.50 if score is None else float(score)
                if name in reply_result.get("uncertain", []):
                    score = min(score, .50)
                previous = values.get(name)
                values[name] = value
                if name in current.get("not_applicable", []):
                    current["not_applicable"].remove(name)
                if not confirmed:
                    evidence[name] = snippet
                confidence[name] = score
                explanations[name] = reply_result.get("explanations", {}).get(name) or \
                    "Supplier reply explicitly supplied this value; confidence is grounded in the reply excerpt."
                statuses[name] = "high_confidence" if score >= 0.70 else "uncertain"
                history.setdefault(name, []).append({"filename": source_name, "snippet": snippet,
                    "confidence": score, "received_at": message.sent_at or now,
                    "source_type": "supplier_reply", "gmail_message_id": message.id,
                    **(confirmed or {}), "previous_value": previous if previous != value else None})
                updated_fields.append(name)
            for name in reply_result.get("not_applicable", []):
                snippet = reply_result.get("evidence", {}).get(name)
                if not snippet or snippet not in reply_text or not _explicit_not_applicable(snippet):
                    continue
                previous = values.pop(name, None)
                confidence.pop(name, None)
                statuses[name] = "not_applicable"
                evidence[name] = snippet
                current.setdefault("not_applicable", [])
                if name not in current["not_applicable"]:
                    current["not_applicable"].append(name)
                explanations[name] = reply_result.get("explanations", {}).get(name) or "Supplier confirmed this field is not applicable."
                history.setdefault(name, []).append({"filename": source_name, "snippet": snippet,
                    "confidence": None, "received_at": message.sent_at or now,
                    "source_type": "supplier_reply", "gmail_message_id": message.id,
                    "status": "not_applicable", "previous_value": previous})
                updated_fields.append(name)
            resolved = {name for name in updated_fields if statuses.get(name) in
                        {"high_confidence", "not_applicable"}}
            current["uncertain"] = sorted((set(current.get("uncertain", [])) - resolved) |
                                          {name for name, score in confidence.items() if score is None or score < 0.70})
            required = {field["name"] for field in schema if field.get("required") and
                        field.get("scope") not in {"supplier_master", "system"}}
            not_applicable = set(current.get("not_applicable", []))
            current["missing"] = sorted(name for name in required if not values.get(name) and name not in not_applicable)
            for field in schema:
                name = field["name"]
                if field.get("scope") == "supplier_master":
                    statuses[name] = "supplier_master"
                elif field.get("scope") == "system":
                    statuses[name] = "system_metadata"
                elif name in not_applicable:
                    statuses[name] = "not_applicable"
                elif name in current["missing"]:
                    statuses[name] = "missing"
                elif name in current["uncertain"]:
                    statuses[name] = "uncertain"
                elif values.get(name):
                    statuses[name] = "high_confidence"
                else:
                    statuses.setdefault(name, "not_stated")
            current["issues"] = [issue for issue in current.get("issues", [])
                                  if not any(issue.endswith(": " + name) for name in resolved)]
            current.setdefault("reply_history", []).append({"gmail_message_id": message.id,
                "gmail_thread_id": message.gmail_thread_id, "source_name": source_name,
                "received_at": message.sent_at or now, "text": reply_text,
                **({"previous_analysis": history_entries[-1]} if replay else {}),
                "updated_fields": updated_fields, "extraction_issues": reply_result.get("issues", []),
                "model_notes": reply_result.get("model_notes", [])})
            current["questions"] = ["Please provide " + field.get("label", field["name"]) + "."
                                    for field in schema if field["name"] in current["missing"]]
            if current.get("requirements_schema"):
                apply_validation(current, schema)
            current["values"]["Extraction_Confidence_JSON"] = json.dumps(confidence, ensure_ascii=False)
            current["values"]["Extraction_Evidence_JSON"] = json.dumps(history, ensure_ascii=False)
            if settings.company_scope and "Supplier_Name" in updated_fields:
                from .supplier_identity import resolve
                resolve(settings, session, session.get(IntakeItemRow, intake_id), row.id, current)
            current["values"]["Extraction_Notes"] = "; ".join(current.get("issues", []))
            status = "ready_for_approval" if not current["missing"] and not current["uncertain"] and not current.get("issues") else "needs_information"
            still_open = set(current["missing"]) | set(current["uncertain"])
            if decision.should_create_draft and (
                    not (requested & still_open) or not (resolved - still_open)
                    or current.get("supplier_match", {}).get("status") == "conflict"):
                decision = draft_policy.skip("no_validated_action")
            current["draft_decision"] = decision.model_dump()
            current["reply_history"][-1]["draft_decision"] = decision.model_dump()
            draft_policy.audit(session, message.id, decision, proposal_id)
            from .supplier_workflow import retire_answered_drafts
            retire_answered_drafts(session, proposal_id, current)
            row.result_json = json.dumps(current, ensure_ascii=False)
            row.status = status
            row.updated_at = now
            message.processing_status = status
            intake = session.get(IntakeItemRow, intake_id)
            if intake:
                source = session.get(GmailMessageRow, intake.gmail_message_id) if intake.gmail_message_id else None
                if source and source.processing_status in {"needs_information", "draft_ready", "analyzing"}:
                    source.processing_status = status
                if settings.company_scope and status == "ready_for_approval":
                    from .comparison_decisions import assign_pilot_request
                    assign_pilot_request(session, intake, current, "Supplier reply")
                    row.result_json = json.dumps(current, ensure_ascii=False)
                intake.processing_status = "processed" if status == "ready_for_approval" else "needs_review"
            session.add(AuditEventRow(id=str(uuid4()), entity_type="destination_proposal", entity_id=row.id,
                action="supplier_reply_processed", details_json=json.dumps({"gmail_message_id": message.id,
                    "updated_fields": updated_fields, "status": status,
                    "retry": replay, "association": "manual" if manual_link else "automatic"}), created_at=now))
            session.commit()
            outcome = {"updated_fields": updated_fields, "status": status, "drafts": []}
        if not decision.should_create_draft:
            return outcome
        try:
            with get_session(settings) as session:
                row = session.get(DestinationProposalRow, proposal_id)
                database = session.get(SupplierDatabaseRow, row.database_id)
                intake = session.get(IntakeItemRow, row.intake_id)
                refreshed = payload(row, database, intake)
            from .supplier_workflow import generate_proposal_clarification_drafts
            outcome["drafts"] = generate_proposal_clarification_drafts(settings, proposal_id, refreshed)
        except Exception as exc:  # a supplier reply is retained even if draft preparation fails
            logger.warning("follow-up clarification drafts were not prepared for proposal %s: %s",
                           proposal_id, type(exc).__name__)
            outcome["drafts"] = []
    return outcome


def process(settings: Settings, intake_id: str, database_id: str | None = None, progress=None, target_ids: list[str] | None = None) -> dict:
    from .supplier_workflow import route_databases
    with get_session(settings) as session:
        intake = session.get(IntakeItemRow, intake_id)
        if not intake:
            raise NotFoundError("Source document not found")
        source = intake.raw_text
        gmail_id = intake.gmail_message_id if intake.source_type in {"gmail_body", "gmail_attachment"} else None
        source_hash = hashlib.sha256(source.encode()).hexdigest()
        from ..db.models import SourceDocumentRow
        parse_errors = session.query(SourceDocumentRow).filter_by(intake_item_id=intake_id).filter(SourceDocumentRow.parse_error.is_not(None)).all()
        if parse_errors:
            intake.processing_status = "needs_review"
            session.commit()
            failures = [f"{item.filename}: {item.parse_error}" for item in parse_errors]
            return {"action": {"id": None, "intake_id": intake_id, "status": "attachment_unreadable"},
                    "actions": [], "proposals": [], "draft": None, "notes": failures}
        # Verify the message is a quotation before matching any destination schema.
        from .classification import classify_intake
        from ..domain.enums import ClassificationStatus
        classification_status = str(intake.classification_status)
        if classification_status == ClassificationStatus.relevant:
            # Reprocessing an already verified quotation must not silently replace
            # its classification verdict with a new probabilistic answer.
            classified, verdict = intake, None
        elif classification_status in {ClassificationStatus.needs_review, ClassificationStatus.irrelevant}:
            # Preserve the classification gate. A user can explicitly resolve it
            # through the review flow; destination extraction does not override it.
            classified, verdict = intake, None
        else:
            classified, verdict = classify_intake(settings, intake_id)
        if classified.classification_status != ClassificationStatus.relevant:
            classified.processing_status = "processed" if classified.classification_status == ClassificationStatus.irrelevant else "needs_review"
            session.add(intake)
            intake.classification_status = classified.classification_status
            intake.processing_status = classified.processing_status
            session.commit()
            status = "not_a_quotation" if classified.classification_status == ClassificationStatus.irrelevant else "needs_review"
            return {"action": {"id": None, "intake_id": intake_id, "status": status}, "actions": [], "proposals": [], "draft": None,
                    "notes": ["Email classified as not a quotation." if status == "not_a_quotation" else "Email type is uncertain; it was set aside for review."]}
        routing, _, _ = route_databases(settings, source)
        targets = [item["database_id"] for item in routing if item["score"] > 0]
        if target_ids is not None:
            targets = target_ids
        if database_id:
            targets = [database_id]
        databases = []
        for target in targets:
            database = session.get(SupplierDatabaseRow, target)
            if database and database.status == "active":
                databases.append((database.id, database.schema_json, database.name))
        intake.processing_status = "processing" if databases else "needs_review"
        if not databases:
            considered = "; ".join(item["name"] + ": " + item["reason"] for item in routing)
            intake.classification_reason = "Verified quotation, but no destination matched. " + (considered or "No active supplier databases are configured.")
        session.commit()
    results = []
    requirements_version, requirements = active_requirements(settings)
    for target, schema_json, name in databases:
        revision_key = hashlib.sha256(
            (source_hash + schema_json + DESTINATION_EXTRACTION_VERSION + requirements_version).encode()).hexdigest()
        if progress:
            progress("Extracting fields for " + name)
        with get_session(settings) as session:
            previous = session.scalar(select(DestinationProposalRow).where(
                DestinationProposalRow.intake_id == intake_id,
                DestinationProposalRow.database_id == target,
            ).order_by(*DestinationProposalRow.newest_first()).limit(1))
            if (previous and previous.status == "imported" and previous.source_hash == source_hash
                    and previous.schema_json == schema_json
                    and json.loads(previous.result_json).get("requirements_version", "") == requirements_version):
                results.append(payload(previous, session.get(SupplierDatabaseRow, target), session.get(IntakeItemRow, intake_id)))
                continue
            previous_values = json.loads(previous.result_json or "{}").get("values", {}) if previous else {}
            old = session.scalar(select(DestinationProposalRow).where(
                DestinationProposalRow.intake_id == intake_id, DestinationProposalRow.database_id == target, DestinationProposalRow.revision_key == revision_key))
            if old and old.source_hash == source_hash and old.schema_json == schema_json and old.status != "failed":
                results.append(payload(old, session.get(SupplierDatabaseRow, target), session.get(IntakeItemRow, intake_id)))
                continue
            if old and old.status == "imported":
                results.append(payload(old, session.get(SupplierDatabaseRow, target), session.get(IntakeItemRow, intake_id)))
                continue
        try:
            if len(source) > settings.max_text_chars:
                raise ValidationFailureError("Source exceeds extraction context limit")
            schema = overlay(json.loads(schema_json), requirements)
            result = extract(settings, schema, source)
            if requirements:
                result.update(requirements_schema=schema, requirements_version=requirements_version)
                apply_validation(result, schema)
            if not settings.company_scope:
                from .supplier_workflow import _match_database_record
                with get_session(settings) as context:
                    database_row = context.get(SupplierDatabaseRow, target)
                    supplier_values, supplier_evidence, existing_supplier = _match_database_record(
                        schema, result["values"], source, database_row)
                    if existing_supplier:
                        for key, value in supplier_values.items():
                            if schema_by_name := next((f for f in schema if f["name"] == key), None):
                                if schema_by_name.get("scope") == "supplier_master":
                                    result["values"][key] = value
                                    result["evidence"][key] = supplier_evidence.get(key, "Existing supplier master record")
                                    result["field_status"][key] = "supplier_master"
                        if not result["values"].get("Supplier_Name") and supplier_values.get("Supplier_Name"):
                            result["values"]["Supplier_Name"] = supplier_values["Supplier_Name"]
                            result["field_status"]["Supplier_Name"] = "supplier_master"
                            result["missing"] = [name for name in result["missing"] if name != "Supplier_Name"]
                    elif result["values"].get("Supplier_Name") and not result["values"].get("Supplier_ID"):
                        result["values"]["Supplier_ID"] = "SUP-" + uuid4().hex[:8].upper()
            result["values"]["Quotation_ID"] = (previous_values.get("Quotation_ID")
                                                or "QID-" + uuid4().hex[:12].upper())
            with get_session(settings) as context:
                intake_row = context.get(IntakeItemRow, intake_id)
            result["evidence_history"] = {key: [{"filename": intake_row.original_filename if intake_row else "source",
                "snippet": snippet, "confidence": result["confidence"].get(key),
                "status": result["field_status"].get(key), "received_at": utcnow_iso()}]
                for key, snippet in result["evidence"].items()}
            with get_session(settings) as context:
                intake_row = context.get(IntakeItemRow, intake_id)
                received = (intake_row.received_at or intake_row.created_at) if intake_row else None
                if received:
                    timestamp = received if isinstance(received, datetime) else datetime.fromisoformat(received)
                    if timestamp.tzinfo is None:
                        timestamp = timestamp.replace(tzinfo=timezone.utc)
                    result["values"]["Quotation_Received_Date"] = timestamp.astimezone(
                        ZoneInfo(settings.app_timezone)
                    ).date().isoformat()
                    result["field_status"]["Quotation_Received_Date"] = "system_metadata"
                    result["explanations"]["Quotation_Received_Date"] = "Taken from the received email/document timestamp, not inferred from quotation text."
                result["values"]["Record_Data_Status"] = "Supplier-provided quotation; not independently verified"
                result["values"]["Data_Source"] = intake_row.original_filename if intake_row else "Inbound quotation source"
                result["values"]["Extraction_Confidence_JSON"] = json.dumps(result["confidence"], ensure_ascii=False)
                result["values"]["Extraction_Evidence_JSON"] = json.dumps(result["evidence_history"], ensure_ascii=False)
                result["values"]["Extraction_Notes"] = "; ".join(result["issues"])
            from ..db.models import SourceDocumentRow
            with get_session(settings) as check:
                if check.query(SourceDocumentRow).filter(SourceDocumentRow.intake_item_id == intake_id, SourceDocumentRow.parse_error.is_not(None)).count():
                    result["issues"].append("One or more source documents could not be parsed")
            status = "ready_for_approval" if not result["missing"] and not result.get("uncertain") and not result["issues"] and any(result["values"].values()) else "needs_information"
            if gmail_id:
                requested = {f["name"] for f in schema
                             if f.get("company_rule", {}).get("request_if_missing", "true") == "true"}
                outstanding = requested & (set(result["missing"]) | set(result["uncertain"]))
                structured = all(result["confidence"].get(k) == .99 for k in
                                 ("Supplier_Name", "Quotation_Reference", "Origin_City", "Destination_City"))
                if verdict is not None and verdict.document_type != "carrier_quote":
                    decision = draft_policy.skip("not_a_verified_carrier_quote", 0.0)
                else:
                    decision = draft_policy.decide(settings, source, outstanding,
                        offer_confidence=classified.classification_confidence if structured else None)
                result["draft_decision"] = decision.model_dump()
        except Exception as exc:
            # A failed model call for one destination must not prevent the others.
            result = {"values": {}, "evidence": {}, "missing": [], "issues": ["Extraction failed: " + type(exc).__name__]}
            status = "failed"
        result["extraction_version"] = DESTINATION_EXTRACTION_VERSION
        result["routing"] = [item for item in routing if item["database_id"] == target]
        with get_session(settings) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            row = session.scalar(select(DestinationProposalRow).where(DestinationProposalRow.intake_id == intake_id,
                DestinationProposalRow.database_id == target, DestinationProposalRow.revision_key == revision_key))
            if row is not None and row.status != "failed":
                results.append(payload(row, session.get(SupplierDatabaseRow, target), session.get(IntakeItemRow, intake_id)))
                continue
            now = utcnow_iso()
            if row is None:
                row = DestinationProposalRow(
                    id=str(uuid4()), intake_id=intake_id, database_id=target,
                    revision_key=revision_key, status=status, schema_json=schema_json,
                    source_hash=source_hash, result_json=json.dumps(result),
                    created_at=now, updated_at=now,
                )
                session.add(row)
                from ..db.models import SupplierEmailDraftRow
                superseded_ids = session.scalars(select(DestinationProposalRow.id).join(
                    SupplierDatabaseRow, DestinationProposalRow.database_id == SupplierDatabaseRow.id
                ).where(DestinationProposalRow.intake_id == intake_id,
                        DestinationProposalRow.id != row.id,
                        (DestinationProposalRow.database_id == target) | (SupplierDatabaseRow.status != "active"))
                ).all()
                if superseded_ids:
                    superseded_drafts = session.scalars(select(SupplierEmailDraftRow).where(
                        SupplierEmailDraftRow.destination_proposal_id.in_(superseded_ids),
                        SupplierEmailDraftRow.status.in_(["draft", "approved", "send_failed"]),
                    )).all()
                    for draft in superseded_drafts:
                        draft.status = "cancelled"
                        draft.updated_at = now
                        session.add(AuditEventRow(id=str(uuid4()), entity_type="supplier_email_draft",
                            entity_id=draft.id, action="superseded_after_proposal_reanalysis",
                            details_json=json.dumps({"replacement_intake_id": intake_id,
                                                     "replacement_database_id": target}),
                            created_at=now))
            if settings.company_scope and status != "failed":
                from .supplier_identity import resolve
                resolve(settings, session, session.get(IntakeItemRow, intake_id), row.id, result)
                if result["issues"] or result["missing"]:
                    status = "needs_information"
                result["initial_checks"] = intake_checks(result, schema)
            if settings.company_scope and status == "ready_for_approval":
                from .comparison_decisions import assign_pilot_request
                assign_pilot_request(session, session.get(IntakeItemRow, intake_id), result, "Automatic request grouping")
            if gmail_id and "draft_decision" in result:
                draft_policy.audit(session, gmail_id, draft_policy.DraftDecision(**result["draft_decision"]), row.id)
            row.schema_json, row.source_hash, row.result_json, row.status, row.updated_at = schema_json, source_hash, json.dumps(result), status, now
            session.add(AuditEventRow(id=str(uuid4()), entity_type="destination_proposal", entity_id=row.id,
                action="extracted", details_json=json.dumps({"database_id": target, "status": status,
                                                               "extraction_version": DESTINATION_EXTRACTION_VERSION}), created_at=now))
            session.commit()
            proposal_payload = payload(row, session.get(SupplierDatabaseRow, target), session.get(IntakeItemRow, intake_id))
            results.append(proposal_payload)
    proposal_statuses = {item.get("status") for item in results}
    if "failed" in proposal_statuses:
        gmail_status = "extraction_failed"
    elif "needs_information" in proposal_statuses:
        gmail_status = "needs_information"
    elif "ready_for_approval" in proposal_statuses:
        gmail_status = "ready_for_approval"
    elif "approved" in proposal_statuses:
        gmail_status = "approved"
    elif "imported" in proposal_statuses:
        gmail_status = "imported"
    elif proposal_statuses == {"rejected"}:
        gmail_status = "rejected"
    elif results:
        gmail_status = "needs_review"
    else:
        gmail_status = "no_destination_match"
    with get_session(settings) as session:
        intake_row = session.get(IntakeItemRow, intake_id)
        if intake_row:
            intake_row.processing_status = "processed" if results else "needs_review"
            if intake_row.gmail_message_id:
                from ..db.models import GmailMessageRow
                message = session.get(GmailMessageRow, intake_row.gmail_message_id)
                if message:
                    message.processing_status = gmail_status
        session.commit()
    # Generate or refresh drafts for new and previously saved proposals. This also
    # repairs a past run where extraction succeeded but draft persistence did not.
    for proposal_payload in results:
        if (proposal_payload["status"] != "needs_information"
                or not proposal_payload.get("draft_decision", {}).get("should_create_draft", True)):
            proposal_payload["drafts"] = []
            continue
        try:
            from .supplier_workflow import generate_proposal_clarification_drafts
            proposal_payload["drafts"] = generate_proposal_clarification_drafts(
                settings, proposal_payload["id"], proposal_payload)
        except Exception as exc:  # drafts are local and must not stop quotation processing
            logger.warning("clarification drafts were not prepared for proposal %s: %s",
                           proposal_payload.get("id"), type(exc).__name__)
    first = results[0] if results else {"id": None, "intake_id": intake_id, "database_id": None, "status": "no_destination_match"}
    diagnostic = []
    if not results:
        with get_session(settings) as session:
            item = session.get(IntakeItemRow, intake_id)
            diagnostic = [item.classification_reason or "No active destination database matched this quotation."]
    return {"action": first, "actions": results, "proposals": results, "draft": None, "notes": diagnostic}


def decide(settings: Settings, proposal_id: str, operation: str) -> dict:
    from .supplier_workflow import _append_row
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        row = session.get(DestinationProposalRow, proposal_id)
        if row is None:
            raise NotFoundError("Proposal not found")
        database = session.get(SupplierDatabaseRow, row.database_id)
        intake = session.get(IntakeItemRow, row.intake_id)
        if operation not in {"approve", "reject", "import"}:
            raise ValidationFailureError("Unknown proposal action")
        if row.status == "imported":
            if operation != "import":
                raise ValidationFailureError("Imported record history is read-only")
            return payload(row, database, intake)
        if database.status != "active" or database.schema_json != row.schema_json or hashlib.sha256(intake.raw_text.encode()).hexdigest() != row.source_hash:
            raise ValidationFailureError("Source or destination schema changed; reprocess before approval")
        result = json.loads(row.result_json)
        if operation in {"approve", "import"} and active_requirements(settings)[0] != result.get("requirements_version", ""):
            raise ValidationFailureError("Company requirements changed. Reanalyze this quotation before approving or importing it.")
        if operation in {"approve", "import"} and settings.company_scope:
            if result.get("supplier_match", {}).get("status") == "conflict":
                raise ValidationFailureError("Confirm the supplier before continuing.")
            from .company_requirements import strict_mode
            from .company_desk import review_key, strict_review_needed
            if strict_mode(settings) and strict_review_needed(result) and result.get("strict_review") != review_key(result):
                raise ValidationFailureError("Record an additional source check in Approvals before continuing.")
        if operation == "approve":
            if row.status not in {"ready_for_approval", "approved"}:
                raise ValidationFailureError("Only validated, complete proposals can be approved")
            row.status = "approved"
        elif operation == "reject":
            row.status = "rejected"
        else:
            if row.status != "approved":
                raise ValidationFailureError("Approve this destination record before import")
            from .comparison_decisions import assign_pilot_request, match_explicit_shipment
            if settings.company_scope:
                assign_pilot_request(session, intake, result, "Automatic request grouping")
            else:
                match_explicit_shipment(session, intake)
            columns = {field["name"] for field in json.loads(row.schema_json)}
            values = {key: value or "" for key, value in result["values"].items() if key in columns}
            _, backup = _append_row(settings, database, values)
            result["backup_filename"] = Path(backup).name
            row.result_json = json.dumps(result)
            row.status = "imported"
            from .supplier_databases import _parse_csv
            database.record_count = len(_parse_csv(Path(database.csv_path))[1])
        row.updated_at = utcnow_iso()
        if intake.gmail_message_id:
            from ..db.models import GmailMessageRow
            message = session.get(GmailMessageRow, intake.gmail_message_id)
            if message:
                message.processing_status = {
                    "approve": "approved", "reject": "rejected", "import": "imported",
                }[operation]
        session.add(AuditEventRow(id=str(uuid4()), entity_type="destination_proposal", entity_id=row.id,
            action=operation, details_json=json.dumps({"database_id": row.database_id}), created_at=row.updated_at))
        session.commit()
        result_payload = payload(row, database, intake)
        imported_database_id = database.id if operation == "import" else None
    if imported_database_id:
        from .supplier_master import sync_supplier_master
        sync_supplier_master(settings, imported_database_id)
    return result_payload

def confirm_supplier(settings: Settings, proposal_id: str, supplier_id: str, remember: bool) -> dict:
    from ..db.models import GmailMessageRow
    from .supplier_identity import resolve
    from .supplier_workflow import generate_proposal_clarification_drafts
    from .comparison_decisions import assign_pilot_request

    if not settings.company_scope or not supplier_id:
        raise ValidationFailureError("Choose a supplier in this workspace.")
    with get_session(settings) as session:
        session.execute(text("BEGIN IMMEDIATE"))
        row = session.get(DestinationProposalRow, proposal_id)
        if not row:
            raise NotFoundError("Quotation not found")
        latest = session.scalar(select(DestinationProposalRow.id).where(
            DestinationProposalRow.intake_id == row.intake_id, DestinationProposalRow.database_id == row.database_id
        ).order_by(*DestinationProposalRow.newest_first()).limit(1))
        result = json.loads(row.result_json)
        if latest != row.id or row.status != "needs_information" or result.get("supplier_match", {}).get("status") != "conflict":
            raise ValidationFailureError("Open the latest unresolved quotation.")
        intake = session.get(IntakeItemRow, row.intake_id)
        resolve(settings, session, intake, row.id, result, supplier_id, remember)
        if not (result["missing"] or result["uncertain"] or result["issues"]):
            row.status = "ready_for_approval"
            assign_pilot_request(session, intake, result, "Supplier confirmed")
        if intake.gmail_message_id and (message := session.get(GmailMessageRow, intake.gmail_message_id)):
            message.processing_status = row.status
        row.updated_at = utcnow_iso()
        row.result_json = json.dumps(result)
        session.commit()
    data = get_proposal(settings, proposal_id)
    data["drafts"] = generate_proposal_clarification_drafts(settings, proposal_id, data)
    return data
