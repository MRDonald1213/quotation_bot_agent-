"""Self-contained synthetic purchasing scenario with no live dependencies."""
from __future__ import annotations

import threading
import time
from datetime import date, timedelta
from secrets import token_urlsafe

from ..domain.exceptions import ValidationFailureError

DRAFT = "Thank you for quotation B-2200. Please confirm the destination handling charge per 40HC container and its currency."
STAGES = ("review", "approved", "simulated_sent", "reply_received", "accepted")
SUPPLIERS = (("A", "Caspian Demo Logistics", 2500, 18),
             ("B", "Silk Road Demo Cargo", 2200, 17),
             ("C", "Absheron Demo Freight", 2450, 19))


def demo_history() -> list[dict]:
    from decimal import Decimal
    from .performance import DEFAULT, scores
    prices = ((2520, 2500, 2480), (2850, 2790, 2890), (2460, 2440, 2570))
    history = []
    for index, (code, supplier, _, _) in enumerate(SUPPLIERS):
        rows = []
        for period, amount in enumerate(prices[index]):
            hours = (4, 32, 8)[index] + period
            missing = index == 1 or (index == 2 and period == 0)
            rows.append(dict(reference=f"DEMO-{period+1}-{code}", amount=amount, hours=hours,
                price=100 * Decimal(min(row[period] for row in prices)) / amount,
                speed=100-int(hours*100/48), efficiency=50 if missing else 100,
                completeness=100*13/14 if missing else 100, consistency=100))
        history.append(dict(supplier=supplier, rows=rows, **scores(rows, DEFAULT)))
    return history


def snapshot(stage: str = "review", selected: str | None = None) -> dict:
    replied = stage in {"reply_received", "accepted"}
    rows = []
    for identifier, name, rate, days in SUPPLIERS:
        fee = 650 if identifier == "B" and replied else None if identifier == "B" else 0
        rows.append({"id": identifier, "supplier": name, "rate": rate,
                     "fee": fee, "total": rate+fee if fee is not None else None, "days": days})
    recommended = min((row for row in rows if row["total"] is not None), key=lambda row: row["total"])
    alternative = next(row for row in rows if row["id"] == "B")
    return {"history": demo_history(), "stage": stage, "selected": selected, "rows": rows, "recommended": recommended["id"],
            "metrics": {"offers": len(rows), "confirmed_totals": sum(row["total"] is not None for row in rows),
                        "needs_clarification": sum(row["total"] is None for row in rows)},
            "difference": alternative["total"]-recommended["total"] if replied else None,
            "draft": DRAFT, "reply": "Destination handling is USD 650 per 40HC container." if replied else None,
            "route": "Guangzhou → Baku", "reference": "DEMO-RFQ-001",
            "basis": "per 40HC container", "currency": "USD"}


class GuidedDemo:
    def __init__(self):
        self.sessions: dict[str, tuple[float, str, str | None]] = {}
        self.lock = threading.Lock()

    def read(self, token: str | None) -> dict:
        with self.lock:
            current = self.sessions.get(token or "")
            if not current or current[0] <= time.monotonic():
                return snapshot()
            return snapshot(current[1], current[2])

    def advance(self, token: str | None, action: str, offer: str | None) -> tuple[str, dict]:
        with self.lock:
            now = time.monotonic()
            self.sessions = {key: value for key, value in self.sessions.items() if value[0] > now}
            stage, selected = self.sessions.get(token or "", (0, "review", None))[1:]
            if action == "reset":
                self.sessions.pop(token or "", None)
                return token_urlsafe(24), snapshot()
            transitions = {"approve": ("review", "approved"),
                           "send": ("approved", "simulated_sent"),
                           "reply": ("simulated_sent", "reply_received"),
                           "accept": ("reply_received", "accepted")}
            if action not in transitions or transitions[action][0] != stage:
                raise ValidationFailureError("This step is unavailable. Refresh the demo and try again.")
            if action == "accept":
                if offer not in {supplier[0] for supplier in SUPPLIERS}:
                    raise ValidationFailureError("Choose one offer.")
                selected = offer
            if token not in self.sessions and len(self.sessions) >= 1000:
                raise ValidationFailureError("The demo is busy. Try again shortly.")
            token = token if token in self.sessions else token_urlsafe(24)
            stage = transitions[action][1]
            self.sessions[token] = (now + 3600, stage, selected)
            return token, snapshot(stage, selected)


def excel(data: dict) -> bytes:
    from .comparison_export import export_comparison

    today = date.today()
    quotes = [{
        "Supplier_Name": row["supplier"], "Quotation_ID": row["id"],
        "Quotation_Reference": f"DEMO-{row['id']}", "Origin_City": "Guangzhou", "Destination_City": "Baku",
        "Transport_Mode": "Ocean", "Currency": "USD", "Pricing_Basis": data["basis"],
        "Quoted_Price": row["rate"], "Additional_Charges": f"USD {row['fee']}",
        "confirmed_total": row["total"], "Delivery_Time": f"{row['days']} days",
        "Quotation_Received_Date": today.isoformat(), "Quotation_Valid_Until": (today+timedelta(days=14)).isoformat(),
        "Record_Data_Status": "Synthetic demo quotation", "total_cost_status": "confirmed",
        "Selected_in_demo": "Yes" if row["id"] == data["selected"] else "No",
    } for row in data["rows"]]
    return export_comparison({"quotes": quotes, "groups": [{"route": data["route"],
        "lowest_confirmed_total_quote_id": data["recommended"], "fastest_quote_id": "B",
        "quotes_with_unknown_total": 0}]}, today)
