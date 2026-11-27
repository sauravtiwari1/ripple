# Architecture

The browser talks to the Vite app on port 3000. Vite's dev and preview servers proxy `/api/*` to FastAPI on port 8000, so requests stay same-origin and opaque session cookies stay HttpOnly. FastAPI checks the session and live membership on each protected request. SQLite enforces foreign keys.

```mermaid
flowchart LR
  UI[Vite + React + TanStack Query] --> API[FastAPI / typed Pydantic contracts]
  UI -->|description or voice| Assistant[Assistant: built-in parser or optional hosted model]
  Assistant -->|plan facts only| Facts
  API --> Auth[Session + organization + role enforcement]
  Auth --> DB[(SQLAlchemy / SQLite)]
  API --> Extract[PyMuPDF / sensitive-field screening]
  Extract --> Facts[Typed facts + provenance]
  Facts --> Rules[Decision-table evaluator + Decimal money]
  Store[(Versioned rule store)] --> Rules
  Review[Policy review: watcher, proposals, impact preview, approval] --> Store
  Knowledge[(Evidence ladder: office answers, outcomes, recollections)] --> Rules
  Calendar[Campus calendar copy] -.->|heads-up only| UI
  Rules --> Tasks[Persistent workflow + dependencies]
  Tasks --> Packet[PDF drafts + permitted evidence ZIP]
  DB --> Memory[Organization-owned knowledge]
  Memory --> Replay[Next-year event / reset approvals]
  Replay --> Rules
```

## Data model

Eighteen tables, in four groups:

| Group | Tables |
|---|---|
| Identity | `users`, `organizations`, `memberships`, `sessions` |
| Policy | `policy_sources`, `policy_rules` (one row per rule version), `policy_changes`, `policy_source_snapshots`, `policy_review_tasks`, `policy_proposals` |
| Events | `event_templates`, `event_instances`, `event_facts`, `documents`, `workflow_tasks`, `task_evidence` |
| Knowledge and audit | `guidance`, `audit_events` |

Monetary values are serialized as decimal strings in validated fact JSON, and no float enters a money calculation. JSON fields hold typed facts, dependency IDs, provenance and compact reusable knowledge. Ownership, membership, evidence references and event links use relational foreign keys and indexes.

## Evaluation

`GET /api/events/{id}` refreshes the derived analysis and synchronizes tasks with the requirements. The plan's facts are evaluated against the active versions of all 23 decision tables, then the Python output layer applies verified office answers, counts deadlines back from the event date, and splits money into buckets. All rules are cheap enough to re-run in full on every change; `affected_rules` reports which rules read the changed facts. Event revisions reject stale edits; this is not a distributed transactional editor. See [POLICY-ENGINE.md](./POLICY-ENGINE.md).

## Workflow

Fact edits invalidate previous internal review and task completion. Tasks follow the requirements and depend on each other where the dependency is real; for example, contract review waits on the inflatable answer. Office tasks complete only with the office's written approval attached, recorded as "approval recorded". Question tasks close only when a level-2 office answer is verified by the advisor. An answer the advisor records counts as verified; answers students record wait for the advisor. Advisor acknowledgment is always internal review.

## Handover

Replay creates a separate event for the next year, copies the plan, resets approvals and evidence, and assigns the incoming treasurer. Knowledge (the `guidance` table) belongs to the organization, so it carries forward automatically. An answer applies only inside its venue scope and before its re-check date, so last year's answer is shown but flagged for re-check. Prior documents and signatures are never copied.

## Optional hosted models

The optional hosted adapters receive only sanitized text and return structured JSON validated with Pydantic. They have no workflow tools, authentication controls, filesystem access or database session. Hosted-model output never determines a policy verdict. Every hosted path has a deterministic fallback and fails without changing facts or approvals.

## Schema management

Startup uses SQLAlchemy `create_all` rather than migration history, which suits a prototype with synthetic data. Schema evolution in production should use reviewed Alembic migrations.
