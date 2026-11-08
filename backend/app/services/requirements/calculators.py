"""Money and list formatting used by rule outcomes. Python only: rules name a calculator and pass
policy parameters (like a gratuity limit); the arithmetic never lives in rule data.

Every calculator reproduces the requirements engine's existing arithmetic exactly, including its
treatment of $0 as "no amount" (Python truthiness on Decimal).
"""

from collections.abc import Callable, Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

D = Decimal


def money(v) -> str:
    return format(D(v).quantize(D(".01"), rounding=ROUND_HALF_UP), ".2f")


def joined(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _optional_money(value: Decimal | None) -> str | None:
    return money(value) if value else None


def food_cost_with_gratuity(x: Mapping[str, Any], params: Mapping[str, Any]) -> str | None:
    """Food subtotal plus gratuity when the quote's food lines are payable food."""
    food = x["food_amount"] or D(0)
    gratuity = (
        (food * (x["gratuity_percent"] or D(0)) / D(100)).quantize(D(".01"), rounding=ROUND_HALF_UP)
        if x["quote_food"]
        else D(0)
    )
    return money(food + gratuity) if x["food_amount"] else None


def gratuity_excess(x: Mapping[str, Any], params: Mapping[str, Any]) -> str:
    """The part of the gratuity above the limit, on the food subtotal."""
    limit = D(str(params["limit"]))
    excess = (x["food_amount"] * (x["gratuity_percent"] - limit) / D(100)).quantize(
        D(".01"), rounding=ROUND_HALF_UP
    )
    return money(excess)


CALCULATORS: dict[str, Callable[[Mapping[str, Any], Mapping[str, Any]], str | None]] = {
    "food_cost_with_gratuity": food_cost_with_gratuity,
    "gratuity_excess": gratuity_excess,
    "sales_tax": lambda x, _p: _optional_money(x["sales_tax"]),
    "apparel_amount": lambda x, _p: _optional_money(x["apparel_amount"]),
    "gift_card_amount": lambda x, _p: _optional_money(x["gift_card_amount"]),
}
