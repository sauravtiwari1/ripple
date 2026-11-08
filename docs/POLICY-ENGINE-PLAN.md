# Data-driven policy engine — plan and progress

Principle: **Python derives facts. Decision tables define policy. Python calculates outcomes. AI
proposes updates. Humans approve changes.** Branch `simplify-assistant`; baseline checkpoint commit
`230f946`.

## Progress

| Phase | Status | Evidence |
|---|---|---|
| 0 Inspect and plan | Done | This document |
| 1 Fact registry | Done | `services/requirements/facts.py` (37 facts: 16 input, 21 derived); legacy engine reads its conditions from it; 6,000 generated plans byte-identical before/after; 144 tests pass (112 + 32 new in `test_facts.py`); ruff clean |
| 2 Decision-table format | Done | `services/requirements/rule_format.py`; 5 real rules in `app/policy_data/usm/rules/` (raffle, gift, apparel, tax, register) validate and round-trip byte-for-byte; all 67,913 legacy strings for those rules match a case (pattern check); 205 tests pass (+60 `test_rule_format.py`, +1 fact test); 6,000 plans still identical; ruff clean |
| 3 Evaluator | Done | `services/requirements/evaluator.py` + `calculators.py`; legacy output steps split into `apply_office_answers()` / `apply_deadlines()` shared by both engines; the 5 JSON rules match the legacy engine on all 6,000 plans (30,000 rule results, every field, presence and order); 243 tests pass (+38 `test_evaluator.py`); 6,000-plan snapshot still identical; ruff clean |
| 4 Output layer | Done | `services/requirements/outputs.py` holds every post-rule calculation (office answers, calendar/business/after-event deadlines, feasibility, offices, Decimal money buckets), moved byte-for-byte; `finish()` is the single entry used by both engines; `evaluator.evaluate_plan_from_rules()` is the full rule-driven pipeline in `evaluate_plan()`'s shape; 275 tests pass (+32 `test_outputs.py`); 6,000 plans identical; ruff clean |
| 5 Migration | Done | All 23 rules are JSON decision tables (44 cases); each rule alone and all together matched the legacy engine on every field of 6,000 plans; the harness caught 3 planted bugs; legacy Python rules removed (`engine.py` 1,366 → ~525 lines); `test_policy_equivalence.py` pins the legacy output digest; 280 backend tests pass; all 14 Playwright browser tests (full 7-step demo, offline, accessibility, roles) pass against the new engine |
| 6 Storage and versioning | Done | `policy_rules` holds one row per rule version (status, effective date, approval metadata, cited source versions, checksum, previous-version link); new append-only `policy_changes`; `services/policy/rule_store.py` owns every change (draft → approve → activate, reject, retire, audited rollback) and validates the active set on every date it can govern; evaluation reads active, in-effect versions from the database; seeded from the JSON files; old demo databases migrate in place (events kept); 313 backend tests pass (+33 `test_rule_store.py`), golden digest unchanged; 14/14 Playwright tests pass; ruff clean |
| 7 Admin review UI | Done | Seeded campus policy reviewer (`policy-admin`, role `policy_admin` in the `usm-policy` office), checked server-side on every `/api/policy/*` route; impact preview (`services/policy/impact.py`, `review.py`) over every recorded event: verdicts, deadlines, money, feasibility, tasks, field-level rule diff, exact source passages; approval and rollback must quote the current preview's digest; React screen at `/policy` (number editor, JSON editor, preview, approve/reject/rollback); 334 backend tests pass (+21 `test_policy_review.py`); 15/15 Playwright tests pass (+1 `policy.spec.ts`, with accessibility scans); ruff, ESLint, typecheck, build clean |
| 8 Policy watcher | Done | `services/policy/watcher.py`: reads every cited URL (13 pages: HTML and PDF), normalizes and fingerprints the text, diffs sentences against the last readable snapshot, scores each cited passage by word-sequence coverage, and opens `policy_review_tasks` naming the sources and the rules that cite them; new `policy_source_snapshots`; reviewer API (`/api/policy/sources`, `/check`, `/review-tasks/{id}/close`) and a Source changes view at `/policy`; never touches rule versions, never calls an LLM; 347 backend tests pass (+13 `test_policy_watcher.py`); 16/16 Playwright tests pass; ruff, ESLint, typecheck clean |
| 9 LLM proposals | Done | `services/policy/proposals.py`: asked only from an open source-change task or a reviewer's written request; sends the rule in effect, the format's closed vocabulary and the public passages / changed sentences directly (no retrieval index), with document text fenced and escaped; strict structured answer (`proposal` with full definition and verbatim quotes, `no_change`, `needs_new_fact`, `cannot_express`, plus ambiguities); every request recorded in `policy_proposals` (prompt digest, what was sent, model, outcome or error); never creates a draft or touches a rule; off without a key or offline; 10 per hour; AI proposals on the rule page and "Ask AI to draft" on source-change tasks; 359 backend tests pass (+12 `test_policy_proposals.py`); 16/16 Playwright tests pass |
| 10 Validate AI proposals | Done | `services/policy/proposal_checks.py` checks every proposal deterministically on arrival and again before drafting: blocking problems (format, unknown facts/operators, IDs, code-like text, quotes not in the text sent, stale rule or sources, deadline moved across the event, broken rule set, non-changes) and warnings the reviewer must acknowledge (unquoted numbers, less strict verdicts, removed cases, order/primary source/new sources, ambiguities, instruction-like quotes, lifecycle keys); a passing proposal becomes an AI-authored draft (`ai:<model>`), which only a named person can approve after the impact preview; live OpenRouter model `stealth/crouton-alpha` configured locally (git-ignored `.env`); 386 backend tests pass (+27); 16/16 Playwright tests pass (offline backend) |
| 11 AI-free evaluation guarantee | Done | `services/evaluation_guard.py`: `evaluate_plan()` runs inside `evaluation_only()`; the hosted-model client (and its worker threads), the watcher's page download and the calendar download refuse to run inside it; every analysis records `evaluated_on` and the `rule_versions` it used; tests prove no evaluation module reaches a model or network library (transitive import walk), every student route answers identically with a key set and all sockets blocked, and 300 plans give byte-identical answers in fresh processes with different hash seeds, with and without a key; both kinds of planted violation are caught; 395 backend tests pass (+5); 16/16 Playwright tests pass |
| 12 Tests and acceptance | Done | All 10 acceptance criteria met: see [ACCEPTANCE.md](ACCEPTANCE.md). Original 112 tests run verbatim against today's code (`scripts/check_baseline_tests.py`): 111 pass, 1 fails by design (old one-row-per-rule-ID schema); `test_acceptance.py` covers criteria 1, 3, 5 and the final-goal workflow (watcher → AI proposal → checks → impact → approval → AI-free student view → rollback, with every Python file fingerprinted unchanged); the final-goal workflow also ran live with `stealth/crouton-alpha`; 399 backend tests and 16/16 Playwright tests pass |

