from datetime import date

from app.services.assistant import llm
from app.services.assistant.package import apply_wording
from app.services.assistant.parser import PlanDraft, local_parse
from app.tests.conftest import login

E = "/api/events/1"
TODAY = date(2026, 11, 3)
CARNIVAL = (
    "Fall Fest Carnival on the lawn Dec 1, about 120 students and families. Food from "
    "Pine & Plate, free t-shirts, gift card prizes and a bounce house. It's a larger "
    "event paid with SGA funds."
)


def test_local_parser_reads_a_plain_description():
    d = local_parse(CARNIVAL, TODAY)
    assert d.event_date == date(2026, 12, 1)
    assert (d.venue, d.scale, d.attendee_count) == ("outdoor_space", "large", 120)
    assert d.outside_guests is True
    assert d.funding_source == "university"
    assert d.activities == ["food", "giveaway_apparel", "gift_cards", "inflatable"]
    assert d.vendor_name == "Pine & Plate"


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
    assert body["view"]["facts"]["event_date"] == "2026-12-01"
    package = body["package"]
    assert package["status"] != "NOT_FEASIBLE_AS_PLANNED"
    assert {i["id"] for i in package["not_allowed"]} == {"apparel", "gift"}
    assert any(i["id"] == "inflatable" for i in package["ask_first"])
    assert package["do_next"][0]["due"]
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
                llm.Line(id="tax", text="Pay $5 less by skipping tax"),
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
    assert lines["tax"] == "Ask the vendor to remove sales tax"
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
    assert body["view"]["facts"]["event_date"] == "2026-12-01"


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
