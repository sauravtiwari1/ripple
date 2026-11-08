"""Policy review API: reviewer-only access, impact preview, approval, rejection and rollback."""

import json

import pytest
from sqlalchemy import delete, select

from app.db import Base, SessionLocal, engine
from app.models import Membership, Organization, PolicyChange, PolicyRule, User, WorkflowTask
from app.seed import initialize
from app.services.requirements.engine import file_rules

E = "/api/events/1"
REVIEWER = "policy-admin"
STUDENT_ROLES = ["rha-treasurer", "rha-advisor", "rha-incoming", "ieee-officer"]


@pytest.fixture(autouse=True)
def restore_published_rules():
    """Leave the published rule set for the tests that follow."""
    yield
    Base.metadata.drop_all(engine)
    initialize()


def sign_in(client, user_id):
    assert client.post("/api/demo/session", json={"user_id": user_id}).status_code == 200


def definition(client, rule_id):
    detail = client.get(f"/api/policy/rules/{rule_id}").json()
    return next(v for v in detail["versions"] if v["state"] == "in_effect")["definition"]


def three_week_register(client) -> dict:
    """LSI shortens the special-event minimum from 4 weeks to 3: a data edit, no Python."""
    data = definition(client, "register")
    for case in data["cases"]:
        lead = case["then"].get("lead")
        if lead and lead["days"] == 28:
            lead["days"], lead["note"] = 21, "3-week minimum from submission (LSI)"
    return data


def draft(client, data, **extra) -> int:
    r = client.post(f"/api/policy/rules/{data['id']}/drafts", json={"definition": data, **extra})
    assert r.status_code == 200, r.text
    return r.json()["version_id"]


