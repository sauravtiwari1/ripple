from itertools import islice

import pytest

from app.schemas import QuoteFacts
from app.services.requirements import facts
from app.tests.policy_plans import generate


def derive(**plan):
    return facts.derive(QuoteFacts(**plan))


def test_registry_documents_every_fact():
    described = facts.describe()
    assert len(described) == len(facts.FACTS) >= 30
    for entry in described:
        assert entry["name"] and entry["returns"] and entry["description"] and entry["unknown"]


def test_every_fact_has_a_machine_readable_type():
    for fact in facts.FACTS.values():
        assert fact.kind in facts.KINDS, fact.name
        assert bool(fact.values) == (fact.kind == "enum"), fact.name
    assert facts.FACTS["funding_source"].values == ("university", "sga", "org_account", "unknown")
    assert facts.FACTS["funding_source"].nullable is False
    assert facts.FACTS["venue"].nullable is True
    assert facts.FACTS["members_only"].kind == "tribool"
    assert facts.FACTS["food_amount"].kind == "number"
    assert facts.FACTS["food_route"].values == ("eagle_dining", "caterer", "donated", "homemade")
    assert {"kind", "values", "nullable"} <= set(facts.describe()[0])


def test_derived_facts_are_read_only():
    x = derive()
    with pytest.raises(TypeError):
        x["on_campus"] = False  # type: ignore[index]
    with pytest.raises(TypeError):
        facts.FACTS["on_campus"] = None  # type: ignore[index]


def test_unregistered_names_are_reported_as_needs_new_fact():
    assert facts.unregistered(["on_campus", "end_time", "food_route", "end_time"]) == ["end_time"]
    assert facts.unregistered(facts.FACTS) == []


def test_an_empty_plan_keeps_unknowns_explicit():
    x = derive()
    for name in (
        "location",
        "venue",
        "venue_name",
        "attendee_count",
        "scale",
        "members_only",
        "outside_guests",
        "money_collected",
        "alcohol",
        "contract_terms",
        "food_amount",
        "gratuity_percent",
        "sales_tax",
        "apparel_amount",
        "gift_card_amount",
    ):
        assert x[name] is None, name
    assert x["funding_source"] == "unknown" and x["funding_unknown"] is True
    # The two documented stricter defaults:
    assert x["university_money"] is True
    assert x["on_campus"] is True
    assert (x["sga"], x["own_account"]) == (False, False)
    assert x["activities"] == frozenset()
    assert x["food_route"] is None and x["quote_food"] is False
    assert x["special_event_reasons"] == [] and x["special_event"] is False
    assert x["size_known"] is False
    assert (x["venue_label"], x["vendor_label"]) == ("the venue", "the vendor")
    assert x["agreements"] == [] and x["has_agreements"] is False
    assert x["sga_outside_costs"] == [] and x["academic_problems"] == []


@pytest.mark.parametrize(
    ("funding", "university", "sga", "own"),
    [
        ("university", True, False, False),
        ("sga", True, True, False),
        ("org_account", False, False, True),
        ("unknown", True, False, False),
    ],
)
def test_funding_classification(funding, university, sga, own):
    x = derive(funding_source=funding)
    assert (x["university_money"], x["sga"], x["own_account"]) == (university, sga, own)


def test_zero_amounts_do_not_imply_activities():
    x = derive(food_amount="0", gift_card_amount="0", apparel_amount="0")
    assert x["activities"] == frozenset()
    x = derive(food_amount="260.00", gift_card_amount="50.00", apparel_amount="340.00")
    assert x["activities"] == {"food", "gift_cards", "apparel"}
    x = derive(apparel_amount="340.00", activities=["giveaway_apparel"])
    assert x["activities"] == {"giveaway_apparel"}


def test_food_route_only_when_food_is_planned():
    assert derive(vendor={"name": "Pine & Plate"})["food_route"] is None
    assert derive(activities=["food"])["food_route"] is None
    assert derive(activities=["food"], vendor={"name": "Pine & Plate"})["food_route"] == "caterer"
    assert derive(activities=["food"], vendor={"name": "ARAMARK"})["food_route"] == "eagle_dining"
    stated = derive(activities=["food"], food_source="homemade", vendor={"name": "Eagle Dining"})
    assert stated["food_route"] == "homemade"


@pytest.mark.parametrize(
    ("plan", "expected"),
    [
        ({"food_source": "caterer"}, True),
        ({"vendor": {"name": "Eagle Dining Catering"}}, True),
        ({"food_source": "eagle_dining"}, False),  # Eagle Dining stated, but not its own quote
        ({"food_source": "donated", "vendor": {"name": "Pine & Plate"}}, False),
    ],
)
def test_quote_food(plan, expected):
    assert derive(activities=["food"], **plan)["quote_food"] is expected


