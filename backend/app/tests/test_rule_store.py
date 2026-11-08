"""Rule versions in the database: seeding, lifecycle, effective dates, rollback and history."""

import json
from datetime import date

import pytest
from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.models import EventInstance, PolicyChange, PolicyRule, PolicySource
from app.schemas import QuoteFacts
from app.seed import initialize
from app.services.policy import rule_store as store
from app.services.policy.rule_store import PolicyStoreError
from app.services.requirements import rule_format as rf
from app.services.requirements.engine import RULES, RULES_DIR, evaluate_plan, file_rules

TODAY = date(2026, 11, 9)
ADMIN = "policy-admin"
# University-paid catering with 19% gratuity: under the published 20% limit.
PLAN = QuoteFacts(
    event_date="2026-12-07",
    location="off_campus",
    funding_source="university",
    vendor={"name": "Aramark Catering"},
    food_amount="260",
    gratuity_percent="19",
)


@pytest.fixture
def db():
    """A freshly seeded store; restored afterwards so other tests see the published rules."""
    Base.metadata.drop_all(engine)
    initialize()
    with SessionLocal() as session:
        yield session
    Base.metadata.drop_all(engine)
    initialize()


def file_data(rule_id: str) -> dict:
    return json.loads((RULES_DIR / f"{rule_id}.json").read_text(encoding="utf-8"))


def gratuity_limit(limit: int, **extra) -> dict:
    """The gratuity rule with its threshold changed: a policy edit with no Python."""
    data = file_data("gratuity")
    for cond in data["applies_when"]["all"]:
        if cond.get("fact") == "gratuity_percent":
            cond[">"] = limit
    then = data["cases"][0]["then"]
    then["amount"]["limit"] = limit
    then["summary"] = then["summary"].replace("over 20%", f"over {limit}%")
    return {**data, **extra}


def row(db, rule_id: str, version: int) -> PolicyRule:
    return db.scalar(
        select(PolicyRule).where(PolicyRule.rule_id == rule_id, PolicyRule.version == version)
    )


def gratuity_result(today=TODAY, plan=PLAN):
    return next(
        (r for r in evaluate_plan(plan, today)["requirements"] if r["id"] == "gratuity"), None
    )


def publish(db, data: dict, effective_from: date | None = None) -> PolicyRule:
    draft = store.create_draft(db, data, actor=ADMIN, note="test edit")
    store.approve(db, draft.id, actor=ADMIN, effective_from=effective_from)
    store.activate(db, draft.id, actor=ADMIN)
    db.commit()
    return draft


# Seeding


def test_seed_stores_each_file_as_an_approved_active_version(db):
    rows = list(db.scalars(select(PolicyRule)))
    assert len(rows) == len(RULES) == 23
    for r in rows:
        published = next(f for f in file_rules() if f.id == r.rule_id)
        assert (r.version, r.status, r.origin) == (published.version, "active", "seed")
        assert r.approved_by == store.SEED_ACTOR and r.approved_at and r.activated_at
        rule = store.to_rule(r)
        assert rule in file_rules()
        assert set(r.source_versions) == set(rf.cited_sources(rule))
        assert all(db.get(PolicySource, s).version == v for s, v in r.source_versions.items())
    assert [c.action for c in store.history(db)] == ["seeded"] * 23
    assert store.current_rules(db) == file_rules()


def test_reseeding_is_a_no_op(db):
    assert store.seed_from_files(db, file_rules()) == []
    initialize()
    assert db.scalar(select(PolicyRule.id).order_by(PolicyRule.id.desc())) == 23
    assert len(store.history(db)) == 23


def test_a_changed_file_needs_a_new_version_number(db):
    edited = rf.parse_rule(gratuity_limit(18))  # still version 1
    with pytest.raises(PolicyStoreError, match="needs a new version number"):
        store.seed_from_files(db, [edited])
    redated = rf.parse_rule({**file_data("gift"), "effective_from": "2026-09-01"})
    with pytest.raises(PolicyStoreError, match="needs a new version number"):
        store.seed_from_files(db, [redated])


