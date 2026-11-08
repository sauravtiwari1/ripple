"""What the policy reviewer sees: rules, versions, history, source passages and impact previews.

Reading and previewing never write. Approval and rollback must quote the digest of a preview
computed from the current state, so a reviewer can only approve exactly what they last saw.
"""

from collections.abc import Callable
from datetime import date, datetime, timezone

from sqlalchemy import select

from app.models import PolicyProposal, PolicyReviewTask, PolicyRule, PolicySourceSnapshot
from app.services.policy import impact, watcher
from app.services.policy import rule_store as store
from app.services.policy.rule_store import PolicyStoreError
from app.services.requirements.engine import CITATIONS, RULES
from app.services.requirements.evaluator import active_rules

Guidance = Callable[[str], list[dict]]

VERSION_FIELDS = (
    "id",
    "rule_id",
    "version",
    "status",
    "effective_from",
    "origin",
    "created_by",
    "created_at",
    "approved_by",
    "approved_at",
    "approval_note",
    "activated_at",
    "retired_at",
    "previous_id",
    "source_versions",
    "checksum",
)


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def version_view(row: PolicyRule, current: set[int], today: date) -> dict:
    return {
        **{f: _iso(getattr(row, f)) for f in VERSION_FIELDS},
        "state": store.state(row, current, today),
        "title": row.definition.get("title"),
        "definition": row.definition,
    }


def rules_overview(db, today: date) -> list[dict]:
    """One line per stable rule ID: the version in effect, and what is waiting for review."""
    in_effect = store.in_effect(db, today)
    rows = list(db.scalars(select(PolicyRule)))
    open_tasks: dict[str, int] = {}
    for task in db.scalars(select(PolicyReviewTask).where(PolicyReviewTask.status == "open")):
        for rule_id in task.rule_ids:
            open_tasks[rule_id] = open_tasks.get(rule_id, 0) + 1
    out = []
    for rule_id, (title, _fields) in RULES.items():
        mine = [r for r in rows if r.rule_id == rule_id]
        current = in_effect.get(rule_id)
        out.append(
            {
                "rule_id": rule_id,
                "title": current.definition["title"] if current else title,
                "order": current.definition["order"] if current else None,
                "in_effect_version": current.version if current else None,
                "effective_from": _iso(current.effective_from) if current else None,
                "versions": len(mine),
                "drafts": sum(r.status == "draft" for r in mine),
                "scheduled": sum(r.status == "active" and r.effective_from > today for r in mine),
                "source_changes": open_tasks.get(rule_id, 0),
            }
        )
    return sorted(out, key=lambda r: (r["order"] is None, r["order"] or 0, r["rule_id"]))


def rule_detail(db, rule_id: str, today: date) -> dict:
    if rule_id not in RULES:
        raise PolicyStoreError(f"unknown rule {rule_id!r}")
    current = {r.id for r in store.in_effect(db, today).values()}
    rows = list(
        db.scalars(
            select(PolicyRule)
            .where(PolicyRule.rule_id == rule_id)
            .order_by(PolicyRule.version.desc())
        )
    )
    return {
        "rule_id": rule_id,
        "today": today.isoformat(),
        "versions": [version_view(r, current, today) for r in rows],
        "history": [
            {
                "id": c.id,
                "version": c.version,
                "action": c.action,
                "from_status": c.from_status,
                "to_status": c.to_status,
                "actor": c.actor,
                "note": c.note,
                "detail": c.detail,
                "created_at": _iso(c.created_at),
            }
            for c in reversed(store.history(db, rule_id))
        ],
        "passages": impact.passages(db, rows),
        "proposals": rule_proposals(db, rule_id, today),
    }


def _governing_row(db, rule_id: str, rules, day: date) -> PolicyRule | None:
    """The stored row behind the version of `rule_id` that `rules` would run on `day`."""
    rule = next((r for r in active_rules(rules, day) if r.id == rule_id), None)
    if rule is None:
        return None
    return db.scalar(
        select(PolicyRule).where(PolicyRule.rule_id == rule_id, PolicyRule.version == rule.version)
    )


def _payload(db, *, kind, row, effective_from, before, after, today, guidance_for) -> dict:
    as_of = max(today, effective_from)
    current = _governing_row(db, row.rule_id, before, as_of)
    payload = {
        "kind": kind,
        "rule_id": row.rule_id,
        "version": row.version,
        "version_id": row.id,
        "checksum": row.checksum,
        "effective_from": effective_from.isoformat(),
        "compared_with_version": current.version if current else None,
        "definition_before": current.definition if current else None,
        "definition_after": row.definition,
        "diff": impact.definition_diff(current.definition if current else None, row.definition),
        "passages": impact.passages(db, [r for r in (current, row) if r is not None]),
        "impact": impact.preview(
            db,
            before_rules=before,
            after_rules=after,
            as_of=as_of,
            guidance_for=guidance_for,
        ),
    }
    return {**payload, "digest": impact.digest(payload)}


def activation_preview(
    db, row_id: int, effective_from: date | None, today: date, guidance_for: Guidance
) -> dict:
    """What activating a draft or approved version would change, from the date it takes effect."""
    row = db.get(PolicyRule, row_id)
    if row is None:
        raise PolicyStoreError(f"no rule version {row_id}")
    day = effective_from or row.effective_from
    return _payload(
        db,
        kind="activate",
        row=row,
        effective_from=day,
        before=list(store.current_rules(db)),
        after=store.rules_if_activated(db, row, day),
        today=today,
        guidance_for=guidance_for,
    )


