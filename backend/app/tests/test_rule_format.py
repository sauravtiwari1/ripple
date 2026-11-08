import copy
import json
import re
from pathlib import Path

import pytest

from app.services.requirements import facts as registry
from app.services.requirements import rule_format as rf

RULES_DIR = Path(__file__).resolve().parents[1] / "policy_data" / "usm" / "rules"


def gift() -> dict:
    return json.loads((RULES_DIR / "gift.json").read_text(encoding="utf-8"))


def rejected(data: dict, *fragments: str, **context):
    with pytest.raises(ValueError) as caught:
        rf.parse_rule(data, **context)
    message = str(caught.value)
    for fragment in fragments:
        assert fragment in message, message
    return message


def with_when(when) -> dict:
    data = gift()
    data["cases"][0]["when"] = when
    return data


def with_then(**changes) -> dict:
    data = gift()
    data["cases"][1]["then"].update(changes)
    return data


# The USM rule files


def test_the_rule_files_load_as_one_self_sufficient_set_and_round_trip_exactly():
    rules = rf.load_rule_files(RULES_DIR)  # no outside flags needed
    assert {r.id for r in rules} == set(rf._default_context()["rule_ids"])
    for rule in rules:
        on_disk = json.loads((RULES_DIR / f"{rule.id}.json").read_text(encoding="utf-8"))
        assert rf.dump_rule(rule) == on_disk
        assert rf.dump_rule(rf.parse_rule(rf.dump_rule(rule))) == on_disk


def test_a_flag_reader_needs_an_earlier_setter_or_a_supplied_flag(tmp_path):
    (tmp_path / "tax.json").write_bytes((RULES_DIR / "tax.json").read_bytes())
    with pytest.raises(rf.RuleFormatError) as caught:
        rf.load_rule_files(tmp_path)
    assert caught.value.problems == [
        "rule 'tax' reads flag 'university_food_ok' but no rule ordered before it sets it"
    ]
    assert [r.id for r in rf.load_rule_files(tmp_path, external_flags={"university_food_ok"})] == [
        "tax"
    ]
    (tmp_path / "food.json").write_bytes((RULES_DIR / "food.json").read_bytes())
    assert sorted(r.id for r in rf.load_rule_files(tmp_path)) == ["food", "tax"]


# Conditions: a closed language


@pytest.mark.parametrize(
    ("when", "fragment"),
    [
        ({"fact": "own_account", "equals": True}, "unsupported operator 'equals'"),
        ({"fact": "own_account", "is": True, ">": 1}, "exactly one operator"),
        ({"fact": "own_account"}, "exactly one operator"),
        ({"or": ["always"]}, "unsupported condition"),
        ({"kind": "always"}, "unsupported condition"),
        ({"all": []}, "at least 1 item"),
        ("sometimes", 'a condition is "always" or an object'),
        ({"fact": "food_amount", ">": 200.5}, "JSON integers or decimal strings"),
        ({"fact": "food_amount", ">": True}, "JSON integers or decimal strings"),
        ({"fact": "food_amount", ">": "lots"}, "is not a number"),
    ],
)
def test_condition_shapes_outside_the_language_are_rejected(when, fragment):
    rejected(with_when(when), fragment)


def test_an_unregistered_fact_is_reported_as_needs_new_fact():
    rejected(with_when({"fact": "end_time", ">": 22}), "needs_new_fact 'end_time'")


@pytest.mark.parametrize(
    ("when", "fragment"),
    [
        ({"fact": "own_account", "is": "yes"}, "isn't a valid value of 'own_account'"),
        ({"fact": "own_account", "is": None}, "isn't a valid value of 'own_account'"),
        ({"fact": "funding_source", "is": "grant"}, "isn't a valid value of 'funding_source'"),
        ({"fact": "venue", "in": ["lawn", None]}, "isn't a valid value of 'venue'"),
        ({"fact": "on_campus", ">": 1}, "needs a number fact"),
        ({"fact": "agreements", "is": "x"}, "lists are text-only"),
        ({"fact": "activities", "is": "food"}, "use has_activity"),
        ({"has_activity": "karaoke"}, "unknown activity 'karaoke'"),
        ({"flag": "approved_by_vendor"}, "unknown flag 'approved_by_vendor'"),
    ],
)
def test_conditions_are_type_checked_against_the_fact_registry(when, fragment):
    rejected(with_when(when), fragment)


def test_valid_condition_forms_are_accepted():
    for when in (
        {"fact": "members_only", "is": None},
        {"fact": "venue", "in": ["outdoor_space", None]},
        {"fact": "food_amount", "<=": "200.00"},
        {"fact": "attendee_count", ">": 100},
        {"not": {"any": [{"has_activity": "apparel"}, {"flag": "police_paid"}]}},
    ):
        rf.parse_rule(with_when(when))


# Outcomes: a closed set of fields and values


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"approved": True}, "Extra inputs are not permitted"),
        ({"verdict": "ANSWERED"}, "verdict"),
        ({"verdict": "APPROVED"}, "verdict"),
        ({"task_type": "approval"}, "task_type"),
        ({"money_bucket": "free"}, "money_bucket"),
        ({"sources": []}, "at least 1 item"),
        ({"sources": ["made-up-source"]}, "unknown source IDs ['made-up-source']"),
        ({"depends_on": ["karaoke"]}, "unknown rule IDs ['karaoke']"),
        ({"sets": ["anything_goes"]}, "unknown flags ['anything_goes']"),
        ({"amount": {"calc": "total_cost"}}, "unknown calculator 'total_cost'"),
        ({"amount": {"calc": "gratuity_excess"}}, "takes parameters ['limit']"),
        ({"amount": {"calc": "sales_tax", "limit": 20}}, "takes parameters none"),
        ({"amount": {"money": "336"}}, "money"),
        ({"lead": {"days": 0, "basis": "published", "note": "x"}}, "days"),
        ({"lead": {"days": 5, "basis": "whenever", "note": "x"}}, "basis"),
    ],
)
def test_outcome_fields_and_values_are_closed(changes, fragment):
    rejected(with_then(**changes), fragment)


