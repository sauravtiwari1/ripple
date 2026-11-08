from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.schemas import QuoteFacts
from app.services.requirements import facts
from app.services.requirements import rule_format as rf
from app.services.requirements.calculators import CALCULATORS
from app.services.requirements.engine import apply_deadlines, apply_office_answers, evaluate_plan
from app.services.requirements.evaluator import (
    RuleRenderError,
    _equals,
    active_rules,
    evaluate_condition,
    evaluate_rules,
    render_text,
)
from app.tests.policy_plans import generate

RULES_DIR = Path(__file__).resolve().parents[1] / "policy_data" / "usm" / "rules"
TODAY = date(2026, 11, 9)


def cond(raw):
    return rf.Rule.model_validate(
        {**_rule_data(), "applies_when": raw}, context=rf._default_context()
    ).applies_when


def x_of(**plan):
    return facts.derive(QuoteFacts(**plan))


def _rule_data(**overrides) -> dict:
    """A minimal valid rule; tests override the parts they exercise."""
    then = {
        "verdict": "ACTION",
        "summary": "Summary.",
        "action": "Action.",
        "office": "Office",
        "sources": ["pcard-gift-cards"],
        "short": "Short",
    }
    data = {
        "schema_version": 1,
        "id": "gift",
        "title": "Gift cards",
        "version": 1,
        "status": "active",
        "effective_from": "2026-01-01",
        "order": 100,
        "primary_source": "pcard-gift-cards",
        "applies_when": "always",
        "cases": [{"label": "only", "when": "always", "then": then}],
    }
    data.update(overrides)
    return data


def rule(**overrides) -> rf.Rule:
    return rf.parse_rule(_rule_data(**overrides))


def case(label, when, **then):
    base = {
        "verdict": "ACTION",
        "summary": label,
        "action": "Action.",
        "office": "Office",
        "sources": ["pcard-gift-cards"],
        "short": "Short",
    }
    return {"label": label, "when": when, "then": {**base, **then}}


# Equivalence with the legacy engine for every rule already written as data


def test_evaluate_plan_is_the_rule_pipeline_with_shared_outputs():
    # Field-by-field equivalence with the original Python rules is pinned by
    # test_policy_equivalence.py; here: the engine entry point is exactly this pipeline.
    rules = rf.load_rule_files(RULES_DIR)
    for i, (f, today, guidance) in enumerate(generate()):
        if i == 1000:
            break
        out, flags = evaluate_rules(active_rules(rules, today), facts.derive(f), {})
        apply_office_answers(out, f, guidance)
        apply_deadlines(out, f, today)
        assert evaluate_plan(f, today, guidance)["requirements"] == out
        assert set(flags) <= set(rf.FLAGS)


# Three-valued logic


UNKNOWN = {"fact": "food_amount", ">": 200}  # unknown when food_amount is None
TRUE = {"fact": "on_campus", "is": True}
FALSE = {"fact": "on_campus", "is": False}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (UNKNOWN, None),
        ({"not": UNKNOWN}, None),
        ({"all": [TRUE, UNKNOWN]}, None),
        ({"all": [FALSE, UNKNOWN]}, False),
        ({"all": [TRUE, TRUE]}, True),
        ({"any": [FALSE, UNKNOWN]}, None),
        ({"any": [TRUE, UNKNOWN]}, True),
        ({"any": [FALSE, FALSE]}, False),
        ({"fact": "food_amount", "is": None}, True),
        ({"fact": "members_only", "is": True}, False),  # `is` is never unknown
        ({"fact": "venue", "in": ["outdoor_space", None]}, True),
        ({"has_activity": "food"}, False),
        ({"flag": "police_paid"}, False),
    ],
)
def test_conditions_on_an_empty_plan(raw, expected):
    assert evaluate_condition(cond(raw), x_of(), {}) is expected


def test_comparisons_use_exact_decimals():
    x = x_of(food_amount="200.00")
    assert evaluate_condition(cond({"fact": "food_amount", "<=": 200}), x, {}) is True
    assert evaluate_condition(cond({"fact": "food_amount", ">": "199.99"}), x, {}) is True
    assert evaluate_condition(cond({"fact": "food_amount", ">": 200}), x, {}) is False
    assert evaluate_condition(cond({"fact": "food_amount", "<": "200.01"}), x, {}) is True


