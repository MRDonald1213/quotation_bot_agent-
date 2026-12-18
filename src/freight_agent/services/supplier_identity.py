"""Resolve workspace supplier identity independently of sender trust and quote review."""
import csv
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from difflib import SequenceMatcher
from email.utils import parseaddr
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db.models import AuditEventRow, DestinationProposalRow, IntakeItemRow, SupplierDatabaseRow, SupplierMasterRow, utcnow_iso
from ..domain.exceptions import ValidationFailureError
from .company_imports import _update_supplier_master

CONFLICT = "Confirm the supplier before continuing."


def normalized(name: str) -> str:
    words = re.findall(r"[^\W_]+", name.casefold())
    while len(words) > 1 and words[-1] in {"llc", "ltd", "limited", "inc", "mmc", "gmbh", "plc"}:
        words.pop()
    return " ".join(words)


def _related(a: str, b: str) -> bool:
    def initials(name: str) -> str:
        return "".join(word[0] for word in name.split())
    return (len(initials(a)) >= 3 and initials(a) == b.split()[0]
            or len(initials(b)) >= 3 and initials(b) == a.split()[0]
            or SequenceMatcher(None, a, b).ratio() >= .89)


def _profiles(settings: Settings, session: Session) -> dict[str, dict]:
    profiles = {}
    with settings.project_supplier_master_csv_path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            key = row.get("Supplier_ID")
            if key and row.get("Supplier_Name") and (key not in profiles or not row.get("Quotation_ID")):
                profiles[key] = dict(name=row["Supplier_Name"], aliases=set(), tax="",
                                     email="" if row.get("Quotation_ID") else (row.get("Primary_Contact_Email") or "").casefold(),
                                     status=row.get("Data_Status") or "Unverified")
    with closing(sqlite3.connect(settings.company_pilot_dir.resolve() / "registry.sqlite3")) as db:
        for records, in db.execute("SELECT records FROM imports WHERE company_id=? AND kind='suppliers' ORDER BY rowid",
                                   (settings.company_scope,)):
            for item in json.loads(records):
                if profile := profiles.get(item["supplier_id"]):
                    profile["aliases"] = {normalized(alias) for alias in item.get("aliases", "").split("|")}
                    profile["tax"] = (item.get("tax_id") or item.get("voen") or "").casefold()
    for details in session.scalars(select(AuditEventRow.details_json).where(AuditEventRow.action == "supplier_confirmed")):
        item = json.loads(details)
        if item.get("alias") and item.get("supplier_id") in profiles:
            profiles[item["supplier_id"]]["aliases"].add(normalized(item["alias"]))
    return profiles


def resolve(settings: Settings, session: Session, intake: IntakeItemRow, proposal_id: str,
            result: dict, choice: str = "", remember: bool = False) -> None:
    values = result["values"]
    raw = str(values.get("Supplier_Name") or "").strip()
    name = normalized(raw)
    parent = normalized(re.sub(r"(?i)\s*\([^()]+ branch\)$", "", raw))
    sender = parseaddr(intake.sender or "")[1].casefold() if intake.gmail_message_id else ""
    values["Data_Status"] = result["supplier_verification"] = "Unverified"
    values["Supplier_ID"] = None
    if not name or "Supplier_Name" in result["missing"] or name in {"unknown", "not stated", "n a", "none", "not provided"} or raw.startswith(("=", "+", "-", "@")):
        if "Supplier_Name" not in result["missing"]:
            result["missing"].append("Supplier_Name")
        result["field_status"]["Supplier_Name"] = "missing"
        return
    if "Supplier_Name" in result.get("uncertain", []) or not result["evidence"].get("Supplier_Name"):
        return
    profiles = _profiles(settings, session)
    names, emails, similar, taxes = set(), set(), set(), set()
    tax_ids = {x.casefold() for x in re.findall(
        r"(?im)^[ \t]*(?:supplier tax id|tax id|vöen|voen|vat number)[ \t]*[:=][ \t]*([\w.-]+)[ \t]*$", intake.raw_text)}
    for key, profile in profiles.items():
        other = normalized(profile["name"])
        if name == other or parent == other or name in profile["aliases"]:
            names.add(key)
        elif other and _related(name, other):
            similar.add(key)
        if sender and sender == profile["email"]:
            emails.add(key)
        if profile["tax"] and profile["tax"] in tax_ids:
            taxes.add(key)
    candidates = names | emails | taxes
    if not names:
        candidates |= similar
    conflict = (len(candidates) > 1 or len(tax_ids) > 1
                or bool(candidates and not (names or taxes or emails & similar))
                or any(tax_ids and profiles[k]["tax"] and profiles[k]["tax"] not in tax_ids for k in candidates))
    if choice:
        if choice != "__new__" and choice not in candidates:
            raise ValidationFailureError("Choose a listed supplier.")
        result["issues"] = [issue for issue in result["issues"] if issue != CONFLICT]
    elif conflict:
        result["supplier_match"] = dict(status="conflict", candidates=[
            dict(id=k, name=profiles[k]["name"]) for k in sorted(candidates)])
        if CONFLICT not in result["issues"]:
            result["issues"].append(CONFLICT)
        return
    key = choice or next(iter(candidates), "")
    created = key in {"", "__new__"}
    if created:
        # Store only the profile. The quote is still awaiting separate review and import.
        key = "SUP-" + uuid4().hex[:12].upper()
        _update_supplier_master(settings.project_supplier_master_csv_path, [
            dict(supplier_id=key, name=raw, status="unverified")])
        path = settings.project_supplier_master_csv_path
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for number, record in enumerate(csv.DictReader(stream), 2):
                if record.get("Supplier_ID") == key:
                    database = session.get(SupplierDatabaseRow, session.get(DestinationProposalRow, proposal_id).database_id)
                    database.record_count = number - 1
                    now = utcnow_iso()
                    session.add(SupplierMasterRow(id=str(uuid4()), database_id=database.id,
                                source_row=number, supplier_identity=key, record_json=json.dumps(record),
                                source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                created_at=now, updated_at=now))
                    break
    profile = profiles.get(key, {})
    values["Supplier_ID"] = key
    if key in emails or profile.get("status", "").lower() in {"restricted", "archived"}:
        values["Data_Status"] = result["supplier_verification"] = profile["status"]
    result["supplier_match"] = dict(status="created" if created else "matched", id=key,
                                    name=profile.get("name", raw), sender_matched=key in emails,
                                    contact=profile.get("email", ""))
    session.add(AuditEventRow(id=str(uuid4()), entity_type="destination_proposal", entity_id=proposal_id,
        action="supplier_confirmed" if choice else "supplier_" + result["supplier_match"]["status"],
        details_json=json.dumps(dict(supplier_id=key, alias=raw if remember and not created else "")),
        created_at=utcnow_iso()))
