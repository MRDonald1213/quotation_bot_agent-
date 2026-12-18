"""Company quotation history. No inferred response times or delivery ratings."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import mean
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..config import Settings
from ..db.engine import get_session
from ..db.models import SupplierEmailDraftRow
from .comparison import compare_supplier_master_quotes
from .destination_proposals import list_proposals

METRICS = ("completeness", "price", "speed", "consistency", "efficiency")
DEFAULT = [25, 25, 20, 15, 15]


class WeightSetting(BaseModel):
    weights: list[int] = Field(min_length=5, max_length=5)

    @field_validator("weights")
    @classmethod
    def valid_weights(cls, weights):
        if min(weights) < 0 or sum(weights) != 100:
            raise ValueError("Non-negative percentages must add up to 100.")
        return weights


def scores(samples: list[dict], weights: list[int]) -> dict:
    metrics = {}
    total = Decimal(0)
    coverage = 0
    for key, weight in zip(METRICS, weights, strict=True):
        data = [Decimal(str(sample[key])) for sample in samples if sample.get(key) is not None]
        value = mean(data) if data else None
        metrics[key] = {"samples": len(data), "value": float(round(value, 2)) if data else None}
        if weight and len(data) >= 3:
            coverage += weight
            total += value * weight
    return {"metrics": metrics, "coverage": coverage,
            "score": float(round(total / coverage, 2)) if coverage >= 80 else None}


def reply_speed(sent: list[str], replies: list[dict]) -> int | None:
    for start in sorted(sent):
        for reply in replies:
            try:
                elapsed = datetime.fromisoformat(reply["received_at"]) - datetime.fromisoformat(start)
            except (KeyError, ValueError, TypeError):
                continue
            if elapsed.total_seconds() >= 0:
                return max(0, 100 - int(elapsed.total_seconds() / 1728))
    return None


def history(settings: Settings, weights: list[int], country: str = "", route: str = "") -> dict:
    today = datetime.now(ZoneInfo(settings.app_timezone)).date()
    report = compare_supplier_master_quotes(settings, historical=True)
    price = {}
    for group in report["groups"]:
        totals = {q["Quotation_ID"]: Decimal(q["confirmed_total"]) for q in group["quotes"]
                  if q["supplier_verification"].casefold() in {"approved", "preferred"} and q["confirmed_total"] and Decimal(q["confirmed_total"]) > 0}
        if len(totals) >= 2:
            for key, total in totals.items():
                price[key] = 100 * min(totals.values()) / total
    sent = defaultdict(list)
    with get_session(settings) as session:
        for identifier, stamp in session.execute(select(SupplierEmailDraftRow.destination_proposal_id,
                SupplierEmailDraftRow.sent_at).where(SupplierEmailDraftRow.sent_at.is_not(None))):
            sent[identifier].append(stamp)
    buckets = defaultdict(list)
    countries, routes = set(), set()
    for p in list_proposals(settings, refresh_routes=False):
        v = p.get("values", {})
        if not v.get("Supplier_Name") or p["status"] in {"failed", "rejected"}:
            continue
        when = v.get("Quotation_Received_Date")
        if not when or not today - timedelta(days=364) <= date.fromisoformat(when) <= today:
            continue
        lane = f"{v.get('Origin_City') or '—'} → {v.get('Destination_City') or '—'}"
        places = {v.get("Origin_Country"), v.get("Destination_Country")} - {None, ""}
        routes.add(lane)
        countries.update(places)
        if (country and country not in places) or (route and route != lane):
            continue
        replies = p.get("reply_history", [])
        original = p.get("initial_checks")
        verified = str(p.get("supplier_verification")).lower() in {"approved", "preferred"}
        eligible = verified and p["status"] == "imported"
        omitted = original["missing"] if original else p.get("missing", [])
        key = (v.get("Supplier_ID") if verified else None, v["Supplier_Name"])
        buckets[key].append(dict(id=p["id"], reference=v.get("Quotation_Reference"), date=when, route=lane,
            omitted=omitted, amount=v.get("Quoted_Price"), currency=v.get("Currency"), basis=v.get("Pricing_Basis"),
            rounds=len(replies), eligible=eligible, completeness=original.get("completeness") if original else None,
            consistency=original.get("consistency") if original else None, speed=reply_speed(sent[p["id"]], replies),
            price=price.get(v.get("Quotation_ID")), efficiency=100 / (1 + len(replies))))
    suppliers = []
    for (supplier_id, name), rows in buckets.items():
        missing = Counter(field for row in rows for field in row["omitted"])
        suppliers.append(dict(name=name, supplier_id=supplier_id, history=rows, omissions=dict(missing),
                              **scores([r for r in rows if r["eligible"]], weights)))
    suppliers.sort(key=lambda x: (x["score"] is None, -(x["score"] or 0), x["name"]))
    return dict(weights=weights, suppliers=suppliers, countries=sorted(countries), routes=sorted(routes))


class Explanation(BaseModel):
    supplier_id: str = Field(max_length=120)
    route: str = Field(default="", max_length=500)
    country: str = Field(default="", max_length=150)


def explain(settings: Settings, weights: list[int], body: Explanation) -> dict:
    import json
    from ..agents.model import make_agent
    from ..domain.exceptions import NotFoundError
    from .daily_comparison import SummaryOrder
    report = history(settings, weights, body.country, body.route)
    supplier = next((row for row in report["suppliers"] if row["supplier_id"] == body.supplier_id), None)
    if not supplier or supplier["score"] is None:
        raise NotFoundError("Insufficient supplier history for this scope.")
    labels = ("Mandatory fields present at intake", "Price compared with the lowest confirmed cost",
              "Reply speed over the first 48 hours", "Intake without conflicts or uncertainty",
              "Clarification efficiency")
    lines = []
    for label, metric, weight in zip(labels, supplier["metrics"].values(), weights, strict=True):
        if metric["samples"] >= 3 and weight:
            lines.append(f"{label} scored {metric['value']:g}/100 across {metric['samples']} quotations "
                         f"({weight} of {supplier['coverage']} measured weight points).")
    try:
        agent = make_agent(settings, SummaryOrder, "PERFORMANCE_FACTS. Order all observation IDs by impact on "
            "the supplier score, most important weaknesses first. Include every ID once.", "performance_explanation")
        order = agent.run_sync(json.dumps(dict(enumerate(lines)))).output.observation_ids
        if sorted(order) == list(range(len(lines))):
            return {"source":"AI summary", "lines":[lines[i] for i in order]}
    except Exception:
        pass
    return {"source":"Calculated explanation", "lines":lines}
