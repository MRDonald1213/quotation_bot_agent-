"""Grounded conversational answers for supplier-directory questions."""
from __future__ import annotations

import logging
import re
from typing import Any

from ..agents.chat_agent import classify_question, phrase
from ..config import Settings
from ..domain.exceptions import ModelUnavailableError
from .comparison import compare_supplier_master_quotes
from .destination_proposals import list_proposals
from .supplier_intelligence import _exact_lane, list_suppliers, query

logger = logging.getLogger(__name__)


def _payment_terms(settings: Settings, result: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    suppliers = result["exact_matches"] or result["partial_matches"]
    if not suppliers and not _has_search_criteria(result):
        suppliers = list_suppliers(csv_path=settings.project_supplier_master_csv_path)["suppliers"]
    origin, destination = result.get("origin"), result.get("destination")
    rows = []
    for supplier in suppliers:
        if supplier.get("Supplier_Default_Payment_Terms"):
            rows.append({"supplier": supplier["Supplier_Name"], "reference": "Supplier profile",
                         "value": supplier["Supplier_Default_Payment_Terms"]})
        for quote in supplier["quotations"]:
            if origin and destination and not _exact_lane(quote, origin, destination):
                continue
            rows.append({"supplier": supplier["Supplier_Name"], "reference": quote.get("Quotation_Reference") or "Quotation",
                         "value": quote.get("Payment_Terms") or "Not stated"})
    if not rows:
        return "I couldn't find payment terms in the supplier records for this question. Import a reviewed quotation with payment terms to see them here.", []
    return "Here are the payment terms recorded in the supplier master. Any quotation with a blank payment field is marked Not stated.", rows[:12]


def _has_search_criteria(result: dict[str, Any]) -> bool:
    return any(result.get(key) for key in ("origin", "requested_mode", "requested_capability",
                                          "requested_equipment", "requested_payment"))


def _missing_details(settings: Settings, result: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    suppliers = {record["Supplier_Name"].casefold() for record in result["exact_matches"] + result["partial_matches"]}
    origin = (result.get("origin") or "").casefold()
    destination = (result.get("destination") or "").casefold()
    rows = []
    for proposal in list_proposals(settings, refresh_routes=False):
        if proposal["status"] in {"failed", "rejected", "superseded"}:
            continue
        values = proposal["values"]
        name = values.get("Supplier_Name") or "Supplier pending identification"
        if suppliers and name.casefold() not in suppliers:
            continue
        if origin and destination and not _exact_lane(values, origin, destination):
            continue
        labels = {field["name"]: field.get("label") or field["name"].replace("_", " ") for field in proposal["schema"]}
        details = [f"Missing: {labels.get(key, key)}" for key in proposal.get("missing", [])]
        details.extend(f"Needs confirmation: {labels.get(key, key)}" for key in proposal.get("uncertain", []))
        if details:
            rows.append({"supplier": name, "reference": values.get("Quotation_Reference") or proposal["source_name"],
                         "value": "; ".join(details), "proposal_id": proposal["id"]})
    report = compare_supplier_master_quotes(settings)
    for quote in report["quotes"]:
        if (suppliers and quote["Supplier_Name"].casefold() not in suppliers
                or origin and destination and not _exact_lane(quote, origin, destination)):
            continue
        if quote["total_cost_status"] == "unknown":
            rows.append({"supplier": quote["Supplier_Name"], "reference": quote["Quotation_Reference"] or "Quotation",
                         "value": "Total cost unconfirmed. Check the price evidence and documented fees."})
    if rows:
        return "These quotation records need missing information or further confirmation.", rows[:12]
    if report["quotes"] or list_suppliers(csv_path=settings.project_supplier_master_csv_path)["count"]:
        return "I found no open quotation gaps for this question in the records available here.", []
    return "There are no supplier quotations available to check. Review an incoming quotation to see missing fields and clarification drafts here.", []


def _compare_matching(settings: Settings, result: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    groups = compare_supplier_master_quotes(settings)["groups"]
    if _has_search_criteria(result):
        matched = {item["Supplier_ID"] for item in result["exact_matches"]}
        groups = [group for group in groups if all(quote["Supplier_ID"] in matched for quote in group["quotes"])]
    rows = []
    for group in groups[:5]:
        by_id = {quote["Quotation_ID"]: quote for quote in group["quotes"]}
        cheapest = by_id.get(group["lowest_price_quote_id"])
        confirmed = by_id.get(group["lowest_confirmed_total_quote_id"])
        parts = []
        preferred = by_id.get(group.get("recommended_quote_id"))
        if preferred:
            parts.append(f"Recommended for confirmed cost: {preferred['Supplier_Name']} ({preferred['Quotation_Reference']})")
        elif settings.company_scope:
            parts.append("No unique eligible recommendation")
        if cheapest:
            parts.append(f"Lowest quoted rate: {cheapest['Supplier_Name']}, {group['currency']} {cheapest['Quoted_Price']}")
        if confirmed:
            parts.append(f"Lowest confirmed total: {confirmed['Supplier_Name']}, {group['currency']} {confirmed['confirmed_total']}")
        if group["quotes_with_unknown_total"]:
            parts.append(f"Offers with an unconfirmed total: {group['quotes_with_unknown_total']}")
        rows.append({"supplier": group["route"], "reference": f"{group['transport_mode']} · {group['pricing_basis']}",
                     "value": ". ".join(parts) or "No confirmed price is available."})
    if not rows:
        return "I couldn't find a comparable group for this question. Import at least two reviewed quotations with compatible routes and pricing terms, or ask for a specific route.", []
    return "Here are the comparable quotation groups. The quoted rate and confirmed total are reported separately because some offers have unconfirmed costs.", rows


def answer_supplier_directory(settings: Settings, question: str) -> dict[str, Any]:
    """Phrase deterministic directory findings with the configured model when available.

    Supplier matches and counts remain computed by Python. If Ollama or the configured
    OpenAI-compatible endpoint is unavailable, return the plain findings instead of an empty
    response or a failed assistant request.
    """
    result = query(question, settings.project_supplier_master_csv_path)
    normalized = question.strip().casefold()
    details = []
    details_title = None
    if re.fullmatch(r"(?:hi|hello|hey|привет|здравствуйте|salam|good (?:morning|afternoon|evening))[.!\s]*", normalized):
        intent = "help"
    elif re.search(r"missing|unverified|incomplete|не хватает|отсутствует|недостающие|çatışmayan", normalized):
        intent = "missing"
    elif re.search(r"payment|оплат|ödəniş", normalized):
        intent = "payment"
    elif re.search(r"\b(compare|comparison|recommend|best|cheapest|choose|lowest|сравни|сравнить|выбрать|выгоднее|дешевле|müqayisə|sərfəli)\b", normalized):
        intent = "compare"
    elif re.search(r"\b(price|rate|cost|цена|стоимость|qiymət)\b", normalized):
        intent = "price"
    elif re.search(r"transit|how long|срок доставки", normalized):
        intent = "transit"
    elif re.search(r"valid until|expiry|expire|действует", normalized):
        intent = "validity"
    else:
        intent = classify_question(settings, question)
    if intent == "help":
        result["explanation"] = "Hello! I can check rates, transit times, validity, payment terms and missing fees. Try asking which offer has the lowest confirmed total."
    elif intent == "missing":
        result["explanation"], details = _missing_details(settings, result)
        details_title = "Information to confirm"
    elif intent == "payment":
        result["explanation"], details = _payment_terms(settings, result)
        details_title = "Recorded payment terms"
    elif intent == "compare":
        result["explanation"], details = _compare_matching(settings, result)
        details_title = "Comparable quotations"
    elif intent in {"price", "transit", "validity"}:
        details_title = {"price":"Quoted rates", "transit":"Transit times", "validity":"Valid until"}[intent]
        matches = {s["Supplier_ID"] for s in result["exact_matches"]}
        for q in compare_supplier_master_quotes(settings)["quotes"]:
            if (matches or _has_search_criteria(result)) and q["Supplier_ID"] not in matches:
                continue
            if result.get("origin") and result.get("destination") and not _exact_lane(q, result["origin"], result["destination"]):
                continue
            if intent == "price":
                total = q.get("confirmed_total")
                cost = f"{q['Currency']} {total}" if total is not None else "unconfirmed"
                value = f"Quoted {q['Currency']} {q['Quoted_Price']} {q['Pricing_Basis']}. Total {cost}"
            else:
                value = q.get("Delivery_Time" if intent == "transit" else "Quotation_Valid_Until") or "Not stated"
            details.append(dict(supplier=q["Supplier_Name"], reference=q["Quotation_Reference"], value=value))
        result["explanation"] = "No matching imported offer. Check the supplier name or specify the route."
    elif (not _has_search_criteria(result) and not (result["exact_matches"] or result["partial_matches"])
          and result["explanation"].startswith("I found ")):
        result["explanation"] = "Tell me the supplier name, freight route or service you want to check. You can also ask for payment terms, missing information or a quotation comparison."
    if details:
        # Keep verified monetary pairs and references intact even if a model swaps two names.
        lead = " ".join(f"{row['supplier']} ({row['reference']}) — {row['value']}." for row in details[:3])
        result["explanation"] = lead.rstrip(".") + "."
        if len(details) > 3:
            result["explanation"] += " More results are listed below."
    plain_answer = result["explanation"]
    answer = plain_answer
    wording = "plain"
    if details:
        return {**result, "answer": plain_answer, "plain_answer": plain_answer, "wording": "records",
                "details": details, "details_title": details_title}
    try:
        answer = phrase(settings, question=question, findings=plain_answer)
        wording = "model"
    except ModelUnavailableError as exc:
        logger.info("Supplier assistant kept its deterministic answer: %s", exc)
    return {**result, "answer": answer, "plain_answer": plain_answer, "wording": wording,
            "details": details, "details_title": details_title}


__all__ = ["answer_supplier_directory"]
