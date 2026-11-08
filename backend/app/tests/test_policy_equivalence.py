"""The decision-table engine reproduces the original Python rules exactly.

GOLDEN_DIGEST is the SHA-256 of the original (pre-migration) engine's complete output for the 6,000
seeded plans in policy_plans.py: every requirement field, order, feasibility and telemetry. It was
computed before the original rule code was removed. Any change to rule data or the output layer that
alters a single character for any plan fails this test; a deliberate policy change must update the
digest in the same commit and say why.
"""

import hashlib
import json

from app.services.policy import rule_store
from app.services.requirements.engine import RULES, evaluate_plan, file_rules
from app.tests.policy_plans import generate

GOLDEN_DIGEST = "43044a831374e70a618e1fd087ec2195486e6a570942f36a73d0a8cf11c3e11d"


def digest() -> str:
    h = hashlib.sha256()
    for f, today, guidance in generate():
        result = evaluate_plan(f, today, guidance)
        result.pop("evaluation_ms")
        h.update(json.dumps(result, sort_keys=True, default=str).encode())
        h.update(b"\n")
    return h.hexdigest()


def test_every_rule_is_served_from_decision_tables():
    assert {r.id for r in file_rules()} == set(RULES)
    assert all(r.status == "active" for r in file_rules())
    for rule in file_rules():
        assert (rule.title, rule.reads_fields) == (RULES[rule.id][0], RULES[rule.id][1])
    # Evaluation reads the seeded rule store, which holds exactly the version-controlled files.
    assert rule_store.current_rules() == file_rules()


def test_output_matches_the_original_engine_on_6000_plans():
    assert digest() == GOLDEN_DIGEST