def test_a_new_file_version_is_seeded_and_takes_over_from_its_date(db):
    v2 = rf.parse_rule(gratuity_limit(18, version=2, effective_from="2026-12-01"))
    (added,) = store.seed_from_files(db, [v2])
    db.commit()
    assert (added.previous_id, added.status) == (row(db, "gratuity", 1).id, "active")
    assert gratuity_result() is None  # 19% is under the old 20% limit today
    assert gratuity_result(date(2026, 12, 1))["amount"] == "2.60"


# Drafts and approval


def test_a_draft_or_approved_version_never_runs(db):
    draft = store.create_draft(db, gratuity_limit(18), actor=ADMIN)
    db.commit()
    assert (draft.version, draft.status) == (2, "draft")
    assert draft.previous_id == row(db, "gratuity", 1).id
    assert gratuity_result() is None
    store.approve(db, draft.id, actor=ADMIN, note="Matches the new form")
    db.commit()
    assert draft.status == "approved" and draft.approved_by == ADMIN
    assert gratuity_result() is None


@pytest.mark.parametrize("actor", ["", "  ", "ai:openrouter/free", "AI:model", "policy_data"])
def test_only_a_named_human_approves(db, actor):
    draft = store.create_draft(db, gratuity_limit(18), actor=ADMIN)
    with pytest.raises(PolicyStoreError, match="named human"):
        store.approve(db, draft.id, actor=actor)
    assert draft.status == "draft"


def test_ai_drafts_are_labelled_and_humans_cannot_pose_as_ai(db):
    ai = store.create_draft(db, gratuity_limit(18), actor="ai:test-model", origin="ai")
    assert (ai.origin, ai.created_by) == ("ai", "ai:test-model")
    with pytest.raises(PolicyStoreError, match="matching named actor"):
        store.create_draft(db, gratuity_limit(18), actor=ADMIN, origin="ai")
    with pytest.raises(PolicyStoreError, match="matching named actor"):
        store.create_draft(db, gratuity_limit(18), actor="ai:test-model")
    with pytest.raises(PolicyStoreError, match="origin"):
        store.create_draft(db, gratuity_limit(18), actor=ADMIN, origin="seed")


@pytest.mark.parametrize(
    "change",
    [
        {"id": "brand_new_rule"},  # rule IDs are a fixed catalog
        {"applies_when": {"fact": "unregistered_fact", "is": True}},
        {"applies_when": {"fact": "gratuity_percent", "~=": 20}},
        {"primary_source": "made-up-source"},
        {"cases": []},
    ],
)
def test_invalid_drafts_are_refused(db, change):
    with pytest.raises(PolicyStoreError):
        store.create_draft(db, {**file_data("gratuity"), **change}, actor=ADMIN)
    assert db.scalar(select(PolicyRule).where(PolicyRule.status == "draft")) is None


def test_lifecycle_keys_in_a_draft_are_ignored(db):
    data = gratuity_limit(18, version=99, status="active")
    draft = store.create_draft(db, data, actor=ADMIN)
    assert (draft.version, draft.status) == (2, "draft")
    assert "status" not in draft.definition and "version" not in draft.definition


def test_reject_needs_a_reason_and_is_final(db):
    draft = store.create_draft(db, gratuity_limit(18), actor=ADMIN)
    with pytest.raises(PolicyStoreError, match="reason"):
        store.reject(db, draft.id, actor=ADMIN, note=" ")
    store.reject(db, draft.id, actor=ADMIN, note="Misreads the form")
    with pytest.raises(PolicyStoreError, match="is rejected"):
        store.approve(db, draft.id, actor=ADMIN)
    with pytest.raises(PolicyStoreError, match="is rejected"):
        store.activate(db, draft.id, actor=ADMIN)


def test_approval_is_refused_when_a_cited_source_changed(db):
    draft = store.create_draft(db, gratuity_limit(18), actor=ADMIN)
    db.get(PolicySource, "food-form-gratuity").version = "2027-01-15"
    with pytest.raises(PolicyStoreError, match="food-form-gratuity"):
        store.approve(db, draft.id, actor=ADMIN)


def test_only_approved_versions_activate(db):
    draft = store.create_draft(db, gratuity_limit(18), actor=ADMIN)
    with pytest.raises(PolicyStoreError, match="expected approved"):
        store.activate(db, draft.id, actor=ADMIN)


