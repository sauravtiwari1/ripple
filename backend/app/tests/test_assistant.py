from datetime import date

from app.schemas import QuoteFacts
from app.services.assistant import llm
from app.services.assistant.package import apply_wording
from app.services.assistant.parser import PlanDraft, local_parse, merge, missing
from app.tests.conftest import login

E = "/api/events/1"
TODAY = date(2026, 11, 3)
CARNIVAL = (
    "Fall Fest Carnival on the lawn Dec 7, about 120 students and families. Food from "
    "Pine & Plate, free t-shirts, gift card prizes and a bounce house. It's a larger "
    "event paid with SGA funds."
)


def test_local_parser_reads_a_plain_description():
    d = local_parse(CARNIVAL, TODAY)
    assert d.event_date == date(2026, 12, 7)
    assert (d.venue, d.scale, d.attendee_count) == ("outdoor_space", "large", 120)
    assert d.outside_guests is True
    assert d.funding_source == "sga"
    assert d.activities == ["food", "giveaway_apparel", "gift_cards", "inflatable"]
    assert (d.vendor_name, d.food_source) == ("Pine & Plate", "caterer")


def test_local_parser_reads_the_name_and_campus_dining():
    d = local_parse(
        "Mugs and Movies inside the RHA center on Dec 3, about 120 students. Food from "
        "Eagle dining. It's a larger event paid with our own funds.",
        TODAY,
    )
    assert d.event_name == "Mugs and Movies"
    assert (d.vendor_name, d.food_source) == ("Eagle Dining", "eagle_dining")
    assert (d.venue, d.venue_name) == ("residence_hall", "RHA Center")
    assert (d.funding_source, d.activities) == ("org_account", ["food", "movie"])
    assert local_parse(CARNIVAL, TODAY).event_name == "Fall Fest Carnival"
    for text in ["We're doing a movie night", "About 150 people.", "Pizza, shirts and a DJ"]:
        assert local_parse(text, TODAY).event_name is None


def test_local_parser_reads_dates_counts_and_places_in_plain_words():
    assert local_parse("Trivia tomorrow", TODAY).event_date == date(2026, 11, 4)
    assert local_parse("Trivia on Friday", TODAY).event_date == date(2026, 11, 6)
    assert local_parse("Trivia next Friday", TODAY).event_date == date(2026, 11, 13)
    assert local_parse("Trivia in two weeks", TODAY).event_date == date(2026, 11, 17)
    assert local_parse("about a hundred students", TODAY).attendee_count == 100
    tcc = local_parse("Bake sale at the Thad Cochran Center", TODAY)
    assert (tcc.venue, tcc.venue_name, tcc.location) == (
        "union_complex",
        "Thad Cochran Center",
        "on_campus",
    )
    bsu = local_parse("Worship night at the Baptist Student Union, SGA funds", TODAY)
    assert (bsu.location, bsu.venue, bsu.venue_name) == ("off_campus", None, "BSU")
    assert local_parse("Study night in a classroom", TODAY).venue == "academic_building"
    assert local_parse("Game night on campus", TODAY).location == "on_campus"


def test_local_parser_reads_what_changes_the_rules():
    meeting = local_parse("General body meeting, pizza from Domino's, our dues", TODAY)
    assert (meeting.members_only, meeting.food_source, meeting.vendor_name) == (
        True,
        "caterer",
        "Domino's",
    )
    assert local_parse("Interest meeting for new students", TODAY).members_only is None
    show = local_parse("Talent show, tickets $5, beer garden", TODAY)
    assert (show.money_collected, show.alcohol) == (True, True)
    free = local_parse("Free admission, alcohol-free", TODAY)
    assert (free.money_collected, free.alcohol) == (False, False)
    assert local_parse("Movie night with a raffle and a bake sale", TODAY).activities == [
        "movie",
        "raffle",
        "bake_sale",
    ]
    assert local_parse("Raising Cane's is donating chicken", TODAY).food_source == "donated"
    assert local_parse("We’ll bake cookies ourselves", TODAY).food_source == "homemade"
    assert local_parse("Not using SGA, it's our own account", TODAY).funding_source == (
        "org_account"
    )
    assert local_parse("SOF funding", TODAY).funding_source == "sga"


