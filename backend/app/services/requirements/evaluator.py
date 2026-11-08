"""Deterministic interpreter for decision-table rules (rule_format.py).

Walks validated rule models over registered facts. It never evaluates strings as code: conditions
are matched structurally, placeholders are substituted from a fixed registry, and money comes from
named Python calculators. The same facts, rules and flags always give the same outcomes.

Truth is three-valued (Kleene): True, False, or None for "unknown". A comparison on an unknown
number is unknown; `is`/`in`/`has_activity`/`flag` are always True or False. A rule applies, and a
case matches, only when its condition is True, so missing information never satisfies a policy.
"""

import re
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from time import perf_counter_ns
from typing import Any

from app.schemas import QuoteFacts
from app.services.requirements import facts as event_facts
from app.services.requirements import rule_format as rf
from app.services.requirements.calculators import CALCULATORS, joined, money
from app.services.requirements.outputs import finish

Truth = bool | None


class RuleRenderError(RuntimeError):
    """A rule's text or amount couldn't be produced from the facts (a rule-data defect)."""


# Conditions


def _equals(actual: Any, expected: Any) -> bool:
    if expected is None or actual is None:
        return actual is None and expected is None
    if isinstance(expected, bool) or isinstance(actual, bool):
        return isinstance(actual, bool) and isinstance(expected, bool) and actual is expected
    return actual == expected


def _all(cond, x, flags) -> Truth:
    # Kleene AND: any False decides; otherwise any unknown makes it unknown.
    unknown = False
    for c in cond.items:
        r = evaluate_condition(c, x, flags)
        if r is False:
            return False
        unknown = unknown or r is None
    return None if unknown else True


def _any(cond, x, flags) -> Truth:
    # Kleene OR: any True decides; otherwise any unknown makes it unknown.
    unknown = False
    for c in cond.items:
        r = evaluate_condition(c, x, flags)
        if r is True:
            return True
        unknown = unknown or r is None
    return None if unknown else False


def _not(cond, x, flags) -> Truth:
    inner = evaluate_condition(cond.item, x, flags)
    return None if inner is None else not inner


def _compare(cond, x, _flags) -> Truth:
    actual = x[cond.fact]
    if actual is None:
        return None
    actual, limit = Decimal(actual), cond.number
    if cond.op == ">":
        return actual > limit
    if cond.op == ">=":
        return actual >= limit
    if cond.op == "<":
        return actual < limit
    return actual <= limit


_CONDITIONS = {
    "always": lambda _c, _x, _f: True,
    "all": _all,
    "any": _any,
    "not": _not,
    "is": lambda c, x, _f: _equals(x[c.fact], c.value),
    "in": lambda c, x, _f: any(_equals(x[c.fact], v) for v in c.values),
    "compare": _compare,
    "has_activity": lambda c, x, _f: c.activity in x["activities"],
    "flag": lambda c, _x, f: f.get(c.flag) is True,
}


def evaluate_condition(cond: Any, x: Mapping[str, Any], flags: Mapping[str, bool]) -> Truth:
    handler = _CONDITIONS.get(getattr(cond, "kind", None))
    if handler is None:
        raise TypeError(f"unsupported condition {type(cond).__name__}")
    return handler(cond, x, flags)


# Text


def _placeholder(name: str, x: Mapping[str, Any]) -> str:
    fact, how = rf.PLACEHOLDERS[name]
    value = x[fact]
    if how == "text":
        return str(value)
    if value is None or (how == "joined" and not value):
        raise RuleRenderError(f"{{{name}}} has no value for this plan")
    if how == "joined":
        return joined(value)
    if how == "percent":
        # Plain notation: 30 -> "30", 22.50 -> "22.5" (normalize() alone would print "3E+1").
        return format(value.normalize(), "f")
    if how == "money":
        return money(value)
    raise RuleRenderError(f"unknown rendering {how!r} for {{{name}}}")


_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


def render_text(
    text: Any, x: Mapping[str, Any], flags: Mapping[str, bool], *, required: bool, where: str
) -> str | None:
    if text is None:
        parts = []
    elif isinstance(text, str):
        parts = [text]
    else:
        parts = [s.text for s in text if s.when is None or evaluate_condition(s.when, x, flags)]
    rendered = "".join(_PLACEHOLDER.sub(lambda m: _placeholder(m[1], x), p) for p in parts)
    if not rendered:
        if required:
            raise RuleRenderError(f"{where} rendered empty")
        return None
    return rendered


def render_list(entries: Iterable[Any], x: Mapping[str, Any], flags: Mapping[str, bool]):
    return [
        e if isinstance(e, str) else e.item
        for e in entries
        if isinstance(e, str) or e.when is None or evaluate_condition(e.when, x, flags)
    ]


# Rules