def test_booleans_never_equal_numbers():
    # In Python True == 1; rule equality must not inherit that.
    assert _equals(True, 1) is False and _equals(1, True) is False
    assert _equals(None, None) is True and _equals(None, False) is False
    x = x_of(attendee_count=1)
    assert evaluate_condition(cond({"fact": "attendee_count", "is": 1}), x, {}) is True


def test_flags_and_activities():
    x = x_of(food_amount="10.00")
    assert evaluate_condition(cond({"has_activity": "food"}), x, {}) is True
    assert evaluate_condition(cond({"flag": "police_paid"}), x, {"police_paid": True}) is True


# Rule and case selection


def test_unknown_applicability_skips_the_rule():
    out, _ = evaluate_rules([rule(applies_when=UNKNOWN)], x_of(), {})
    assert out == []


def test_first_true_case_wins_and_unknown_cases_fall_through():
    r = rule(
        cases=[
            case("unknown", UNKNOWN),
            case("false", FALSE),
            case("first true", TRUE),
            case("second true", "always"),
        ]
    )
    out, _ = evaluate_rules([r], x_of(), {})
    assert [o["summary"] for o in out] == ["first true"]


def test_no_matching_case_emits_nothing():
    out, _ = evaluate_rules([rule(cases=[case("never", FALSE)])], x_of(), {})
    assert out == []


def test_flags_flow_forward_in_order_only():
    setter = rule(id="police", order=190, cases=[case("paid", "always", sets=["police_paid"])])
    reader = rule(id="advertising", order=230, applies_when={"flag": "police_paid"})
    early_reader = rule(id="sound", order=160, applies_when={"flag": "police_paid"})
    out, flags = evaluate_rules([reader, early_reader, setter], x_of(), {})
    assert [o["id"] for o in out] == ["police", "advertising"]
    assert flags == {"police_paid": True}
    out, flags = evaluate_rules([early_reader], x_of(), {"police_paid": True})
    assert [o["id"] for o in out] == ["sound"] and flags == {}


def test_output_shape_matches_the_legacy_add_defaults():
    (r,), _ = evaluate_rules([rule()], x_of(), {})
    assert r == {
        "id": "gift",
        "title": "Gift cards",
        "verdict": "ACTION",
        "summary": "Summary.",
        "action": "Action.",
        "office": "Office",
        "source_ids": ["pcard-gift-cards"],
        "evidence_level": 1,
        "lead_days": None,
        "lead_basis": "unknown",
        "lead_note": None,
        "due_date": None,
        "late": False,
        "amount": None,
        "money_bucket": None,
        "alternative": None,
        "note": None,
        "task_type": None,
        "depends_on": [],
        "guidance": [],
        "short": "Short",
    }
    (ask,), _ = evaluate_rules([rule(cases=[case("q", "always", verdict="ASK")])], x_of(), {})
    assert ask["evidence_level"] is None
    pinned = rule(cases=[case("q", "always", verdict="ASK", evidence_level=1)])
    assert evaluate_rules([pinned], x_of(), {})[0][0]["evidence_level"] == 1


def test_evaluation_is_deterministic():
    rules = rf.load_rule_files(RULES_DIR, external_flags={"university_food_ok"})
    plan = QuoteFacts(funding_source="org_account", activities=["gift_cards", "raffle"])
    first = evaluate_rules(rules, facts.derive(plan), {"university_food_ok": False})
    assert all(
        evaluate_rules(rules, facts.derive(plan), {"university_food_ok": False}) == first
        for _ in range(5)
    )


# Active versions


def test_only_active_versions_in_effect_run():
    draft = rule(version=4, status="draft")
    future = rule(version=3, effective_from="2027-01-01")
    retired = rule(version=2, status="retired")
    current = rule(version=1, effective_from="2026-01-01")
    newer = rule(version=5, effective_from="2026-06-01", order=5)
    assert active_rules([draft, future, retired, current], TODAY) == [current]
    assert active_rules([current, newer], TODAY) == [newer]
    assert active_rules([future], date(2027, 1, 1)) == [future]