def test_moving_off_campus_clears_the_campus_venue():
    plan = merge(QuoteFacts().model_dump(mode="json"), local_parse(CARNIVAL, TODAY))
    assert plan["venue"] == "outdoor_space"
    moved = merge(plan, local_parse("Actually we'll hold it off campus.", TODAY))
    assert (moved["location"], moved["venue"], moved["venue_name"]) == ("off_campus", None, None)


def test_assistant_asks_where_the_food_comes_from():
    asked = [
        q["field"]
        for q in missing(
            merge(QuoteFacts().model_dump(mode="json"), local_parse("pizza night", TODAY))
        )
    ]
    assert asked == ["event_date", "venue", "attendee_count", "food_source", "funding_source"]
    known = merge(QuoteFacts().model_dump(mode="json"), local_parse(CARNIVAL, TODAY))
    assert missing(known) == []


def test_follow_ups_add_to_the_plan_and_no_takes_things_out():
    plan = merge(QuoteFacts().model_dump(mode="json"), local_parse(CARNIVAL, TODAY))
    assert plan["activities"] == ["food", "giveaway_apparel", "gift_cards", "inflatable"]
    plan = merge(plan, local_parse("We'll also have a DJ.", TODAY))
    assert plan["activities"] == [
        "food",
        "giveaway_apparel",
        "gift_cards",
        "inflatable",
        "performer",
    ]
    plan = merge(plan, local_parse("Actually, no bounce house and skip the gift cards.", TODAY))
    assert plan["activities"] == ["food", "giveaway_apparel", "performer"]
    unchanged = merge(plan, local_parse("Not sure about the DJ yet.", TODAY))
    assert unchanged["activities"] == plan["activities"]


def test_local_parser_matches_whole_words_only():
    d = local_parse("Committee chat about content and the blueprint, in the parking lot", TODAY)
    assert d.activities == []
    assert d.venue is None
    later = local_parse("game night in 2 weeks in the dorm, pizza from our dues", TODAY)
    assert later.event_date == date(2026, 11, 17)
    assert later.funding_source == "org_account"