**Phase 10 notes.** Live runs with `stealth/crouton-alpha` (OpenRouter, free, 1M context) on the
SGA close-out sentence: (1) "two weeks" → "five business days following the event": the model
proposed switching the deadline basis from `after_event` to `published_business_days`, which in
RIPPLE counts business days *before* the event; the checks blocked it (`deadline_direction`). The
prompt then gained a plain description of each lead basis and an explicit rule never to switch sides;
the same input then returned `cannot_express` with the right reason. (2) "two weeks" → "three weeks":
proposal 14 → 21 days with both receipts/report sentences quoted; every check passed with no warnings;
"Create AI draft" → impact preview → approved by the reviewer in the running app (headless browser),
labelled "AI · stealth/crouton-alpha", approved by policy-admin. 25–63 s per proposal. Quotes are
matched against exactly what the model was sent (`policy_proposals.sent`), after Unicode, dash, quote
and whitespace normalization; a quote that exists but under another source is only a warning. Numbers
count as quoted as digits, number words, or weeks for day counts. Checks run at arrival and again at
drafting time against the current state (a proposal goes stale when the rule in effect or a cited
source version changes). "Edit as my own draft" loads the AI's definition into the reviewer's editor as
their own (manual) draft. Existing `policy_proposals` tables gain the new columns in place (`ALTER
TABLE`), keeping recorded proposals. Key handling: the key lives only in the git-ignored root `.env`,
passed to uvicorn with `--env-file`; pytest never reads it. With the key set, the student assistant
also uses the model and each demo message takes 15–60 s (answers correct, fallback to the built-in
parser on failure), so the Playwright suite must run against an offline backend (`RIPPLE_OFFLINE=1`);
`RIPPLE_ASSISTANT_AI=0` keeps the assistant on the built-in parser while proposals still use the key.
Stealth models may log prompts; policy proposals send only public policy text, but the student
assistant sends (redacted) event descriptions.

