"""Deterministic commercial pricing and an allowlisted customer preview."""
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Literal

from pydantic import BaseModel, Field

from ..domain.exceptions import ValidationFailureError

class PricingInput(BaseModel):
    method: Literal["fixed_profit", "markup", "gross_margin"]
    value: Decimal = Field(ge=0, max_digits=12, decimal_places=4)
    fees: Decimal = Field(default=Decimal("0"), ge=0, max_digits=12, decimal_places=2)


class PricingResult(BaseModel):
    cost: Decimal
    selling_price: Decimal
    gross_profit: Decimal


class CustomerOfferPreview(BaseModel):
    reference: str
    route: str
    service: str
    price: Decimal
    currency: str
    pricing_basis: str
    valid_until: date
    terms: str


def calculate_price(confirmed_cost: Decimal, pricing: PricingInput) -> PricingResult:
    if not confirmed_cost.is_finite() or confirmed_cost <= 0:
        raise ValidationFailureError("A positive confirmed procurement cost is required.")
    if pricing.method == "gross_margin" and pricing.value >= 100:
        raise ValidationFailureError("Gross margin must be below 100%.")
    with localcontext() as ctx:
        ctx.prec = 40
        effective_cost = confirmed_cost + pricing.fees
        percentage = pricing.value / 100
        match pricing.method:
            case "fixed_profit":
                raw = effective_cost + pricing.value
            case "markup":
                raw = effective_cost * (1 + percentage)
            case "gross_margin":
                raw = effective_cost / (1 - percentage)
        price = raw.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        return PricingResult(cost=effective_cost, selling_price=price,
                             gross_profit=price - effective_cost)
