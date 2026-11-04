"""Exact quote arithmetic plus the cited requirements engine.

Money uses Decimal only. Policy verdicts come from app.services.requirements.engine,
where every requirement cites a published source or a recorded office answer."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.schemas import QuoteFacts
from app.services.requirements.engine import RULES, evaluate_plan

D = Decimal


def money(v):
    return format(v.quantize(D(".01"), rounding=ROUND_HALF_UP), ".2f")


def budget(f: QuoteFacts):
    gratuity = (
        None
        if f.food_amount is None or f.gratuity_percent is None
        else (f.food_amount * f.gratuity_percent / D(100)).quantize(
            D(".01"), rounding=ROUND_HALF_UP
        )
    )
    vals = [f.food_amount, f.apparel_amount, f.gift_card_amount, f.sales_tax, gratuity]
    total = None if any(v is None for v in vals) else sum(vals, D(0))
    avoidable = (f.sales_tax or D(0)) + (
        max(D(0), (gratuity or D(0)) - (f.food_amount or D(0)) * D(".20"))
    )
    return {
        "food": None if f.food_amount is None else money(f.food_amount),
        "gratuity": None if gratuity is None else money(gratuity),
        "total": None if total is None else money(total),
        "potential_avoidable_charge": money(avoidable),
        "restricted_purchase_amount": money(
            (f.gift_card_amount or D(0)) if f.funding_source != "org_account" else D(0)
        ),
        "cost_requiring_review": None if total is None else money(total),
        "confirmed_savings": "0.00",
    }


def evaluate(f: QuoteFacts, today: date, guidance=None, changed_fields=None):
    plan = evaluate_plan(f, today, guidance)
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
        },
    }
