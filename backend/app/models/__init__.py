from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "org_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Session(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires: Mapped[datetime] = mapped_column(DateTime)


class PolicySource(Base):
    __tablename__ = "policy_sources"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    version: Mapped[str]
    source_url: Mapped[str | None]
    passage: Mapped[str]
    review_status: Mapped[str] = mapped_column(default="UNVERIFIED_DEMO")


class PolicyRule(Base):
    """One version of one decision-table rule (services/policy/rule_store.py owns every change).

    `definition` is the rule's authoring JSON without its lifecycle keys; `version`, `status` and
    `effective_from` live in columns. Versions are immutable once stored: a change is a new version.
    Only `active` versions whose `effective_from` has arrived are evaluated."""

    __tablename__ = "policy_rules"
    __table_args__ = (UniqueConstraint("rule_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[str] = mapped_column(String, index=True)
    version: Mapped[int]
    status: Mapped[str] = mapped_column(index=True)
    effective_from: Mapped[date] = mapped_column(Date)
    source_id: Mapped[str] = mapped_column(ForeignKey("policy_sources.id"))
    definition: Mapped[dict] = mapped_column(JSON)
    checksum: Mapped[str]
    # Version of every cited source when this rule version was written: {source_id: version}.
    source_versions: Mapped[dict] = mapped_column(JSON, default=dict)
    previous_id: Mapped[int | None] = mapped_column(ForeignKey("policy_rules.id"))
    origin: Mapped[str]  # seed | manual | ai
    created_by: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(default=now)
    approved_by: Mapped[str | None] = mapped_column(default=None)
    approved_at: Mapped[datetime | None] = mapped_column(default=None)
    approval_note: Mapped[str | None] = mapped_column(default=None)
    activated_at: Mapped[datetime | None] = mapped_column(default=None)
    retired_at: Mapped[datetime | None] = mapped_column(default=None)


class PolicyChange(Base):
    """Append-only history of every rule-version change. Policy is campus-wide, so this is
    separate from the org-scoped audit_events."""

    __tablename__ = "policy_changes"
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_version_id: Mapped[int] = mapped_column(ForeignKey("policy_rules.id"), index=True)
    rule_id: Mapped[str] = mapped_column(String, index=True)
    version: Mapped[int]
    action: Mapped[str]
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    actor: Mapped[str]
    note: Mapped[str | None]
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)


class PolicySourceSnapshot(Base):
    """What a watched source page said when the policy watcher read it (services/policy/watcher.py).

    One row per distinct reading: a new row only when the text or the read status changes;
    `checked_at` moves forward while nothing changes. Page text is untrusted data."""

    __tablename__ = "policy_source_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String, index=True)
    status: Mapped[str]  # ok | unreadable | unreachable
    fingerprint: Mapped[str | None]
    text: Mapped[str | None]
    word_count: Mapped[int] = mapped_column(default=0)
    # How much of each cited passage on this page appears in the text (0-1): {source_id: score}.
    coverage: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None]
    # Where the text came from: "web", "saved copy" (pages directory) or "uploaded by <user>".
    # Copies are compared only with copies, so formatting differences never look like changes.
    origin: Mapped[str] = mapped_column(default="web")
    fetched_at: Mapped[datetime] = mapped_column(default=now)
    checked_at: Mapped[datetime] = mapped_column(default=now)


class PolicyReviewTask(Base):
    """A detected source change for the policy reviewer to look at. The watcher creates these;
    it never changes a rule."""

    __tablename__ = "policy_review_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String, index=True)
    kind: Mapped[str]  # cited_text_changed | page_changed
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("policy_source_snapshots.id"))
    previous_snapshot_id: Mapped[int] = mapped_column(ForeignKey("policy_source_snapshots.id"))
    source_ids: Mapped[list] = mapped_column(JSON, default=list)
    rule_ids: Mapped[list] = mapped_column(JSON, default=list)
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    coverage: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(default="open")  # open | dismissed | resolved
    created_at: Mapped[datetime] = mapped_column(default=now)
    resolved_by: Mapped[str | None] = mapped_column(default=None)
    resolved_at: Mapped[datetime | None] = mapped_column(default=None)
    resolution_note: Mapped[str | None] = mapped_column(default=None)


