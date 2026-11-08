"""Acceptance criteria from the policy-engine brief, and its final-goal workflow, end to end.

"USM updates a policy threshold. RIPPLE detects the change, the LLM proposes a structured rule
update with an exact source quotation, the advisor reviews its impact on existing events, and
approves it. The updated rule takes effect without changing Python code. Students continue
receiving deterministic policy evaluations without any LLM calls."

Criteria 2 (the original 112 tests) and 4 (the existing demo) are checked outside pytest:
`python scripts/check_baseline_tests.py` and the Playwright suite. See docs/ACCEPTANCE.md.
"""

import hashlib
import json
import re
import socket
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from app.db import SessionLocal
from app.models import PolicyRule
from app.seed import HERO_DATE
from app.services.assistant import llm
from app.services.policy import proposals, rule_store
from app.services.policy.proposals import RuleProposal
from app.services.requirements.engine import CITATIONS, RULES, file_rules
from app.tests.conftest import login
from app.tests.test_api import confirm
from app.tests.test_policy_equivalence import GOLDEN_DIGEST, digest
from app.tests.test_policy_watcher import SGA, sga_page

APP = Path(__file__).resolve().parents[1]
E = "/api/events/1"
OLD = CITATIONS["sof-closeout"][3]
NEW = OLD.replace("two weeks", "three weeks")


def python_fingerprint() -> str:
    """SHA-256 over every Python source file in the app: proves no code changed."""
    h = hashlib.sha256()
    for path in sorted(APP.rglob("*.py")):
        if "__pycache__" not in path.parts:
            h.update(str(path.relative_to(APP)).encode())
            h.update(path.read_bytes())
    return h.hexdigest()


def requirement(view: dict, rule_id: str) -> dict | None:
    return next((r for r in view["analysis"]["requirements"] if r["id"] == rule_id), None)


# 1. All 23 existing rules are represented by the new architecture.


def test_criterion_1_every_rule_is_a_stored_decision_table(client):
    with SessionLocal() as db:
        rows = list(db.scalars(select(PolicyRule).where(PolicyRule.status == "active")))
        assert sorted(r.rule_id for r in rows) == sorted(RULES)
        assert len(rows) == 23 and all(r.definition["cases"] for r in rows)
        assert rule_store.current_rules(db) == file_rules()
    telemetry = client.post(E + "/analyze").json()["telemetry"]
    assert telemetry["rules_evaluated"] == 23
    assert sorted(telemetry["rule_versions"]) == sorted(RULES)


# 3. Generated event plans produce equivalent outputs under both engines.


def test_criterion_3_outputs_match_the_original_engine_on_6000_plans():
    # Matched the original engine exactly until the old code was removed (ORIGINAL_ENGINE_DIGEST);
    # GOLDEN_DIGEST adds only the deliberate, plan-by-plan-verified corrections listed in
    # test_policy_equivalence.py.
    assert digest() == GOLDEN_DIGEST


# 5-10 and the final goal, as one workflow through the API.


