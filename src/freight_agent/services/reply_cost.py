"""Ground model-selected shipment totals in the supplier's own words."""

import re
from decimal import Decimal
from ..agents.reply_cost import interpret
from ..config import Settings
from .replies import _new_reply_text

LABEL = re.compile(
    r"(?i)^(?:(?:final|confirmed|all[- ]in|shipment|grand|freight|overall) +)*total(?: payable| for (?:the )?(?:entire )?shipment)?|^итого(?: к оплате)?|^итоговая стоимость|^yekun məbləğ"
)
UNCERTAIN = re.compile(
    r"(?i)\b(?:examples?|estimated?|alternatives?|approximately|if|or|subtotal|surcharge|fee|base rate|base quoted rate|excluding|per|пример\w*|или|ориентировочно|за единицу|təxminən|və ya)\b|e\.g\.|[/\[]"
)
VARIABLE = re.compile(
    r"(?i)subject to|may (?:vary|change)|weekly index|variable|can change|индекс|меняться|dəyişə|indeks"
)
EXCLUDED = re.compile(r"(?i)exclu|not included|не включ|исключ|daxil deyil|istisna")
NUMBER = r"(?:\d{1,3}(?:[ ,]\d{3})+(?:\.\d{1,2})?|\d{1,3}(?:[ .]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)"


def source_lines(body: str) -> list[str]:
    lines = []
    for raw in _new_reply_text(body).replace("*", "").splitlines():
        value = re.sub(r"^[•–—-]\s+", "", " ".join(raw.split()))
        if not value:
            continue
        if (
            lines
            and raw[:1].isspace()
            and value == " ".join(raw.split())
            and ":" not in value
            and not LABEL.match(lines[-1])
            and not LABEL.match(value)
        ):
            lines[-1] += " " + value
        else:
            lines.append(value)
    return lines


def amount_in(line: str, currency: str, explicit: bool) -> Decimal | None:
    code = re.escape(currency)
    if currency == "EUR":
        code = "(?:EUR|€)"
    pattern = rf"(?:{code}\s*({NUMBER})|({NUMBER})\s*{code})"
    if UNCERTAIN.search(line):
        return None
    if explicit:
        value = re.sub(
            r"^(?::|is|=)\s*", "", LABEL.sub("", line, count=1).strip(), flags=re.I
        )
        match = re.fullmatch(pattern + r"\.?", value, re.I)
    else:
        match = re.search(r"(?<![\w.,-])" + pattern + r"(?!\w|[.,]\d)", line, re.I)
        if match and re.search(r"\d", line[: match.start()] + line[match.end() :]):
            return None
    if not match:
        return None
    raw = (match[1] or match[2]).replace(" ", "")
    if re.search(r",\d{1,2}$", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        raw = raw.replace(".", "")
    else:
        raw = raw.replace(",", "")
    return Decimal(raw) or None


def analyze(body: str, currency: str, settings: Settings | None = None) -> dict | None:
    lines = source_lines(body)
    currency = currency.strip().upper()
    if not lines or not re.fullmatch("[A-Z]{3}", currency):
        return None
    explicit = [i for i, line in enumerate(lines) if LABEL.match(line)]
    if len(explicit) > 1 or any(
        re.match(
            r"(?i)^(?:examples?|alternatives?|estimate|пример|вариант|nümunə|or|или|və ya)\b",
            line,
        )
        for line in lines
    ):
        return None
    reading = (
        interpret(settings, lines, currency)
        if settings and len(lines) <= 100 and sum(map(len, lines)) <= 10000
        else None
    )
    if reading and reading.scope in ("alternatives", "estimate", "unit_only"):
        return None
    index = (
        explicit[0]
        if explicit
        else (reading.total_line if reading and reading.scope == "shipment" else None)
    )
    if index is None or index >= len(lines):
        return None
    line = lines[index]
    amount = amount_in(line, currency, bool(explicit))
    if (
        amount is None
        and explicit
        and reading
        and reading.scope == "shipment"
        and reading.total_line == index
    ):
        # Prose after the amount can describe scope or exceptions.
        amount = amount_in(line, currency, False)
    if amount is None:
        return None

    def evidence(pattern: re.Pattern, indices: list[int]) -> list[str]:
        return [s for i, s in enumerate(lines) if pattern.search(s) or i in indices][:6]

    return {
        "total_evidence": line,
        "shipment_total": format(amount, ".2f"),
        "currency": currency,
        "variable_charges": evidence(VARIABLE, reading.variable if reading else []),
        "exclusions": evidence(EXCLUDED, reading.exclusions if reading else []),
    }
