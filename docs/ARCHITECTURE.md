# Architecture

The browser talks to the Vite app on port 3000. Vite's dev and preview servers proxy `/api/*` to FastAPI on port 8000, so requests stay same-origin; opaque session cookies stay HttpOnly. FastAPI checks the session and live membership on each protected request. SQLite enforces foreign keys.

```mermaid
flowchart LR
  UI[Vite + React + TanStack Query] --> API[FastAPI / typed Pydantic contracts]
  UI -->|description or voice| Assistant[Assistant: built-in parser or OpenRouter via instructor]
  Assistant -->|plan facts only| Facts
  API --> Auth[Session + organization + role enforcement]
  Auth --> DB[(SQLAlchemy / SQLite)]
  API --> Extract[PyMuPDF / sensitive-field screening]
  Extract --> Facts[Typed unconfirmed facts + provenance]
  Facts --> Rules[Cited requirements engine + Decimal money]
  Knowledge[(Evidence ladder: office answers, outcomes, recollections)] --> Rules
  Rules --> Tasks[Persistent workflow + dependencies]
  Tasks --> Packet[PDF drafts + permitted evidence ZIP]
  DB --> Memory[Organization-owned playbook]
  Memory --> Replay[New 2027 instance / reset approvals]
  Replay --> Rules
```

The fourteen tables separate users, organizations, memberships, sessions, policy sources, policy rule metadata, documents, templates, event instances, event facts, workflow tasks, task evidence, and audit events. Monetary values are serialized as decimal strings in validated fact JSON. No float enters a money calculation. JSON fields represent typed facts, dependency IDs, provenance, and compact reusable knowledge; ownership, user membership, evidence references, and event links have relational foreign keys and indexes.

`GET /api/events/{id}` refreshes derived analysis and synchronizes task requirements. The actual evaluator is timed with `perf_counter_ns`; network time is measured separately in the browser. All 23 rules are cheap enough to rerun in full. `affected_rules` reports fact dependencies, not a false claim of partial execution. Event revisions reject sequential stale edits. This is not a distributed transactional editor.

Fact edits invalidate previous internal review and task completion. Tasks follow the requirements and depend on each other where it's real; for example, contract review waits on the inflatable answer. Office tasks complete only with the office's written approval attached, recorded as "approval recorded." Question tasks close only when a level-2 office answer is verified by the advisor. An answer the advisor records counts as verified; answers students record wait for the advisor. Advisor acknowledgment is always internal review.

Replay creates a separate event for the next year, copies the plan, resets approvals and evidence, and assigns the incoming treasurer. Knowledge (the `guidance` table) belongs to the organization, so it carries forward automatically. An answer applies only inside its venue scope and before its re-check date, so last year's answer is shown but flagged for re-check. Prior documents and signatures are never copied.

The optional hosted adapter only receives sanitized text and returns structured JSON. It has no workflow tools, authentication control, filesystem API, or database session. Pydantic validation and evidence-field resetting occur after extraction. Hosted-model output never determines policy verdicts.

The startup uses SQLAlchemy `create_all` rather than migration history. For an initial prototype this is explicit; schema evolution in production should use reviewed Alembic migrations.
