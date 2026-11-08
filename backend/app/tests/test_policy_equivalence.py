"""Pinned outputs for 6,000 seeded plans: any unintended change to rules or outputs fails here.

The digest is the SHA-256 of the complete output for the 6,000 plans in policy_plans.py: every
requirement field, order, feasibility and telemetry. A deliberate change must update GOLDEN_DIGEST in
the same commit and say why (history below).

ORIGINAL_ENGINE_DIGEST is the original (pre-migration) Python engine's output, computed before its
code was removed; the decision-table engine matched it exactly (Phases 1-12).

Deliberate changes since (2026-11-08), each confirmed plan by plan against the previous output:
- every register requirement carries `approved_days_before` (7; the form-approval date moved from
  Python into rule data; the date itself is unchanged in all 6,000 plans);
- 542 plans: unknown size, outside guests, money or alcohol no longer counts as "not a special
  event": register plans for 4 weeks until confirmed and names what to confirm (176 feasibility
  statuses change accordingly);
- 106 plans: an office answer scoped to a venue no longer applies when the plan's venue is unknown
  (the inflatable question is asked again);
- a 30% gratuity reads "30%", not "3E+1%" (no generated plan has one; unit-tested).
"""

import hashlib
import json

from app.services.policy import rule_store
from app.services.requirements.engine import RULES, evaluate_plan, file_rules
from app.tests.policy_plans import generate

ORIGINAL_ENGINE_DIGEST = "43044a831374e70a618e1fd087ec2195486e6a570942f36a73d0a8cf11c3e11d"
GOLDEN_DIGEST = "94b3823c8af5b22d9ece8b712dfc8d03d6c5183596ab8518df5c1511a0112184"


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
