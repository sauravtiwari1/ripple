# RIPPLE

**Know what it takes before you make it happen.**

RIPPLE is an event-planning assistant for university student organizations. An officer describes an event in plain language (date, venue, head count, who pays, food, activities, and an optional vendor quote), and RIPPLE lists the policies, offices, approvals and deadlines that plan involves. Every requirement cites a published university source or a verified office answer. When no written rule settles a question, RIPPLE drafts the question for the right office and stores the answer, so the next year's officers do not start over.

RIPPLE does not approve or submit anything. Offices make decisions; RIPPLE records them and prepares the paperwork.

> **Status:** research prototype built for the University of Southern Mississippi (USM). It is not affiliated with or endorsed by the university. All people, organizations' records, vendors, quotes and office replies in the demo data are fictional; policy excerpts point to public USM pages and are not official determinations.

## Features

- **Plain-language planning.** Type or speak the plan (Web Speech API in Chrome and Edge). A built-in parser reads it offline; an optional hosted model can be enabled instead.
- **Feasibility check.** A verdict for the chosen date and, when the date cannot work, the earliest date that meets every deadline.
- **Requirements engine.** 23 policy rules covering event registration, special events, catering, snacks, bake sales, apparel, gift cards, raffles, movies, academic spaces, inflatables and structures, contracts, performers, printing, advertising, campus police, and student-government funding. Each requirement names its office and source; deadlines are counted back from the event date.
- **Money review.** Quoted costs are split into *not with university funds*, *needs approval first*, and *avoidable*, using exact decimal arithmetic.
- **Evidence ladder.** Published policy, verified office answer, organization outcome, and officer recollection. Only the first two can settle a requirement, and office answers are scoped to a venue and re-checked every July 1.
- **Task tracking.** Tasks with real dependencies. Office tasks complete only when the office's written approval is attached.
- **Handover.** A next-year event copies the plan and the organization's knowledge, resets approvals, and flags answers due for re-checking.
- **Form preparation.** Answers laid out in the order of the university's event form, plus a draft packet (worksheets, question drafts, permitted evidence) as a ZIP.
- **Campus calendar notice.** Warns when a similar event is scheduled at the same time, using the public calendar feed. It never changes a verdict.
- **Policy administration.** Versioned rules with impact previews, approval, rollback and history; a watcher for changes to cited sources; and optional AI-drafted rule proposals that require human approval.
- **Security.** Server-side organization and role checks on every request, PDF screening for embedded instructions and sensitive data, and restricted evidence that other organizations cannot access.

## How it works

Facts are derived in Python, policy is defined in versioned decision tables, and outcomes (dates, amounts, verdicts) are calculated in Python. Language models are optional: they can read a description or propose a rule change, but they never decide a verdict, and student evaluations never call a model.

| Layer | Technology |
|---|---|
| Frontend | Vite, React 19, TypeScript, TanStack Query, React Flow, Radix Colors |
| Backend | FastAPI, Pydantic 2, SQLAlchemy 2, SQLite |
| Documents | PyMuPDF, pypdf, ReportLab |
| Optional models | OpenRouter (OpenAI-compatible API) via `instructor` |
| Tests | pytest, Playwright, axe-core |

See [Architecture](./docs/ARCHITECTURE.md) and [Policy engine](./docs/POLICY-ENGINE.md) for details.

## Getting started

Requirements: Python 3.11 or later, and Node.js 20.9 or later (Node.js 22 LTS recommended).

### macOS and Linux

