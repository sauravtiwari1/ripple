"""Exact quote arithmetic plus the cited requirements engine.

Money uses Decimal only. Policy verdicts come from app.services.requirements.engine,
where every requirement cites a published source or a recorded office answer."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.schemas import QuoteFacts
from app.services.policy import rule_store
from app.services.requirements.engine import RULES, evaluate_plan, food_route
from app.services.requirements.evaluator import active_rules

D = Decimal


def money(v):
    return format(v.quantize(D(".01"), rounding=ROUND_HALF_UP), ".2f")


# Quote lines that belong to a planned activity. A line for something not planned isn't required.
# Gift cards aren't here: university money can't buy them, so the plan's checkbox is enough.
# A quoted gift-card line still counts toward the total.
COSTED = {
    "food": "food_amount",
    "giveaway_apparel": "apparel_amount",
}


def budget(f: QuoteFacts):
    gratuity = (
        None
        if f.food_amount is None or f.gratuity_percent is None
        else (f.food_amount * f.gratuity_percent / D(100)).quantize(
            D(".01"), rounding=ROUND_HALF_UP
        )
    )
    planned = set(f.activities)
    route = food_route(f)
    if route == "donated":
        # Donated food costs nothing, so the total doesn't wait for a food price.
        planned.discard("food")
    lines = (f.food_amount, f.apparel_amount, f.gift_card_amount)
    # The total is unknown only while something it depends on is missing; 0 is a real answer.
    missing = [
        field
        for activity, field in COSTED.items()
        if activity in planned and getattr(f, field) is None
    ]
    if (
        ("food" in planned or f.food_amount is not None)
        and route != "homemade"
        and f.gratuity_percent is None
    ):
        missing.append("gratuity_percent")
    if (planned & set(COSTED) or any(v is not None for v in lines)) and f.sales_tax is None:
        missing.append("sales_tax")
    priced = sum((v for v in (*lines, f.sales_tax, gratuity) if v is not None), D(0))
    total = None if missing else priced
    avoidable = (f.sales_tax or D(0)) + (
        max(D(0), (gratuity or D(0)) - (f.food_amount or D(0)) * D(".20"))
    )
    return {
        "food": None if f.food_amount is None else money(f.food_amount),
        "gratuity": None if gratuity is None else money(gratuity),
        "total": None if total is None else money(total),
        # What's priced so far, shown while the total still waits for something.
        "so_far": money(priced),
        "missing": missing,
        "potential_avoidable_charge": money(avoidable),
        "restricted_purchase_amount": money(
            (f.gift_card_amount or D(0)) if f.funding_source != "org_account" else D(0)
        ),
        "cost_requiring_review": None if total is None else money(total),
        "confirmed_savings": "0.00",
    }


def evaluate(f: QuoteFacts, today: date, guidance=None, changed_fields=None):
    """A student's analysis: deterministic, offline, no model. The same facts, date and rule
    versions (recorded in telemetry) always give the same answer."""
    rules = rule_store.current_rules()
    plan = evaluate_plan(f, today, guidance, rules)
    return {
        "budget": budget(f),
        "requirements": plan["requirements"],
        "feasibility": plan["feasibility"],
        "telemetry": {
            "evaluation_ms": plan["evaluation_ms"],
            "rules_evaluated": plan["telemetry_rules"],
            "affected_rules": len(
                [
                    key
                    for key, (_, fields) in RULES.items()
                    if not changed_fields or set(fields) & set(changed_fields)
                ]
            ),
            "llm_calls": 0,
            "llm_tokens": 0,
            "engine": "deterministic_python",
            # Everything the answer depends on besides the facts: reproducible from these alone.
            "evaluated_on": today.isoformat(),
            "rule_versions": {r.id: r.version for r in active_rules(rules, today)},
        },
    }
