"""Student evaluations are AI-free, work offline without credentials, and are repeatable.

Three kinds of proof:
1. Structure: no module on the evaluation path imports a model client, the network, or the parts
   of RIPPLE that use them (checked transitively over the source).
2. Runtime: with an API key set and every socket blocked, every student-facing route that
   evaluates a plan answers normally and nothing tries to call out; a guard makes any future
   attempt fail loudly.
3. Repeatability: the same plans give byte-identical answers in fresh processes with different
   hash seeds, with and without credentials.
"""

import ast
import hashlib
import json
import os
import socket
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from app.services import evaluation_guard
from app.services.assistant import llm
from app.services.requirements import engine as requirements_engine
from app.services.requirements.engine import evaluate_plan, file_rules
from app.tests.conftest import login
from app.tests.policy_plans import generate
from app.tests.test_api import confirm, view

BACKEND = Path(__file__).resolve().parents[2]
E = "/api/events/1"

# Where a student's analysis is computed.
EVALUATION_ROOTS = [
    "app.services.policy.engine",
    "app.services.requirements.engine",
    "app.services.workflow.engine",
]
FORBIDDEN_APP = {
    "app.services.assistant.llm",
    "app.services.policy.proposals",
    "app.services.policy.proposal_checks",
    "app.services.policy.watcher",
    "app.services.calendar",
    "app.services.extraction.provider",
}
FORBIDDEN_LIBRARIES = {
    "httpx", "requests", "urllib", "http", "socket", "aiohttp", "openai", "instructor",
    "anthropic", "langchain", "llama_index",
}  # fmt: skip


# 1. Structure


