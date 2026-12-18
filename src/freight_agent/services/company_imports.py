"""Validated, versioned company setup imports."""
from __future__ import annotations

import csv
import io
import json
import os
from ..db.models import utcnow_iso
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import pycountry
from sqlalchemy import text

from ..config import Settings
from ..db.engine import get_session
from ..domain.exceptions import ValidationFailureError
from .company_accounts import CompanyRegistry, normal_email
from .company_requirements import ALIASES, KEY, MODES
from .supplier_databases import SUPPLIER_MASTER_FIELDS

SUPPLIER_FIELDS = {
    "supplier_id": "Supplier_ID", "name": "Supplier_Name", "email": "Primary_Contact_Email",
    "mode": "Category", "status": "Data_Status",
}
RULE_FIELDS = {"field_key", "label", "data_type", "applies_to", "required", "request_if_missing", "override_allowed"}
TEMPLATES = {
    "suppliers": "supplier_id,name,email,country,origin,destination,mode,language,status\n"
    "SUP001,Example Forwarding,rates@example.test,AZ,Guangzhou,Sumgait,rail,en,approved\n",
    "requirements": "field_key,label,data_type,applies_to,required,request_if_missing,override_allowed\n"
    "destination_fee,Destination handling,money,rail,true,true,false\n",
}