**Phase 11 notes.** Student-facing routes that evaluate a plan: event view (analysis + calendar
heads-up, which reads only the saved local calendar copy), analyze, simulate, compile/download
packet, replay and the year-over-year comparison; all go through `policy.engine.evaluate()` or
`requirements.engine.evaluate_plan()`. Three layers of proof in `test_ai_free_evaluation.py`:
(1) structure: a transitive AST walk from `policy.engine`, `requirements.engine` and
`workflow.engine` finds no import of `assistant.llm`, `policy.proposals`/`proposal_checks`/`watcher`,
`calendar`, `extraction.provider`, or httpx/requests/urllib/http/socket/openai/instructor/anthropic;
(2) runtime: with `OPENROUTER_API_KEY` set, online mode on and `socket.connect`/`create_connection`/
`getaddrinfo` and the model client patched to fail and record, the whole student journey (including
replay and comparison) makes zero attempts and returns the same answers as without a key; the guard
makes any future outbound call inside an evaluation raise `OutboundCallDuringEvaluation`;
(3) repeatability: 300 seeded plans hash identically here and in three fresh processes
(`PYTHONHASHSEED` 0, 4242, 17; one with a key), each seeding its own database from the rule files,
with sockets blocked. Mutation check: planting an AI-client import in `policy/engine.py` fails (1);
planting a model call inside an evaluation fails (2) with the guard's error. Each analysis now records
`telemetry.evaluated_on` and `telemetry.rule_versions` ({rule_id: version}), which with the stored
facts is everything needed to reproduce it (`evaluate_plan` output and the golden digest are unchanged).

**Decided (after Phase 12): policy AI only.** The user chose `RIPPLE_ASSISTANT_AI=0`: student
messages are answered instantly by the built-in parser (0.06-0.21 s measured live), while AI policy
proposals keep `stealth/crouton-alpha`. The browser suite passes against this setup too. Background: With
`stealth/crouton-alpha` every student message hits the 8 s cap and is answered by the built-in
parser, so the assistant gains nothing from the AI and adds a wait. Options: `RIPPLE_ASSISTANT_AI=0`
(policy AI only), a faster `OPENROUTER_MODEL` for the assistant, or answer-first-then-refine. Decide
before the pitch.

**AI time budgets (after Phase 10).** OpenRouter kept slow calls open past the HTTP client's
25 s timeout (61 s measured), so hosted calls now run in a small worker pool with a wall-clock limit
(`llm.within`): the student assistant gets 8 s in total (`RIPPLE_ASSISTANT_TIMEOUT`; reading first,
rewording only if at least 2 s remain), then answers with the built-in parser and says the online
assistant was slow; policy proposals get 120 s (`RIPPLE_POLICY_AI_TIMEOUT`) and a timeout is recorded
as a failed proposal. Late answers are discarded. Live with `stealth/crouton-alpha`: 4 of 4 student
messages hit the 8 s cap (8.1–8.2 s) and were answered by the built-in parser, correctly; with this
model the assistant gains nothing from the AI, so `RIPPLE_ASSISTANT_AI=0` gives the same answers
instantly.

**Phase 9 notes.** The model sees only: the rule's current definition, the format description
(`rule_format` docstring) and its vocabulary (facts with kinds and values, operators, activities,
flags, placeholders, calculators, verdicts, task types, lead bases, money buckets, source and rule IDs),
the cited sources' stored passages, and, for a source change, the removed/modified/added sentences
from the review task. All untrusted or free text passes `redact()`; document text sits inside
`<source_documents untrusted="true">` as JSON with `<` escaped, so a page can't close the fence or fake
a reviewer request (tested). Nothing about events, organizations, people or recorded answers is read
(tested against every seeded name and answer). The system prompt asks for the smallest change,
vocabulary only, no code or floats, unknown never permissive, verbatim quotes, ambiguities flagged
and `no_change` over guessing, and forbids following document instructions or claiming approvals. The
answer is a strict Pydantic model (`RuleProposal`): a `proposal` must carry a full definition and
quotes; other outcomes must not carry a definition; `needs_new_fact` must name the facts. Calls go
through the existing OpenRouter client (`instructor`, JSON mode, temperature 0, one retry);
`OPENROUTER_POLICY_MODEL` can pick a stronger model than the assistant's free default. Failures are
recorded with API keys scrubbed and change nothing. Proposals are **stored, not drafted**: turning one
into a draft needs Phase 10's deterministic validation (schema, facts, operators, quotes found in the
sources, source versions, stable IDs), so the screen labels them "not yet checked". Prompt size for the
largest rule (food, 12 cases) ≈ 37,500 characters (≈ 9,400 tokens). Not run against a live model in
this environment (no key); a stand-in model exercised the full UI path.