@pytest.mark.parametrize(
    ("summary", "fragment"),
    [
        ("Ask {organizer} first.", "unknown placeholder {organizer}"),
        ("{vendor.__class__.__init__}", "braces are only allowed"),
        ("{0} or {}", "braces are only allowed"),
        ([{"text": "Pay {vendor} } now"}], "braces are only allowed"),
    ],
)
def test_text_allows_only_registered_placeholders(summary, fragment):
    rejected(with_then(summary=summary), fragment)


def test_registered_placeholders_and_segments_are_accepted():
    rf.parse_rule(
        with_then(
            summary=[
                {"text": "Ask {vendor} at {venue} about {agreements}."},
                {"text": " Members only.", "when": {"fact": "members_only", "is": True}},
            ],
            amount={"calc": "gratuity_excess", "limit": 20},
            sources=["pcard-gift-cards", {"item": "lsi-banking", "when": {"flag": "police_paid"}}],
        )
    )


# Rule metadata


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"status": "live"}, "status"),
        ({"version": 0}, "version"),
        ({"schema_version": 2}, "schema_version"),
        ({"id": "Gift"}, "id"),
        ({"id": "karaoke"}, "not an existing rule ID"),
        ({"primary_source": "nowhere"}, "primary_source 'nowhere'"),
        ({"reads_fields": ["end_time"]}, "not plan fields ['end_time']"),
        ({"cases": []}, "at least 1 item"),
        ({"effective_from": "next week"}, "effective_from"),
    ],
)
def test_rule_metadata_is_validated(changes, fragment):
    data = gift()
    data.update(changes)
    rejected(data, fragment)


def test_new_rule_ids_need_explicit_permission():
    data = gift()
    data["id"] = "karaoke"
    rf.parse_rule(data, allow_new_id=True, **rf._default_context())


def test_case_labels_must_be_unique():
    data = gift()
    data["cases"][1]["label"] = data["cases"][0]["label"]
    rejected(data, "case labels must be unique")


# Rule sets


def _rule(rule_id: str, order: int, *, sets=(), reads=None) -> rf.Rule:
    data = gift()
    data.update(id=rule_id, order=order)
    data["cases"][1]["then"]["sets"] = list(sets)
    if reads:
        data["applies_when"] = {"flag": reads}
    return rf.parse_rule(data)


def test_rule_sets_need_unique_ids_and_orders():
    problems = rf.check_rule_set([_rule("gift", 100), _rule("gift", 100)])
    assert "more than one version in the set for ['gift']" in problems
    assert "order values must be unique; repeated [100]" in problems


def test_flags_must_be_set_by_an_earlier_rule():
    setter, reader = _rule("police", 190, sets=["police_paid"]), "police_paid"
    assert rf.check_rule_set([setter, _rule("advertising", 230, reads=reader)]) == []
    assert rf.check_rule_set([setter, _rule("advertising", 150, reads=reader)]) == [
        "rule 'advertising' reads flag 'police_paid' but no rule ordered before it sets it"
    ]
    assert rf.check_rule_set([], external_flags=["made_up"]) == [
        "unknown external flags ['made_up']"
    ]


def test_file_name_must_match_rule_id(tmp_path):
    (tmp_path / "presents.json").write_text(json.dumps(gift()), encoding="utf-8")
    with pytest.raises(rf.RuleFormatError) as caught:
        rf.load_rule_files(tmp_path)
    assert caught.value.problems == ["presents.json: file name must match rule id 'gift'"]


# Registries and safety


def test_registries_are_consistent():
    for name, (fact, _render) in rf.PLACEHOLDERS.items():
        assert fact in registry.FACTS, name
    assert set(rf.FLAGS) == {"university_food_ok", "police_paid"}
    assert set(rf.CALCULATORS) == {
        "food_cost_with_gratuity",
        "gratuity_excess",
        "sales_tax",
        "apparel_amount",
        "gift_card_amount",
    }


def test_the_format_module_never_executes_text():
    source = Path(rf.__file__).read_text(encoding="utf-8")
    # Built-ins only: `re.compile(` (a regex) is fine, a bare `compile(` is not.
    assert not re.search(r"(?<![\w.])(eval|exec|compile|__import__)\s*\(", source)
    assert ".format(" not in source and "format_map" not in source


def test_parse_does_not_mutate_its_input():
    data = gift()
    before = copy.deepcopy(data)
    rf.parse_rule(data)
    assert data == before


def test_new_outcome_fields_validate():
    data = gift()
    then = data["cases"][1]["then"]
    then["approved_days_before"] = 7
    then["lead"] = {"days": 5, "basis": "after_event_business_days", "note": "5 business days"}
    then["special_reasons"] = "unconfirmed"
    rule = rf.parse_rule(data)
    assert rule.cases[1].then.approved_days_before == 7
    for bad in (0, 400, "7 days"):
        then["approved_days_before"] = bad
        with pytest.raises(ValueError):
            rf.parse_rule(data)
