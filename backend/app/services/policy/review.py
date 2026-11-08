"""What the policy reviewer sees: rules, versions, history, source passages and impact previews.

Reading and previewing never write. Approval and rollback must quote the digest of a preview
computed from the current state, so a reviewer can only approve exactly what they last saw.
"""

from collections.abc import Callable
from datetime import date

from sqlalchemy import select

from app.models import PolicyRule
from app.services.policy import impact
from app.services.policy import rule_store as store
from app.services.policy.rule_store import PolicyStoreError
from app.services.requirements.engine import RULES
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
