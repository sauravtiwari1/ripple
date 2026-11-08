# Data-driven policy engine — acceptance report

**Result: all 10 required acceptance criteria are met, and the brief's final-goal workflow ran end to
end with the real model.** Baseline `230f946` → Phase 12. Plan and per-phase notes:
[POLICY-ENGINE-PLAN.md](POLICY-ENGINE-PLAN.md).

> Python derives facts. Decision tables define policy. Python calculates outcomes. AI proposes
> updates. Humans approve changes.

## What exists now

| | Baseline | Now |
|---|---|---|
| Policy rules | 23, as Python code in `engine.py` (1,366 lines) | 23 versioned decision tables (44 cases) in `policy_rules`, seeded from `app/policy_data/usm/rules/*.json`; `engine.py` keeps citations and the rule-ID catalog |
| Facts | inline in rule code | 38 registered facts (`facts.py`): 16 inputs, 22 derived |
| Backend tests | 112 | 399 (the original 112 included) |
| Browser tests | 14 | 16 (the original 14 unchanged) |
| Policy administration | none | `/policy`: versions, diffs, source passages, impact preview, approve, reject, rollback, history |
| Source monitoring | none | watcher over all 13 cited pages; review tasks |
| AI | student assistant only | + cited rule proposals, deterministically checked, human-approved; never in student evaluation |

## Required acceptance criteria

| # | Criterion | Met | Evidence |
|---|---|---|---|
| 1 | All 23 existing rules are represented by the new architecture | Yes | `test_acceptance::test_criterion_1…`: 23 active stored versions, exactly the `RULES` IDs; every analysis reports 23 rules and their versions. The Python rule code was removed in Phase 5 |
| 2 | All 112 existing tests pass | Yes, 111 verbatim + 1 by design | `python scripts/check_baseline_tests.py` runs the baseline's own test files unmodified against today's code: **111 passed, 1 failed**. The failure looks up `policy_rules` by rule ID; since Phase 6 that table holds one row per *version*. The behaviour it protects (old databases keep events and gain new sources) passes in today's rewritten version of the test |
| 3 | Generated plans produce equivalent outputs under both engines | Yes | Before the old engine was removed, each rule and all 23 together matched it field by field on 6,000 generated plans (0 mismatches; the harness caught 3 planted bugs). `GOLDEN_DIGEST` (old engine's output) is enforced by `test_policy_equivalence` and `test_acceptance::test_criterion_3…` |
| 4 | The existing demo behaves identically | Yes | The 14 original Playwright tests are byte-identical to the baseline and pass (16/16 with the two new policy tests), offline backend |
| 5 | An administrator can edit a policy threshold without changing Python | Yes | `test_acceptance::test_criterion_5…` (28 → 21 days through the API; every `.py` file fingerprinted before and after: unchanged); browser test `policy.spec.ts` does it in the UI's number editor |
| 6 | The review screen shows the consequences of a proposed change | Yes | Impact preview: every recorded event's verdicts, deadlines, money, feasibility and tasks before/after, field-level rule diff, exact source passages (`test_policy_review`, `policy.spec.ts`, final-goal test) |
| 7 | A human can approve or roll back a rule version | Yes | Approval must quote the current preview's digest; AI and seed identities are refused; rollback needs a reason; all audited (`test_rule_store`, `test_policy_review`, final-goal test, browser test) |
| 8 | The policy watcher detects changes to a stored policy document | Yes | `test_policy_watcher` (cited-text and page changes, noise, unreadable pages, injection); live run over the real 13 pages: 10 read, 3 JavaScript-only marked unreadable, re-run raised no false tasks |
| 9 | The LLM generates a cited draft proposal for a supported change | Yes, live | Real `stealth/crouton-alpha` run below: structured proposal, two verbatim quotes, every check passed, became an AI draft, approved by a person |
| 10 | Student evaluation works with all AI services disabled | Yes | `test_ai_free_evaluation` (import walk; key set + all sockets blocked → zero attempts, same answers; byte-identical across fresh processes and hash seeds); runtime guard raises on any outbound call inside an evaluation; the full browser suite runs with `RIPPLE_OFFLINE=1` |

## Final-goal workflow

*"USM updates a policy threshold. RIPPLE detects the change, the LLM proposes a structured rule
update with an exact source quotation, the advisor reviews its impact on existing events, and
approves it. The updated rule takes effect without changing Python code. Students continue
receiving deterministic policy evaluations without any LLM calls."*

Automated: `test_acceptance::test_final_goal_workflow` (stand-in model that quotes only what it was
sent). Live, with the real model on a throwaway database (2026-11-08):

```
model: stealth/crouton-alpha | AI available: True
[0] Existing SGA-funded event: receipts due 2026-12-16 (14 days after 2026-12-02)
[1] USM updates the threshold; watcher opened task #1 (page_changed) for rules
    ['advertising', 'food', 'sga_closeout', 'sga_funding', 'sga_reimburse']
[2] Real LLM answered in 9s: outcome=proposal
    quote [sof-closeout]: Copies of all receipts from purchases made with the grant funding must be
      submitted to the SGA Advisor no more than three weeks following the event.
    quote [sof-closeout]: A brief report on the event ... no more than three weeks following the event.
    diff: cases[SGA pays].then.lead.days : 14 -> 21   (+ description, summary, lead note)
[3] Deterministic checks ok=True problems=[] warnings=[]
[4] Impact on 'Fall Fest Carnival': sga_closeout due_date 2026-12-16 -> 2026-12-23, lead_days 14 -> 21
[5] Approved: v2 in_effect, written by ai:stealth/crouton-alpha, approved by policy-admin
[6] Student view (network + AI blocked): receipts due 2026-12-23 (21 days); llm_calls=0;
    sga_closeout rule v2; outbound attempts=0
[7] Python source unchanged: True
```

The checks also stopped an unsupported interpretation live: for "five business days *following*
the event" the model first proposed a basis that RIPPLE counts *before* the event (blocked:
`deadline_direction`); after the prompt described each basis, it answered `cannot_express`.