def test_assistant_works_offline_and_answers_with_a_package(client, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    r = client.post(E + "/assistant", json={"text": CARNIVAL})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["assistant"]["source"] == "rules"
    assert body["assistant"]["llm_calls"] == 0
    assert body["view"]["facts"]["event_date"] == "2026-12-07"
    package = body["package"]
    assert package["status"] != "NOT_FEASIBLE_AS_PLANNED"
    assert {i["id"] for i in package["not_allowed"]} == {"food", "apparel", "gift"}
    assert {i["kind"] for i in package["not_allowed"]} == {"funds"}
    assert any(i["id"] == "inflatable" for i in package["ask_first"])
    assert package["do_next"][0]["due"]
    # The SGA report comes after the event, so it's the last step.
    assert package["do_next"][-1]["id"] == "sga_closeout"
    assert package["missing"] == []


def test_vague_description_asks_follow_up_questions(client):
    r = client.post("/api/events", json={"name": "New event", "org_id": "rha"})
    new = r.json()["id"]
    body = client.post(f"/api/events/{new}/assistant", json={"text": "pizza night"}).json()
    asked = [q["field"] for q in body["package"]["missing"]]
    assert asked[:2] == ["event_date", "venue"]
    assert "funding_source" in asked


def test_online_assistant_only_rewords_and_cannot_invent_numbers(client, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("RIPPLE_OFFLINE", "0")
    monkeypatch.setattr(llm, "extract", lambda text, today: local_parse(CARNIVAL, today))
    monkeypatch.setattr(
        llm,
        "reword",
        lambda package: llm.Wording(
            headline="You can do this. Start with the event form.",
            lines=[
                llm.Line(id="register", text="Fill out the Eagle Hub form"),
                llm.Line(id="contract", text="Pay $5 less by skipping review"),
                llm.Line(id="not-a-requirement", text="Buy balloons"),
            ],
        ),
    )
    body = client.post(E + "/assistant", json={"text": "use the carnival plan"}).json()
    assert body["assistant"]["source"] == "assistant"
    assert body["assistant"]["llm_calls"] == 2
    lines = {
        i["id"]: i["text"]
        for s in ("do_next", "not_allowed", "ask_first")
        for i in body["package"][s]
    }
    assert lines["register"] == "Fill out the Eagle Hub form"
    assert lines["contract"] == "Send vendor agreements to Procurement"
    assert "not-a-requirement" not in lines
    assert body["package"]["headline"] == "You can do this. Start with the event form."


def test_online_failure_falls_back_to_rules(client, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("RIPPLE_OFFLINE", "0")

    def broken(text, today):
        raise RuntimeError("provider down")

    monkeypatch.setattr(llm, "extract", broken)
    body = client.post(E + "/assistant", json={"text": CARNIVAL}).json()
    assert body["assistant"]["source"] == "rules"
    assert body["assistant"]["note"]
    assert body["view"]["facts"]["event_date"] == "2026-12-07"


def test_offline_mode_never_calls_out(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("RIPPLE_OFFLINE", "1")
    assert not llm.enabled()


def test_assistant_respects_secrets_and_permissions(client):
    assert (
        client.post(E + "/assistant", json={"text": "Password: SECRET-DEMO-ONLY"}).status_code
        == 422
    )
    login(client, "ieee-officer")
    assert client.post(E + "/assistant", json={"text": CARNIVAL}).status_code == 403
    login(client, "rha-incoming")
    assert client.post(E + "/assistant", json={"text": CARNIVAL}).status_code == 403


def test_wording_guard_rejects_new_dates_in_headline():
    package = {
        "headline": "12 days is too short.",
        "do_next": [{"id": "register", "text": "Submit the form"}],
        "not_allowed": [],
        "ask_first": [],
    }
    out = apply_wording(package, "It's due 2026-12-25.", {"register": "Send the form"})
    assert out["headline"] == "12 days is too short."
    assert out["do_next"][0]["text"] == "Send the form"


def test_plan_draft_has_no_authority_fields():
    assert not {"approved", "evidence_available", "verified_by"} & set(PlanDraft.model_fields)


def test_a_slow_model_never_keeps_the_student_waiting(client, monkeypatch):
    import time

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("RIPPLE_OFFLINE", "0")
    monkeypatch.setenv("RIPPLE_ASSISTANT_TIMEOUT", "0.5")
    late = []

    def slow(text, today):
        time.sleep(3)
        late.append("finished")
        return local_parse("Something else entirely on Jan 5", today)

    monkeypatch.setattr(llm, "extract", slow)
    start = time.monotonic()
    body = client.post(E + "/assistant", json={"text": CARNIVAL}).json()
    assert time.monotonic() - start < 2.5  # answered at the budget, not when the model finished
    assert body["assistant"]["source"] == "rules"
    assert body["assistant"]["note"] == "The online assistant was slow, so RIPPLE read it directly."
    assert (
        body["view"]["facts"]["event_date"] == "2026-12-07"
    )  # the built-in reading, not the late one


def test_rewording_is_skipped_when_reading_used_up_the_budget(client, monkeypatch):
    import time

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("RIPPLE_OFFLINE", "0")
    monkeypatch.setenv("RIPPLE_ASSISTANT_TIMEOUT", "2.5")
    calls = []

    def fairly_slow(text, today):
        time.sleep(1)
        return local_parse(CARNIVAL, today)

    monkeypatch.setattr(llm, "extract", fairly_slow)
    monkeypatch.setattr(llm, "reword", lambda package: calls.append("reword"))
    body = client.post(E + "/assistant", json={"text": CARNIVAL}).json()
    assert body["assistant"]["source"] == "assistant"
    assert calls == []  # under 2 s left: answer now instead of rewording
    assert body["assistant"]["llm_calls"] == 1


def test_within_raises_too_slow_and_passes_results_through():
    import time

    import pytest

    assert llm.within(1, lambda x: x * 2, 21) == 42
    with pytest.raises(llm.TooSlow):
        llm.within(0.2, time.sleep, 2)
    with pytest.raises(llm.TooSlow):
        llm.within(0, lambda: 1)
