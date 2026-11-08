"""Impact preview for a rule change: what would change for every recorded event. Writes nothing.

Both sides are evaluated with the same deterministic pipeline (`engine.evaluate_plan`) on the same
date: the later of today and the date the change takes effect, so a future-dated change is
previewed as it will apply, not as a no-op today. Only requirement outcomes, deadlines, money,
feasibility and task lists are compared and returned; recorded knowledge, documents and plan
details never leave their organization through a preview.
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

from sqlalchemy import select

from app.models import EventFacts, EventInstance, Organization, PolicyRule, PolicySource
from app.schemas import QuoteFacts
from app.services.policy import rule_store
from app.services.requirements import rule_format as rf
from app.services.requirements.engine import evaluate_plan
from app.services.workflow.engine import task_specs

# Requirement fields a reviewer needs to see change, grouped by what they mean.
VERDICT_FIELDS = ("verdict",)
DEADLINE_FIELDS = ("due_date", "late", "lead_days", "lead_basis")
MONEY_FIELDS = ("amount", "money_bucket")
TEXT_FIELDS = ("title", "summary", "action", "office", "short", "alternative", "note")
OTHER_FIELDS = ("source_ids", "task_type", "depends_on")
COMPARED = VERDICT_FIELDS + DEADLINE_FIELDS + MONEY_FIELDS + TEXT_FIELDS + OTHER_FIELDS
FEASIBILITY_FIELDS = ("status", "headline", "earliest_feasible_date", "money", "not_with_funds")
TASK_FIELDS = ("title", "type", "office", "due")


# Definitions


def _flatten(value: Any, path: str, out: dict[str, Any]) -> None:
    if isinstance(value, dict):
        if not value and path:
            out[path] = {}
        for key, item in value.items():
            _flatten(item, f"{path}.{key}" if path else key, out)
    elif isinstance(value, list):
        labelled = value and all(isinstance(v, dict) and "label" in v for v in value)
        if not value and path:
            out[path] = []
        for i, item in enumerate(value):
            _flatten(item, f"{path}[{item['label'] if labelled else i}]", out)
    else:
        out[path] = value


def definition_diff(before: dict | None, after: dict | None) -> list[dict]:
    """Field-level differences between two rule definitions, by readable path
    (cases are keyed by label, e.g. `cases[gratuity above the limit].then.amount.limit`)."""
    flat_before: dict[str, Any] = {}
    flat_after: dict[str, Any] = {}
    _flatten(before or {}, "", flat_before)
    _flatten(after or {}, "", flat_after)
    paths = list(dict.fromkeys([*flat_before, *flat_after]))
    return [
        {"path": p, "before": flat_before.get(p), "after": flat_after.get(p)}
        for p in paths
        if flat_before.get(p, ...) != flat_after.get(p, ...)
    ]


def passages(db, rule_rows: Iterable[PolicyRule]) -> list[dict]:
    """The exact cited source passages for the versions under review, with the source version
    each rule version was written against and the version stored now."""
    recorded: dict[str, set[str]] = {}
    for row in rule_rows:
        for source_id in rf.cited_sources(rule_store.to_rule(row)):
            recorded.setdefault(source_id, set()).add(row.source_versions.get(source_id, ""))
    out = []
    for source_id, versions in recorded.items():
        source = db.get(PolicySource, source_id)
        out.append(
            {
                "id": source_id,
                "name": source.name,
                "version": source.version,
                "url": source.source_url,
                "passage": source.passage,
                "written_against": sorted(v for v in versions if v),
                "changed_since": any(v and v != source.version for v in versions),
            }
        )
    return out


# Outcomes


def _brief(r: dict) -> dict:
    return {"id": r["id"], **{f: r.get(f) for f in COMPARED}}


def requirement_changes(before: list[dict], after: list[dict]) -> list[dict]:
    b = {r["id"]: r for r in before}
    a = {r["id"]: r for r in after}
    changes = []
    for rule_id in dict.fromkeys([*b, *a]):
        if rule_id not in a:
            changes.append({"rule_id": rule_id, "change": "removed", "before": _brief(b[rule_id])})
        elif rule_id not in b:
            changes.append({"rule_id": rule_id, "change": "added", "after": _brief(a[rule_id])})
        else:
            fields = {
                f: {"before": b[rule_id].get(f), "after": a[rule_id].get(f)}
                for f in COMPARED
                if b[rule_id].get(f) != a[rule_id].get(f)
            }
            if fields:
                changes.append({"rule_id": rule_id, "change": "changed", "fields": fields})
    return changes


def task_changes(before: list[dict], after: list[dict]) -> dict:
    b = {t["key"]: t for t in task_specs(before)}
    a = {t["key"]: t for t in task_specs(after)}
    return {
        "added": [{"key": k, **{f: a[k][f] for f in TASK_FIELDS}} for k in a if k not in b],
        "removed": [{"key": k, **{f: b[k][f] for f in TASK_FIELDS}} for k in b if k not in a],
        "changed": [
            {
                "key": k,
                "fields": {
                    f: {"before": b[k][f], "after": a[k][f]}
                    for f in TASK_FIELDS
                    if b[k][f] != a[k][f]
                },
            }
            for k in a
            if k in b and any(b[k][f] != a[k][f] for f in TASK_FIELDS)
        ],
    }


def _counts(changes: list[dict]) -> dict[str, int]:
    """Requirements whose verdict, deadline or money changed (an added or removed requirement
    counts for each of these it carries)."""

    def touched(fields: tuple[str, ...], present: str) -> int:
        n = 0
        for c in changes:
            if c["change"] == "changed":
                n += any(f in c["fields"] for f in fields)
            else:
                r = c.get("after") or c.get("before")
                n += present == "verdict" or r.get(present) is not None
        return n

    return {
        "verdicts": touched(VERDICT_FIELDS, "verdict"),
        "deadlines": touched(DEADLINE_FIELDS, "due_date"),
        "money": touched(MONEY_FIELDS, "money_bucket"),
    }


def preview(
    db,
    *,
    before_rules: list[rf.Rule],
    after_rules: list[rf.Rule],
    as_of: date,
    guidance_for: Callable[[str], list[dict]],
) -> dict:
    """Compare every recorded event's outcome under the current and the proposed rule sets."""
    problems = rule_store.check_active_set(after_rules)
    events = []
    totals = {"verdicts": 0, "deadlines": 0, "money": 0, "tasks": 0, "feasibility": 0}
    checked = 0
    if not problems:
        orgs = {o.id: o.name for o in db.scalars(select(Organization))}
        for event in db.scalars(select(EventInstance).order_by(EventInstance.id)):
            stored = db.get(EventFacts, event.id)
            if stored is None:
                continue
            checked += 1
            facts = QuoteFacts.model_validate(stored.data)
            guidance = guidance_for(event.org_id)
            old = evaluate_plan(facts, as_of, guidance, before_rules)
            new = evaluate_plan(facts, as_of, guidance, after_rules)
            reqs = requirement_changes(old["requirements"], new["requirements"])
            feas = {
                f: {"before": old["feasibility"].get(f), "after": new["feasibility"].get(f)}
                for f in FEASIBILITY_FIELDS
                if old["feasibility"].get(f) != new["feasibility"].get(f)
            }
            tasks = task_changes(old["requirements"], new["requirements"])
            task_count = sum(len(v) for v in tasks.values())
            if not (reqs or feas or task_count):
                continue
            for key, n in _counts(reqs).items():
                totals[key] += n
            totals["tasks"] += task_count
            totals["feasibility"] += bool(feas)
            events.append(
                {
                    "event_id": event.id,
                    "event_name": event.name,
                    "org_name": orgs.get(event.org_id, event.org_id),
                    "event_date": str(facts.event_date) if facts.event_date else None,
                    "requirements": reqs,
                    "feasibility": feas,
                    "tasks": tasks,
                }
            )
    return {
        "as_of": as_of.isoformat(),
        "problems": problems,
        "events_checked": checked,
        "events_affected": len(events),
        "totals": totals,
        "events": events,
    }


def digest(payload: dict) -> str:
    """Fingerprint of a whole preview; approval must quote it, so what is approved is exactly
    what the reviewer saw (same version, date, definitions, passages and impact)."""
    body = {k: v for k, v in payload.items() if k != "digest"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