@pytest.mark.parametrize(
    ("plan", "reasons"),
    [
        ({"attendee_count": 101}, ["more than 100 people"]),
        ({"attendee_count": 100}, []),
        ({"scale": "large"}, ["a larger event"]),
        ({"attendee_count": 50, "scale": "large"}, []),  # a stated count wins over the wording
        ({"outside_guests": None, "money_collected": False, "alcohol": None}, []),
        (
            {
                "attendee_count": 500,
                "outside_guests": True,
                "money_collected": True,
                "alcohol": True,
            },
            [
                "more than 100 people",
                "guests from outside the university",
                "money collected",
                "alcohol",
            ],
        ),
    ],
)
def test_special_event_reasons(plan, reasons):
    x = derive(**plan)
    assert x["special_event_reasons"] == reasons
    assert x["special_event"] is bool(reasons)


def test_size_known():
    assert derive(attendee_count=20)["size_known"] is True
    assert derive(scale="small")["size_known"] is True
    assert derive(outside_guests=True)["size_known"] is True
    assert derive(outside_guests=False)["size_known"] is False


def test_location_facts():
    assert derive(location="off_campus", venue_name="RC Cook Union")["near_dining"] is False
    assert derive(venue_name="RC Cook Union")["near_dining"] is True  # unknown -> on campus
    assert derive(venue_name="Payne Center")["near_dining"] is False
    assert derive(venue="academic_building")["academic_space"] is True
    assert derive(venue="academic_building", location="off_campus")["academic_space"] is False
    assert derive(venue="outdoor_space")["venue_label"] == "outdoor campus space"


@pytest.mark.parametrize(
    ("funding", "acts", "amount", "expected"),
    [
        ("university", [], "340.00", True),
        ("sga", [], "340.00", True),
        ("unknown", [], "340.00", True),
        ("org_account", [], "340.00", False),
        ("university", ["giveaway_apparel"], "340.00", False),
        ("university", [], "0", False),
        ("university", [], None, False),
    ],
)
def test_staff_shirts(funding, acts, amount, expected):
    x = derive(funding_source=funding, activities=acts, apparel_amount=amount)
    assert x["staff_shirts"] is expected


def test_agreements_and_outside_costs_keep_their_order():
    x = derive(
        contract_terms=True,
        vendor={"name": "Bounce Co"},
        activities=["performer", "inflatable", "tent_or_stage", "movie"],
        location="off_campus",
    )
    assert x["agreements"] == [
        "Bounce Co's booking terms",
        "the inflatable rental agreement",
        "the tent or stage rental agreement",
        "the performer agreement",
    ]
    assert x["sga_outside_costs"] == [
        "off-campus costs",
        "the inflatable rental",
        "the tent or stage rental",
        "the performer",
        "the movie license",
    ]
    assert derive(contract_terms=True, vendor={"name": "Eagle Dining"})["agreements"] == []
    assert derive(contract_terms=None, vendor={"name": "Bounce Co"})["agreements"] == []


def test_academic_problems():
    assert derive(activities=["bake_sale", "performer"])["academic_problems"] == [
        "food or drink",
        "amplified sound",
    ]


def test_every_fact_derives_with_its_documented_type_on_generated_plans():
    bools = [f.name for f in facts.FACTS.values() if f.returns == "bool"]
    lists = [f.name for f in facts.FACTS.values() if f.returns == "list[str]"]
    for plan, _today, _guidance in islice(generate(), 1500):
        x = facts.derive(plan)
        assert set(x) == set(facts.FACTS)
        assert all(isinstance(x[name], bool) for name in bools)
        assert all(isinstance(x[name], list) for name in lists)
        assert isinstance(x["activities"], frozenset)


# Special-event questions still open (unknown is never "no")


@pytest.mark.parametrize(
    ("plan", "unconfirmed"),
    [
        ({}, ["how many people come", "whether guests from outside the university come",
              "whether money is collected", "whether alcohol is served"]),
        ({"attendee_count": 40, "outside_guests": False, "money_collected": False,
          "alcohol": False}, []),
        ({"scale": "small", "outside_guests": False, "money_collected": False}, 
         ["whether alcohol is served"]),
        ({"attendee_count": 150}, []),  # already a special event: nothing left to confirm
        ({"alcohol": True}, []),
    ],
)  # fmt: skip
def test_special_unconfirmed_lists_open_questions(plan, unconfirmed):
    x = derive(**plan)
    assert x["special_unconfirmed"] == unconfirmed
    assert x["special_event_possible"] is bool(unconfirmed)
    assert not (x["special_event"] and x["special_event_possible"])
