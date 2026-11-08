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
    small = evaluate_plan(
        facts(scale="small", outside_guests=False, money_collected=False, alcohol=False), TODAY
    )["feasibility"]
    assert small["required_lead_days"] == 14
    assert small["status"] == "NOT_FEASIBLE_AS_PLANNED"
    assert small["headline"].endswith("minimum for smaller events.")
    later = evaluate_plan(facts(event_date="2026-12-08"), TODAY)["feasibility"]
    assert later["status"] != "NOT_FEASIBLE_AS_PLANNED"
    assert later["submit_by"] == "2026-11-10"


def test_special_event_follows_lsis_definition_not_the_officers_wording():
    def lead(**kw):
        answered = {"outside_guests": False, "money_collected": False, "alcohol": False}
        return requirement(facts(**{**answered, **kw}), "register")

    crowd = lead(attendee_count=120, scale="small")
    assert (crowd["lead_days"], crowd["special_reasons"]) == (28, ["more than 100 people"])
    assert lead(attendee_count=80, scale="large")["lead_days"] == 14
    assert lead(attendee_count=40, money_collected=True)["lead_days"] == 28
    assert lead(attendee_count=40, alcohol=True)["lead_days"] == 28
    # Unknown is never "no": until the size is known, plan for the special-event minimum.
    unknown = lead(scale=None)
    assert unknown["lead_days"] == 28
    assert "RIPPLE doesn't know yet how many people come" in unknown["summary"]
    assert unknown["special_unconfirmed"] == ["how many people come"]
    assert "ppm-special-event" in unknown["source_ids"]
    unanswered = lead(attendee_count=40, money_collected=None, alcohol=None)
    assert unanswered["lead_days"] == 28
    assert unanswered["special_unconfirmed"] == [
        "whether money is collected",
        "whether alcohol is served",
    ]
    headline = evaluate_plan(facts(attendee_count=120), TODAY)["feasibility"]["headline"]
    assert headline == (
        "12 days is shorter than LSI's 4-week minimum for a special event (more than 100 people)."
    )


def test_money_split_follows_requirements():
    # University money can't pay the outside caterer, the giveaway shirts, or the gift cards,
    # so nothing on this quote is payable with it and its sales tax isn't the issue.
    money = evaluate_plan(facts(), TODAY)["feasibility"]["money"]
    assert money == {"not_with_funds": "707.20", "needs_approval": "0.00", "avoidable": "0.00"}
    assert Decimal("707.20") + Decimal("18.20") == Decimal(budget(facts())["total"])


def test_university_money_cannot_pay_an_outside_caterer_on_campus():
    food = requirement(facts(), "food")
    assert food["verdict"] == "NOT_WITH_FUNDS"
    assert food["source_ids"][0] == "catering-policy"
    assert food["amount"] == "317.20"
    assert "first right of refusal" in food["alternative"]
    assert "Auxiliary Services" in food["alternative"]
    assert food["short"] == "Switch the food to Eagle Dining"
    assert not has(facts(), "gratuity") and not has(facts(), "tax")
    # Own money: allowed with Eagle Dining's written release.
    own = requirement(facts(funding_source="org_account"), "food")
    assert own["verdict"] == "ACTION"
    assert "first right of refusal" in own["action"]
    # SGA money is university money, and SGA wants to hear about a release.
    sga = requirement(facts(funding_source="sga"), "food")
    assert sga["verdict"] == "NOT_WITH_FUNDS" and "sof-fror" in sga["source_ids"]
    assert "email SGA" in sga["alternative"]


def test_switching_to_eagle_dining_drops_the_other_caterers_gratuity():
    moved = facts(food_source="eagle_dining")
    food = requirement(moved, "food")
    assert (food["verdict"], food["amount"], food["money_bucket"]) == (
        "ACTION",
        "260.00",
        "needs_approval",
    )
    assert not has(moved, "gratuity")
    # An Eagle Dining quote with university money keeps the Food Purchase Form checks.
    quoted = facts(vendor={"name": "Eagle Dining Catering"})
    assert requirement(quoted, "food")["amount"] == "317.20"
    assert requirement(quoted, "gratuity")["amount"] == "5.20"
    assert requirement(quoted, "tax")["money_bucket"] == "avoidable"


