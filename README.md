# RIPPLE

**Know what it takes before you make it happen.**

Student organizations can have the budget and still not be allowed to spend it the way they planned. RIPPLE takes an event plan (date, venue, size, who pays, what's happening, plus an optional vendor quote) and shows the policies, offices, approvals and deadlines involved. Every requirement cites a published USM source or a recorded, verified office answer. When a rule is unclear, RIPPLE turns it into a question for the right office and saves the answer, scoped and re-checked each July 1, so the next officer doesn't start over.

RIPPLE doesn't replace Eagle Hub, SOARFIN or any office, and it never approves anything. Offices decide; RIPPLE records what they said. A Vite + React + TypeScript app talks to a persistent FastAPI / SQLAlchemy / SQLite backend. The demo needs no API key or internet after installation.

For a presentation, build the frontend beforehand and run `./scripts/pitch.sh`. See the [policy sources and evidence ladder](./docs/POLICIES.md) and the [security review](./docs/SECURITY-REVIEW.md).

## Start locally

Requirements: Python 3.11+ and Node.js 20.9+ (Node.js 22 LTS recommended).

### macOS / Linux

From the `ripple` directory, open two terminals:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```sh
cd frontend
npm ci
npm run dev
```

Open **http://127.0.0.1:3000**. API reference: **http://127.0.0.1:8000/docs**.

Alternatively, after installing dependencies, run `./scripts/dev.sh` from this directory. It starts both services on loopback and shuts down its child processes on Ctrl-C. Use the same browser host throughout (`127.0.0.1` is recommended) because session cookies are host-specific.

### Windows (PowerShell)

`scripts/dev.sh` and `scripts/pitch.sh` are bash scripts and don't run on Windows. Use two PowerShell terminals instead. The Windows virtual environment is called `.venv-win` so it doesn't clash with a macOS `.venv` in a shared folder. Commands call its `python.exe` directly, so you don't need `Activate.ps1` (which Windows often blocks). `requirements.txt` includes `tzdata`, which Windows needs for the campus calendar's Central time zone.

**One-time setup** (from the `ripple` directory):

```powershell
cd backend
python -m venv .venv-win
.venv-win\Scripts\python -m pip install -r requirements.txt
cd ..\frontend
npm ci
```

If `node_modules` was copied from a Mac, run `npm ci` again: it contains macOS-only binaries.

**Terminal 1, backend** (from `ripple\backend`):

```powershell
.venv-win\Scripts\python -m app.seed
.venv-win\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Terminal 2, frontend** (from `ripple\frontend`):

```powershell
npm run dev
```

Open **http://127.0.0.1:3000** and click **Restart** in the demo bar to start from the golden demo. Stop each server with **Ctrl+C**.

**Pitch mode on Windows** (offline, built frontend; the equivalent of `scripts/pitch.sh`). Start the backend once while online first, so the campus calendar copy is saved; offline mode reads that copy.

```powershell
# once, while online (from ripple\frontend)
npm run build

# Terminal 1 (from ripple\backend)
$env:RIPPLE_OFFLINE = "1"
.venv-win\Scripts\python -m app.seed
.venv-win\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log

# Terminal 2 (from ripple\frontend), after the backend prints "Application startup complete"
npm run start
```

**Troubleshooting**
- *`ZoneInfoNotFoundError: 'No time zone found with key America/Chicago'`*: `tzdata` is missing; rerun the `pip install -r requirements.txt` step.
- *"Port 3000/8000 is already in use"*: another copy is running. Close it, or find and stop it with `Get-NetTCPConnection -LocalPort 3000,8000 -State Listen` and `Stop-Process -Id <OwningProcess>`.
- *Signed out / 401 after switching between `localhost` and `127.0.0.1`*: the session cookie is host-specific; always use `http://127.0.0.1:3000`.
- *Optional assistant LLM*: copy `.env.example` to `.env`, set `OPENROUTER_API_KEY` and `RIPPLE_OFFLINE=0`, and start the backend with `--env-file ..\.env`.
- *Refresh the campus calendar now*: `.venv-win\Scripts\python -m app.services.calendar` from `ripple\backend`.
- *Tests*: `.venv-win\Scripts\python -m pytest app/tests -q` from `ripple\backend`.

The first development startup seeds the database automatically. `python -m app.seed` explicitly initializes it. The UI signs in as the synthetic RHA treasurer on first visit. The demo identity switcher issues a new backend session; it is not production sign-in.

No environment file is required. For customization, copy [.env.example](./.env.example) to `.env`, and use `uvicorn app.main:app --env-file ../.env --reload --host 127.0.0.1 --port 8000` from the backend. `RIPPLE_ENV=production` disables demo identity, reset, sample-loading, and security-demo endpoints; a real identity integration is intentionally not supplied.

## Project map

```text
ripple/
├── frontend/
│   ├── app/                 Workspace page and global styles (Vite + React + TypeScript)
│   ├── components/          React Flow graph, task evidence controls, API types
│   ├── tests/               Playwright desktop and mobile demo tests
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── main.py          Typed API routes and authorization orchestration
│   │   ├── db.py            SQLite engine, FK enforcement, session factory
│   │   ├── auth/            Hashed-cookie sessions and organization/role checks
│   │   ├── models/          Fourteen relational tables
│   │   ├── schemas/         Pydantic request, response, and extraction models
│   │   ├── services/
│   │   │   ├── extraction/  PyMuPDF local parser and optional hosted adapter
│   │   │   ├── policy/      Explicit Python rule functions and Decimal math
│   │   │   ├── workflow/    Persistent tasks, dependency recalculation, audit
│   │   │   ├── documents/   PDF worksheets, form filling, ZIP manifest
│   │   │   └── security/    PDF validation, sensitive-field checks, retention
│   │   ├── seed/            Synthetic users, event, playbook, PDFs, policies
│   │   └── tests/           Backend success and failure tests
│   ├── templates/official/  Optional reviewed official PDF templates
│   ├── private/             Ignored database and generated private uploads
│   └── requirements.txt
├── sample_data/             Real, generated fictional PDFs
├── scripts/dev.sh
└── docs/                    Architecture, security, policy, demo, validation
```

## The assistant

The app opens on one question: **What are you planning?** Type or click **Speak** (Chrome/Edge; Web Speech API via `react-speech-recognition`). RIPPLE answers with a short package: the verdict, *Do next* (with dates), *Not with university money*, *Ask first*, and anything still missing.

- **Without a key** a built-in parser reads the description (whole-word matching, no network).
- **With `OPENROUTER_API_KEY`** an OpenRouter model (default `openrouter/free`) reads it through `instructor` with Pydantic validation, and rewords the package. Free models still need a key, and free use is capped at 20 requests/minute and 50/day without credits. The model can't add a rule, date or amount: reworded lines that introduce any new number are rejected, and verdicts always come from the rules engine. `RIPPLE_OFFLINE=1` (used by the pitch launcher) disables it.

## What works

- **Event-first plan:** date, place, head count, who pays (SGA funding, other university money, or the group's own), where the food comes from, activities, and whether it's members only, open to the community, selling tickets, or serving alcohol. A vendor quote is optional, and re-reading a quote never overwrites the officer's plan.
- **Feasibility verdict:** for example, "23 days is shorter than LSI's 4-week minimum for a special event (more than 100 people)," with one date to move to: the first that meets the deadline and, when the campus calendar is loaded, has no similar events. The demo's "today" is Monday, Nov 9 2026 (`SCENARIO_DATE`). A banned activity (a raffle, food in a classroom) changes the verdict to "Change the plan first".
- **Requirements engine:** 23 deterministic rules covering registration and special events, catering and snacks, donated and homemade food, bake sales, apparel, gift cards, raffles, movies, academic spaces, inflatables and structures, contracts, performers, printing, advertising, police, and SGA funding before and after the event. Each cites its source and names the office. Deadlines count back from the event date (business days for contract review), and SGA's report is due two weeks after it. Money is split into *not with university funds*, *needs approval first*, and *avoidable*.
- **Ready for Eagle Hub:** the answers Eagle Hub's event form asks for, in its order, with copy buttons. RIPPLE submits nothing.
- **Campus calendar heads-up:** if a similar one-off event is on at the same time, RIPPLE says so and suggests the nearest date that meets every deadline and has none. It's a heads-up, never a "no": the verdict doesn't change. Events come from [Eagle Hub's public calendar feed](https://usm.campusgroups.com/ical/usm/ical_usm.ics), the same one Eagle Hub offers for "add to my calendar"; it needs no sign-in or key. RIPPLE keeps a trimmed copy (title, host, type, tags, times, link; no descriptions) and refreshes it when it starts, if the copy is a day old, and then daily at `RIPPLE_CALENDAR_REFRESH` (default `05:00`, Central; `off` turns it off). `python -m app.services.calendar` refreshes it now. Offline mode only reads the saved copy. The feed hides most locations unless you sign in, so similar means the same kind of event at the same time, not the same building. Weekly meetings, practices and our own events are ignored.
- **Tracking:** "Start tracking" confirms the plan. Tasks use the answer's words and show progress ("2 of 13 done"). When an office answers, "Follow its answer" becomes the next dated task.
- **Evidence ladder:** published policy → verified office answer → organization outcome → officer recollection. Only a level-2 answer verified by the advisor, within its venue scope and before its July 1 re-check, can settle a question or supply a lead time. An answer the advisor records counts as verified; answers students record wait for the advisor.
- **Private by default:** knowledge stays inside the organization. An advisor can share a verified answer with other organizations, scope attached. Another organization's evidence files never cross over.
- **Tasks with real dependencies:** for example, contract review waits on the inflatable answer. Office tasks complete only when the office's written approval is attached ("approval recorded"). Question tasks close only through a verified answer.
- **Handover:** next year's plan resets approvals and excludes old receipts, carries saved answers, and flags any past their re-check date.
- **Kept from the original build:** real PDF extraction with page provenance, exact Decimal money math, a poisoned-invoice defense, organization and role enforcement, HTTP 403 on restricted evidence, a draft packet ZIP with requirement worksheets and question drafts, an audit trail, and accessible dialogs.

## Verify

```sh
cd backend
source .venv/bin/activate
pytest app/tests -q
```

```sh
cd frontend
npm run typecheck
npm run lint
npm run build
npx playwright install chromium  # once, during setup
npm run test:e2e
```

Playwright starts the servers if needed. The end-to-end suite resets the synthetic demo, so avoid running it during a presentation. Tests use a separate temporary SQLite database for backend checks. Browser tests use the development demo database.

See [validation notes](./docs/VALIDATION.md) for the checks actually run, [architecture](./docs/ARCHITECTURE.md), [security model](./docs/SECURITY.md), and [policy/source and official form notes](./docs/POLICIES.md).

## Optional hosted extraction

Set `RIPPLE_OFFLINE=0` to permit this optional path. The pitch launcher forces local-only mode; no hosted request is made in that mode.

Set `LLM_BASE_URL` (an OpenAI-compatible API base), `LLM_API_KEY`, and `LLM_MODEL` in the backend environment. Explicitly call `POST /api/events/{id}/extract?document_id={id}&provider=hosted`. The normal UI always uses local extraction. Sanitized text enters a JSON-only adapter, followed by Pydantic validation. The model receives no tools or database connection. Calls are counted per event, latency is measured, and missing provider token usage stays null / not reported. Failed attempts are counted and do not modify facts or approvals. This optional path needs a configured service and is tested with a stub, not a real account.

## Limits and next steps

- No SSO, Eagle Hub or SOARFIN integration, purchase transactions, email sending, or genuine financial records are included. Policy excerpts are pointers to public USM pages, not official determinations.
- The deterministic parser targets labeled text-based quotes, including the fixtures. Unknown layouts may produce partial/unknown fields. Image-only/scanned PDFs require future OCR; extraction confidence is represented as an unconfirmed status rather than an invented probability.
- Official form field names and coordinate maps must be reviewed for each template. Without a supported map, the original flat form is preserved with a draft watermark and an accompanying worksheet. Signatures, certifications, and approvals remain blank.
- All 14 rules are reevaluated on every change because the rule set is small. The published sources were retrieved in November 2026 and must be re-checked; one (outdoor staked items) still needs its source link.
- SQLite and schema creation suit a local prototype. Add Alembic migrations, atomic concurrency controls, production identity, hardened file storage, malware scanning, full audit controls, and institutional privacy/security review before deployment. Retention cleanup is an explicit command, not an automatically scheduled service.
- The browser email editor is an ephemeral draft; event facts, tasks, evidence, templates, and replay state persist in SQLite. The packet regenerates current email drafts from the stored event.
- No FERPA certification, end-to-end encryption, university approval, or confirmed savings is claimed.