def preview(client, version_id, **body) -> dict:
    r = client.post(f"/api/policy/versions/{version_id}/preview", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def store_state():
    with SessionLocal() as db:
        return (
            [
                (r.rule_id, r.version, r.status, r.effective_from)
                for r in db.scalars(select(PolicyRule))
            ],
            db.query(PolicyChange).count(),
            [(t.key, t.status, t.due_date) for t in db.scalars(select(WorkflowTask))],
        )


# Access


@pytest.mark.parametrize("user_id", STUDENT_ROLES)
def test_only_the_policy_reviewer_reaches_policy_review(client, user_id):
    sign_in(client, user_id)
    digest = "0" * 64
    for method, path, body in [
        ("get", "/api/policy/rules", None),
        ("get", "/api/policy/rules/register", None),
        ("post", "/api/policy/rules/register/drafts", {"definition": {"id": "register"}}),
        ("post", "/api/policy/versions/1/preview", {}),
        ("post", "/api/policy/versions/1/approve", {"preview_digest": digest}),
        ("post", "/api/policy/versions/1/publish", {"preview_digest": digest}),
        ("post", "/api/policy/versions/1/reject", {"note": "no"}),
        ("post", "/api/policy/rules/register/rollback/preview", {"to_version": 1}),
        ("post", "/api/policy/rules/register/rollback", {"to_version": 1, "note": "x",
                                                          "preview_digest": digest}),
    ]:  # fmt: skip
        r = getattr(client, method)(path, **({} if body is None else {"json": body}))
        assert r.status_code == 403, (path, r.status_code)


def test_client_supplied_roles_cannot_grant_review(client):
    r = client.post(
        "/api/demo/session",
        json={"user_id": "rha-advisor", "role": "policy_admin", "org_id": "usm-policy"},
    )
    assert r.status_code == 200
    assert client.get("/api/policy/rules").status_code == 403


def test_the_reviewer_cannot_open_student_events(client):
    sign_in(client, REVIEWER)
    assert client.get("/api/events").json() == []
    assert client.get(E).status_code == 403
    me = client.get("/api/me").json()
    assert [(m["org_id"], m["role"]) for m in me["memberships"]] == [("usm-policy", "policy_admin")]


def test_existing_databases_gain_the_reviewer_without_losing_data(client):
    with SessionLocal() as db:
        db.execute(delete(Membership).where(Membership.user_id == REVIEWER))
        db.execute(delete(User).where(User.id == REVIEWER))
        db.execute(delete(Organization).where(Organization.id == "usm-policy"))
        db.commit()
    before = client.get(E).json()["name"]
    initialize()
    sign_in(client, REVIEWER)
    assert client.get("/api/policy/rules").status_code == 200
    sign_in(client, "rha-treasurer")
    assert client.get(E).json()["name"] == before == "Fall Fest Carnival"


# Reading


def test_overview_lists_every_rule_in_effect(client):
    sign_in(client, REVIEWER)
    body = client.get("/api/policy/rules").json()
    assert body["today"] == "2026-11-09"
    assert len(body["rules"]) == 23
    assert [r["order"] for r in body["rules"]] == sorted(r["order"] for r in body["rules"])
    published = {r.id: r.version for r in file_rules()}
    assert all(
        r["in_effect_version"] == published[r["rule_id"]] and r["drafts"] == 0
        for r in body["rules"]
    )
    detail = client.get("/api/policy/rules/register").json()
    assert [(v["version"], v["state"]) for v in detail["versions"]] == [(2, "in_effect")]
    assert detail["history"][0]["action"] == "seeded"
    assert any(p["id"] == "ppm-special-event" and p["passage"] for p in detail["passages"])
    assert client.get("/api/policy/rules/not_a_rule").status_code == 404


# The acceptance flow: edit a threshold, preview, approve, see events change, roll back


def test_threshold_edit_preview_approve_and_rollback(client):
    sign_in(client, REVIEWER)
    version_id = draft(client, three_week_register(client), note="LSI shortened the minimum")
    before = store_state()
    p = preview(client, version_id)
    assert store_state() == before  # previewing changes nothing

    assert (p["kind"], p["version"], p["compared_with_version"]) == ("activate", 3, 2)
    assert p["diff"] == [
        {"path": "cases[special event on campus].then.lead.days", "before": 28, "after": 21},
        {
            "path": "cases[special event on campus].then.lead.note",
            "before": "4-week minimum from submission (LSI)",
            "after": "3-week minimum from submission (LSI)",
        },
        # The not-yet-confirmed case plans for the same minimum, so it changes with it.
        {"path": "cases[special event not ruled out].then.lead.days", "before": 28, "after": 21},
        {
            "path": "cases[special event not ruled out].then.lead.note",
            "before": "4-week minimum until it's confirmed not to be a special event (LSI)",
            "after": "3-week minimum from submission (LSI)",
        },
    ]
    assert p["definition_before"]["cases"] != p["definition_after"]["cases"]
    assert {s["id"] for s in p["passages"]} >= {"ppm-special-event"}
    impact = p["impact"]
    # Fall Fest, and IEEE's blank event (nothing answered yet, so not ruled out as special).
    assert (impact["events_checked"], impact["events_affected"], impact["problems"]) == (2, 2, [])
    event = next(e for e in impact["events"] if e["event_name"] == "Fall Fest Carnival")
    assert (event["event_name"], event["org_name"]) == (
        "Fall Fest Carnival",
        "Residence Hall Association",
    )
    (change,) = event["requirements"]
    assert change["rule_id"] == "register"
    assert change["fields"]["due_date"] == {"before": "2026-11-04", "after": "2026-11-11"}
    assert change["fields"]["late"] == {"before": True, "after": False}
    assert event["feasibility"]["status"]["before"] == "NOT_FEASIBLE_AS_PLANNED"
    assert event["tasks"]["changed"] == [
        {"key": "register", "fields": {"due": {"before": "2026-11-04", "after": "2026-11-11"}}}
    ]

    r = client.post(
        f"/api/policy/versions/{version_id}/approve",
        json={"preview_digest": p["digest"], "note": "Matches LSI's new handbook"},
    )
    assert r.status_code == 200, r.text
    assert [(v["version"], v["state"]) for v in r.json()["versions"]] == [
        (3, "in_effect"),
        (2, "superseded"),
    ]
    assert [h["action"] for h in r.json()["history"]][:3] == ["activated", "approved", "drafted"]
    assert r.json()["history"][0]["actor"] == REVIEWER

    # Students see the new policy on their next view; RIPPLE itself approved nothing for them.
    sign_in(client, "rha-treasurer")
    analysis = client.get(E).json()["analysis"]
    register = next(x for x in analysis["requirements"] if x["id"] == "register")
    assert (register["due_date"], register["lead_days"]) == ("2026-11-11", 21)
    assert analysis["feasibility"]["status"] != "NOT_FEASIBLE_AS_PLANNED"

    sign_in(client, REVIEWER)
    rp = client.post("/api/policy/rules/register/rollback/preview", json={"to_version": 2}).json()
    assert rp["kind"] == "rollback" and rp["compared_with_version"] == 3
    assert rp["impact"]["events"][0]["requirements"][0]["fields"]["lead_days"] == {
        "before": 21,
        "after": 28,
    }
    r = client.post(
        "/api/policy/rules/register/rollback",
        json={"to_version": 2, "note": "Handbook change postponed", "preview_digest": rp["digest"]},
    )
    assert r.status_code == 200, r.text
    assert [(v["version"], v["state"]) for v in r.json()["versions"]] == [
        (3, "retired"),
        (2, "in_effect"),
    ]
    assert r.json()["history"][0]["note"] == "Handbook change postponed"
    sign_in(client, "rha-treasurer")
    assert client.get(E).json()["analysis"]["feasibility"]["status"] == "NOT_FEASIBLE_AS_PLANNED"


def test_approval_must_quote_the_current_preview(client):
    sign_in(client, REVIEWER)
    version_id = draft(client, three_week_register(client))
    p = preview(client, version_id)
    approve = f"/api/policy/versions/{version_id}/approve"
    stale = client.post(approve, json={"preview_digest": "0" * 64})
    assert stale.status_code == 409 and "Preview again" in stale.json()["detail"]
    # Approving for another date than the one previewed is a different decision.
    other_day = client.post(
        approve, json={"preview_digest": p["digest"], "effective_from": "2027-01-04"}
    )
    assert other_day.status_code == 409
    # So is approving after the facts of an affected event changed.
    sign_in(client, "rha-treasurer")
    e = client.get(E).json()
    moved = {**e["facts"], "event_date": "2026-12-20"}
    r = client.post(
        E + "/simulate",
        json={"facts": moved, "confirmed": True, "expected_revision": e["revision"]},
    )
    assert r.status_code == 200, r.text
    sign_in(client, REVIEWER)
    assert client.post(approve, json={"preview_digest": p["digest"]}).status_code == 409
    statuses = {v["version"]: v["status"] for v in client.get(
        "/api/policy/rules/register").json()["versions"]}  # fmt: skip
    assert statuses == {2: "active", 3: "draft"}


def test_a_future_dated_approval_waits_for_its_date(client):
    sign_in(client, REVIEWER)
    version_id = draft(client, three_week_register(client))
    p = preview(client, version_id, effective_from="2026-11-20")
    assert (p["effective_from"], p["impact"]["as_of"]) == ("2026-11-20", "2026-11-20")
    r = client.post(
        f"/api/policy/versions/{version_id}/approve",
        json={"preview_digest": p["digest"], "effective_from": "2026-11-20"},
    )
    assert r.status_code == 200, r.text
    states = {v["version"]: v["state"] for v in r.json()["versions"]}
    assert states == {3: "scheduled", 2: "in_effect"}
    sign_in(client, "rha-treasurer")
    register = next(x for x in client.get(E).json()["analysis"]["requirements"]
                    if x["id"] == "register")  # fmt: skip
    assert register["lead_days"] == 28  # today is still Nov 9


def test_approving_without_publishing_then_publishing(client):
    sign_in(client, REVIEWER)
    version_id = draft(client, three_week_register(client))
    p = preview(client, version_id)
    r = client.post(
        f"/api/policy/versions/{version_id}/approve",
        json={"preview_digest": p["digest"], "publish": False},
    )
    assert {v["version"]: v["state"] for v in r.json()["versions"]}[3] == "approved"
    p = preview(client, version_id)
    r = client.post(
        f"/api/policy/versions/{version_id}/publish", json={"preview_digest": p["digest"]}
    )
    assert r.status_code == 200, r.text
    assert {v["version"]: v["state"] for v in r.json()["versions"]}[3] == "in_effect"


def test_reject_needs_a_reason_and_is_recorded(client):
    sign_in(client, REVIEWER)
    version_id = draft(client, three_week_register(client))
    reject = f"/api/policy/versions/{version_id}/reject"
    assert client.post(reject, json={"note": ""}).status_code == 422
    r = client.post(reject, json={"note": "Not what the handbook says"})
    assert r.status_code == 200
    assert r.json()["versions"][0]["state"] == "rejected"
    assert r.json()["history"][0]["note"] == "Not what the handbook says"
    p = client.post(f"/api/policy/versions/{version_id}/preview", json={})
    assert p.status_code == 409  # a rejected version can't be previewed for activation


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"id": "gift"}, 409),  # a draft revises the rule it is filed under
        ({"applies_when": {"fact": "attendee_count", "~=": 1}}, 409),  # no new operators
        ({"applies_when": {"fact": "invented_fact", "is": True}}, 409),  # no new facts
        ({"primary_source": "made-up"}, 409),
    ],
)
def test_invalid_drafts_are_refused(client, change, status):
    sign_in(client, REVIEWER)
    data = {**definition(client, "register"), **change}
    r = client.post("/api/policy/rules/register/drafts", json={"definition": data})
    assert r.status_code == status, r.text
    assert client.get("/api/policy/rules/register").json()["versions"][0]["version"] == 2