# Effective dates


def test_an_admin_threshold_edit_runs_only_from_its_effective_date(db):
    v2 = publish(db, gratuity_limit(18), effective_from=date(2026, 12, 1))
    assert v2.status == "active" and row(db, "gratuity", 1).status == "active"
    # Before Dec 1 the published 20% rule still governs; from Dec 1 the 18% version does.
    assert gratuity_result(date(2026, 11, 30)) is None
    after = gratuity_result(date(2026, 12, 1))
    assert after["amount"] == "2.60"  # 1% of $260 over the new 18% limit
    assert after["summary"] == (
        "The quote adds 19% gratuity. Anything over 18% needs written justification."
    )
    # Every other rule's output is exactly what the published files give.
    day = date(2026, 12, 1)
    others = [r for r in evaluate_plan(PLAN, day)["requirements"] if r["id"] != "gratuity"]
    published = evaluate_plan(PLAN, day, rules=file_rules())["requirements"]
    assert others == [r for r in published if r["id"] != "gratuity"]


def test_activation_retires_versions_dated_on_or_after_it(db):
    later = publish(db, gratuity_limit(18), effective_from=date(2027, 1, 1))
    sooner = publish(db, gratuity_limit(15), effective_from=date(2026, 12, 1))
    assert later.status == "retired" and sooner.status == "active"
    assert row(db, "gratuity", 1).status == "active"  # still governs before Dec 1
    assert gratuity_result(date(2027, 2, 1))["amount"] == "10.40"  # 4% over 15%
    actions = [(c.version, c.action) for c in store.history(db, "gratuity")]
    assert actions[-2:] == [(2, "superseded"), (3, "activated")]


def test_activation_that_breaks_the_rule_set_is_refused(db):
    # Moving food after gratuity would make gratuity read a flag no earlier rule sets.
    data = {**file_data("food"), "order": 75}
    draft = store.create_draft(db, data, actor=ADMIN)
    store.approve(db, draft.id, actor=ADMIN)
    with pytest.raises(PolicyStoreError, match="university_food_ok"):
        store.activate(db, draft.id, actor=ADMIN)
    assert draft.status == "approved"


# Rollback and retirement


def test_rollback_restores_the_previous_version_with_an_audit_trail(db):
    v2 = publish(db, gratuity_limit(18), effective_from=date(2026, 11, 1))
    assert gratuity_result()["amount"] == "2.60"
    with pytest.raises(PolicyStoreError, match="reason"):
        store.rollback(db, "gratuity", 1, actor=ADMIN, note="")
    with pytest.raises(PolicyStoreError, match="named human"):
        store.rollback(db, "gratuity", 1, actor="ai:model", note="undo")
    restored = store.rollback(db, "gratuity", 1, actor=ADMIN, note="Form not yet in force")
    db.commit()
    assert (restored.version, restored.status, v2.status) == (1, "active", "retired")
    assert gratuity_result() is None
    trail = [(c.version, c.action, c.actor, c.note) for c in store.history(db, "gratuity")]
    assert trail[-2:] == [
        (2, "rolled_back", ADMIN, None),
        (1, "restored", ADMIN, "Form not yet in force"),
    ]
    assert store.history(db, "gratuity")[-1].detail == {"retired_versions": [2]}


def test_rollback_can_return_to_a_retired_version(db):
    publish(db, gratuity_limit(18), effective_from=date(2026, 11, 1))
    v3 = publish(db, gratuity_limit(15), effective_from=date(2026, 11, 1))
    assert row(db, "gratuity", 2).status == "retired"  # superseded by v3
    store.rollback(db, "gratuity", 2, actor=ADMIN, note="15% was a typo")
    db.commit()
    assert (row(db, "gratuity", 2).status, v3.status) == ("active", "retired")
    assert gratuity_result()["amount"] == "2.60"