def _spreadsheet_rows(filename: str, payload: bytes):
    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        yield from csv.reader(io.StringIO(payload.decode("utf-8-sig")), strict=True)
        return
    if extension != ".xlsx":
        raise ValidationFailureError("Choose a CSV or Excel (.xlsx) file.")
    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    from xml.etree.ElementTree import ParseError

    try:
        with ZipFile(io.BytesIO(payload)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 16_000_000:
                raise ValidationFailureError("The expanded Excel workbook exceeds 16 MB.")
        workbook = load_workbook(io.BytesIO(payload), read_only=True, keep_links=False)
        try:
            sheet = workbook.active
            if (sheet.max_column or 0) > 50 or (sheet.max_row or 0) > 5001:
                raise ValidationFailureError("Use up to 50 columns and 5,000 data rows.")
            for cells in sheet.iter_rows(max_col=50):
                if any(cell.data_type == "f" for cell in cells):
                    raise ValidationFailureError("Replace Excel formulas with their values before importing.")
                values = [cell.value for cell in cells]
                while values and values[-1] is None:
                    values.pop()
                yield ["" if value is None else str(value).lower() if isinstance(value, bool) else str(value)
                       for value in values]
        finally:
            workbook.close()
    except (BadZipFile, InvalidFileException, ParseError, KeyError, ValueError, OSError, TypeError) as exc:
        raise ValidationFailureError("Use a well-formed Excel workbook.") from exc


def preview(filename: str, payload: bytes, kind: str) -> tuple[list[dict], list[str]]:
    if kind not in TEMPLATES:
        raise ValidationFailureError("Unknown import type.")
    reader = _spreadsheet_rows(filename, payload)
    try:
        headers = [header.strip().lower() for header in next(reader, [])]
        if not headers or not all(headers) or len(headers) != len(set(headers)):
            raise ValidationFailureError("Import headers must be nonempty and unique.")
        if len(headers) > 50:
            raise ValidationFailureError("Use up to 50 columns.")
        required = {"supplier_id", "name"} if kind == "suppliers" else RULE_FIELDS
        if not required <= set(headers):
            raise ValidationFailureError("Missing columns: " + ", ".join(sorted(required - set(headers))))
        rows, errors, seen = [], [], set()
        for number, data in enumerate(reader, 2):
            if number > 5001:
                raise ValidationFailureError("Use up to 5,000 data rows.")
            if not any(data):
                continue
            if len(data) > len(headers) or (len(data) < len(headers) and filename.lower().endswith(".csv")):
                errors.append(f"Row {number}: column count differs from the header.")
                continue
            values = data + [""] * (len(headers) - len(data))
            row = {key: value.strip() for key, value in zip(headers, values)}
            key = row["supplier_id" if kind == "suppliers" else "field_key"].casefold()
            try:
                if not key or key in seen:
                    raise ValueError("Enter a unique identifier.")
                if kind == "suppliers":
                    if not row["name"]:
                        raise ValueError("Supplier name is required.")
                    if row.get("email"):
                        row["email"] = normal_email(row["email"])
                    if row.get("country"):
                        try:
                            row["country"] = pycountry.countries.lookup(row["country"]).alpha_2
                        except LookupError:
                            raise ValueError("Choose a valid country or ISO country code.") from None
                    if row.get("status", "").lower() not in {"", "approved", "preferred", "unverified", "restricted", "archived"}:
                        raise ValueError("Unknown supplier status.")
                else:
                    key = ALIASES.get(key, key).casefold()
                    if key in seen or not KEY.fullmatch(row["field_key"]):
                        raise ValueError("Enter a unique field key using letters, digits and underscores.")
                    reserved = {"quotation_id", "quotation_received_date", "record_data_status", "data_status",
                                "data_source", "extraction_confidence_json", "extraction_evidence_json", "extraction_notes"}
                    if key in reserved or key in SUPPLIER_MASTER_FIELDS:
                        raise ValueError("Choose a quotation field. Supplier master and system fields cannot be required.")
                    row["applies_to"] = row["applies_to"].lower()
                    if row["applies_to"] not in {"", "all", *MODES}:
                        raise ValueError("Use all, air, ocean, rail, or road in applies_to.")
                    if not row["label"] or row["data_type"] not in {"text", "money", "date", "number", "boolean"}:
                        raise ValueError("Enter a label and supported data type.")
                    if any(row[field] not in {"true", "false"}
                           for field in ("required", "request_if_missing", "override_allowed")):
                        raise ValueError("Boolean columns accept true or false.")
                seen.add(key)
                rows.append(row)
            except ValueError as exc:
                errors.append(f"Row {number}: {exc}")
        if not rows:
            errors.append("The file has no valid data rows.")
        return rows, errors
    except (UnicodeDecodeError, csv.Error):
        raise ValidationFailureError("Use a well-formed UTF-8 CSV file.") from None
    finally:
        reader.close()


def _update_supplier_master(master: Path, rows: list[dict]) -> None:
    with master.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        headers = reader.fieldnames or []
        existing = list(reader)
    index = {row["Supplier_ID"].casefold(): row for row in existing if not row.get("Quotation_ID")}
    for incoming in rows:
        key = incoming["supplier_id"].casefold()
        row = index.get(key)
        if row is None:
            row = {}
            existing.append(row)
        for source, target in SUPPLIER_FIELDS.items():
            if incoming.get(source) and target in headers:
                row[target] = incoming[source]
        if incoming.get("origin") or incoming.get("destination"):
            row["Primary_Lanes_Regions"] = " → ".join(
                value for key in ("origin", "destination") if (value := incoming.get(key)))
    with NamedTemporaryFile("w", dir=master.parent, encoding="utf-8", newline="", delete=False) as handle:
        pending = Path(handle.name)
        try:
            writer = csv.DictWriter(handle, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(existing)
            handle.flush()
            os.replace(pending, master)
        finally:
            pending.unlink(missing_ok=True)


def _write_import_record(db, registry: CompanyRegistry, owner: dict, kind: str, filename: str,
                         rows: list[dict], version: str) -> None:
    db.execute("INSERT INTO imports VALUES (?,?,?,?,?,?,?)", (version, owner["company_id"], owner["id"],
               kind, filename, json.dumps(rows, ensure_ascii=False), utcnow_iso()))
    registry._audit(db, owner["company_id"], owner["id"], "import_applied", version)


def apply_import(registry: CompanyRegistry, owner: dict, kind: str, filename: str,
                 rows: list[dict], settings: Settings) -> str:
    version = uuid4().hex
    if kind == "suppliers":
        # Use the same writer lock as the ordinary quotation import before modifying the master.
        with get_session(settings) as session:
            session.execute(text("BEGIN IMMEDIATE"))
            with registry.transaction(write=True) as db:
                _write_import_record(db, registry, owner, kind, filename, rows, version)
                _update_supplier_master(settings.project_supplier_master_csv_path, rows)
    else:
        with registry.transaction(write=True) as db:
            _write_import_record(db, registry, owner, kind, filename, rows, version)
    return version