def rollback_preview(
    db, rule_id: str, to_version: int, today: date, guidance_for: Guidance
) -> dict:
    """What restoring an earlier version would change today."""
    after = store.rules_if_rolled_back(db, rule_id, to_version)
    row = db.scalar(
        select(PolicyRule).where(PolicyRule.rule_id == rule_id, PolicyRule.version == to_version)
    )
    return _payload(
        db,
        kind="rollback",
        row=row,
        effective_from=row.effective_from,
        before=list(store.current_rules(db)),
        after=after,
        today=today,
        guidance_for=guidance_for,
    )


# Source watching


def task_view(task) -> dict:
    return {
        "id": task.id,
        "url": task.url,
        "kind": task.kind,
        "status": task.status,
        "source_ids": task.source_ids,
        "sources": {sid: CITATIONS[sid][0] for sid in task.source_ids if sid in CITATIONS},
        "rule_ids": task.rule_ids,
        "rules": {rid: RULES[rid][0] for rid in task.rule_ids if rid in RULES},
        "changes": task.changes,
        "coverage": task.coverage,
        "created_at": _iso(task.created_at),
        "resolved_by": task.resolved_by,
        "resolved_at": _iso(task.resolved_at),
        "resolution_note": task.resolution_note,
    }


def review_tasks(db, status: str | None = "open") -> list[dict]:
    query = select(PolicyReviewTask).order_by(PolicyReviewTask.id.desc())
    if status:
        query = query.where(PolicyReviewTask.status == status)
    return [task_view(t) for t in db.scalars(query)]


def _newest(db, url: str, *conditions):
    return db.scalar(
        select(PolicySourceSnapshot)
        .where(PolicySourceSnapshot.url == url, *conditions)
        .order_by(PolicySourceSnapshot.id.desc())
        .limit(1)
    )


def watched_sources(db) -> list[dict]:
    """Each watched page: how the web reading went, any saved copy a person supplied, and how much
    of each cited passage the newest readable text shows."""
    out = []
    for url, source_ids in watcher.watched_urls().items():
        web = _newest(db, url, PolicySourceSnapshot.origin == "web")
        # Status: the newest web reading, else the newest attempt from saved copies.
        attempt = web or _newest(db, url, PolicySourceSnapshot.origin != "web")
        copy = _newest(
            db, url, PolicySourceSnapshot.origin != "web", PolicySourceSnapshot.status == "ok"
        )
        web_ok = _newest(
            db, url, PolicySourceSnapshot.origin == "web", PolicySourceSnapshot.status == "ok"
        )
        # The newest readable text, from the web or a copy.
        readable = max(
            (r for r in (web_ok, copy) if r is not None), key=lambda r: r.id, default=None
        )
        out.append(
            {
                "url": url,
                "status": attempt.status if attempt else "not_checked",
                "error": attempt.error if attempt else None,
                "checked_at": _iso(attempt.checked_at) if attempt else None,
                "changed_at": _iso(readable.fetched_at) if readable else None,
                "word_count": readable.word_count if readable else 0,
                "read_from": readable.origin if readable else None,
                "copy": {"origin": copy.origin, "at": _iso(copy.fetched_at)} if copy else None,
                "sources": [
                    {
                        "id": sid,
                        "name": CITATIONS[sid][0],
                        "coverage": readable.coverage.get(sid) if readable else None,
                    }
                    for sid in source_ids
                ],
            }
        )
    return out


def close_task(db, task_id: int, *, actor: str, status: str, note: str):
    task = db.get(PolicyReviewTask, task_id)
    if task is None:
        raise PolicyStoreError(f"no review task {task_id}")
    if task.status != "open":
        raise PolicyStoreError(f"review task {task_id} is already {task.status}")
    task.status, task.resolved_by, task.resolution_note = status, actor, note
    task.resolved_at = datetime.now(timezone.utc)
    return task


# AI proposals


PROPOSAL_FIELDS = (
    "id", "rule_id", "task_id", "trigger", "requested_by", "request_note", "model",
    "based_on_version", "outcome", "summary", "quotes", "ambiguities", "new_facts", "reason",
    "status", "error", "duration_ms",
)  # fmt: skip


def proposal_view(row, current_definition: dict | None) -> dict:
    return {
        **{f: getattr(row, f) for f in PROPOSAL_FIELDS},
        "created_at": _iso(row.created_at),
        "definition": row.definition,
        "diff": impact.definition_diff(current_definition, row.definition)
        if row.definition is not None
        else [],
        "checks": row.checks,
        "draft_version_id": row.draft_version_id,
        # Eligible to become a draft: passed every deterministic check and not drafted yet.
        "validated": bool(row.checks.get("ok")) and row.status == "proposed",
    }


def rule_proposals(db, rule_id: str, today: date, limit: int = 10) -> list[dict]:
    current = store.in_effect(db, today).get(rule_id)
    rows = db.scalars(
        select(PolicyProposal)
        .where(PolicyProposal.rule_id == rule_id)
        .order_by(PolicyProposal.id.desc())
        .limit(limit)
    )
    return [proposal_view(r, current.definition if current else None) for r in rows]
