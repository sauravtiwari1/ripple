from datetime import date
from decimal import Decimal

import pytest

from app.schemas import QuoteFacts
from app.services.policy.engine import budget, evaluate
from app.services.requirements.engine import CITATIONS, RULES, evaluate_plan

TODAY = date(2026, 11, 3)


def facts(**kwargs):
    return QuoteFacts(
        **{
            "vendor": {"name": "Pine & Plate Demo Catering"},
            "food_amount": "260.00",
            "apparel_amount": "340.00",
            "gift_card_amount": "50.00",
            "sales_tax": "18.20",
            "gratuity_percent": "22",
            "location": "on_campus",
            "event_date": "2026-11-15",
            "venue": "outdoor_space",
            "scale": "large",
            "outside_guests": True,
            "activities": ["food", "giveaway_apparel", "gift_cards", "inflatable"],
            "funding_source": "university",
            "contract_terms": True,
            **kwargs,
        }
    )


def requirement(f, key, guidance=None):
    return next(r for r in evaluate_plan(f, TODAY, guidance)["requirements"] if r["id"] == key)


def has(f, key, guidance=None):
    return any(r["id"] == key for r in evaluate_plan(f, TODAY, guidance)["requirements"])


def answer(**kwargs):
    return {
        "id": 9,
        "topic": "inflatable",
        "level": 2,
        "office": "Event Services",
        "verified_by": "rha-advisor",
        "lead_days": 14,
        "scope": {"venue": "outdoor_space"},
        "valid_until": "2027-07-01",
        **kwargs,
    }


def test_decimal_arithmetic():
    b = budget(facts())
    assert b["gratuity"] == "57.20"
    assert b["total"] == "725.40"
    assert Decimal("260") + Decimal("340") + Decimal("50") + Decimal("18.20") + Decimal(
        "57.20"
    ) == Decimal("725.40")


def test_twelve_days_is_not_enough_for_a_larger_event():
    result = evaluate_plan(facts(), TODAY)["feasibility"]
    assert result["status"] == "NOT_FEASIBLE_AS_PLANNED"
    assert result["days_until"] == 12
    assert result["required_lead_days"] == 28
    assert result["earliest_feasible_date"] == "2026-12-01"
    assert "register" in result["late"]


def test_smaller_event_needs_two_weeks_and_moving_the_date_fixes_it():
    small = evaluate_plan(facts(scale="small"), TODAY)["feasibility"]
    assert small["required_lead_days"] == 14
    assert small["status"] == "NOT_FEASIBLE_AS_PLANNED"
    later = evaluate_plan(facts(event_date="2026-12-08"), TODAY)["feasibility"]
    assert later["status"] != "NOT_FEASIBLE_AS_PLANNED"
    assert later["submit_by"] == "2026-11-10"


def test_money_split_follows_requirements():
    money = evaluate_plan(facts(), TODAY)["feasibility"]["money"]
    assert money == {
        "not_with_funds": "390.00",
        "needs_approval": "317.20",
        "avoidable": "18.20",
    }
    total = sum(Decimal(v) for v in money.values())
    assert total == Decimal(budget(facts())["total"])


def test_outside_caterer_needs_eagle_dining_release():
    food = requirement(facts(), "food")
    assert food["verdict"] == "ACTION"
    assert "first right of refusal" in food["action"]
    assert "food-form-aramark" in food["source_ids"]
    eagle = requirement(facts(vendor={"name": "Eagle Dining Catering"}), "food")
    assert "first right of refusal" not in eagle["action"]


def test_giveaway_shirts_and_gift_cards_are_not_with_university_funds():
    assert requirement(facts(), "apparel")["verdict"] == "NOT_WITH_FUNDS"
    assert requirement(facts(), "gift")["verdict"] == "NOT_WITH_FUNDS"
    staff = requirement(facts(activities=["food"]), "apparel")
    assert staff["verdict"] == "ACTION"
    own = facts(funding_source="org_account")
    assert requirement(own, "apparel")["verdict"] == "ASK"
    assert requirement(own, "gift")["verdict"] == "ASK"


def test_unknown_funding_is_a_question_and_applies_university_rules():
    f = facts(funding_source="unknown")
    assert requirement(f, "funding")["verdict"] == "ASK"
    assert requirement(f, "gift")["verdict"] == "NOT_WITH_FUNDS"
    assert not has(facts(), "funding")


def test_contract_review_counts_business_days_and_waits_for_inflatable():
    contract = requirement(facts(), "contract")
    assert contract["due_date"] == "2026-11-09"  # 5 business days before Sun Nov 15
    assert contract["depends_on"] == ["inflatable"]
    assert not has(facts(contract_terms=False, activities=["food"]), "contract")


@pytest.mark.parametrize(
    "entry",
    [
        answer(verified_by=None),
        answer(level=4),
        answer(level=3),
        answer(scope={"venue": "residence_hall"}),
        answer(valid_until="2026-11-01"),
    ],
)
def test_only_a_verified_in_scope_current_office_answer_settles_a_question(entry):
    r = requirement(facts(), "inflatable", [entry])
    assert r["verdict"] == "ASK"
    assert r["guidance"]


def test_verified_office_answer_settles_question_and_supplies_lead_time():
    r = requirement(facts(event_date="2026-12-08"), "inflatable", [answer()])
    assert r["verdict"] == "ANSWERED"
    assert r["evidence_level"] == 2
    assert r["lead_basis"] == "office_answer"
    assert r["due_date"] == "2026-11-24"


def test_every_settled_requirement_cites_a_known_source():
    everything = [
        "food",
        "giveaway_apparel",
        "gift_cards",
        "inflatable",
        "tent_or_stage",
        "performer",
        "printing",
    ]
    for r in evaluate_plan(facts(activities=everything), TODAY)["requirements"]:
        assert r["source_ids"], r["id"]
        assert all(s in CITATIONS for s in r["source_ids"]), r["id"]
    assert all(url is None or url.startswith("https://") for _, _, url, _ in CITATIONS.values())


def test_telemetry():
    result = evaluate(facts(), TODAY, changed_fields=["food_amount"])
    assert result["telemetry"]["evaluation_ms"] > 0
    assert result["telemetry"]["llm_calls"] == 0
    assert result["telemetry"]["llm_tokens"] == 0
    assert result["telemetry"]["rules_evaluated"] == len(RULES)
    assert result["telemetry"]["affected_rules"] == 2
