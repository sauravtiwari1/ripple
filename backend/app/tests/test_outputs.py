"""The Python output layer: everything computed after rules decide what applies."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.schemas import QuoteFacts
from app.services.requirements import outputs
from app.services.requirements import rule_format as rf
from app.services.requirements.engine import evaluate_plan
from app.services.requirements.evaluator import evaluate_plan_from_rules
from app.tests.policy_plans import generate

TODAY = date(2026, 11, 9)  # a Monday
RULES_DIR = Path(__file__).resolve().parents[1] / "policy_data" / "usm" / "rules"


def req(rule_id="gift", verdict="ACTION", **extra) -> dict:
    """A requirement in the shape both engines produce, before the output layer runs."""
    base = {
        "id": rule_id,
        "title": rule_id.title(),
        "verdict": verdict,
        "summary": "Summary.",
        "action": "Action.",
        "office": "Office",
        "source_ids": ["src"],
        "evidence_level": None if verdict == "ASK" else 1,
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
        "short": "Short line",
    }
    return {**base, **extra}


def plan(**kwargs) -> QuoteFacts:
    return QuoteFacts(**{"event_date": "2026-12-07", **kwargs})


def answer(**kwargs) -> dict:
    return {
        "id": 9,
        "topic": "inflatable",
        "level": 2,
        "office": "Physical Plant",
        "verified_by": "rha-advisor",
        "lead_days": 14,
        "scope": {"venue": "outdoor_space"},
        "valid_until": "2027-07-01",
        **kwargs,
    }


# Business days and deadlines


@pytest.mark.parametrize(
    ("day", "n", "expected"),
    [
        (date(2026, 11, 15), 5, date(2026, 11, 9)),  # Sunday event: Mon..Fri before it
        (date(2026, 11, 16), 1, date(2026, 11, 13)),  # Monday event: previous Friday
        (date(2026, 11, 18), 2, date(2026, 11, 16)),
        (date(2026, 11, 18), 0, date(2026, 11, 18)),
    ],
)
def test_business_days_before_skips_weekends(day, n, expected):
    assert outputs.business_days_before(day, n) == expected


def test_deadlines_by_basis():
    out = [
        req("register", lead_days=28, lead_basis="published"),
        req("contract", lead_days=5, lead_basis="published_business_days"),
        req("sga_closeout", lead_days=14, lead_basis="after_event"),
        req("gift"),  # no lead time: untouched
    ]
    outputs.apply_deadlines(out, plan(), TODAY)
    assert [(r["due_date"], r["late"]) for r in out] == [
        ("2026-11-09", False),  # due today is not late
        ("2026-11-30", False),
        ("2026-12-21", False),
        (None, False),
    ]
    late = [req("register", lead_days=28, lead_basis="published")]
    outputs.apply_deadlines(late, plan(), date(2026, 11, 10))
    assert late[0]["late"] is True


def test_no_event_date_means_no_deadlines():
    out = [req("register", lead_days=28, lead_basis="published")]
    outputs.apply_deadlines(out, QuoteFacts(), TODAY)
    assert (out[0]["due_date"], out[0]["late"]) == (None, False)


# Office answers


def test_a_verified_in_scope_answer_settles_a_question():
    out = [req("inflatable", "ASK", short="Ask Physical Plant about the inflatable")]
    outputs.apply_office_answers(out, plan(venue="outdoor_space"), [answer()])
    r = out[0]
    assert r["verdict"] == "ANSWERED" and r["evidence_level"] == 2
    assert r["summary"].startswith("Physical Plant answered in writing")
    assert r["action"].startswith("Do what Physical Plant asked")
    assert r["asked"] == "Ask Physical Plant about the inflatable"
    assert r["short"] == "Follow Physical Plant's answer"
    assert (r["lead_days"], r["lead_basis"]) == (14, "office_answer")
    assert r["lead_note"] == "14 days, per Physical Plant"
    assert r["guidance"][0]["applies"] is True


def test_possessive_for_offices_ending_in_s():
    out = [req("inflatable", "ASK")]
    outputs.apply_office_answers(
        out, plan(venue="outdoor_space"), [answer(office="Event Services")]
    )
    assert out[0]["short"] == "Follow Event Services' answer"


@pytest.mark.parametrize(
    "entry",
    [
        answer(verified_by=None),
        answer(level=3),
        answer(level=4),
        answer(scope={"venue": "residence_hall"}),
        answer(valid_until="2026-12-01"),  # expires before the Dec 7 event
        answer(topic="police"),
    ],
)
def test_other_answers_are_context_never_permission(entry):
    out = [req("inflatable", "ASK")]
    outputs.apply_office_answers(out, plan(venue="outdoor_space"), [entry])
    assert out[0]["verdict"] == "ASK"
    assert out[0]["lead_basis"] == "unknown"


def test_an_answer_never_changes_a_published_verdict_or_lead_time():
    out = [
        req("inflatable", "ACTION"),
        req("register", "ACTION", lead_days=28, lead_basis="published"),
    ]
    guidance = [answer(), answer(id=10, topic="register", lead_days=3, scope={})]
    outputs.apply_office_answers(out, plan(venue="outdoor_space"), guidance)
    assert out[0]["verdict"] == "ACTION"
    assert (out[0]["lead_days"], out[0]["lead_basis"]) == (14, "office_answer")
    assert (out[1]["lead_days"], out[1]["lead_basis"]) == (28, "published")


def test_guidance_is_listed_by_level_then_newest():
    out = [req("inflatable", "ASK")]
    entries = [answer(id=1, level=4), answer(id=2), answer(id=3), answer(id=4, level=3)]
    outputs.apply_office_answers(out, plan(), entries)
    assert [g["id"] for g in out[0]["guidance"]] == [3, 2, 4, 1]


def test_a_venue_scoped_answer_needs_the_venue_known():
    # An answer for the outdoor lawn says nothing about an event whose venue isn't known yet.
    assert outputs.applicable(answer(), QuoteFacts(event_date="2026-12-07")) is False
    assert outputs.applicable(answer(), plan(venue="union_complex")) is False
    assert outputs.applicable(answer(), plan(venue="outdoor_space")) is True
    assert outputs.applicable(answer(scope={}), QuoteFacts(event_date="2026-12-07")) is True


# Feasibility


def feasible(out, f=None, today=TODAY):
    return outputs.feasibility(f or plan(), today, out)


def test_incomplete_without_a_date():
    result = feasible([req("register", lead_days=14, lead_basis="published")], QuoteFacts())
    assert result["status"] == "INCOMPLETE"
    assert result["form_approved_by"] is None and result["days_until"] is None


@pytest.mark.parametrize(
    ("register_extra", "f", "headline"),
    [
        (
            {"special_reasons": ["more than 100 people", "alcohol"]},
            plan(event_date="2026-11-30"),
            "21 days is shorter than LSI's 4-week minimum for a special event (more than 100 "
            "people).",
        ),
        (
            {"special_reasons": []},
            plan(event_date="2026-11-10", location="off_campus"),
            "1 day is shorter than LSI's 4-week minimum for off-campus events.",
        ),
        (
            {"special_reasons": []},
            plan(event_date="2026-11-30"),
            "21 days is shorter than LSI's 4-week minimum for smaller events.",
        ),
    ],
)
def test_not_feasible_headlines(register_extra, f, headline):
    out = [req("register", lead_days=28, lead_basis="published", **register_extra)]
    outputs.apply_deadlines(out, f, TODAY)
    result = feasible(out, f)
    assert result["status"] == "NOT_FEASIBLE_AS_PLANNED"
    assert result["headline"] == headline
    assert result["earliest_feasible_date"] == "2026-12-07"


def test_status_order_after_the_lead_time_check():
    register = req("register", lead_days=14, lead_basis="published")
    blocked = req("raffle", "NOT_ALLOWED")
    assert feasible([register, blocked])["status"] == "CHANGES_NEEDED"
    assert feasible([register, blocked, blocked])["headline"].startswith("2 parts of the plan")
    late = req("tax", late=True)
    after = req("sga_closeout", late=True, lead_basis="after_event")
    assert feasible([register, late])["status"] == "AT_RISK"
    assert feasible([register, after])["status"] == "ON_TRACK"  # after-event isn't "late" yet
    assert feasible([register, req("police", "ASK")])["status"] == "OPEN_QUESTIONS"
    assert feasible([register])["headline"].startswith("On schedule.")


def test_money_buckets_and_offices():
    out = [
        req("gift", "NOT_WITH_FUNDS", money_bucket="not_with_funds", amount="50.00",
            office="Your treasurer"),
        req("apparel", "NOT_WITH_FUNDS", money_bucket="not_with_funds", amount="340.00",
            office="Advisor"),
        req("food", money_bucket="needs_approval", amount="317.20",
            office="Eagle Dining → Procurement (P-Card)"),
        req("tax", money_bucket="avoidable", amount="18.20", office="Your treasurer"),
        req("contract", office="Procurement & Contract Services (214 Bond Hall)"),
        req("sound", "INFO", office="Leadership & Student Involvement"),
        req("food", money_bucket="needs_approval", amount=None),  # unknown amounts add nothing
    ]  # fmt: skip
    result = feasible(out)
    assert result["money"] == {
        "not_with_funds": "390.00",
        "needs_approval": "317.20",
        "avoidable": "18.20",
    }
    assert result["offices"] == ["Eagle Dining", "Office", "Procurement & Contract Services"]
    assert result["form_approved_by"] is None  # no register rule in this list
    assert result["not_with_funds"] == ["gift", "apparel"]


# The full pipeline and the boundary between rules and outputs


def test_finish_runs_answers_then_deadlines_then_feasibility():
    out = [req("inflatable", "ASK")]
    result = outputs.finish(out, plan(venue="outdoor_space"), TODAY, [answer()])
    assert result["requirements"][0]["due_date"] == "2026-11-23"  # lead time from the answer
    assert result["feasibility"]["open_questions"] == []


def test_the_rule_pipeline_uses_the_same_output_layer():
    rules = rf.load_rule_files(RULES_DIR)
    for i, (f, today, guidance) in enumerate(generate()):
        if i == 1500:
            break
        result = evaluate_plan_from_rules(f, today, guidance, rules)
        assert result["feasibility"] == outputs.feasibility(f, today, result["requirements"])
        assert result["telemetry_rules"] == len(rules) == 23
        engine = evaluate_plan(f, today, guidance)
        assert {**engine, "evaluation_ms": 0} == {**result, "evaluation_ms": 0}


@pytest.mark.parametrize(
    "computed",
    [
        {"due_date": "2026-12-01"},
        {"late": True},
        {"guidance": []},
        {"asked": "x"},
        {"status": "ON_TRACK"},
        {"verdict": "ANSWERED"},
        {"evidence_level": 2},
    ],
)
def test_rule_data_cannot_set_computed_fields(computed):
    data = json.loads((RULES_DIR / "gift.json").read_text(encoding="utf-8"))
    data["cases"][1]["then"].update(computed)
    with pytest.raises(ValueError):
        rf.parse_rule(data)


def test_business_days_after_the_event():
    # Friday event: 5 business days after is the next Friday; weekends don't count.
    assert outputs.business_days_after(date(2026, 12, 4), 5) == date(2026, 12, 11)
    assert outputs.business_days_after(date(2026, 12, 4), 1) == date(2026, 12, 7)
    out = [req("sga_closeout", lead_days=5, lead_basis="after_event_business_days")]
    outputs.apply_deadlines(out, plan(event_date="2026-12-04"), TODAY)
    assert out[0]["due_date"] == "2026-12-11"
    # A step after the event is never "late" before the event happens.
    late = [req("sga_closeout", lead_days=5, lead_basis="after_event_business_days", late=True)]
    assert (
        feasible([req("register", lead_days=14, lead_basis="published"), *late])["status"]
        == "ON_TRACK"
    )


def test_form_approval_date_comes_from_the_register_rule():
    register = req("register", lead_days=14, lead_basis="published", approved_days_before=7)
    assert feasible([register])["form_approved_by"] == "2026-11-30"
    longer = req("register", lead_days=14, lead_basis="published", approved_days_before=10)
    assert feasible([longer])["form_approved_by"] == "2026-11-27"


def test_a_possible_special_event_is_named_in_the_headline():
    register = req(
        "register", lead_days=28, lead_basis="published", special_reasons=[],
        special_unconfirmed=["whether money is collected", "whether alcohol is served"],
    )  # fmt: skip
    f = plan(event_date="2026-11-30")
    outputs.apply_deadlines([register], f, TODAY)
    assert feasible([register], f)["headline"] == (
        "21 days is shorter than LSI's 4-week minimum for a possible special event "
        "(still to confirm: whether money is collected)."
    )