def test_eagle_dining_with_own_funds_is_an_order_not_an_approval():
    own = facts(vendor={"name": "Eagle Dining"}, funding_source="org_account")
    food = requirement(own, "food")
    assert food["title"] == "Catering order with Eagle Dining"
    assert food["action"] == "Place the catering order with Eagle Dining."
    assert food["money_bucket"] is None
    assert food["task_type"] == "preparation"
    assert "first right of refusal" not in food["summary"]
    assert evaluate_plan(own, TODAY)["feasibility"]["money"]["needs_approval"] == "0.00"
    # University money keeps the Food Purchase Form approval the P-Card manual requires.
    university = requirement(facts(vendor={"name": "Eagle Dining"}), "food")
    assert university["money_bucket"] == "needs_approval"
    assert "Food Purchase Form" in university["action"]


def test_quote_total_needs_only_what_is_planned_and_accepts_zero():
    food_only = dict(
        activities=["food"], apparel_amount=None, gift_card_amount=None, sales_tax=None
    )
    b = budget(facts(**food_only, gratuity_percent=None))
    assert b["total"] is None
    assert b["missing"] == ["gratuity_percent", "sales_tax"]
    b = budget(facts(**food_only | {"sales_tax": "0"}, gratuity_percent="0"))
    assert (b["total"], b["missing"]) == ("260.00", [])
    assert budget(QuoteFacts())["total"] == "0.00"


def test_lawn_inflatable_cites_usm_policy_and_asks_physical_plant():
    lawn = requirement(facts(), "inflatable")
    assert lawn["verdict"] == "ASK"
    assert lawn["office"] == "Physical Plant"
    assert lawn["short"] == "Ask Physical Plant about the inflatable"
    assert lawn["source_ids"] == ["lawn-inflatables"]
    assert CITATIONS["lawn-inflatables"][2] == "https://usm.policystat.com/policy/16419411/latest"
    indoors = requirement(facts(venue="union_complex"), "inflatable")
    assert indoors["source_ids"] == ["staked-items"]
    assert indoors["short"] == "Ask Event Services about the inflatable"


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
        "movie",
        "raffle",
        "bake_sale",
    ]
    for funding in ("university", "sga", "org_account", "unknown"):
        for venue in ("outdoor_space", "academic_building", "union_complex"):
            plan = facts(activities=everything, funding_source=funding, venue=venue)
            for r in evaluate_plan(plan, TODAY)["requirements"]:
                assert r["source_ids"], r["id"]
                assert all(s in CITATIONS for s in r["source_ids"]), r["id"]
                assert r["id"] in RULES
    assert all(url is None or url.startswith("https://") for _, _, url, _ in CITATIONS.values())


def test_money_changing_hands_needs_a_paid_upd_officer():
    police = requirement(facts(money_collected=True, event_date="2026-12-08"), "police")
    assert (police["verdict"], police["amount"], police["due_date"]) == (
        "ACTION",
        "336.00",
        "2026-12-01",
    )
    assert police["source_ids"] == ["ppm-upd-money", "advisor-upd-cost"]
    assert "$112 an hour" in police["action"]
    ads = requirement(facts(money_collected=True), "advertising")
    assert "UPD is paid" in ads["summary"]
    assert requirement(facts(), "police")["verdict"] == "ASK"


def test_raffles_are_not_allowed_and_change_the_status():
    plan = facts(activities=["raffle"], event_date="2026-12-08", attendee_count=40)
    raffle = requirement(plan, "raffle")
    assert (raffle["verdict"], raffle["source_ids"]) == ("NOT_ALLOWED", ["ppm-raffles"])
    result = evaluate_plan(plan, TODAY)["feasibility"]
    assert result["status"] == "CHANGES_NEEDED"
    assert result["not_allowed"] == ["raffle"]
    assert not has(facts(activities=["raffle"], location="off_campus"), "raffle")


def test_movies_need_a_license_and_academic_space_allows_no_food_or_sound():
    movie = requirement(facts(activities=["movie"]), "movie")
    assert movie["verdict"] == "ACTION" and "Swank" in movie["action"]
    classroom = facts(venue="academic_building", activities=["food", "performer"])
    blocked = requirement(classroom, "academic_space")
    assert blocked["verdict"] == "NOT_ALLOWED"
    assert "food or drink and amplified sound" in blocked["action"]
    assert not has(classroom, "food")