class PolicyProposal(Base):
    """An AI-drafted suggestion for a rule (services/policy/proposals.py), kept for audit.

    A proposal is never a rule version: it can't run, and only becomes a draft after deterministic
    validation and a human's decision. Every request is recorded, including failures."""

    __tablename__ = "policy_proposals"
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_id: Mapped[str] = mapped_column(String, index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("policy_review_tasks.id"))
    trigger: Mapped[str]  # source_change | reviewer_request
    requested_by: Mapped[str]
    request_note: Mapped[str | None]
    model: Mapped[str]
    based_on_version: Mapped[int]
    prompt_digest: Mapped[str]
    sent: Mapped[dict] = mapped_column(JSON, default=dict)  # exactly what the model was given
    outcome: Mapped[str | None]  # proposal | no_change | needs_new_fact | cannot_express
    summary: Mapped[str | None]
    definition: Mapped[dict | None] = mapped_column(JSON, default=None)
    quotes: Mapped[list] = mapped_column(JSON, default=list)
    ambiguities: Mapped[list] = mapped_column(JSON, default=list)
    new_facts: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="proposed")  # proposed | failed | drafted
    error: Mapped[str | None]
    duration_ms: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)
    # Deterministic checks (services/policy/proposal_checks.py): {"ok", "problems", "warnings"}.
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    checked_at: Mapped[datetime | None] = mapped_column(default=None)
    draft_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("policy_rules.id"), default=None
    )


class EventTemplate(Base):
    __tablename__ = "event_templates"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str]
    knowledge: Mapped[dict] = mapped_column(JSON)


class EventInstance(Base):
    __tablename__ = "event_instances"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    template_id: Mapped[int | None] = mapped_column(ForeignKey("event_templates.id"))
    previous_id: Mapped[int | None] = mapped_column(ForeignKey("event_instances.id"))
    name: Mapped[str]
    year: Mapped[int] = mapped_column(default=2026)
    llm_calls: Mapped[int] = mapped_column(default=0)
    confirmed: Mapped[bool] = mapped_column(default=False)
    revision: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)


class EventFacts(Base):
    __tablename__ = "event_facts"
    event_id: Mapped[int] = mapped_column(ForeignKey("event_instances.id"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
    provenance: Mapped[list] = mapped_column(JSON, default=list)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event_instances.id"), index=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    filename: Mapped[str]
    path: Mapped[str]
    category: Mapped[str] = mapped_column(default="quote")
    zone: Mapped[int] = mapped_column(default=2)
    suspicious: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=now)


class WorkflowTask(Base):
    __tablename__ = "workflow_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("event_instances.id"), index=True)
    key: Mapped[str]
    title: Mapped[str]
    task_type: Mapped[str]
    owner_role: Mapped[str]
    assigned_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    dependencies: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(default="DRAFT")
    required_evidence: Mapped[str]
    security_zone: Mapped[int] = mapped_column(default=2)
    due_date: Mapped[str]
    office: Mapped[str | None] = mapped_column(default=None)
    lead_basis: Mapped[str | None] = mapped_column(default=None)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class TaskEvidence(Base):
    __tablename__ = "task_evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("workflow_tasks.id"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"))
    verified_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class Guidance(Base):
    """Recorded knowledge on the evidence ladder (levels 2-4; level 1 is a PolicySource).

    Private to the organization by default. An advisor verifies an office answer;
    only verified answers can be shared with other organizations, with their scope."""

    __tablename__ = "guidance"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("event_instances.id"))
    topic: Mapped[str] = mapped_column(index=True)
    question: Mapped[str]
    answer: Mapped[str]
    level: Mapped[int]
    office: Mapped[str | None]
    lead_days: Mapped[int | None]
    scope: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"))
    recorded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    verified_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    visibility: Mapped[str] = mapped_column(default="org")
    valid_until: Mapped[str | None]
    fictional: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("event_instances.id"))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=now)