```sh
# Backend (terminal 1)
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```sh
# Frontend (terminal 2)
cd frontend
npm ci
npm run dev
```

Alternatively, once dependencies are installed, `./scripts/dev.sh` starts both services and stops them on Ctrl+C.

### Windows (PowerShell)

```powershell
# One-time setup, from the repository root
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd ..\frontend
npm ci
```

```powershell
# Terminal 1, from backend
.venv\Scripts\python -m app.seed
.venv\Scripts\python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 2, from frontend
npm run dev
```

The scripts in `scripts/` are Bash scripts for macOS and Linux.

### Using the app

Open **http://127.0.0.1:3000**. The API reference is at **http://127.0.0.1:8000/docs**.

Use `127.0.0.1` consistently rather than `localhost`, because session cookies are host-specific. On first visit the app signs in as a demo identity (a student treasurer); the identity switcher changes to the advisor, an incoming officer, a member of another organization, or the policy reviewer (`/policy`). The walkthrough bar at the bottom of the screen steps through the main workflow, and **Restart** resets the demo data.

The first startup seeds the database automatically; `python -m app.seed` initializes it explicitly.

### Offline demo mode

Offline mode serves the production build and disables every hosted request (models and calendar download). Start the backend online once first, so a copy of the campus calendar is saved.

```sh
cd frontend && npm run build && cd ..
./scripts/demo.sh
```

On Windows, set `$env:RIPPLE_OFFLINE = "1"` before starting the backend without `--reload`, and run `npm run start` in `frontend` after `npm run build`.

## Configuration

No environment file is required. To customize settings, copy [.env.example](./.env.example) to `.env` and start the backend with `--env-file ../.env`.

| Variable | Default | Purpose |
|---|---|---|
| `RIPPLE_ENV` | `development` | `production` disables demo identities, reset and sample-loading endpoints. A production identity integration is not included |
| `SCENARIO_DATE` | `2026-11-09` | Fixed "today" used by the demo data |
| `RIPPLE_OFFLINE` | `0` | `1` disables all hosted requests |
| `OPENROUTER_API_KEY` | none | Enables the optional hosted models |
| `OPENROUTER_MODEL` | `openrouter/free` | Model for the assistant |
| `OPENROUTER_POLICY_MODEL` | `OPENROUTER_MODEL` | Model for rule proposals |
| `RIPPLE_ASSISTANT_AI` | `1` | `0` keeps the student assistant on the built-in parser while rule proposals still use the model |
| `RIPPLE_ASSISTANT_TIMEOUT` | `8` | Seconds before the assistant falls back to the built-in parser |
| `RIPPLE_POLICY_AI_TIMEOUT` | `120` | Seconds allowed for a rule proposal |
| `RIPPLE_CALENDAR_REFRESH` | `05:00` | Daily calendar refresh time (US Central); `off` disables it |
| `RETENTION_DAYS` | `365` | Retention period for private uploads |
| `FRONTEND_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Allowed browser origins |

Never commit `.env`.

## Testing

```sh
# Backend, from backend/ with the virtual environment active
python -m pytest app/tests -q

# Frontend, from frontend/
npm run typecheck
npm run lint
npm run build
npx playwright install chromium   # once
npm run test:e2e
```

Backend tests use a temporary SQLite database. The browser tests start the servers if needed and reset the demo database. Linting uses `ruff` (`pip install ruff`, then `python -m ruff check app`).

## Project structure

```text
├── backend/
│   ├── app/
│   │   ├── main.py              API routes and authorization
│   │   ├── auth/                Sessions, memberships and role checks
│   │   ├── models/              SQLAlchemy models (18 tables)
│   │   ├── schemas/             Pydantic request and response models
│   │   ├── policy_data/usm/     Decision-table rule files
│   │   ├── services/
│   │   │   ├── requirements/    Facts, rule format, evaluator and output layer
│   │   │   ├── policy/          Rule store, impact preview, source watcher, AI proposals
│   │   │   ├── assistant/       Description parser, optional model, answer package
│   │   │   ├── workflow/        Tasks and dependencies
│   │   │   ├── extraction/      Quote parsing (PyMuPDF) and optional hosted extraction
│   │   │   ├── documents/       Packet generation
│   │   │   ├── calendar/        Campus calendar feed
│   │   │   └── security/        PDF screening, redaction, retention
│   │   ├── seed/                Synthetic demo data
│   │   └── tests/
│   └── requirements.txt
├── frontend/
│   ├── app/                     Main workspace and styles
│   ├── components/              Assistant, workflow graph, policy review, dialogs
│   └── tests/                   Playwright tests
├── sample_data/                 Fictional sample PDFs
├── scripts/                     Development and offline demo launchers
└── docs/
```

## Documentation

- [Architecture](./docs/ARCHITECTURE.md)
- [Policy engine](./docs/POLICY-ENGINE.md)
- [Policy sources and the evidence ladder](./docs/POLICIES.md)
- [Security and privacy model](./docs/SECURITY.md) and [security review](./docs/SECURITY-REVIEW.md)
- [Design and accessibility](./docs/DESIGN.md)

## Limitations

- No single sign-on, no integration with university systems, no email sending, and no purchases. Demo identities are not production authentication.
- The quote parser reads labeled text-based PDFs. Scanned or image-only PDFs would need OCR.
- Sensitive-data screening is pattern-based and can produce false positives and false negatives.
- Business-day calculations skip weekends but not university holidays.
- Next-year replay is currently fixed to 2027.
- SQLite with `create_all` and no migrations; production use would need Alembic, hardened file storage, malware scanning, rate limiting, and an institutional privacy and security review.
- Policy sources were retrieved in November 2026 and must be re-checked before being relied on. No FERPA compliance or university approval is claimed.

## License

Released under the [MIT License](./LICENSE).
