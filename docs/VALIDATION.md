# Verification performed

The redesigned application was checked locally on macOS with Python 3.13, Node 25, and Vite 8. Backend package versions are pinned; frontend resolved versions are in `package-lock.json`.

| Check | Observed result |
|---|---|
| `python -m ruff check app` | Passed |
| `pytest app/tests -q` | **77 passed** |
| `npm run typecheck` | Passed in strict mode |
| `npm run lint` | Passed |
| `npm run build` | Type check + Vite production build passed (~1.5 s) |
| `npm run test:e2e` against `scripts/pitch.sh` | **7 passed** |
| Axe checks within the browser suite | No violations in the audited WCAG 2 A/AA and 2.1 AA tagged checks |
| `npm audit --omit=dev --audit-level=moderate` | Zero reported runtime advisories at verification time |
| `bash -n scripts/pitch.sh` and `bash -n scripts/dev.sh` | Passed |
| `./scripts/pitch.sh` | Started both services successfully with local-only extraction and the built frontend |

## Security regressions

The original adversarial run reproduced 13 failing cases in a 14-case audit module. The implemented fixes passed the original suite and all added cases. An additional test verifies local-only mode blocks hosted extraction without incrementing the LLM-call counter. See [the security review](./SECURITY-REVIEW.md) for exact findings and scope.

The full backend suite covers financial arithmetic, the cited requirements engine (lead times, business-day contract deadlines, funding-source rules, money split, citation integrity), the evidence ladder (independent verification, scope, expiry, private-by-default sharing, foreign-evidence rejection), plan preservation on quote re-extraction, recorded office approvals, missing evidence, gift-card routing, apparel certification, contract detection, active membership revocation, cross-organization denial, incoming-officer receipt restrictions, role-header spoofing, guarded transitions and dependencies, official completion denial, advisor-only internal review, wrong-event evidence, replay reset, actual PDF output, permission-filtered packet exports, blank signatures, safe form fallbacks, reviewed coordinate mapping, upload types and sizes, non-page PDF channels, sensitive free-text/filename screening, sanitized error responses, session rotation/environment boundaries, retained internal-review invalidation, retention, and real evaluator telemetry.

Hosted extraction is tested with an HTTP stub for redaction, evidence-field resetting, latency measurement, missing token usage, and safe failure. No external model account or official university service was exercised. Official-form tests use synthetic templates, not verified USM templates.

## Browser verification

The seven Playwright tests exercise:

1. Actual PDF upload that keeps the plan, $640 total, zero LLM calls, cited source links, feasibility change after moving the date, funding-source changes, recording and independently verifying an office answer, poisoned invoice handling, fact confirmation, owner assignment, private task evidence, preparation completion, task graph, advisor denial/acknowledgment, ZIP download, IEEE isolation, incoming restrictions, replay and refresh persistence.
2. A 390px mobile workspace without horizontal page overflow.
3. The five-beat pitch with all external network requests blocked, an internet-offline browser event while localhost remains reachable, zero main-frame navigations, actual advisor/incoming identities, reset approvals, excluded evidence, and restart from the incoming perspective.
4. Workspace and simulator accessibility, keyboard focus wrapping, Escape/focus restoration, controlled graph dragging, and 390px/768px/1024px responsive widths.
5. A transport outage: last budget remains unchanged/read-only, a healthy public probe does not restore writes, and explicit reconnection re-verifies identity and refreshes data.
6. The equivalent gateway-error path, using a failed API response rather than a transport error.
7. Accessibility checks for the playbook, activity view, source evidence, email editor, and task evidence dialog.

The complete production browser run finished with **7 passed in 1.3 minutes** on this machine. This is an observation of the test run, not a performance guarantee. The five-beat test separately enforces completion within 60 seconds; narrated guidance allocates a 60-second demonstration inside the [150-second pitch](./PITCH.md). All UI evaluator timing comes from the actual backend request.

## Practical limits

Automated accessibility checks do not constitute full accessibility certification; screen-reader and user studies remain appropriate. Backend tests emit upstream Starlette/httpx and PyMuPDF native-extension deprecation warnings. Runtime dependencies have zero reported advisories in the recorded audit; the development toolchain still reports moderate transitive advisories. This work is not an independent security audit or institutional deployment approval.