def test_rollback_targets_must_have_been_active(db):
    draft = store.create_draft(db, gratuity_limit(18), actor=ADMIN)
    store.approve(db, draft.id, actor=ADMIN)
    with pytest.raises(PolicyStoreError, match="never active"):
        store.rollback(db, "gratuity", 2, actor=ADMIN, note="x")
    with pytest.raises(PolicyStoreError, match="already the current"):
        store.rollback(db, "gratuity", 1, actor=ADMIN, note="x")
    with pytest.raises(PolicyStoreError, match="no version 7"):
        store.rollback(db, "gratuity", 7, actor=ADMIN, note="x")


def test_retiring_a_rule_others_depend_on_is_refused(db):
    police = row(db, "police", 1)
    with pytest.raises(PolicyStoreError, match="police_paid"):
        store.retire(db, police.id, actor=ADMIN, note="Rescinded")
    assert police.status == "active"
    gift = row(db, "gift", 1)
    store.retire(db, gift.id, actor=ADMIN, note="Rescinded")
    db.commit()
    plan = PLAN.model_copy(update={"gift_card_amount": "50"})
    assert all(r["id"] != "gift" for r in evaluate_plan(plan, TODAY)["requirements"])
    assert evaluate_plan(plan, TODAY)["telemetry_rules"] == 22


# Integrity


def test_tampered_definitions_are_refused(db):
    store.current_rules(db)  # the process has loaded and verified the published rules
    gift = row(db, "gift", 1)
    gift.definition = {**gift.definition, "title": "Edited in the database"}
    db.commit()
    # The running process keeps evaluating the content it verified when it loaded...
    plan = PLAN.model_copy(update={"gift_card_amount": "50"})
    titles = {r["id"]: r["title"] for r in evaluate_plan(plan, TODAY)["requirements"]}
    assert titles["gift"] == "Gift cards"
    # ...and refuses to load the edited row (on restart or after any change to the active set).
    store._cache = None
    with pytest.raises(PolicyStoreError, match="checksum"):
        evaluate_plan(plan, TODAY)


def test_evaluation_without_any_active_rule_fails_closed(db):
    for r in db.scalars(select(PolicyRule)):
        r.status = "retired"
    db.commit()
    with pytest.raises(PolicyStoreError, match="no active policy rules"):
        evaluate_plan(PLAN, TODAY)


def test_versions_are_immutable_rows_with_previous_references(db):
    v2 = publish(db, gratuity_limit(18), effective_from=date(2026, 12, 1))
    v3 = publish(db, gratuity_limit(15), effective_from=date(2027, 1, 1))
    assert (v2.previous_id, v3.previous_id) == (row(db, "gratuity", 1).id, v2.id)
    assert v2.checksum == store.checksum(v2.definition) != row(db, "gratuity", 1).checksum
    assert db.scalar(select(EventInstance).where(EventInstance.id == 1)) is not None


# API


def test_policies_endpoint_shows_version_states(client):
    with SessionLocal() as session:
        publish(session, gratuity_limit(18), effective_from=date(2027, 1, 1))
    try:
        body = client.get("/api/policies").json()
        states = {(r["rule_id"], r["version"]): r["state"] for r in body["rules"]}
        assert body["today"] == "2026-11-09"
        assert states[("gratuity", 1)] == "in_effect"
        assert states[("gratuity", 2)] == "scheduled"
        assert sum(s == "in_effect" for s in states.values()) == 23
        with SessionLocal() as session:
            actions = [c.action for c in session.scalars(select(PolicyChange))]
        assert actions[-3:] == ["drafted", "approved", "activated"]
    finally:
        Base.metadata.drop_all(engine)
        initialize()


def test_the_published_files_are_valid_on_every_date_they_govern():
    assert store.check_active_set(file_rules()) == []


def test_a_rule_cannot_take_effect_before_the_rule_that_sets_its_flag():
    # Found while building the store: gratuity and tax read `university_food_ok`, which only the
    # food rule sets, so they can't be in effect before food is.
    early = rf.parse_rule({**file_data("gratuity"), "effective_from": "2025-09-07"})
    rules = [early if r.id == "gratuity" else r for r in file_rules()]
    # Every date the set changes on before food takes effect (2026-08-01) is reported.
    assert store.check_active_set(rules) == [
        f"from {day}: rule 'gratuity' reads flag 'university_food_ok' but no rule ordered "
        "before it sets it"
        for day in ("2025-09-07", "2026-03-01", "2026-05-13")
    ]
