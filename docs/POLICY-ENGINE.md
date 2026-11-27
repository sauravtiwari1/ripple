# Policy engine

RIPPLE's policy rules are data, not code. Each rule is a validated decision table stored with a
version, an effective date and an approval record. Python derives the facts a rule may read,
evaluates the active tables, and calculates dates and money. A language model may propose a rule
change, but only a human reviewer can approve one, and student evaluations never call a model.

```text
plan ──▶ facts (facts.py) ──▶ active decision tables (evaluator.py) ──▶ output layer (outputs.py)
                                       ▲
             rule store (policy_rules) ┘◀── reviewer approval ◀── impact preview ◀── draft
                                                                                  ▲
                         source watcher ──▶ review task ──▶ optional AI proposal ─┘
```

## Rule format

One JSON file per rule seeds the rule store: `backend/app/policy_data/usm/rules/<rule_id>.json`.
The format is defined and validated in `backend/app/services/requirements/rule_format.py`.

```json
{
  "schema_version": 1,
  "id": "inflatable",
  "title": "Inflatable approval",
  "version": 1,
  "status": "active",
  "effective_from": "2026-08-01",
  "order": 120,
  "primary_source": "lawn-inflatables",
  "applies_when": {"has_activity": "inflatable"},
  "cases": [
    {
      "label": "on a lawn",
      "when": {"fact": "venue", "is": "outdoor_space"},
      "then": {"verdict": "ASK", "office": "Physical Plant", "sources": ["lawn-inflatables"], "...": "..."}
    },
    {"label": "anywhere else", "when": "always", "then": {"verdict": "ASK", "...": "..."}}
  ]
}
```

- **Cases** are checked in order and the first match wins.
- **Conditions** use a closed vocabulary: `always`, `all`, `any`, `not`, equality (`is`), membership
  (`in`), numeric comparisons (`>`, `>=`, `<`, `<=`), `has_activity`, and `flag`. Numbers are JSON
  integers or decimal strings, never floats. A comparison on an unknown fact is itself unknown.
- **Facts.** A rule may read only facts registered in `services/requirements/facts.py`. Input facts come
  from the plan; derived facts (for example, whether an event is a special event) are computed in Python.
- **Outcomes** have a fixed set of fields: verdict (`ACTION`, `ASK`, `NOT_WITH_FUNDS`, `NOT_ALLOWED`,
  `INFO`), office, sources, task type, lead time and its basis (calendar days, business days, or days
  after the event), money bucket, dependencies on other rules, and short text.
- **Text** may contain placeholders from a fixed registry (`{venue}`, `{vendor}`, ...). They are
  substituted, never formatted or evaluated.
- **Money** is never computed in a rule. A rule names a registered calculator (for example
  `gratuity_excess` with a `limit` parameter) and Python computes the amount with `Decimal`.
- **Cross-rule signals** are explicit flags. A rule may read a flag only if a rule with a lower `order`
  sets it.

The format has no expression syntax, `eval` or `exec`. A malformed rule, an unknown fact or operator,
or a reference to an unknown rule is rejected when the rule loads.

The verdict `ANSWERED` cannot appear in a rule: only a verified office answer (evidence level 2)
produces it. See [POLICIES.md](./POLICIES.md) for the evidence ladder and the published sources.

## Versions and review

The `policy_rules` table holds one row per rule version. Its lifecycle:

```text
draft ──▶ approved ──▶ active ──▶ retired
   └────▶ rejected
```

- Only `active` versions whose `effective_from` date has arrived are evaluated. A change can be
  scheduled ahead of its effective date.
- Every change goes through `services/policy/rule_store.py`. Rejecting, retiring and rolling back need
  a reason. Each action is recorded in the append-only `policy_changes` table.
- Before approval, the **impact preview** (`services/policy/impact.py`, `review.py`) re-evaluates every
  recorded event under the proposed version and lists the changed verdicts, deadlines, money, feasibility
  and tasks, with a field-level rule diff and the exact source passages. Approval must quote the
  preview's digest, so a reviewer cannot approve a change they have not previewed.
- When editing a seed file, increase `version` for any change to its content or `effective_from`. The
  seed refuses a changed file with an unchanged version.

Reviewers use the `/policy` screen (API `/api/policy/*`). Access is checked server-side for the
`policy_admin` role; the demo data includes a `policy-admin` identity.

## Source watcher

`services/policy/watcher.py` downloads every cited source (HTML and PDF), normalizes and fingerprints
the text, and compares it with the last readable snapshot (`policy_source_snapshots`). When a cited
passage changes or disappears, it opens a review task (`policy_review_tasks`) naming the source and the
rules that cite it. The watcher never edits a rule.

Some sources (USM PolicyStat) require a university sign-in. For those, a reviewer uploads a saved copy
of the page on `/policy`. `RIPPLE_POLICY_PAGES_DIR` points the watcher at a directory of saved copies.

## AI-assisted proposals

`services/policy/proposals.py` can ask a language model to draft a rule update, but only from an open
review task or a reviewer's written request. The model receives the rule in effect, the format's
closed vocabulary, and the public source passages, with document text fenced and escaped. It must
return a full rule definition with verbatim quotations from the text it was given.

`services/policy/proposal_checks.py` validates every proposal deterministically, on arrival and again
before it becomes a draft:

- **Blocking problems:** invalid format, unknown facts or operators, code-like text, quotations not
  found in the source text, a stale rule or source, a deadline moved across the event date, or a rule
  set that no longer validates.
- **Warnings the reviewer must acknowledge:** for example, numbers that do not appear in a quotation.

A proposal that passes becomes a draft marked `ai:<model>`. It still needs the same human review and
approval as any other draft.

## Deterministic evaluation

`evaluate_plan()` runs inside `services/evaluation_guard.py`. Inside that guard, the hosted-model
client, the watcher's downloads and the calendar download refuse to run. Every analysis records the
date it was evaluated for and the rule versions it used.

Tests that enforce this:

| Test | Checks |
|---|---|
| `test_ai_free_evaluation.py` | No evaluation module imports a model or network library; evaluation succeeds with sockets blocked and an API key set; results repeat across processes |
| `test_policy_equivalence.py` | Outputs on 6,000 generated plans match a pinned digest. An intended change updates the digest in the same commit |
| `test_rule_format.py`, `test_evaluator.py`, `test_rule_store.py` | Format validation, evaluation and the version lifecycle |
| `test_policy_review.py`, `test_policy_watcher.py`, `test_policy_proposals.py`, `test_proposal_checks.py` | Review API, source watching, proposals and their checks |
| `test_acceptance.py` | The full workflow: source change → proposal → checks → impact preview → approval → AI-free evaluation |

## Adding or changing a rule

1. Edit or add `backend/app/policy_data/usm/rules/<rule_id>.json` and increase its `version`.
   Never rename a rule ID.
2. If the rule needs a new kind of input, register a fact in `services/requirements/facts.py`.
3. Add any new citation to `CITATIONS` in `services/requirements/engine.py`, and a new rule ID to
   `RULES`.
4. Add or update tests in `test_engine.py` or `test_evaluator.py`. If generated-plan outputs change
   intentionally, update the digest in `test_policy_equivalence.py` and explain why in the commit.

Rules for another institution would live in their own directory alongside `policy_data/usm/`. Some
campus details (venue names, dining buildings and citations) are still defined in Python and would
need to move into data for a second institution.
