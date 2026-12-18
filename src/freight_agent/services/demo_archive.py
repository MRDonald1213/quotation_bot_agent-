"""Fictional, read-only examples. No mailbox, registry, or model dependencies."""
from datetime import date, timedelta

LANES = (
    ("Guangzhou", "Baku", "Ocean", "40HC", "USD"),
    ("Shenzhen", "Baku", "Rail", "40HC", "USD"),
    ("Shanghai", "Alat", "Ocean", "20GP", "EUR"),
    ("Istanbul", "Baku", "Road", "FTL", "EUR"),
    ("Mersin", "Baku", "Road", "FTL", "USD"),
    ("Dubai", "Baku", "Air", "kg", "USD"),
    ("Tbilisi", "Baku", "Road", "FTL", "AZN"),
)
NAMES = ("Caspian", "Silk Road", "Absheron", "Aras", "Bosporus", "Anatolia", "Falcon", "Harbor",
         "Pearl", "Marlin", "Jet", "Bridge", "Bosphorus East", "Beacon", "Meridian", "Atlas",
         "Voyage", "Kura", "Volga", "Amber")
QUESTIONS = (
    ("Please confirm handling per unit.", "Handling per unit"),
    ("Zəhmət olmasa, vahid üzrə emal haqqını təsdiqləyin.", "Emal haqqı"),
    ("Подтвердите сбор за обработку единицы.", "Сбор за обработку"),
)


def archive() -> dict:
    rows = []
    for index in range(30):
        origin, destination, mode, basis, currency = LANES[index % len(LANES)]
        received = date(2026, 10, 1) + timedelta(days=index)
        offers = []
        for position in range(4):
            pending = index >= 20 and position == 0
            asks = position == 0 or position == 1 and index < 15
            question, answer = QUESTIONS[(index + position) % len(QUESTIONS)]
            issue = None
            if position == 3:
                issue = ("expired", "duplicate", "unknown_supplier", "currency")[index % 4]
            if index >= 20 and position in {1, 2}:
                issue = "conflict" if position == 1 else "expired"
            unit = "EUR" if issue == "currency" and currency == "USD" else "USD" if issue == "currency" else currency
            rate = 5 + position if mode == "Air" else 1350 + index * 17 + position * 70
            fee = None if pending else (2 if mode == "Air" else 190) if asks else 0
            total = None if issue or fee is None else rate + fee
            name = NAMES[(index * 3 + position) % len(NAMES)] + " Demo Freight"
            offers.append(dict(supplier=name, rate=rate, currency=unit, fee=fee, total=total, issue=issue,
                question=question if asks else None, reply=f"{answer} · {unit} {fee}" if asks and not pending else None,
                previous=rate + 1 if position == 2 and index % 2 == 0 else None))
        eligible = [o for o in offers if o["total"] is not None]
        rows.append(dict(reference=f"DEMO-H{index+1:03}", route=f"{origin} → {destination}", mode=mode,
            basis=basis, currency=currency, received=received, offers=offers,
            recommended=min(eligible, key=lambda o: o["total"])["supplier"] if len(eligible) >= 2 else None))
    return {"requests": rows}