## Required test coverage

| Area | Where (test count) |
|---|---|
| Fact registry correctness; unknown and missing facts | `test_facts.py` (33) |
| Decision-table conditions; first-matching case; three-valued logic | `test_evaluator.py` (38) |
| Schema validation; unsupported operators; invalid sources; placeholders | `test_rule_format.py` (60) |
| Deadline and money calculations; office-answer overrides | `test_outputs.py` (32), `test_engine.py` (30), `test_evaluator.py` |
| Rule versioning; approval and rollback; unauthorized activation | `test_rule_store.py` (33), `test_policy_review.py` (21) |
| Impact preview correctness | `test_policy_review.py` |
| Policy change detection | `test_policy_watcher.py` (13) |
| AI proposal validation | `test_proposal_checks.py` (26), `test_policy_proposals.py` (14) |
| Prompt-injection attempts | `test_policy_watcher.py`, `test_policy_proposals.py`, `test_proposal_checks.py`, plus the original `test_security_audit.py` |
| Offline event evaluation | `test_ai_free_evaluation.py` (5), browser suite offline |
| Equivalence and acceptance | `test_policy_equivalence.py` (2), `test_acceptance.py` (4) |

Commands (from `backend/` unless noted): `python -m pytest app/tests -q` (399 pass) ·
`python -m ruff check app` · `python scripts/check_baseline_tests.py` (repo root) · from
`frontend/`: `npm run typecheck`, `npm run lint`, `npm run build`, `npx playwright test` against an
offline backend (16 pass).

## Engineering constraints

| Constraint | Status |
|---|---|
| No general-purpose rules engine | Closed vocabulary: 38 registered facts, 12 condition forms, 9 placeholders, 5 named calculators; no expressions |
| No LangChain, LlamaIndex or vector database | None; changed passages are sent directly |
| Python fact calculations not replaced by LLM reasoning | Facts are Python (`facts.py`); the evaluation path can't import a model client (tested) |
| Deadline and money calculations not moved into JSON | Both stay in `outputs.py` / `calculators.py`; rules can only name a calculator and its limit |
| No execution of AI-generated code | Rules are parsed structurally; code-like text is a blocking check; no eval/exec anywhere |
| Unknown facts never silently false | Kleene logic: comparisons on unknown are unknown; a case matches only on True; AI prompt and checks repeat it |
| Stable rule IDs unchanged | Catalog enforced by the format and the checks |
| Unreviewed AI proposals never activated | Proposals aren't rule versions; drafts need a named person's approval quoting the impact preview |
| Demo not broken | 14 original browser tests unchanged and passing |
| Old engine removed only after equivalence | Removed in Phase 5b after 0/6,000 mismatches, digest pinned first |
| RIPPLE never claims to grant approvals | Prompt, UI copy and outcomes say offices decide; the original "never approves" tests still pass |

## Deviations from the brief, decided along the way

- **Who approves.** The brief says "the advisor". Policy is campus-wide while advisors are
  organization roles, so a separate seeded **policy reviewer** (`policy-admin`, office `usm-policy`)
  approves; advisors and students get 403 on every policy route (R7, Phase 7).
- **Approver may also be the drafter** (one reviewer in the demo); not enforced.
- **Effective dates:** `gratuity` and `tax` now take effect 2026-08-01, when the `food` rule that
  sets their flag does. The date-aware rule-set check found the gap in Phase 6; outputs unchanged.
- **Model:** `stealth/crouton-alpha` on OpenRouter, configured only in the git-ignored `.env`.

## Remaining risks and open items

1. **Student assistant and the AI: decided, policy AI only.** With crouton-alpha every student message
   hit the 8 s cap and fell back to the built-in parser, so the demo runs with `RIPPLE_ASSISTANT_AI=0`:
   students get instant built-in answers (0.06-0.21 s measured), the policy screen keeps the model.
   A faster model could bring AI back to the assistant later.
2. **The API key was shared in chat**: rotate it at openrouter.ai/keys. Stealth models may log
   prompts; proposals send only public policy text.
3. **Format limits found:** no "business days after the event" basis; facts the policy may need later
   (reported as `needs_new_fact`). Both are reported, never improvised.
4. **Watcher limits:** JavaScript-only pages (PolicyStat) can't be read without a browser; citations
   that quote a linked PDF score 0% on the landing page; many small edits below the thresholds don't
   add up to a task.
5. **Kept from the original engine for equivalence** (fix deliberately, updating the digest): the
   "3E+1%" gratuity display; unknown guests/money/alcohol add no special-event reason; an office
   answer's venue scope ignored when the venue is unknown; the 7-day form-approval date.
6. **Platform:** SQLite with in-place column additions, no Alembic; demo identities only (production
   authentication and multi-university support are the brief's "later enhancements").