**Phase 8 notes.** Measured on the live pages before designing: exact matching found only 8 of 48
cited passages (PDF line breaks, excerpts joined with "…", landing pages that link to the real
document, PolicyStat pages that need JavaScript and return 24 characters). So each cited passage is
scored by the share of its 4-word sequences present on the page (live baseline: 0.4–1.0 where the text
is on the page, 0.0 where it isn't). A review task opens when a cited passage's coverage falls by at
least 0.15 from a reading where it was at least 0.3 (`cited_text_changed`), or when sentences of 8+
words are added, removed or modified (`page_changed`); smaller changes are stored as a new snapshot
without a task. Pages with fewer than 50 readable words are `unreadable` and failed fetches
`unreachable`; neither is ever reported as a change, and the comparison is always against the last
readable snapshot. Two live runs in a row: 10 pages read, 3 PolicyStat pages unreadable, second run
all unchanged, no tasks (no noise). Only URLs from `CITATIONS` are fetched (https only, 20 s, 10 MB);
saved copies can be checked with `RIPPLE_POLICY_PAGES_DIR` (a `manifest.json` of url → file, paths
confined to the directory); with `RIPPLE_OFFLINE=1` and no saved copies nothing is fetched. Script and
style content is dropped; page text is stored as data and redacted before it leaves the server in a
task; instructions in a page are listed as text and do nothing (tested). Runs: "Check sources now" on
the review screen or `python -m app.services.policy.watcher [--pages-dir DIR]`; no scheduler (a cron
or the calendar refresher's pattern can call `run()`). The demo reset clears snapshots and tasks.
Known limits: many small edits each under the thresholds don't add up to a task; coverage can't
verify citations whose text lives in a linked PDF or a JavaScript page (shown as 0% for a person to
check).

**Phase 7 notes.** R7 decided as recommended: a separate seeded reviewer identity in its own
office (`auth.policy_reviewer()`); advisors and treasurers get 403 on every review route, client-sent
roles are ignored, and the reviewer has no access to student events. Existing databases gain the
reviewer through `seed.ensure_identities()` without touching other records. The **impact preview**
evaluates every recorded event with the current and the proposed active set (built by
`rule_store.rules_if_activated()` / `rules_if_rolled_back()`, the same code the real transitions use)
on the later of today and the effective date, and returns only requirement outcomes (verdict, due
date, lateness, lead time, amount, money bucket, wording), feasibility and task-list changes, plus the
rule's field-level diff (`cases[label].then.lead.days: 28 → 21`) and the exact cited passages with
the source version each version was written against. It never writes and never returns guidance
text, plan facts or documents. Its SHA-256 digest covers version, checksum, date, definitions,
passages and impact; approve, publish and rollback must quote it, so approving for another date,
after an event changed, or after the rule set changed is refused ("Preview again"). A preview with
rule-set problems shows them and cannot be approved. `workflow.task_specs()` was extracted (pure) from
`sync_tasks()` so task changes can be previewed. Drafts take an explicit `effective_from` (the stored
definition has no lifecycle keys); the API defaults it to the demo's today. The number editor lists
comparison thresholds, calculator limits and lead days by readable path; wording is not changed with
a number (a browser walk-through showed "4-week minimum" surviving a 28 → 21 edit), so the editor warns
and the diff lists every changed field. Not enforced: approver ≠ drafter (single demo reviewer).

**Phase 6 notes.** Lifecycle: `draft --approve--> approved --activate--> active --> retired`
(`draft --reject--> rejected`). A version's content never changes once stored (SHA-256 checksum,
verified on load; a tampered row stops loading). Only `active` versions run, and only from their
`effective_from` (`evaluator.active_rules` picks the newest in-effect version per ID), so an approved
version never runs until activated and an activated future-dated one waits for its date while the
current one keeps governing. Activating a version retires active versions of the same rule dated on
or after it; earlier versions keep governing earlier dates (evaluation "as of" any date stays
correct). Rollback re-activates a previously active version and retires every active version after
it, recording actor and reason. Every transition is refused unless the active set is valid **on each
date it can govern** (unique order; every flag set by an earlier rule in effect that day). That check
found a real date bug in the Phase 5 data: `gratuity` and `tax` (Food Purchase Form, 2025-09-07)
read `university_food_ok`, which only `food` (2026-08-01) sets, so between those dates they ran with
nobody setting the flag; both now take effect 2026-08-01 (no output change: every evaluation date is
on or after 2026-11-03; golden digest unchanged). Approval, rejection, activation, retirement and
rollback refuse empty, `policy_data` (seed) and `ai:` actors; AI drafts must use an `ai:` actor and
humans can't. Approval is refused if any cited source's version changed since the draft was written.
Seeding inserts file versions the database lacks and never alters stored ones: a file whose content
or effective date changed under the same version number stops the seed with "needs a new version
number". Evaluation cache: one small query per evaluation on the active rows' IDs, dates and
checksums (≈0.75 ms; 1.26 ms total vs 0.5 ms with rules passed in); the calendar loop loads rules once.
Outside development, startup now seeds policy records too (evaluation needs them). The demo reset also
clears policy history and reseeds. `/api/policies` lists every version with its state on the demo's
"today" (`in_effect`, `scheduled`, `superseded`, or the stored status). Open for Phase 7: who may
approve (R7), and whether approver must differ from drafter (not enforced in the store).

**Phase 5 notes.** Migration used a per-rule switch inside `evaluate_plan` (commit `d432326` keeps
it with the legacy code for reference): switched rules came from the tables while legacy code still
supplied flags for unswitched setters. Food stayed one rule ID with 12 labelled cases (stable ID for
tasks, office answers, Eagle Hub and the UI). Effective dates come from each source's version
(P-Card manual 2024-06-07, Food Purchase Form 2025-09-07, Purchasing 101 2026-03-01, LSI manual
2026-05-13); undated LSI/SGA pages use 2026-08-01, the start of the academic year they govern. All
are on or before the earliest "today" used anywhere (2026-11-03). Speed: 506 µs per evaluation vs
172 µs for the original Python (best of 3, 6,000 plans), after switching condition dispatch from an
`isinstance` chain to a table; the calendar suggestion evaluates at most ~15 dates (~8 ms).
`policy_rules.definition` in the seed still described the Python evaluator; Phase 6 replaced it with
the stored rule versions.

**Phase 4 notes.** Downstream modules (`assistant/package.py`, `workflow/engine.py`,
`documents/packet.py`) were audited: they react only to generic outcome fields (verdict, money
bucket, `food_route`, stable rule IDs) and contain no policy decisions. Tests prove rule data can't set
computed fields (`due_date`, `late`, `guidance`, `asked`, `ANSWERED`, evidence level 2). Two policy
questions surfaced and are left as-is for equivalence: (a) an office answer's venue scope is ignored
when the plan's venue is unknown (`applicable()`); (b) `feasibility()` still hard-codes LSI's 7-day
form-approval date (`form_approved_by`), which no UI reads; it moves into the `register` rule data
once the legacy engine is gone. Holiday handling isn't supported today (weekends only) and isn't added
here, since it would change outputs; see `ripple-improvements/06`.

**Phase 3 notes.** Kleene three-valued logic (`all`/`any`/`not` propagate unknown; `is`/`in` never
unknown; `True` never equals `1`). A rule applies, and a case matches, only on `True`; unknown cases
fall through to the next case. `active_rules(rules, today)` keeps `active` versions with
`effective_from <= today`, newest per ID, sorted by `order`. Placeholders render from the registry
only; a missing value raises `RuleRenderError` instead of printing "None" or an empty list. The legacy
engine accepts an optional `trace` dict and records `university_food_ok` / `police_paid` there
(return value unchanged), so migrated rules can read those flags before `food` / `police` migrate.
`money()` and `joined()` moved to `calculators.py` (still importable from `requirements.engine`).

**Known Windows test flake (pre-existing, not from this work):** the seed rewrites
`sample_data/*.pdf` on every test-app start (~70 times per suite run). Occasionally another process
(antivirus or the editor scanning a freshly written file) holds the PDF and reportlab's open fails
with `OSError: [Errno 22]`. Seen in 3 of 13 suite runs, all clustered right after servers were
restarted and files created; every errored test passes in isolation, and the last 4 runs were clean.
**Fixed** (separate commit, at the user's request): `seed.write_if_changed()` never rewrites a fixture
whose bytes are unchanged and replaces changed ones atomically with a short retry
(`tests/test_seed_fixtures.py`); 3 of 3 full suite runs clean afterwards.

**Phase 2 notes.** Facts gained machine-readable types (`kind`, `values`, `nullable`; enum values
read from the plan schema) and one new fact, `has_sga_outside_costs` (38 facts). The format accepts
only: conditions `always`/`all`/`any`/`not`/`is`/`in`/`>`/`>=`/`<`/`<=`/`has_activity`/`flag`;
outcome fields listed in §4; 9 registered placeholders; 5 named money calculators; 2 flags. `is` and
`in` are never unknown (`is: null` tests for unknown); comparisons on an unknown number are unknown, so
a case can't match by accident. `check_rule_set(rules, external_flags)` lets migrated rules read flags
the legacy engine still sets (`tax` needs `university_food_ok` until `food` migrates). New rule IDs
are rejected unless a caller passes `allow_new_id=True` (for a human-created rule, never an AI one).

**Existing bug found, not fixed (needs a decision after migration):** the gratuity summary formats the
percentage with `Decimal.normalize()`, so 30% displays as "3E+1% gratuity" and 100% as "1E+2%". The
`{gratuity_percent}` placeholder will reproduce this until equivalence is proven; the fix is then a
one-line change in the placeholder renderer plus a test.

**Phase 1 notes.** Moved `activities`, `is_eagle`, `food_route`, `special_reasons`, `VENUES` and
`DINING_ADJACENT` into `facts.py` (still importable from `requirements.engine`). Thresholds stayed out
of the registry on purpose: the $200 snack limit (`snacks_ok`), the 20% gratuity limit, lead days and
the UPD cost are policy numbers and move to rule data in Phase 2. `app/tests/policy_plans.py` is the
seeded plan generator the Phase 5 harness reuses (all 23 rules, 36 rule/verdict pairs, 63 wording
variants reached). Cost: about 50 µs more per evaluation (219 vs 168 µs, best of 3), because all facts
are derived up front; acceptable, and can become lazy later if the calendar suggestion needs it.

## 1. Baseline (measured, Windows, 2026-11-08)

| Item | Found |
|---|---|
| Policy rules | **23** rule IDs in `RULES` (`services/requirements/engine.py`, 1,512 lines). Each emits **at most one** requirement per evaluation. |
| Rule variants | 40 `add(...)` call sites = 41 verdict/text variants (the `no_handouts` helper serves both `food` and `bake_sale`). `food` alone has 11 variants (~200 lines). |
| Citations | **50** level-1 sources in `CITATIONS` (code), mirrored to `policy_sources` by the seed. |
| Verdicts | `ACTION`, `ASK`, `NOT_WITH_FUNDS`, `NOT_ALLOWED`, `INFO` from rules; `ANSWERED` set later by the office-answer override. |
| Tests | **112 passed** (engine 30, api 38, assistant 16, security 15, calendar 7, documents 3, provider 2, retention 1). |
| DB tables | `policy_sources` (id, name, version, source_url, passage, review_status) and `policy_rules` (id = rule ID PK, source_id, `definition` JSON = metadata only: title, reads_facts, "evaluator" pointer). Nothing reads `policy_rules` for evaluation; `/api/policies` returns it; the frontend doesn't call it. |
| Migrations | None. `seed.schema_is_current()` drops and rebuilds the demo DB when a known column is missing. No Alembic. |
| Dependencies | PyYAML is present only transitively (via `uvicorn[standard]`), not pinned. No Alembic. |

## 2. How the current engine works

`evaluate_plan(f, today, guidance)`:
1. **Derives locals** (these become the fact registry): `acts`, `university`, `sga`, `own`, `on_campus`,
   `vendor`, `eagle_vendor`, `venue` label, `near_dining`, `route` (food), `academic`, `reasons`
   (special event), `quote_food`, `snacks_ok`, `staff_shirts`, `agreements`, SGA `outside` costs.
2. **Emits requirements in a fixed order:** funding, register, org_registration, academic_space *or*
   food, bake_sale, gratuity, tax, apparel, gift, raffle, inflatable *or* structures, contract, performer,
   sound, movie, printing, police, sga_funding, sga_reimburse, sga_closeout, advertising.
3. **Output layer (stays Python):** `short_line()`, office-answer override (ASK → ANSWERED, lead time
   from a verified answer), deadlines (calendar days, business days, `after_event`), then
   `feasibility()` (offices, Decimal money buckets, status/headline). `policy/engine.py` adds the budget
   and telemetry.

**Cross-rule dependencies found (must be modelled explicitly):**
- `university_food_ok` is set inside 3 food branches and read by `gratuity` and `tax`.
- `police_paid` (police verdict ACTION) is read by `advertising`.
- `academic_space` firing suppresses `food` (`if academic … elif food`).
- `inflatable` firing suppresses `structures` (one emission, key chosen at runtime).

## 3. Fact registry (Phase 1, implemented) — `services/requirements/facts.py`

As built: also exposes `venue_label`, `vendor_label` (text values), `funding_unknown`, and the raw
`location`, `attendee_count`, `scale` input facts. API: `FACTS` (read-only registry), `derive(plan)`
(read-only mapping), `unregistered(names)` (= `needs_new_fact`), `describe()` (plain data for
validators, the review screen and AI prompts).

Pure functions over validated `QuoteFacts`, each with a stable name, return type, and explicit
unknown (`None`). Existing behaviour is preserved exactly, including where the current code treats
unknown as a default (documented per fact).

| Fact | Type | Derivation (existing code) | Unknown handling today |
|---|---|---|---|
| `activities` | set[str] | `activities()`: selected + implied by quote amounts | — |
| `funding_source` | enum | field | `"unknown"` is a value |
| `university_money` | bool | funding in university/sga/unknown | unknown → **treated as university** (stricter) |
| `sga`, `own_account`, `funding_unknown` | bool | funding equality | — |
| `on_campus` | bool | `location != "off_campus"` | unknown location → **on campus** (stricter) |
| `venue` / `venue_label` | enum / str | field / `VENUES` | label "the venue" |
| `venue_name`, `near_dining` | str / bool | `on_campus and venue_name in DINING_ADJACENT` | unknown → False |
| `academic_space` | bool | `on_campus and venue == academic_building` | — |
| `eagle_vendor` | bool | `is_eagle(vendor.name)` | — |
| `food_route` | enum or None | `food_route()` when food in activities | None = not stated |
| `quote_food` | bool | route caterer, or eagle_dining with an Eagle vendor | — |
| `special_event_reasons` / `special_event` | list[str] / bool | `special_reasons()` (>100, larger, outside guests, money, alcohol) | unknown booleans add no reason (see risk R4) |
| `size_known` | bool | reasons or attendee_count or scale known | — |
| `members_only`, `outside_guests`, `money_collected`, `alcohol`, `contract_terms` | bool or None | fields | tri-state; rules test `is: true` explicitly |
| `food_amount`, `gratuity_percent`, `sales_tax`, `apparel_amount`, `gift_card_amount` | Decimal or None | fields | None = unknown |
| `staff_shirts` | bool | university and apparel and not giveaway and apparel_amount | — |
| `agreements` / `has_agreements` | list[str] / bool | vendor terms (non-Eagle), inflatable, tent/stage, performer | — |
| `sga_outside_costs` / `has_sga_outside_costs` | list[str] / bool | off-campus, inflatable, tent/stage, performer, movie | — |
| `academic_problems` | list[str] | food/drink, amplified sound | — |

`needs_new_fact`: rules may reference only registered facts; a policy needing an unregistered input
(e.g. event end time) is reported as `needs_new_fact`, never approximated.

## 4. Decision-table format (Phase 2)

**Authoring and storage: JSON** (one file per rule, `backend/app/policy_data/usm/rules/<id>.json`), validated
by Pydantic (`extra="forbid"`). JSON rather than YAML: no new pinned dependency, the DB column is JSON,
and the LLM returns JSON. The review UI renders rules in plain English.

```json
{ "id": "gift", "title": "Gift cards", "version": 1, "status": "active",
  "effective_from": "2026-08-01", "order": 90,
  "applies_when": {"has_activity": "gift_cards"},
  "cases": [
    {"label": "own account", "when": {"fact": "own_account", "is": true},
     "then": {"verdict": "ASK", "summary": "…", "action": "…", "office": "Advisor",
              "sources": ["pcard-gift-cards", "lsi-banking"], "task_type": "question",
              "amount": {"calc": "gift_card_amount"}}},
    {"label": "university money", "when": "always", "then": {"verdict": "NOT_WITH_FUNDS", "…": "…"}}
  ] }
```

**Condition language (fixed, closed set):** `all`, `any`, `not`, `{"fact", "is"}` (equality incl.
`null` = unknown), `{"fact", "in": [...]}`, `{"fact", ">"|">="|"<"|"<=": number}`, `has_activity`,
`always`, plus `{"flag": name}`. **Three-valued logic:** a comparison on an unknown fact is UNKNOWN; a
case matches only when its condition is TRUE, so unknown never satisfies a case by accident.

**Deviations from the brief (each required by the real code, all still declarative):**
1. `<=` added: the $200 snack limit is `food_amount <= 200`.
2. `flag` references + `sets: [...]` on outcomes for the four cross-rule dependencies in §2. The
   validator checks a flag is only read by rules ordered after the rule that sets it.
3. **Conditional segments:** text and list fields may be a list of `{"text"|"item", "when"}` segments.
   Without this, `register` alone needs ~24 cases (special/not × size known × 6 venues).
4. **Named amount calculators** (`{"calc": "food_cost_with_gratuity"}`, `{"calc": "gratuity_excess",
   "limit": 20}`, `{"money": "336.00"}`): money math stays Python; limits and literal amounts live in data.
5. `short` (package line) moves into each case; `SHORT`, `SHORT_BY_VERDICT`, `FOOD_SHORT` become data.

**Outcome fields (closed set, mirrors today's `add()`):** verdict, title (override), summary, action,
office, sources, short, task_type, evidence_level, lead_days, lead_basis, lead_note, amount,
money_bucket, alternative, note, depends_on, food_route, special_reasons (calc), evidence, sets.

**Placeholders (closed registry):** `{vendor}`, `{venue}`, `{venue_name}`, `{what}`, `{reasons}`,
`{problems}`, `{agreements}`, `{sga_outside}`, `{gratuity_percent}`, `{sales_tax}`. Unknown
placeholders are rejected at validation, not at render time.

**Food:** stays **one rule with ID `food`** (tasks, office answers, Eagle Hub screen and the UI key on it),
written as ~11 labelled cases in groups: off-campus, donated, homemade, member snacks, outside caterer,
Eagle Dining. Splitting into several rule IDs would break stable IDs and need cross-rule exclusivity.

## 5. Evaluator and output layer (Phases 3–4)

`decision_table.evaluate(facts, rules) -> outcomes` walks active rules by `order`, applies
`applies_when`, takes the first TRUE case, renders placeholders, and returns `add()`-shaped dicts. The
existing Python output layer is refactored out of `evaluate_plan` into functions reused by both engines:
`apply_office_answers()`, `apply_deadlines()`, `feasibility()`, `budget()`. No calculation moves to data.
No `eval`/`exec`; conditions are walked by a ~100-line interpreter over Pydantic models.

## 6. Migration order and equivalence (Phase 5)

Dual engine: `evaluate_plan(..., engine=…)` with a per-rule switch (`legacy` | `table`). The legacy
engine also returns its intermediate flags so migrated rules can read `university_food_ok` /
`police_paid` before `food` / `police` migrate. Output order is preserved.

| Batch | Rules | Why this order |
|---|---|---|
| A | raffle, movie, sound, printing, org_registration, funding, sga_funding, sga_closeout | single case or one condition |
| B | gift, apparel, performer, academic_space (sets flag), bake_sale | verdict varies by funding/venue |
| C | register, contract, inflatable, structures, sga_reimburse, police (sets flag), advertising (reads it) | segments, lead times, business days, dependencies |
| D | tax, gratuity | read `university_food_ok`, money calculators |
| E | food | 11 cases, sets `university_food_ok` |

**Equivalence harness** (`tests/test_policy_equivalence.py` + a CLI report): a seeded generator of
**5,000+ plans** varying funding (4), location (on/off/unknown), venue (6), venue_name (dining-adjacent,
other, none), activity subsets, attendee count (none/20/100/101/500), scale, tri-state
members_only/outside_guests/money_collected/alcohol/contract_terms, food_source (5), vendor
(none/outside/Eagle/Aramark), food amount (none/0/150/200/200.01/260), gratuity (none/18/20/22), tax,
apparel and gift amounts, dates (none, past, inside/outside 2 and 4 weeks, weekend), and guidance sets
(none, verified in-scope answer with lead days, out of scope, expired). For every plan, compare the
**full** requirement list (every field, exact strings and order), feasibility and budget. Report each
mismatch by rule and field. A rule switches to `table` only at zero mismatches; expected outputs are
never edited to make the new engine pass. The 112 existing tests run against both engines.

## 7. Database changes (Phase 6)

`policy_rules` changes from "one row per rule ID" to "one row per rule version": surrogate PK,
`rule_id`, `version` (unique together), `status` (draft/approved/active/retired), `effective_from`,
`definition` (validated JSON), `source_versions`, `created_by`, `approved_by`, `approved_at`,
`previous_version_id`, `origin` (seed/manual/ai). New `policy_changes` history table (actor, action,
rule version, note, time), because `audit_events.org_id` is NOT NULL and policy is campus-wide.
*As built:* also `checksum`, `approval_note`, `activated_at`, `retired_at`, and a `rejected` status;
the reference column is `previous_id`. Instead of rebuilding the whole demo DB, an old-shape
`policy_rules` (nothing references it) is dropped and rebuilt alone, so events and knowledge survive.
Phase 8 adds `policy_source_versions` (source_id, fetched_at, fingerprint, text, status). The demo DB is
rebuilt via `schema_is_current()` (synthetic data only); Alembic remains a later enhancement.

## 8. Compatibility risks

| ID | Risk | Mitigation |
|---|---|---|
| R1 | Wording drift: tests and the UI match exact strings | Byte-for-byte comparison in the harness |
| R2 | Output order changes the UI graph and task order | Explicit `order`; order compared in the harness |
| R3 | Hidden cross-rule dependencies (§2) | Explicit flags, validated ordering |
| R4 | Today some unknowns default to the permissive branch (e.g. unknown `outside_guests` gives no special-event reason → 2-week lead time) | Preserved for equivalence and **listed as a policy question**, not changed silently |
| R5 | Python truthiness: `$0` amounts behave like "none" in several places | Kept inside Python calculators and facts, tested at 0 |
| R6 | `main.py` re-evaluates the plan for many candidate dates (calendar suggestion) | Rules parsed and validated once, cached; benchmark vs legacy |
| R7 | Policy is campus-wide but roles are org-scoped (an RHA advisor approving USM rules is a privilege jump) | **Decision for Phase 7:** add a seeded demo `policy_admin` identity (recommended), or let the advisor approve for the demo |
| R8 | Rebuilding the demo DB on schema change wipes demo state | Synthetic data only; reseeded automatically |
| R9 | Uncommitted work (47 files) on the branch | Commit a baseline checkpoint before Phase 1 |

## 9. Tests to add per phase

- Phase 1: one test per fact, including unknown inputs and `$0`.
- Phase 2: schema rejects unknown operators, facts, flags, placeholders, fields, source IDs, flag order.
- Phase 3: three-valued logic, first-match, `applies_when`, segments, calculators.
- Phase 5: equivalence harness (5,000+ plans) + existing 112 tests on both engines.
- Phases 6–11: versioning, future-dated activation, rollback, unauthorized activation, impact preview,
  watcher fingerprints, AI proposal validation (quote must exist, no unknown facts/ops, injection text
  ignored), and an offline test proving evaluation makes zero network/LLM calls.
