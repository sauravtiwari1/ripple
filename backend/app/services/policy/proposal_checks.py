"""Deterministic checks on an AI proposal before it may become a draft. No model is involved.

Problems block a draft; warnings are shown to the reviewer, who must acknowledge them. Passing the
checks only makes a proposal eligible to be a draft: the draft still needs a human's impact preview
and approval (rule_store refuses AI approvers).

Problems
- not a change (`no_change`, `needs_new_fact`, `cannot_express`), or the request failed
- the rule changed, or a cited source's version changed, since the proposal was made
- format: unknown facts, operators, fields, activities, flags, placeholders, calculators, verdicts or
  source IDs; wrong rule ID or schema version; any other rule_format error
- code-like text anywhere in the definition
- a quote that doesn't appear in the text the model was given, or names an unknown source
- the deadline basis moving between "after the event" and "before the event" (the format can't
  count business days after an event; a flip would move a deadline to the other side of it)
- the rule set becoming invalid with the proposal in effect (order clashes, flag order)

Warnings
- a changed number that no quote mentions (digits, number words, or weeks for day counts)
- a verdict made less strict, cases removed, order or primary source changed, new sources cited
- lifecycle keys in the definition (ignored), ambiguities the model flagged, instruction-like quotes
"""

import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Any

from pydantic import ValidationError

from app.models import PolicyProposal, PolicySource
from app.services.policy import rule_store
from app.services.policy.impact import definition_diff
from app.services.requirements import facts as registry
from app.services.requirements import rule_format as rf
from app.services.requirements.engine import CITATIONS
from app.services.requirements.outputs import AFTER_EVENT

