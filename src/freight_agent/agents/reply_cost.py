"""Select exact evidence from supplier replies, without generating amounts."""

from typing import Literal
from pydantic import BaseModel, Field
from ..config import Settings
from .workspace_chat import generate


class ReplyCost(BaseModel):
    scope: Literal["shipment", "alternatives", "estimate", "unit_only", "unknown"]
    total_line: int | None = Field(default=None, ge=0)
    exclusions: list[int] = Field(default_factory=list, max_length=6)
    variable: list[int] = Field(default_factory=list, max_length=6)


def interpret(settings: Settings, lines: list[str], currency: str) -> ReplyCost | None:
    return generate(
        settings,
        ReplyCost,
        """FREIGHT_REPLY_COST. Interpret a supplier's reply in any language.
    Return zero-based line numbers only. Identify a single explicit total for the whole
    shipment, not a per-unit amount, base, subtotal, example or fee. Never calculate.
    A supplier can state a current shipment total AND exclude duties or index fuel.
    In that case choose shipment and separately select lines about charges that can
    vary and exclusions. If the shipment total itself is hypothetical, ambiguous,
    superseded or conditional on a choice, omit total_line and indicate why.
    Select the line with the actual currency and figure. Ignore signatures and quoted messages.""",
        {"expected_currency": currency, "lines": dict(enumerate(lines))},
    )
