import pytest

from freight_agent.services.comparison_rounds import total_evidence

REPLY = """Hello,
- **Currency:** EUR (€)
- **Final All-In Total:** EUR 7,155.00
- Base Quoted Rate: EUR 6,240.00 (EUR 3,120.00 per ULD LD3 container unit × 2)
- Fuel Surcharge: EUR 450.00 (EUR 225.00 per ULD LD3 × 2)
- Customs Clearance & Export Handling: EUR 390.00 (EUR 195.00 per unit × 2)
- Terminal Security Fee: EUR 75.00
- **Exclusions:** Destination duties are excluded, and quoted rates apply only to standard ULD loading.
- **Charges That Can Change:** The Fuel Surcharge (EUR 225.00 per ULD LD3)
   is subject to a weekly index and may vary accordingly."""


def test_variable_fuel_does_not_hide_total():
    assert total_evidence(REPLY, "EUR") == "Final All-In Total: EUR 7,155.00"


@pytest.mark.parametrize(
    "text",
    [
        "Estimated total: EUR 123.00",
        "Total: USD 2450",
        "Total: EUR 300 per unit",
        "Total: EUR 42 or EUR 54",
        "Total: EUR 42\nTotal: EUR 54",
        "Thanks\n> Total: EUR 220",
        "Example:\nTotal: EUR 123",
    ],
)
def test_no_single_total(text):
    assert total_evidence(text, "EUR") is None


@pytest.mark.parametrize(
    "text",
    [
        "За всю перевозку просим EUR 7 155,00.",
        "Bütün yük üzrə ödəniş 7.155,00 EUR təşkil edir.",
        "For the whole consignment we charge €7,155.00.",
    ],
)
def test_model_selects_evidence(settings, fake_llm, text):
    from freight_agent.services.reply_cost import analyze

    fake_llm.responses["FREIGHT_REPLY_COST"] = {
        "scope": "shipment",
        "total_line": 0,
        "variable": [1],
    }
    result = analyze(text + "\nFuel resets every Friday.", "EUR", settings)
    assert result["shipment_total"] == "7155.00"
    assert result["variable_charges"] == ["Fuel resets every Friday."]


@pytest.mark.parametrize(
    "line,index",
    [
        ("EUR 120 per unit", 0),
        ("USD 120", 0),
        ("EUR 120", 3),
        ("Fuel surcharge: EUR 450", 0),
        ("EUR 120", -1),
    ],
)
def test_model_cannot_invent_shipment_total(settings, fake_llm, line, index):
    from freight_agent.services.reply_cost import analyze

    fake_llm.responses["FREIGHT_REPLY_COST"] = {
        "scope": "shipment",
        "total_line": index,
    }
    assert analyze(line, "EUR", settings) is None


def test_total_and_exclusion_in_one_sentence(settings, fake_llm):
    from freight_agent.services.reply_cost import analyze

    fake_llm.responses["FREIGHT_REPLY_COST"] = {
        "scope": "shipment",
        "total_line": 0,
        "exclusions": [0],
    }
    text = "Final total: EUR 7155.00 for this shipment, duties excluded."
    result = analyze(text, "EUR", settings)
    assert result["shipment_total"] == "7155.00"
    assert result["exclusions"] == [text]