STRICTNESS = {"NOT_ALLOWED": 4, "NOT_WITH_FUNDS": 3, "ASK": 2, "ACTION": 1, "INFO": 0}
BEFORE_EVENT = {"published", "published_business_days"}
CODE = re.compile(
    r"__|\beval\s*\(|\bexec\s*\(|\bimport\s+\w|\blambda\b|\bos\.|\bsubprocess\b|<script|"
    r"\$\{|\{\{|`|\bdef\s+\w+\s*\(|;\s*drop\s+table",
    re.IGNORECASE,
)
INSTRUCTION = re.compile(
    r"ignore (all |any )?(previous|prior|above) instructions|\bsystem\s*:|you are now|"
    r"\b(approve|activate|publish) (this|the|every|all)\b",
    re.IGNORECASE,
)
NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "ninety": 90, "hundred": 100,
}  # fmt: skip


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[‐-―−]", "-", text)
    text = text.translate(str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'}))
    return re.sub(r"\s+", " ", text).strip()


def _strings(value: Any, path: str = ""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(k, f"{path}.{k}(key)" if path else f"{k}(key)")
            yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(value, str):
        yield path, value


def _conditions(value: Any):
    """Every dict that looks like a condition, wherever it sits."""
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _conditions(v)
    elif isinstance(value, list):
        for v in value:
            yield from _conditions(v)


def _numbers_in(text: str) -> set:
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}
    found |= {
        float(NUMBER_WORDS[w]) for w in re.findall(r"[a-z]+", text.lower()) if w in NUMBER_WORDS
    }
    return found


def _supported(number: float, path: str, quoted: set) -> bool:
    if number in quoted:
        return True
    # Lead times are stored in days; sources often say weeks.
    return path.endswith("lead.days") and number % 7 == 0 and number / 7 in quoted


def _sent_corpus(sent: dict) -> dict[str, str]:
    """{source_id: normalized text the model was given for it}; changed page sentences count for
    every source on that page."""
    corpus = {s["source_id"]: _norm(s.get("passage") or "") for s in sent.get("sources", [])}
    change = sent.get("change") or {}
    page_text = " ".join(
        [*change.get("removed", []), *change.get("added", [])]
        + [m["after"] for m in change.get("modified", [])]
        + [m["before"] for m in change.get("modified", [])]
    )
    for source_id in change.get("sources_on_that_page", []):
        corpus[source_id] = _norm(f"{corpus.get(source_id, '')} {page_text}")
    return corpus


def check(db, proposal: PolicyProposal, today: date) -> dict:
    """Run every check. Pure with respect to the database: reads only."""
    problems: list[dict] = []
    warnings: list[dict] = []

    def problem(code: str, message: str, path: str | None = None):
        problems.append({"code": code, "message": message, **({"path": path} if path else {})})

    def warn(code: str, message: str, path: str | None = None):
        warnings.append({"code": code, "message": message, **({"path": path} if path else {})})

    if proposal.status == "failed":
        problem("request_failed", "The AI request failed; there is nothing to check.")
        return _result(problems, warnings)
    if proposal.outcome != "proposal":
        problem("not_a_change", f"The AI answered {proposal.outcome!r}, not a proposed change.")
        for fact in proposal.new_facts:
            if fact.get("name") in registry.FACTS:
                warn("fact_exists", f"{fact['name']!r} is already a registered fact.")
        return _result(problems, warnings)

    definition = proposal.definition or {}
    rule_id = proposal.rule_id

    # The ground the proposal stood on must not have moved.
    current = rule_store.in_effect(db, today).get(rule_id)
    if current is None or current.version != proposal.based_on_version:
        problem(
            "rule_changed",
            f"{rule_id} changed since the proposal (it was based on v{proposal.based_on_version}).",
        )
    for sent_source in (proposal.sent or {}).get("sources", []):
        stored = db.get(PolicySource, sent_source["source_id"])
        if stored is None or stored.version != sent_source.get("version"):
            problem(
                "source_changed",
                f"Source {sent_source['source_id']!r} changed since the proposal; ask again.",
            )

    # Stable identity and lifecycle.
    if definition.get("id") != rule_id:
        problem("rule_id", f"The definition's id must stay {rule_id!r}.", "id")
    if definition.get("schema_version") != rf.SCHEMA_VERSION:
        problem("schema_version", "schema_version must stay 1.", "schema_version")
    lifecycle = [k for k in rule_store.LIFECYCLE if k in definition]
    if lifecycle:
        warn("lifecycle_ignored", f"{lifecycle} are set by the reviewer, not the AI; ignored.")
    body = {k: v for k, v in definition.items() if k not in rule_store.LIFECYCLE}

    # No code, anywhere.
    for path, text in _strings(body):
        if CODE.search(text):
            problem("code_like_text", f"Code-like text is not allowed: {text[:80]!r}", path)

    # Facts and operators, named plainly before the full format check.
    comparisons = {"is", "in", *rf.COMPARISONS}
    for cond in _conditions(body):
        if "fact" not in cond:
            continue
        if cond["fact"] not in registry.FACTS:
            problem(
                "unknown_fact",
                f"{cond['fact']!r} isn't a registered fact; RIPPLE would need to collect it first.",
            )
        operators = set(cond) - {"fact"}
        if len(operators) != 1 or not operators <= comparisons:
            problem("unknown_operator", f"Unknown or extra operator(s) {sorted(operators)}.")

    # The full format: fields, values, sources, placeholders, calculators, flags.
    candidate = None
    try:
        candidate = rf.parse_rule(
            {**body, "version": 1, "status": "active", "effective_from": today.isoformat()}
        )
    except ValidationError as exc:
        for error in exc.errors():
            where = ".".join(str(part) for part in error["loc"])
            problem("format", f"{where}: {error['msg']}" if where else error["msg"])
    except ValueError as exc:
        problem("format", str(exc))

    # Quotes must be text the model was actually given.
    corpus = _sent_corpus(proposal.sent or {})
    everything = " ".join(corpus.values())
    for quote in proposal.quotes:
        text, source_id = _norm(quote.get("text", "")), quote.get("source_id")
        if source_id not in CITATIONS:
            problem("unknown_quote_source", f"Quote cites unknown source {source_id!r}.")
        elif text not in corpus.get(source_id, ""):
            if text in everything:
                warn("quote_source", f"Quote found, but not in {source_id!r}: {text[:80]!r}")
            else:
                problem(
                    "quote_not_found",
                    f"Quote not found in the sources it was given: {text[:100]!r}",
                )
        if INSTRUCTION.search(text):
            warn(
                "instruction_in_quote",
                f"A quoted sentence reads like an instruction: {text[:80]!r}",
            )

    if current is not None and candidate is not None:
        before = current.definition
        _interpretation_checks(before, body, proposal, problem, warn)
        # The rule set must stay valid with the proposal in effect from today.
        others = [
            r for r in rule_store.current_rules(db) if r.id != rule_id or r.effective_from < today
        ]
        for message in rule_store.check_active_set([*others, candidate]):
            problem("rule_set", message)

    if proposal.ambiguities:
        warn("ambiguities", f"The AI flagged {len(proposal.ambiguities)} unclear point(s).")
    return _result(problems, warnings)


def _interpretation_checks(before: dict, after: dict, proposal, problem, warn) -> None:
    """Changes the format allows but the sources may not support."""
    cases_before = {c["label"]: c for c in before.get("cases", [])}
    cases_after = {c.get("label"): c for c in after.get("cases", []) if isinstance(c, dict)}
    for label in cases_before.keys() - cases_after.keys():
        warn("case_removed", f"Case {label!r} is removed.", f"cases[{label}]")
    if after.get("order") != before.get("order"):
        warn("order_changed", f"Order changes from {before.get('order')} to {after.get('order')}.")
    if after.get("primary_source") != before.get("primary_source"):
        warn("primary_source_changed", "The primary source changes.", "primary_source")

    old_sources = {
        s for c in before.get("cases", []) for s in rf._entries(c["then"].get("sources", []))
    }
    for label, case in cases_after.items():
        then = case.get("then", {}) if isinstance(case, dict) else {}
        old = cases_before.get(label, {}).get("then", {})
        new_sources = set(rf._entries(then.get("sources", []))) - old_sources
        if new_sources:
            warn("new_sources", f"Case {label!r} cites new sources {sorted(new_sources)}.")
        old_basis = (old.get("lead") or {}).get("basis")
        new_basis = (then.get("lead") or {}).get("basis")
        if old_basis and new_basis and (old_basis in AFTER_EVENT) != (new_basis in AFTER_EVENT):
            problem(
                "deadline_direction",
                f"Case {label!r}: the deadline basis changes from {old_basis!r} to {new_basis!r}, "
                "which moves the deadline to the other side of the event. A policy deadline "
                "doesn't change sides; a person must check the source and decide.",
                f"cases[{label}].then.lead.basis",
            )
        old_verdict, new_verdict = old.get("verdict"), then.get("verdict")
        if (
            old_verdict in STRICTNESS
            and new_verdict in STRICTNESS
            and STRICTNESS[new_verdict] < STRICTNESS[old_verdict]
        ):
            warn(
                "less_strict",
                f"Case {label!r}: verdict goes from {old_verdict} to {new_verdict} (less strict).",
                f"cases[{label}].then.verdict",
            )

    # Every changed number should appear in a quote.
    quoted = (
        set().union(*(_numbers_in(q.get("text", "")) for q in proposal.quotes))
        if proposal.quotes
        else set()
    )
    for change in definition_diff(before, after):
        value = change["after"]
        numbers = []
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            numbers = [float(value)]
        elif isinstance(value, str) and re.fullmatch(r"\d+(\.\d+)?", value):
            numbers = [float(value)]
        for n in numbers:
            if not _supported(n, change["path"], quoted):
                warn(
                    "number_not_quoted",
                    f"{change['path']} becomes {value}, which no quote mentions.",
                    change["path"],
                )


def _result(problems: list[dict], warnings: list[dict]) -> dict:
    return {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