def test_snack_policy_is_only_for_members():
    meeting = dict(
        members_only=True,
        outside_guests=False,
        food_amount="150.00",
        gratuity_percent="0",
        activities=["food"],
        vendor={"name": "Domino's"},
    )
    own = requirement(facts(**meeting, funding_source="org_account"), "food")
    assert (own["verdict"], own["title"], own["short"]) == (
        "ACTION",
        "Meeting snacks",
        "Keep meeting snacks under $200",
    )
    assert "delivered by the vendor" in own["action"]
    assert "snack-meetings" in own["source_ids"]
    # SGA money covers snacks only through Eagle Dining.
    sga = requirement(facts(**meeting, funding_source="sga"), "food")
    assert (sga["verdict"], sga["source_ids"]) == ("NOT_WITH_FUNDS", ["sof-snacks"])
    # Over $200, or open to others, it's catering again.
    big = requirement(facts(**{**meeting, "food_amount": "250.00"}), "food")
    assert big["verdict"] == "NOT_WITH_FUNDS"
    open_event = requirement(facts(**{**meeting, "members_only": None}), "food")
    assert open_event["verdict"] == "NOT_WITH_FUNDS"


def test_donated_and_homemade_food_rules():
    donated = facts(food_source="donated", food_amount=None, activities=["food"])
    food = requirement(donated, "food")
    assert food["title"] == "Donated food" and "Box #5067" in food["action"]
    # Donated food has no price, so the quote total doesn't wait for one.
    assert budget(donated)["missing"] == []
    near = requirement(
        facts(food_source="donated", venue="union_complex", venue_name="Thad Cochran Center"),
        "food",
    )
    assert (near["verdict"], near["source_ids"]) == ("NOT_ALLOWED", ["snack-locations"])
    homemade = requirement(facts(food_source="homemade", members_only=True), "food")
    assert "Food Safety–certified" in homemade["summary"]
    assert requirement(facts(food_source="homemade"), "food")["verdict"] == "ASK"


def test_bake_sales_wrap_items_and_stay_away_from_dining():
    sale = facts(activities=["bake_sale"], attendee_count=30, outside_guests=False)
    rule = requirement(sale, "bake_sale")
    assert rule["verdict"] == "ACTION" and "individually" in rule["action"]
    assert requirement(sale, "police")["verdict"] == "ASK"
    register = requirement(sale, "register")
    assert register["lead_days"] == 28
    assert "whether money is collected" in register["summary"]
    union = requirement(
        facts(activities=["bake_sale"], venue="union_complex", venue_name="RC Cook Union"),
        "bake_sale",
    )
    assert union["verdict"] == "NOT_ALLOWED"


def test_sga_funding_adds_its_steps_before_and_after_the_event():
    plan = facts(funding_source="sga", event_date="2026-12-08", activities=["inflatable"])
    keys = {r["id"] for r in evaluate_plan(plan, TODAY)["requirements"]}
    assert {"sga_funding", "sga_reimburse", "sga_closeout"} <= keys
    closeout = requirement(plan, "sga_closeout")
    assert (closeout["due_date"], closeout["lead_basis"]) == ("2026-12-22", "after_event")
    assert closeout["evidence"].startswith("The email")
    assert "the inflatable rental" in requirement(plan, "sga_reimburse")["action"]
    ads = requirement(plan, "advertising")
    assert "open to all students at the University of Southern Mississippi" in ads["summary"]
    past = evaluate_plan(facts(funding_source="sga", event_date="2026-10-01"), TODAY)
    assert "sga_closeout" not in past["feasibility"]["late"]
    assert not has(facts(), "sga_funding")


def test_off_campus_events_still_need_the_eagle_hub_form():
    off = facts(location="off_campus", venue=None, funding_source="sga", activities=["food"])
    register = requirement(off, "register")
    assert (register["lead_days"], register["source_ids"]) == (
        14,
        ["lsi-faq-event-form", "eaglehub-notice"],
    )
    assert not has(off, "food")
    assert "off-campus costs" in requirement(off, "sga_reimburse")["action"]
    university = requirement(facts(location="off_campus", venue=None), "food")
    assert university["short"] == "Get the Food Purchase Form approved"


def test_own_money_skips_university_only_rules():
    own = facts(funding_source="org_account", activities=["food", "performer", "inflatable"])
    assert not has(own, "tax") and not has(own, "gratuity") and not has(own, "performer")
    assert requirement(own, "contract")["verdict"] == "ASK"
    eagle = facts(vendor={"name": "Eagle Dining"}, contract_terms=True, activities=["food"])
    assert not has(eagle, "contract")


def test_telemetry():
    result = evaluate(facts(), TODAY, changed_fields=["food_amount"])
    assert result["telemetry"]["evaluation_ms"] > 0
    assert result["telemetry"]["llm_calls"] == 0
    assert result["telemetry"]["llm_tokens"] == 0
    assert result["telemetry"]["rules_evaluated"] == len(RULES)
    assert result["telemetry"]["affected_rules"] == 2
