"""Versioned rule storage: the only code that writes `policy_rules` or `policy_changes`.

Lifecycle of a rule version (one row per version; its rule content never changes once stored):

    draft --approve--> approved --activate--> active --retire / superseded / rollback--> retired
    draft --reject---> rejected

* Only `active` versions are evaluated, and only on dates on or after their `effective_from`
  (`evaluator.active_rules` picks the newest in-effect version per rule ID). An approved version
  never runs until someone activates it, and an activated future-dated version waits for its date.
* Activating a version retires any active version of the same rule dated on or after it, so the
  newest decision governs from its date onward; earlier versions keep governing earlier dates.
* Rollback re-activates a previously active version and retires every version that came after it.
* Every transition is checked against the whole active set on each date it could govern (unique
  order, flags set before they are read) and recorded in `policy_changes` with actor and reason.
* Only a named human approves, activates, retires or rolls back; AI and seed actors are refused.
* Seeding inserts the version-controlled files (`policy_data/usm/rules/*.json`) the database doesn't
  have yet; it never alters a stored version or one created in the database.

Functions flush but don't commit: the caller commits the change and its history together.
"""

import hashlib
import json
from collections.abc import Iterable
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import SessionLocal, engine
from app.models import PolicyChange, PolicyRule, PolicySource
from app.services.requirements import rule_format as rf
from app.services.requirements.evaluator import active_rules

SEED_ACTOR = "policy_data"
AI_PREFIX = "ai:"
LIFECYCLE = ("version", "status", "effective_from")


class PolicyStoreError(ValueError):
    """A rule-version change was refused; `problems` says why."""

    def __init__(self, problems: list[str] | str):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


def _now() -> datetime:
    return datetime.now(timezone.utc)


# Content


def content(rule: rf.Rule) -> dict:
    """A rule's authoring JSON without its lifecycle keys (those live in columns)."""
    data = rf.dump_rule(rule)
    for key in LIFECYCLE:
        data.pop(key, None)
    return data