def _module_file(name: str) -> Path | None:
    base = BACKEND / Path(*name.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def _imports(name: str) -> set[str]:
    """Every module `name` imports anywhere in its source (including inside functions)."""
    tree = ast.parse(_module_file(name).read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            for alias in node.names:
                child = f"{node.module}.{alias.name}"
                if _module_file(child):
                    found.add(child)
    return found


def evaluation_closure() -> tuple[set[str], set[str]]:
    """(app modules reachable from the evaluation roots, everything they import)."""
    seen, external, todo = set(), set(), list(EVALUATION_ROOTS)
    while todo:
        name = todo.pop()
        if name in seen or not _module_file(name):
            continue
        seen.add(name)
        for imported in _imports(name):
            if imported.split(".")[0] == "app":
                todo.append(imported)
            else:
                external.add(imported)
    return seen, external


def test_the_evaluation_path_cannot_reach_a_model_or_the_network():
    app_modules, external = evaluation_closure()
    assert "app.services.requirements.evaluator" in app_modules  # the walk really ran
    assert "app.services.policy.rule_store" in app_modules
    assert not app_modules & FORBIDDEN_APP, app_modules & FORBIDDEN_APP
    libraries = {name.split(".")[0] for name in external}
    assert not libraries & FORBIDDEN_LIBRARIES, libraries & FORBIDDEN_LIBRARIES


def test_the_import_walk_would_notice_a_model_client():
    # Guard against a vacuous check: the AI paths themselves do import these.
    assert "app.services.assistant.llm" in _imports("app.services.policy.proposals")
    assert "httpx" in _imports("app.services.policy.watcher")


# 2. Runtime guard


def test_evaluation_marks_itself_and_outbound_paths_refuse_inside_it(monkeypatch):
    seen = []
    monkeypatch.setattr(
        requirements_engine,
        "evaluate_plan_from_rules",
        lambda *args: seen.append(evaluation_guard.evaluating()) or {},
    )
    evaluate_plan(generate().__next__()[0], date(2026, 11, 9), rules=[])
    assert seen == [True] and evaluation_guard.evaluating() is False

    from app.services import calendar
    from app.services.policy import watcher

    with evaluation_guard.evaluation_only():
        for call in (
            llm._client,
            lambda: llm.within(5, lambda: 1),
            lambda: watcher.http_fetcher(next(iter(watcher.watched_urls()))),
            calendar.refresh,
        ):
            with pytest.raises(evaluation_guard.OutboundCallDuringEvaluation):
                call()
    assert llm.within(5, lambda: 1) == 1  # outside an evaluation, nothing changes


# Every route that evaluates a student's plan, in the order a student and the handover use them.
def student_journey(client) -> dict:
    out = {}
    out["view"] = view(client)
    out["analyze"] = client.post(E + "/analyze").json()
    out["confirm"] = confirm(client)
    moved = {**out["confirm"]["facts"], "event_date": "2026-12-14"}
    r = client.post(
        E + "/simulate", json={"facts": moved, "expected_revision": out["confirm"]["revision"]}
    )
    assert r.status_code == 200, r.text
    out["simulate"] = r.json()
    assert client.post(E + "/compile-packet").status_code == 200
    assert client.get(E + "/packet").status_code == 200
    login(client, "rha-incoming")
    replay = client.post(E + "/replay")
    assert replay.status_code == 200, replay.text
    out["comparison"] = client.get(f"/api/events/{replay.json()['id']}/comparison").json()
    return out


def _stable(value):
    """Drop timing and ids that legitimately differ between runs."""
    if isinstance(value, dict):
        return {
            k: _stable(v)
            for k, v in value.items()
            if k not in ("evaluation_ms", "created_at", "updated_at", "fetched_at", "expires")
        }
    if isinstance(value, list):
        return [_stable(v) for v in value]
    return value


def test_with_a_key_set_and_the_network_blocked_students_get_the_same_answers(client, monkeypatch):
    without_key = student_journey(client)

    # Fresh demo state, now with credentials present and online mode on.
    from app.db import Base, engine
    from app.seed import initialize
    from app.tests.conftest import describe_hero_event

    Base.metadata.drop_all(engine)
    initialize()
    describe_hero_event()
    login(client, "rha-treasurer")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-not-a-real-key")
    monkeypatch.setenv("RIPPLE_OFFLINE", "0")
    monkeypatch.setenv("RIPPLE_ASSISTANT_AI", "1")
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args[:2])
        raise OSError("network blocked by test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(llm, "_client", lambda: attempts.append("model") or 1 / 0)

    with_key = student_journey(client)
    assert attempts == []
    for step in ("analyze",):
        telemetry = with_key[step]["telemetry"]
        assert (telemetry["llm_calls"], telemetry["engine"]) == (0, "deterministic_python")
        assert telemetry["evaluated_on"] == "2026-11-09"
        assert len(telemetry["rule_versions"]) == 23
        assert telemetry["rule_versions"] == {r.id: r.version for r in file_rules()}
    assert _stable(with_key) == _stable(without_key)


# 3. Repeatability across processes

COUNT = 300
SCRIPT = r"""
import hashlib, json, socket, sys

def refuse(*a, **k):
    raise OSError("network blocked")
socket.socket.connect = refuse
socket.create_connection = refuse
socket.getaddrinfo = refuse

sys.path.insert(0, sys.argv[1])
from app.seed import initialize_policy
from app.services.requirements.engine import evaluate_plan
from app.tests.policy_plans import generate

initialize_policy()
h = hashlib.sha256()
for i, (f, today, guidance) in enumerate(generate()):
    if i == int(sys.argv[2]):
        break
    result = evaluate_plan(f, today, guidance)
    result.pop("evaluation_ms")
    h.update(json.dumps(result, sort_keys=True, default=str).encode())
print(h.hexdigest())
"""


def digest_here(count: int) -> str:
    h = hashlib.sha256()
    for i, (f, today, guidance) in enumerate(generate()):
        if i == count:
            break
        result = evaluate_plan(f, today, guidance)
        result.pop("evaluation_ms")
        h.update(json.dumps(result, sort_keys=True, default=str).encode())
    return h.hexdigest()


def digest_in_fresh_process(tmp_path: Path, hash_seed: str, with_key: bool) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENROUTER", "LLM_"))}
    env.update(
        RIPPLE_DATA_DIR=str(tmp_path / f"data-{hash_seed}-{with_key}"),
        RIPPLE_OFFLINE="0" if with_key else "1",
        RIPPLE_CALENDAR_REFRESH="off",
        PYTHONHASHSEED=hash_seed,
    )
    if with_key:
        env["OPENROUTER_API_KEY"] = "sk-test-not-a-real-key"
    script = tmp_path / "evaluate_plans.py"
    script.write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run(
        [sys.executable, str(script), str(BACKEND), str(COUNT)],
        capture_output=True,
        text=True,
        env=env,
        cwd=tmp_path,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip().splitlines()[-1]


def test_answers_are_byte_identical_in_fresh_processes(tmp_path):
    here = digest_here(COUNT)
    runs = {
        (seed, key): digest_in_fresh_process(tmp_path, seed, key)
        for seed, key in [("0", False), ("4242", False), ("17", True)]
    }
    assert set(runs.values()) == {here}, runs