def test_final_goal_workflow(client, monkeypatch, tmp_path):
    code_before = python_fingerprint()

    # An existing SGA-funded event: receipts and report are due two weeks after it.
    confirm(client, funding_source="sga")
    closeout = requirement(client.get(E).json(), "sga_closeout")
    two_weeks = str(HERO_DATE + timedelta(days=14))
    assert (closeout["due_date"], closeout["lead_days"]) == (two_weeks, 14)

    # 8. The policy watcher detects a change to a stored policy document.
    page = tmp_path / "sga.html"
    page.write_bytes(sga_page().content)
    (tmp_path / "manifest.json").write_text(json.dumps({SGA: "sga.html"}))
    monkeypatch.setenv("RIPPLE_POLICY_PAGES_DIR", str(tmp_path))
    login(client, "policy-admin")
    assert client.post("/api/policy/sources/check").json()["tasks"] == []  # first reading
    page.write_bytes(sga_page(replace={OLD: NEW}).content)  # USM updates the threshold
    checked = client.post("/api/policy/sources/check").json()
    (task,) = checked["tasks"]
    assert "sga_closeout" in task["rule_ids"]
    assert any("three weeks" in s["after"] for s in task["changes"]["modified"])

    # 9. The LLM proposes a structured rule update with an exact source quotation. A stand-in
    # model answers from what it is sent: it quotes the changed sentence from the prompt itself.
    sent = []

    def model(prompt):
        sent.append(prompt)
        text = prompt[1]["content"]
        quote = re.search(r"Copies of all receipts[^\"]*three weeks following the event\.", text)
        assert quote, "the changed sentence must be in the prompt"
        with SessionLocal() as db:
            d = json.loads(
                json.dumps(rule_store.in_effect(db, HERO_DATE)["sga_closeout"].definition)
            )
        then = d["cases"][0]["then"]
        then["lead"] = {"days": 21, "basis": "after_event", "note": "3 weeks after the event"}
        then["summary"] = then["summary"].replace("two weeks", "three weeks")
        d["description"] = d["description"].replace("two weeks", "three weeks")
        return RuleProposal(
            outcome="proposal",
            summary="SGA now allows three weeks for receipts after the event.",
            definition=d,
            quotes=[{"source_id": "sof-closeout", "text": quote.group(0)}],
        )

    monkeypatch.setattr(proposals, "available", lambda: True)
    monkeypatch.setattr(proposals, "ask_openrouter", model)
    asked = client.post(
        "/api/policy/rules/sga_closeout/proposals", json={"task_id": task["id"]}
    ).json()
    proposal = asked["proposal"]
    assert proposal["outcome"] == "proposal" and proposal["validated"] is True
    assert proposal["checks"]["problems"] == [] and proposal["checks"]["warnings"] == []
    assert {"path": "cases[SGA pays].then.lead.days", "before": 14, "after": 21} in proposal["diff"]
    assert "Fall Fest" not in json.dumps(sent)  # the model never sees events

    # Nothing has changed for students yet: a proposal is not a rule.
    login(client, "rha-treasurer")
    assert requirement(client.get(E).json(), "sga_closeout")["due_date"] == two_weeks
    login(client, "policy-admin")

    # 6. The review screen shows the consequences: the impact on existing events.
    drafted = client.post(f"/api/policy/proposals/{proposal['id']}/draft", json={}).json()
    version_id = drafted["version_id"]
    preview = client.post(f"/api/policy/versions/{version_id}/preview", json={}).json()
    (event,) = preview["impact"]["events"]
    assert event["event_name"] == "Fall Fest Carnival"
    (change,) = event["requirements"]
    three_weeks = str(HERO_DATE + timedelta(days=21))
    assert change["fields"]["due_date"] == {"before": two_weeks, "after": three_weeks}

    # 7. A human approves it (and only a human can).
    with SessionLocal() as db:
        try:
            rule_store.approve(db, version_id, actor="ai:any-model")
            raise AssertionError("an AI identity must not approve")
        except rule_store.PolicyStoreError:
            db.rollback()
    approved = client.post(
        f"/api/policy/versions/{version_id}/approve",
        json={"preview_digest": preview["digest"], "note": "Matches the SOF page"},
    ).json()
    v2 = next(v for v in approved["versions"] if v["version"] == 2)
    assert (v2["state"], v2["origin"], v2["approved_by"]) == ("in_effect", "ai", "policy-admin")

    # 5. It takes effect without changing Python code, and
    # 10. students get it from deterministic evaluation with every AI and network path blocked.
    assert python_fingerprint() == code_before
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args[:1])
        raise OSError("network blocked")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(llm, "_client", lambda: attempts.append("model") or 1 / 0)
    login(client, "rha-treasurer")
    student = client.get(E).json()
    closeout = requirement(student, "sga_closeout")
    assert (closeout["due_date"], closeout["lead_days"]) == (three_weeks, 21)
    telemetry = client.post(E + "/analyze").json()["telemetry"]
    assert telemetry["llm_calls"] == 0 and telemetry["rule_versions"]["sga_closeout"] == 2
    assert attempts == []
    monkeypatch.undo()  # network patches off for the rest of the workflow

    # 7. ...and can roll it back, with a reason, after previewing the rollback.
    login(client, "policy-admin")
    rollback = client.post(
        "/api/policy/rules/sga_closeout/rollback/preview", json={"to_version": 1}
    ).json()
    done = client.post(
        "/api/policy/rules/sga_closeout/rollback",
        json={
            "to_version": 1,
            "note": "SGA postponed the change",
            "preview_digest": rollback["digest"],
        },
    )
    assert done.status_code == 200, done.text
    login(client, "rha-treasurer")
    assert requirement(client.get(E).json(), "sga_closeout")["due_date"] == two_weeks
    assert python_fingerprint() == code_before


# 5. An administrator can manually edit a threshold without changing Python (no AI involved).


def test_criterion_5_manual_threshold_edit(client):
    code_before = python_fingerprint()
    login(client, "policy-admin")
    d = next(
        v["definition"]
        for v in client.get("/api/policy/rules/register").json()["versions"]
        if v["state"] == "in_effect"
    )
    for case in d["cases"]:
        lead = case["then"].get("lead")
        if lead and lead["days"] == 28:
            lead["days"], lead["note"] = 21, "3-week minimum from submission (LSI)"
    version_id = client.post(
        "/api/policy/rules/register/drafts", json={"definition": d, "note": "LSI changed"}
    ).json()["version_id"]
    preview = client.post(f"/api/policy/versions/{version_id}/preview", json={}).json()
    client.post(
        f"/api/policy/versions/{version_id}/approve", json={"preview_digest": preview["digest"]}
    )
    login(client, "rha-treasurer")
    assert requirement(client.get(E).json(), "register")["lead_days"] == 21
    assert python_fingerprint() == code_before