def test_a_change_that_breaks_the_rule_set_shows_problems_and_cannot_be_approved(client):
    sign_in(client, REVIEWER)
    food = {**definition(client, "food"), "order": 75}  # after gratuity, which reads its flag
    version_id = draft(client, food)
    p = preview(client, version_id)
    assert p["impact"]["problems"] and p["impact"]["events"] == []
    assert any("university_food_ok" in x for x in p["impact"]["problems"])
    r = client.post(
        f"/api/policy/versions/{version_id}/approve", json={"preview_digest": p["digest"]}
    )
    assert r.status_code == 409


def test_a_preview_never_carries_private_knowledge_or_documents(client):
    sign_in(client, REVIEWER)
    version_id = draft(client, three_week_register(client))
    text = json.dumps(preview(client, version_id))
    with SessionLocal() as db:
        from app.models import Guidance

        answers = [g.answer for g in db.scalars(select(Guidance))]
    assert answers and not any(a in text for a in answers)
    for private in ('"guidance"', '"facts"', '"documents"', "rha_quote.pdf", "provenance"):
        assert private not in text


# Diff and count helpers


def test_definition_diff_uses_readable_paths():
    from app.services.policy.impact import definition_diff

    before = {"title": "A", "cases": [{"label": "x", "then": {"sources": ["s1"]}}]}
    after = {"title": "A", "cases": [{"label": "x", "then": {"sources": ["s1", "s2"]}},
                                     {"label": "y", "then": {}}]}  # fmt: skip
    assert definition_diff(before, after) == [
        {"path": "cases[x].then.sources[1]", "before": None, "after": "s2"},
        {"path": "cases[y].label", "before": None, "after": "y"},
        {"path": "cases[y].then", "before": None, "after": {}},
    ]
    assert definition_diff(after, after) == []
    assert definition_diff(None, {"a": 1}) == [{"path": "a", "before": None, "after": 1}]


def test_added_and_removed_requirements_count_for_what_they_carry():
    from app.services.policy.impact import _counts, requirement_changes

    req = {"id": "gift", "verdict": "NOT_WITH_FUNDS", "due_date": None, "money_bucket": "x"}
    dated = {"id": "register", "verdict": "ACTION", "due_date": "2026-11-11", "money_bucket": None}
    changes = requirement_changes([req], [dated])
    assert [c["change"] for c in changes] == ["removed", "added"]
    assert _counts(changes) == {"verdicts": 2, "deadlines": 1, "money": 1}