# Text and amounts


def test_segments_and_placeholders_render():
    text = (
        rf.parse_rule(
            _rule_data(
                cases=[
                    case(
                        "t",
                        "always",
                        summary=[
                            {"text": "Ask {vendor} about {agreements}."},
                            {
                                "text": " Members only.",
                                "when": {"fact": "members_only", "is": True},
                            },
                            {"text": " Tax ${sales_tax}.", "when": {"fact": "sales_tax", ">": 0}},
                        ],
                    )
                ]
            )
        )
        .cases[0]
        .then.summary
    )
    x = x_of(
        vendor={"name": "Bounce Co"},
        contract_terms=True,
        activities=["inflatable"],
        sales_tax="18.2",
    )
    assert render_text(text, x, {}, required=True, where="t") == (
        "Ask Bounce Co about Bounce Co's booking terms and the inflatable rental agreement."
        " Tax $18.20."
    )


def test_percent_renders_in_plain_notation():
    text = "Gratuity {gratuity_percent}%"
    assert render_text(text, x_of(gratuity_percent="22.5"), {}, required=True, where="t") == (
        "Gratuity 22.5%"
    )
    # Decimal.normalize() alone prints 30 as "3E+1"; the original engine showed exactly that.
    for value, shown in [("30", "30"), ("40.00", "40"), ("22.50", "22.5"), ("100", "100")]:
        rendered = render_text(text, x_of(gratuity_percent=value), {}, required=True, where="t")
        assert rendered == f"Gratuity {shown}%"


def test_missing_values_raise_instead_of_rendering_garbage():
    with pytest.raises(RuleRenderError):
        render_text("{reasons}", x_of(), {}, required=True, where="t")
    with pytest.raises(RuleRenderError):
        render_text("{sales_tax}", x_of(), {}, required=True, where="t")
    segments = (
        rf.parse_rule(
            _rule_data(
                cases=[case("t", "always", summary=[{"text": "x", "when": FALSE}])],
            )
        )
        .cases[0]
        .then.summary
    )
    with pytest.raises(RuleRenderError):
        render_text(segments, x_of(), {}, required=True, where="t")
    assert render_text(segments, x_of(), {}, required=False, where="t") is None


@pytest.mark.parametrize(
    ("plan", "name", "params", "expected"),
    [
        ({"gift_card_amount": "0"}, "gift_card_amount", {}, None),
        ({"gift_card_amount": "50"}, "gift_card_amount", {}, "50.00"),
        ({"apparel_amount": "340"}, "apparel_amount", {}, "340.00"),
        ({"sales_tax": "18.2"}, "sales_tax", {}, "18.20"),
        ({}, "sales_tax", {}, None),
        # 260 + 22% gratuity on a payable caterer quote
        (
            {"food_amount": "260", "gratuity_percent": "22", "activities": ["food"],
             "food_source": "caterer"},
            "food_cost_with_gratuity", {}, "317.20",
        ),
        # Stated Eagle Dining with no Eagle quote: the gratuity isn't the quote's
        (
            {"food_amount": "260", "gratuity_percent": "22", "activities": ["food"],
             "food_source": "eagle_dining"},
            "food_cost_with_gratuity", {}, "260.00",
        ),
        ({"food_amount": "0"}, "food_cost_with_gratuity", {}, None),
        ({"food_amount": "260", "gratuity_percent": "22"}, "gratuity_excess", {"limit": 20},
         "5.20"),
        ({"food_amount": "260", "gratuity_percent": "22.5"}, "gratuity_excess", {"limit": "20"},
         "6.50"),
    ],
)  # fmt: skip
def test_calculators(plan, name, params, expected):
    assert CALCULATORS[name](x_of(**plan), params) == expected


def test_money_literal_and_calculator_registry_agree_with_the_format():
    assert set(CALCULATORS) == set(rf.CALCULATORS)
    r = rule(cases=[case("upd", "always", amount={"money": "336.00"})])
    assert evaluate_rules([r], x_of(), {})[0][0]["amount"] == "336.00"
    assert Decimal("336.00") == Decimal(evaluate_rules([r], x_of(), {})[0][0]["amount"])