def active_rules(rules: Iterable[rf.Rule], today: date) -> list[rf.Rule]:
    """Rules that may run today: status active and in effect, the newest version per ID."""
    chosen: dict[str, rf.Rule] = {}
    for rule in rules:
        if rule.status != "active" or rule.effective_from > today:
            continue
        current = chosen.get(rule.id)
        if current is None or (rule.effective_from, rule.version) > (
            current.effective_from,
            current.version,
        ):
            chosen[rule.id] = rule
    return sorted(chosen.values(), key=lambda r: r.order)


def outcome(rule: rf.Rule, case: rf.Case, x: Mapping[str, Any], flags: Mapping[str, bool]) -> dict:
    """One requirement, in exactly the shape the legacy engine's add() produced."""
    then = case.then
    where = f"{rule.id} / {case.label}"

    def text(field: str, *, required: bool):
        return render_text(
            getattr(then, field), x, flags, required=required, where=f"{where}.{field}"
        )

    amount = None
    if isinstance(then.amount, rf.AmountMoney):
        amount = then.amount.money
    elif isinstance(then.amount, rf.AmountCalc):
        params = {} if then.amount.limit is None else {"limit": then.amount.limit}
        try:
            amount = CALCULATORS[then.amount.calc](x, params)
        except (TypeError, ArithmeticError) as exc:
            raise RuleRenderError(f"{where}.amount: {exc}") from exc

    r = {
        "id": rule.id,
        "title": text("title", required=False) or rule.title,
        "verdict": then.verdict,
        "summary": text("summary", required=True),
        "action": text("action", required=True),
        "office": text("office", required=True),
        "source_ids": render_list(then.sources, x, flags),
        "evidence_level": then.evidence_level
        if then.evidence_level is not None
        else (1 if then.verdict != "ASK" else None),
        "lead_days": then.lead.days if then.lead else None,
        "lead_basis": then.lead.basis if then.lead else "unknown",
        "lead_note": render_text(
            then.lead.note, x, flags, required=True, where=f"{where}.lead.note"
        )
        if then.lead
        else None,
        "due_date": None,
        "late": False,
        "amount": amount,
        "money_bucket": then.money_bucket,
        "alternative": text("alternative", required=False),
        "note": text("note", required=False),
        "task_type": then.task_type,
        "depends_on": render_list(then.depends_on, x, flags),
        "guidance": [],
        "short": text("short", required=True),
    }
    # Fields the legacy engine added only for some requirements.
    if then.food_route is not None:
        r["food_route"] = then.food_route
    if then.special_reasons == "from_facts":
        r["special_reasons"] = x["special_event_reasons"]
    elif then.special_reasons == "none":
        r["special_reasons"] = []
    elif then.special_reasons == "unconfirmed":
        r["special_reasons"] = []
        r["special_unconfirmed"] = x["special_unconfirmed"]
    if then.approved_days_before is not None:
        r["approved_days_before"] = then.approved_days_before
    if then.evidence is not None:
        r["evidence"] = text("evidence", required=True)
    return r


def evaluate_rules(
    rules: Iterable[rf.Rule],
    x: Mapping[str, Any],
    external_flags: Mapping[str, bool] | None = None,
) -> tuple[list[dict], dict[str, bool]]:
    """Run rules in `order` over derived facts. Returns (requirements, flags set by the rules).

    Each rule emits at most one requirement: the first case whose condition is True, provided the
    rule's applies_when is True. `external_flags` supplies flags from outside the set (the legacy
    engine during migration).
    """
    flags = dict(external_flags or {})
    out = []
    for rule in sorted(rules, key=lambda r: r.order):
        if evaluate_condition(rule.applies_when, x, flags) is not True:
            continue
        case = next((c for c in rule.cases if evaluate_condition(c.when, x, flags) is True), None)
        if case is None:
            continue
        out.append(outcome(rule, case, x, flags))
        for flag in case.then.sets:
            flags[flag] = True
    return out, {k: v for k, v in flags.items() if k not in (external_flags or {})}


def evaluate_plan_from_rules(
    f: QuoteFacts,
    today: date,
    guidance: list[dict] | None,
    rules: Iterable[rf.Rule],
    external_flags: Mapping[str, bool] | None = None,
) -> dict:
    """The whole rule-driven pipeline, in the same shape as engine.evaluate_plan():

    validated plan -> registered facts -> active decision tables -> Python output layer
    (office answers, deadlines, feasibility). No network, no model, no randomness.
    """
    start = perf_counter_ns()
    running = active_rules(rules, today)
    out, _flags = evaluate_rules(running, event_facts.derive(f), external_flags)
    return {
        **finish(out, f, today, guidance),
        "telemetry_rules": len(running),
        "evaluation_ms": (perf_counter_ns() - start) / 1_000_000,
    }