def checksum(definition: dict) -> str:
    canonical = json.dumps(definition, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def to_rule(
    row: PolicyRule, *, status: str | None = None, effective_from: date | None = None
) -> rf.Rule:
    """The validated rule model for a stored version. Refuses tampered or inconsistent rows."""
    where = f"{row.rule_id} v{row.version}"
    if checksum(row.definition) != row.checksum:
        raise PolicyStoreError(f"{where}: stored definition does not match its checksum")
    if row.definition.get("id") != row.rule_id:
        raise PolicyStoreError(f"{where}: definition id does not match the rule ID")
    if row.definition.get("primary_source") != row.source_id:
        raise PolicyStoreError(f"{where}: source_id does not match the definition")
    data = {
        **row.definition,
        "version": row.version,
        "status": status or row.status,
        "effective_from": (effective_from or row.effective_from).isoformat(),
    }
    try:
        return rf.parse_rule(data)
    except ValueError as exc:
        raise PolicyStoreError(f"{where}: {exc}") from exc


def source_versions(db: Session, rule: rf.Rule) -> dict[str, str]:
    """{source_id: version} for every source the rule cites, as stored in policy_sources now."""
    found, missing = {}, []
    for source_id in rf.cited_sources(rule):
        source = db.get(PolicySource, source_id)
        if source is None:
            missing.append(source_id)
        else:
            found[source_id] = source.version
    if missing:
        raise PolicyStoreError(f"{rule.id}: cited sources missing from policy_sources {missing}")
    return found


# Validation


def check_active_set(rules: Iterable[rf.Rule]) -> list[str]:
    """Problems with a set of active versions on every date it can govern."""
    active = [r for r in rules if r.status == "active"]
    problems: dict[str, None] = {}
    for day in sorted({r.effective_from for r in active}):
        for problem in rf.check_rule_set(active_rules(active, day)):
            problems.setdefault(f"from {day}: {problem}")
    return list(problems)


def _active_rows(db: Session, rule_id: str | None = None) -> list[PolicyRule]:
    query = select(PolicyRule).where(PolicyRule.status == "active").order_by(PolicyRule.id)
    if rule_id is not None:
        query = query.where(PolicyRule.rule_id == rule_id)
    return list(db.scalars(query))


def _validate_after(
    db: Session, *, activate: PolicyRule | None = None, retire: Iterable[PolicyRule] = ()
) -> None:
    """Refuse a transition unless the resulting active set is valid on every date."""
    leaving = [*retire, *([activate] if activate is not None else [])]
    add = to_rule(activate, status="active") if activate is not None else None
    problems = check_active_set(_with(db, leaving=leaving, add=add))
    if problems:
        raise PolicyStoreError(problems)


def _superseded(
    db: Session, row: PolicyRule, effective_from: date | None = None
) -> list[PolicyRule]:
    """Active versions of the same rule that `row` replaces: those dated on or after it."""
    day = effective_from or row.effective_from
    return [r for r in _active_rows(db, row.rule_id) if r.id != row.id and r.effective_from >= day]


def _with(
    db: Session, *, leaving: Iterable[PolicyRule], add: rf.Rule | None = None
) -> list[rf.Rule]:
    """The active set with `leaving` rows removed and `add` (if any) added."""
    gone = {r.id for r in leaving}
    rules = [to_rule(r) for r in _active_rows(db) if r.id not in gone]
    return rules + ([add] if add is not None else [])


def rules_if_activated(
    db: Session, row: PolicyRule, effective_from: date | None = None
) -> list[rf.Rule]:
    """The active set as it would be after activating `row` (optionally on another date), exactly
    as `activate` would leave it. Nothing is written."""
    _expect(row, "draft", "approved")
    candidate = to_rule(row, status="active", effective_from=effective_from)
    return _with(db, add=candidate, leaving=[row, *_superseded(db, row, effective_from)])


def _rollback_plan(db: Session, rule_id: str, to_version: int):
    target = db.scalar(
        select(PolicyRule).where(PolicyRule.rule_id == rule_id, PolicyRule.version == to_version)
    )
    if target is None:
        raise PolicyStoreError(f"{rule_id} has no version {to_version}")
    if target.status not in ("active", "retired") or target.activated_at is None:
        raise PolicyStoreError(
            f"{rule_id} v{to_version} was never active; only a previously approved and "
            "active version can be restored"
        )
    newer = [
        r
        for r in _active_rows(db, rule_id)
        if (r.effective_from, r.version) > (target.effective_from, target.version)
    ]
    if target.status == "active" and not newer:
        raise PolicyStoreError(f"{rule_id} v{to_version} is already the current version")
    return target, newer


def rules_if_rolled_back(db: Session, rule_id: str, to_version: int) -> list[rf.Rule]:
    """The active set as it would be after `rollback`. Nothing is written."""
    target, newer = _rollback_plan(db, rule_id, to_version)
    return _with(db, add=to_rule(target, status="active"), leaving=[target, *newer])


def _human(actor: str | None) -> str:
    name = (actor or "").strip()
    if not name or name == SEED_ACTOR or name.lower().startswith(AI_PREFIX):
        raise PolicyStoreError(
            "only a named human reviewer can approve, reject, activate, retire or roll back a rule"
        )
    return name


def _reason(note: str | None) -> str:
    text = (note or "").strip()
    if not text:
        raise PolicyStoreError("a reason is required")
    return text


def _get(db: Session, row_id: int) -> PolicyRule:
    row = db.get(PolicyRule, row_id)
    if row is None:
        raise PolicyStoreError(f"no rule version {row_id}")
    return row


def _expect(row: PolicyRule, *statuses: str) -> None:
    if row.status not in statuses:
        raise PolicyStoreError(
            f"{row.rule_id} v{row.version} is {row.status}; expected {' or '.join(statuses)}"
        )


# History


def _record(
    db: Session,
    row: PolicyRule,
    action: str,
    actor: str,
    *,
    from_status: str | None,
    note: str | None = None,
    detail: dict | None = None,
) -> None:
    db.add(
        PolicyChange(
            rule_version_id=row.id,
            rule_id=row.rule_id,
            version=row.version,
            action=action,
            from_status=from_status,
            to_status=row.status,
            actor=actor,
            note=note,
            detail=detail or {},
        )
    )


def _retire(db: Session, rows: Iterable[PolicyRule], action: str, actor: str, **detail) -> None:
    for row in rows:
        row.status, row.retired_at = "retired", _now()
        _record(db, row, action, actor, from_status="active", detail=detail)


# Transitions


def create_draft(
    db: Session,
    data: dict,
    *,
    actor: str,
    origin: str = "manual",
    note: str | None = None,
    based_on: int | None = None,
    effective_from: date | None = None,
) -> PolicyRule:
    """Store a new draft version of an existing rule ID. It runs only after approval and
    activation. The version number is assigned here (`version`/`status` in `data` are ignored);
    the proposed effective date is `effective_from`, else the one in `data`, and approval may
    change it."""
    name = (actor or "").strip()
    if origin not in ("manual", "ai"):
        raise PolicyStoreError("origin must be 'manual' or 'ai'")
    if not name or name == SEED_ACTOR or (origin == "ai") != name.lower().startswith(AI_PREFIX):
        raise PolicyStoreError(f"drafts from origin {origin!r} need a matching named actor")
    if not isinstance(data, dict) or not isinstance(data.get("id"), str):
        raise PolicyStoreError("a draft needs a rule definition with an id")
    rule_id = data["id"]
    versions = [
        r.version for r in db.scalars(select(PolicyRule).where(PolicyRule.rule_id == rule_id))
    ]
    lifecycle = {"version": max(versions, default=0) + 1, "status": "draft"}
    if effective_from is not None:
        lifecycle["effective_from"] = effective_from.isoformat()
    try:
        rule = rf.parse_rule({**data, **lifecycle})
    except ValueError as exc:
        raise PolicyStoreError(str(exc)) from exc
    if based_on is not None:
        previous = _get(db, based_on)
        if previous.rule_id != rule_id:
            raise PolicyStoreError("a draft can only be based on a version of the same rule")
    else:
        current = sorted(_active_rows(db, rule_id), key=lambda r: (r.effective_from, r.version))
        previous = current[-1] if current else None
    definition = content(rule)
    row = PolicyRule(
        rule_id=rule_id,
        version=rule.version,
        status="draft",
        effective_from=rule.effective_from,
        source_id=rule.primary_source,
        definition=definition,
        checksum=checksum(definition),
        source_versions=source_versions(db, rule),
        previous_id=previous.id if previous else None,
        origin=origin,
        created_by=name,
    )
    db.add(row)
    db.flush()
    _record(db, row, "drafted", name, from_status=None, note=note)
    return row


def approve(
    db: Session,
    row_id: int,
    *,
    actor: str,
    effective_from: date | None = None,
    note: str | None = None,
) -> PolicyRule:
    """A human approves a draft, optionally setting its effective date. Approval alone never makes
    a version run; `activate` does, and only from its effective date."""
    name = _human(actor)
    row = _get(db, row_id)
    _expect(row, "draft")
    now_versions = source_versions(db, to_rule(row))
    if now_versions != row.source_versions:
        changed = sorted(
            k
            for k in set(now_versions) | set(row.source_versions)
            if now_versions.get(k) != row.source_versions.get(k)
        )
        raise PolicyStoreError(
            f"cited sources changed since this draft was written {changed}; "
            "review the new text and write a new draft"
        )
    if effective_from is not None:
        row.effective_from = effective_from
    row.status, row.approved_by, row.approved_at, row.approval_note = "approved", name, _now(), note
    _record(
        db,
        row,
        "approved",
        name,
        from_status="draft",
        note=note,
        detail={"effective_from": row.effective_from.isoformat()},
    )
    return row


def reject(db: Session, row_id: int, *, actor: str, note: str) -> PolicyRule:
    name, reason = _human(actor), _reason(note)
    row = _get(db, row_id)
    _expect(row, "draft")
    row.status = "rejected"
    _record(db, row, "rejected", name, from_status="draft", note=reason)
    return row


def activate(db: Session, row_id: int, *, actor: str, note: str | None = None) -> PolicyRule:
    """Publish an approved version. It governs from its effective date; until then the version in
    effect keeps running. Active versions of the same rule dated on or after it are retired."""
    name = _human(actor)
    row = _get(db, row_id)
    _expect(row, "approved")
    superseded = _superseded(db, row)
    _validate_after(db, activate=row, retire=superseded)
    _retire(db, superseded, "superseded", name, by_version=row.version)
    row.status, row.activated_at = "active", _now()
    _record(
        db,
        row,
        "activated",
        name,
        from_status="approved",
        note=note,
        detail={
            "effective_from": row.effective_from.isoformat(),
            "superseded_versions": [r.version for r in superseded],
        },
    )
    return row


def retire(db: Session, row_id: int, *, actor: str, note: str) -> PolicyRule:
    """Withdraw an active version entirely (it stops running on every date)."""
    name, reason = _human(actor), _reason(note)
    row = _get(db, row_id)
    _expect(row, "active")
    _validate_after(db, retire=[row])
    row.status, row.retired_at = "retired", _now()
    _record(db, row, "retired", name, from_status="active", note=reason)
    return row


def rollback(db: Session, rule_id: str, to_version: int, *, actor: str, note: str) -> PolicyRule:
    """Re-activate a previously active version and retire every active version after it."""
    name, reason = _human(actor), _reason(note)
    target, newer = _rollback_plan(db, rule_id, to_version)
    _validate_after(db, activate=target, retire=newer)
    _retire(db, newer, "rolled_back", name, restored_version=to_version)
    from_status = target.status
    target.status, target.activated_at, target.retired_at = "active", _now(), None
    _record(
        db,
        target,
        "restored",
        name,
        from_status=from_status,
        note=reason,
        detail={"retired_versions": [r.version for r in newer]},
    )
    return target


# Seeding from version control


def seed_from_files(db: Session, rules: Iterable[rf.Rule]) -> list[PolicyRule]:
    """Insert the version-controlled rule versions the database doesn't have yet.

    A stored version is never altered: if a file's content differs from the stored version with
    the same number, seeding stops and asks for a new version number."""
    added = []
    for rule in sorted(rules, key=lambda r: (r.id, r.version)):
        definition = content(rule)
        digest = checksum(definition)
        stored = list(db.scalars(select(PolicyRule).where(PolicyRule.rule_id == rule.id)))
        same = next((r for r in stored if r.version == rule.version), None)
        if same is not None:
            if same.checksum != digest or same.effective_from != rule.effective_from:
                raise PolicyStoreError(
                    f"{rule.id}.json version {rule.version} differs from the stored version "
                    f"{rule.version}; a changed rule needs a new version number"
                )
            continue
        reviewed = rule.status in ("approved", "active", "retired")
        row = PolicyRule(
            rule_id=rule.id,
            version=rule.version,
            status=rule.status,
            effective_from=rule.effective_from,
            source_id=rule.primary_source,
            definition=definition,
            checksum=digest,
            source_versions=source_versions(db, rule),
            previous_id=max(stored, key=lambda r: r.version).id if stored else None,
            origin="seed",
            created_by=SEED_ACTOR,
            approved_by=SEED_ACTOR if reviewed else None,
            approved_at=_now() if reviewed else None,
            approval_note=f"Reviewed in version control: policy_data/usm/rules/{rule.id}.json"
            if reviewed
            else None,
            activated_at=_now() if rule.status in ("active", "retired") else None,
        )
        db.add(row)
        db.flush()
        if row.status == "active":
            _retire(db, _superseded(db, row), "superseded", SEED_ACTOR, by_version=row.version)
        _record(db, row, "seeded", SEED_ACTOR, from_status=None, detail={"file": f"{rule.id}.json"})
        added.append(row)
    problems = check_active_set(to_rule(r) for r in _active_rows(db))
    if problems:
        raise PolicyStoreError(problems)
    return added


# Reading


_cache: tuple[tuple, tuple[rf.Rule, ...]] | None = None
_ACTIVE_KEY = (
    select(PolicyRule.id, PolicyRule.effective_from, PolicyRule.checksum)
    .where(PolicyRule.status == "active")
    .order_by(PolicyRule.id)
)


def current_rules(db: Session | None = None) -> tuple[rf.Rule, ...]:
    """Every active rule version (any effective date), validated; the evaluator picks the one in
    effect for each date. Parsed once per process and reloaded whenever the active set changes
    (checked on every call with one small query on the active rows' IDs, dates and checksums)."""
    global _cache
    if db is None:
        with engine.connect() as conn:
            key = tuple(tuple(r) for r in conn.execute(_ACTIVE_KEY))
    else:
        key = tuple(tuple(r) for r in db.execute(_ACTIVE_KEY))
    cached = _cache
    if cached is not None and cached[0] == key:
        return cached[1]
    if not key:
        raise PolicyStoreError("no active policy rules in the database; run `python -m app.seed`")
    if db is None:
        with SessionLocal() as session:
            return current_rules(session)
    rules = tuple(to_rule(r) for r in _active_rows(db))
    problems = check_active_set(rules)
    if problems:
        raise PolicyStoreError(problems)
    _cache = (key, rules)
    return rules


def state(row: PolicyRule, in_effect_ids: set[int], today: date) -> str:
    """Display state: in_effect, scheduled, superseded, or the stored status."""
    if row.status != "active":
        return row.status
    if row.id in in_effect_ids:
        return "in_effect"
    return "scheduled" if row.effective_from > today else "superseded"


def in_effect(db: Session, today: date) -> dict[str, PolicyRule]:
    """The version of each rule that governs `today`."""
    chosen: dict[str, PolicyRule] = {}
    for row in _active_rows(db):
        if row.effective_from > today:
            continue
        best = chosen.get(row.rule_id)
        if best is None or (row.effective_from, row.version) > (best.effective_from, best.version):
            chosen[row.rule_id] = row
    return chosen


def history(db: Session, rule_id: str | None = None) -> list[PolicyChange]:
    query = select(PolicyChange).order_by(PolicyChange.id)
    if rule_id is not None:
        query = query.where(PolicyChange.rule_id == rule_id)
    return list(db.scalars(query))
