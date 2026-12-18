"""Versioned quotation requirements for the company document pipeline."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing

from ..config import Settings

KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
ALIASES = {
    "transit_time": "Delivery_Time", "delivery_duration": "Delivery_Time",
    "delivery_city": "Destination_City", "delivery_country": "Destination_Country",
    "payment_conditions": "Payment_Terms", "rate_basis": "Pricing_Basis",
    "origin": "Origin_City", "destination": "Destination_City", "mode": "Transport_Mode",
    "base_price": "Quoted_Price", "weight": "Cargo_Weight", "volume": "Cargo_Volume",
    "pricing_unit": "Pricing_Basis", "transit_days": "Delivery_Time", "valid_until": "Quotation_Valid_Until",
    "destination_fee": "Destination_Handling_Fee", "additional_charges": "Additional_Charges",
    "fuel_surcharge": "Fuel_Surcharge", "insurance": "Insurance_Included", "payment_terms": "Payment_Terms",
}
MODES = {
    "air": {"air", "air freight"}, "ocean": {"sea", "maritime", "ocean", "ocean freight", "sea freight"},
    "rail": {"rail", "train", "rail freight"}, "road": {"road", "truck", "road freight", "trucking", "drayage"},
}


def active_requirements(settings: Settings) -> tuple[str, list[dict]]:
    if settings.company_scope is None:
        return "", []
    with closing(sqlite3.connect(settings.company_pilot_dir.resolve() / "registry.sqlite3")) as connection:
        row = connection.execute(
            "SELECT id,records FROM imports WHERE company_id=? AND kind='requirements' ORDER BY rowid DESC LIMIT 1",
            (settings.company_scope,)).fetchone()
    return (row[0], json.loads(row[1])) if row else ("", [])


def overlay(schema: list[dict], rules: list[dict]) -> list[dict]:
    fields = {field["name"].casefold(): dict(field) for field in schema}
    for rule in rules:
        name = ALIASES.get(rule["field_key"].casefold(), rule["field_key"])
        key = name.casefold()
        if key not in fields:
            fields[key] = {"name": name, "label": rule["label"], "scope": "quotation",
                           "type": {"money": "currency"}.get(rule["data_type"], rule["data_type"])}
        field = fields[key]
        if field.get("scope") in {"system", "supplier_master"}:
            continue
        field["aliases"] = list(dict.fromkeys([*(field.get("aliases") or []), rule["label"], *[a.strip() for a in rule.get("aliases", "").split("|") if a.strip()]]))
        field["company_rule"] = rule
    return list(fields.values())


def _applies(rule: dict, mode: str) -> bool:
    return rule["applies_to"] in {"", "all", transport_mode(mode)}


def intake_checks(result: dict, schema: list[dict]) -> dict:
    mode = str(result["values"].get("Transport_Mode") or "")
    required = set(result["missing"])
    for field in schema:
        if field.get("scope") in {"system", "supplier_master"} or field["name"] in result["not_applicable"]:
            continue
        rule = field.get("company_rule")
        if field.get("required") or (rule and rule["required"] == "true" and _applies(rule, mode)):
            required.add(field["name"])
    return {
        "missing": list(result["missing"]),
        "completeness": 100 * len(required.difference(result["missing"])) / len(required) if required else None,
        "consistency": 0 if result["issues"] or result["uncertain"] else 100,
    }


def apply_validation(result: dict, schema: list[dict]) -> None:
    mode = str(result["values"].get("Transport_Mode") or "")
    missing = set(result["missing"])
    for field in schema:
        rule = field.get("company_rule")
        if not rule or not _applies(rule, mode):
            continue
        name = field["name"]
        value = result["values"].get(name)
        if rule["required"] == "true":
            field["required"] = True
        if not value and rule["required"] == "true" and name not in result["not_applicable"]:
            missing.add(name)
            result["field_status"][name] = "missing"
        allowed = {item.strip().casefold() for item in rule.get("allowed_values", "").split("|") if item.strip()}
        alternatives = {str(value).casefold()}
        if str(value).casefold() in {"yes", "no"}:
            alternatives.add("true" if str(value).casefold() == "yes" else "false")
        if value and allowed and alternatives.isdisjoint(allowed):
            issue = f"Value is outside the company’s allowed list: {name}"
            if issue not in result["issues"]:
                result["issues"].append(issue)
            result["field_status"][name] = "uncertain"
            if name not in result["uncertain"]:
                result["uncertain"].append(name)
    result["missing"] = sorted(missing)
    result["questions"] = [
        "Please provide " + field.get("label", field["name"]) + "."
        for field in schema if field["name"] in missing
        and field.get("company_rule", {}).get("request_if_missing", "true") == "true"
    ]


def strict_mode(settings: Settings) -> bool:
    if not settings.company_scope:
        return False
    with closing(sqlite3.connect(settings.company_pilot_dir.resolve() / "registry.sqlite3")) as db:
        return db.execute("SELECT strictness FROM companies WHERE id=?", (settings.company_scope,)).fetchone()[0] == "strict"



def transport_mode(value: str) -> str:
    key = value.casefold().strip()
    return next((name for name, aliases in MODES.items() if key in aliases), key)
