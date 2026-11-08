"""The decision-table rule format: Pydantic models and validation only.

A rule is data: "when <condition>, produce <outcome>"; the first matching case wins. Rules read
only registered facts (facts.py), use a closed set of operators, and produce a closed set of
outcome fields. Nothing here executes a rule (the evaluator is a separate module), and nothing in
the format can carry code: there is no expression syntax, no eval/exec, and text placeholders are
plain names from a fixed registry that are substituted, never formatted.

Authoring form (JSON), one file per rule:

    {"schema_version": 1, "id": "gift", "title": "Gift cards", "version": 1, "status": "active",
     "effective_from": "2026-08-01", "order": 100, "primary_source": "pcard-gift-cards",
     "applies_when": {"has_activity": "gift_cards"},
     "cases": [{"label": "own account", "when": {"fact": "own_account", "is": true},
                "then": {"verdict": "ASK", ...}},
               {"label": "university money", "when": "always", "then": {...}}]}

Conditions:
    "always"
    {"all": [c, ...]}   {"any": [c, ...]}   {"not": c}
    {"fact": name, "is": value}          equality, value may be null (= unknown); never unknown
    {"fact": name, "in": [v, ...]}       membership, may include null; never unknown
    {"fact": name, ">"|">="|"<"|"<=": n} numbers only; unknown when the fact is unknown
    {"has_activity": name}               {"flag": name}
Numbers in comparisons are JSON integers or decimal strings ("200.01"), never floats.

Text fields are a string or a list of segments [{"text": "...", "when": c}, ...]; list fields
(sources, depends_on) accept {"item": "...", "when": c} entries. A segment without "when" always
applies.
"""

import json
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any, Literal, Union, get_args

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_serializer,
    model_validator,
)

from app.schemas import Activity, FoodSource, QuoteFacts
from app.services.requirements import facts as registry

SCHEMA_VERSION = 1
# Lifecycle of a stored rule version (services/policy/rule_store.py). Only `active` versions whose
# effective date has arrived are evaluated; `rejected` drafts are kept for the record.
STATUSES = ("draft", "approved", "active", "retired", "rejected")
# ANSWERED is not here on purpose: only a verified office answer (Python) can produce it.
VERDICTS = ("ACTION", "ASK", "NOT_WITH_FUNDS", "NOT_ALLOWED", "INFO")
TASK_TYPES = ("official", "preparation", "question")
LEAD_BASES = ("published", "published_business_days", "after_event", "after_event_business_days")
MONEY_BUCKETS = ("not_with_funds", "needs_approval", "avoidable")
FOOD_ROUTE_TAGS = (*get_args(FoodSource), "snacks", "university_offcampus")
# "apparel" is not selectable but is implied by a quoted apparel amount (facts.activities).
ACTIVITY_NAMES = (*get_args(Activity), "apparel")
COMPARISONS = (">", ">=", "<", "<=")

# Cross-rule signals. A rule may read a flag only if a rule with a lower `order` sets it.
FLAGS = {
    "university_food_ok": "A food case found university money may pay for the quoted food "
    "(read by gratuity and tax)",
    "police_paid": "A paid UPD officer is required (read by advertising)",
}

# Text placeholders: name -> (fact it reads, how it is rendered).
PLACEHOLDERS = {
    "vendor": ("vendor_label", "text"),
    "venue": ("venue_label", "text"),
    "venue_name": ("venue_name", "text"),
    "reasons": ("special_event_reasons", "joined"),
    "unconfirmed": ("special_unconfirmed", "joined"),
    "problems": ("academic_problems", "joined"),
    "agreements": ("agreements", "joined"),
    "sga_outside": ("sga_outside_costs", "joined"),
    "gratuity_percent": ("gratuity_percent", "percent"),
    "sales_tax": ("sales_tax", "money"),
}
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")

# Money stays in Python: rules name a calculator (and its policy parameters) or give a literal.
CALCULATORS = {
    "food_cost_with_gratuity": (
        frozenset(),
        "Food subtotal plus gratuity when the quote's food is payable; none without a food amount",
    ),
    "gratuity_excess": (frozenset({"limit"}), "Food subtotal × (gratuity % − limit %)"),
    "sales_tax": (frozenset(), "Quoted sales tax; none when zero or unknown"),
    "apparel_amount": (frozenset(), "Quoted apparel subtotal; none when zero or unknown"),
    "gift_card_amount": (frozenset(), "Quoted gift-card subtotal; none when zero or unknown"),
}

Scalar = bool | int | str | None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# Conditions. Internally each carries a `kind`; the authoring JSON never does.


class _Cond(_Strict):
    def authoring(self) -> Any:
        raise NotImplementedError

    @model_serializer(mode="plain")
    def _serialize(self) -> Any:
        return self.authoring()


class Always(_Cond):
    kind: Literal["always"] = "always"

    def authoring(self):
        return "always"


class AllOf(_Cond):
    kind: Literal["all"] = "all"
    items: list["Condition"] = Field(min_length=1)

    def authoring(self):
        return {"all": [c.authoring() for c in self.items]}


class AnyOf(_Cond):
    kind: Literal["any"] = "any"
    items: list["Condition"] = Field(min_length=1)

    def authoring(self):
        return {"any": [c.authoring() for c in self.items]}


class NotOf(_Cond):
    kind: Literal["not"] = "not"
    item: "Condition"

    def authoring(self):
        return {"not": self.item.authoring()}


class FactIs(_Cond):
    kind: Literal["is"] = "is"
    fact: str
    value: Scalar

    def authoring(self):
        return {"fact": self.fact, "is": self.value}


class FactIn(_Cond):
    kind: Literal["in"] = "in"
    fact: str
    values: list[Scalar] = Field(min_length=1)

    def authoring(self):
        return {"fact": self.fact, "in": list(self.values)}


class FactCompare(_Cond):
    kind: Literal["compare"] = "compare"
    fact: str
    op: Literal[">", ">=", "<", "<="]
    value: int | str

    @field_validator("value", mode="before")
    @classmethod
    def _number(cls, v):
        if isinstance(v, bool) or not isinstance(v, (int, str)):
            raise ValueError('comparison values are JSON integers or decimal strings like "200.01"')
        try:
            if not Decimal(str(v)).is_finite():
                raise InvalidOperation
        except InvalidOperation:
            raise ValueError(f"{v!r} is not a number") from None
        return v

    @property
    def number(self) -> Decimal:
        return Decimal(str(self.value))

    def authoring(self):
        return {"fact": self.fact, self.op: self.value}


class HasActivity(_Cond):
    kind: Literal["has_activity"] = "has_activity"
    activity: str

    def authoring(self):
        return {"has_activity": self.activity}


class FlagSet(_Cond):
    kind: Literal["flag"] = "flag"
    flag: str

    def authoring(self):
        return {"flag": self.flag}


def _parse_condition(raw: Any) -> Any:
    """Authoring JSON -> tagged dict. Anything outside the closed language is rejected."""
    if isinstance(raw, _Cond):
        return raw
    if raw == "always":
        return {"kind": "always"}
    if not isinstance(raw, dict):
        raise ValueError('a condition is "always" or an object')
    keys = set(raw)
    single = {"all": "items", "any": "items", "not": "item"}
    if len(keys) == 1 and (key := next(iter(keys))) in single:
        return {"kind": key, single[key]: raw[key]}
    if keys == {"has_activity"}:
        return {"kind": "has_activity", "activity": raw["has_activity"]}
    if keys == {"flag"}:
        return {"kind": "flag", "flag": raw["flag"]}
    if "fact" in keys:
        ops = keys - {"fact"}
        if len(ops) != 1:
            raise ValueError(
                f"a fact condition needs exactly one operator (is, in, {', '.join(COMPARISONS)}); "
                f"got {sorted(ops) or 'none'}"
            )
        op = ops.pop()
        if op == "is":
            return {"kind": "is", "fact": raw["fact"], "value": raw["is"]}
        if op == "in":
            return {"kind": "in", "fact": raw["fact"], "values": raw["in"]}
        if op in COMPARISONS:
            return {"kind": "compare", "fact": raw["fact"], "op": op, "value": raw[op]}
        raise ValueError(f"unsupported operator {op!r}")
    raise ValueError(f"unsupported condition with keys {sorted(keys)}")


Condition = Annotated[
    Union[Always, AllOf, AnyOf, NotOf, FactIs, FactIn, FactCompare, HasActivity, FlagSet],
    Field(discriminator="kind"),
    BeforeValidator(_parse_condition),
]
for _model in (AllOf, AnyOf, NotOf):
    _model.model_rebuild()


# Outcomes


class Segment(_Strict):
    text: str = Field(min_length=1)
    when: Condition | None = None


class Item(_Strict):
    item: str = Field(min_length=1)
    when: Condition | None = None


Text = Annotated[str, Field(min_length=1)] | Annotated[list[Segment], Field(min_length=1)]
ListEntry = Annotated[str, Field(min_length=1)] | Item


class Lead(_Strict):
    days: int = Field(ge=1, le=366)
    basis: Literal[LEAD_BASES]  # type: ignore[valid-type]
    note: Text


class AmountCalc(_Strict):
    calc: str
    limit: int | str | None = None


class AmountMoney(_Strict):
    money: str = Field(pattern=r"^\d{1,7}\.\d{2}$")


class Outcome(_Strict):
    verdict: Literal["ACTION", "ASK", "NOT_WITH_FUNDS", "NOT_ALLOWED", "INFO"]
    title: Text | None = None
    summary: Text
    action: Text
    office: Text
    sources: list[ListEntry] = Field(min_length=1)
    short: Text
    task_type: Literal["official", "preparation", "question"] | None = None
    # Omitted: 1 for published-policy verdicts, none for ASK (set 1 to cite policy on an ASK).
    evidence_level: Literal[1] | None = None
    lead: Lead | None = None
    amount: AmountCalc | AmountMoney | None = None
    money_bucket: Literal["not_with_funds", "needs_approval", "avoidable"] | None = None
    alternative: Text | None = None
    note: Text | None = None
    depends_on: list[ListEntry] = []
    food_route: Literal[FOOD_ROUTE_TAGS] | None = None  # type: ignore[valid-type]
    # "from_facts" attaches the special-event reasons; "none" attaches an empty list.
    special_reasons: Literal["from_facts", "none", "unconfirmed"] | None = None
    # Days before the event the office must have approved the form (LSI: 7). Python computes
    # the date; the rule only states the policy number.
    approved_days_before: int | None = Field(None, ge=1, le=365)
    evidence: Text | None = None
    sets: list[str] = []


class Case(_Strict):
    label: str = Field(min_length=1, max_length=80)
    when: Condition
    then: Outcome


class Rule(_Strict):
    schema_version: Literal[1]
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    title: str = Field(min_length=1, max_length=120)
    description: str | None = None
    version: int = Field(ge=1)
    status: Literal[STATUSES]  # type: ignore[valid-type]
    effective_from: date
    order: int = Field(ge=1, le=10_000)
    primary_source: str
    # Plan fields this rule depends on, for "what changed" telemetry (QuoteFacts field names).
    reads_fields: list[str] = []
    applies_when: Condition
    cases: list[Case] = Field(min_length=1)

    @model_validator(mode="after")
    def _semantics(self, info: ValidationInfo):
        problems = check_rule(self, **(info.context or {}))
        if problems:
            raise ValueError("; ".join(problems))
        return self


class RuleFormatError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


# Semantic checks (everything Pydantic's shape validation can't express)


def _conditions(rule: Rule) -> Iterable[tuple[str, Any]]:
    """Every condition in the rule, with a readable location."""

    def walk(where: str, cond: Any):
        yield where, cond
        if isinstance(cond, (AllOf, AnyOf)):
            for i, c in enumerate(cond.items):
                yield from walk(f"{where}[{i}]", c)
        elif isinstance(cond, NotOf):
            yield from walk(f"{where}.not", cond.item)

    yield from walk("applies_when", rule.applies_when)
    for case in rule.cases:
        here = f"case '{case.label}'"
        yield from walk(f"{here}.when", case.when)
        for field, value in _text_and_list_fields(case.then):
            if isinstance(value, list):
                for i, part in enumerate(value):
                    if isinstance(part, (Segment, Item)) and part.when is not None:
                        yield from walk(f"{here}.{field}[{i}].when", part.when)
        if case.then.lead and isinstance(case.then.lead.note, list):
            for i, part in enumerate(case.then.lead.note):
                if part.when is not None:
                    yield from walk(f"{here}.lead.note[{i}].when", part.when)


TEXT_FIELDS = ("title", "summary", "action", "office", "short", "alternative", "note", "evidence")
LIST_FIELDS = ("sources", "depends_on")


def _text_and_list_fields(outcome: Outcome):
    for name in (*TEXT_FIELDS, *LIST_FIELDS):
        value = getattr(outcome, name)
        if value is not None:
            yield name, value


def _texts(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [part.text for part in value]


def _entries(value: list) -> list[str]:
    return [part if isinstance(part, str) else part.item for part in value]


def cited_sources(rule: Rule) -> list[str]:
    """Every source ID a rule can cite (primary first, then case sources), without repeats."""
    ids = [rule.primary_source] + [s for case in rule.cases for s in _entries(case.then.sources)]
    return list(dict.fromkeys(ids))


def _value_ok(fact: registry.Fact, value: Scalar) -> bool:
    if value is None:
        return fact.nullable
    if fact.kind in ("bool", "tribool"):
        return isinstance(value, bool)
    if fact.kind == "enum":
        return isinstance(value, str) and value in fact.values
    if fact.kind == "number":
        return isinstance(value, int) and not isinstance(value, bool)
    if fact.kind == "text":
        return isinstance(value, str)
    return False


def _check_condition(where: str, cond: Any) -> list[str]:
    if isinstance(cond, HasActivity):
        if cond.activity not in ACTIVITY_NAMES:
            return [f"{where}: unknown activity {cond.activity!r}"]
        return []
    if isinstance(cond, FlagSet):
        return [] if cond.flag in FLAGS else [f"{where}: unknown flag {cond.flag!r}"]
    if not isinstance(cond, (FactIs, FactIn, FactCompare)):
        return []
    fact = registry.FACTS.get(cond.fact)
    if fact is None:
        return [f"{where}: needs_new_fact {cond.fact!r} (RIPPLE doesn't collect or derive it)"]
    if fact.kind in ("list", "set"):
        hint = " (use has_activity)" if fact.kind == "set" else " (lists are text-only)"
        return [f"{where}: fact {cond.fact!r} can't be used in a condition{hint}"]
    if isinstance(cond, FactCompare):
        if fact.kind != "number":
            return [f"{where}: {cond.op!r} needs a number fact; {cond.fact!r} is {fact.kind}"]
        return []
    values = [cond.value] if isinstance(cond, FactIs) else cond.values
    bad = [v for v in values if not _value_ok(fact, v)]
    if bad:
        allowed = list(fact.values) if fact.kind == "enum" else fact.kind
        nullable = " or null" if fact.nullable else ""
        return [f"{where}: {bad!r} isn't a valid value of {cond.fact!r} ({allowed}{nullable})"]
    return []


def _check_text(where: str, text: str) -> list[str]:
    problems = [
        f"{where}: unknown placeholder {{{name}}}"
        for name in _PLACEHOLDER.findall(text)
        if name not in PLACEHOLDERS
    ]
    if "{" in _PLACEHOLDER.sub("", text) or "}" in _PLACEHOLDER.sub("", text):
        problems.append(f"{where}: braces are only allowed around a placeholder name")
    return problems


def _default_context() -> dict:
    # Imported lazily: engine.py owns the citation list and the stable rule-ID catalog.
    from app.services.requirements.engine import CITATIONS, RULES

    return {"sources": set(CITATIONS), "rule_ids": set(RULES)}


def check_rule(
    rule: Rule,
    *,
    sources: Iterable[str] | None = None,
    rule_ids: Iterable[str] | None = None,
    allow_new_id: bool = False,
) -> list[str]:
    """Semantic problems in one rule; empty when valid."""
    defaults = _default_context() if sources is None or rule_ids is None else {}
    known_sources = set(sources if sources is not None else defaults["sources"])
    known_ids = set(rule_ids if rule_ids is not None else defaults["rule_ids"])
    problems: list[str] = []

    if not allow_new_id and rule.id not in known_ids:
        problems.append(f"id {rule.id!r} is not an existing rule ID (IDs must stay stable)")
    if rule.primary_source not in known_sources:
        problems.append(f"primary_source {rule.primary_source!r} is not a known source")
    unknown_fields = [f for f in rule.reads_fields if f not in QuoteFacts.model_fields]
    if unknown_fields:
        problems.append(f"reads_fields: not plan fields {unknown_fields}")

    labels = [case.label for case in rule.cases]
    if len(labels) != len(set(labels)):
        problems.append("case labels must be unique")

    for where, cond in _conditions(rule):
        problems += _check_condition(where, cond)

    for case in rule.cases:
        here = f"case '{case.label}'"
        out = case.then
        for field, value in _text_and_list_fields(out):
            if field in TEXT_FIELDS:
                for text in _texts(value):
                    problems += _check_text(f"{here}.{field}", text)
        if out.lead:
            for text in _texts(out.lead.note):
                problems += _check_text(f"{here}.lead.note", text)
        missing_sources = [s for s in _entries(out.sources) if s not in known_sources]
        if missing_sources:
            problems.append(f"{here}.sources: unknown source IDs {missing_sources}")
        missing_ids = [d for d in _entries(out.depends_on) if d not in known_ids]
        if missing_ids:
            problems.append(f"{here}.depends_on: unknown rule IDs {missing_ids}")
        unknown_flags = [flag for flag in out.sets if flag not in FLAGS]
        if unknown_flags:
            problems.append(f"{here}.sets: unknown flags {unknown_flags}")
        if isinstance(out.amount, AmountCalc):
            spec = CALCULATORS.get(out.amount.calc)
            if spec is None:
                problems.append(f"{here}.amount: unknown calculator {out.amount.calc!r}")
            else:
                given = {"limit"} if out.amount.limit is not None else set()
                if given != spec[0]:
                    problems.append(
                        f"{here}.amount: {out.amount.calc!r} takes parameters "
                        f"{sorted(spec[0]) or 'none'}"
                    )
                if out.amount.limit is not None:
                    try:
                        Decimal(str(out.amount.limit))
                    except InvalidOperation:
                        problems.append(f"{here}.amount.limit is not a number")
    return problems


def _sets(rule: Rule) -> set[str]:
    return {flag for case in rule.cases for flag in case.then.sets}


def _reads(rule: Rule) -> set[str]:
    return {c.flag for _w, c in _conditions(rule) if isinstance(c, FlagSet)}


def check_rule_set(rules: list[Rule], external_flags: Iterable[str] = ()) -> list[str]:
    """Problems across a set of rules evaluated together (one version per rule ID).

    `external_flags` are flags supplied from outside the set: during migration the legacy engine
    still sets `university_food_ok` and `police_paid` for rules that read them.
    """
    supplied = set(external_flags)
    unknown_external = sorted(supplied - set(FLAGS))
    problems: list[str] = [f"unknown external flags {unknown_external}"] if unknown_external else []
    ids = [r.id for r in rules]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        problems.append(f"more than one version in the set for {dupes}")
    orders = [r.order for r in rules]
    clashes = sorted({o for o in orders if orders.count(o) > 1})
    if clashes:
        problems.append(f"order values must be unique; repeated {clashes}")
    for rule in rules:
        for flag in sorted(_reads(rule)):
            setters = [r.id for r in rules if flag in _sets(r) and r.order < rule.order]
            if not setters and flag not in supplied:
                problems.append(
                    f"rule {rule.id!r} reads flag {flag!r} but no rule ordered before it sets it"
                )
    return problems


def parse_rule(data: Any, **context) -> Rule:
    """Validate one rule from authoring JSON (a dict or a JSON string)."""
    if isinstance(data, (str, bytes)):
        data = json.loads(data)
    return Rule.model_validate(data, context=context or None)


def dump_rule(rule: Rule) -> dict:
    """Authoring JSON for storage, diffs and review; inverse of parse_rule."""
    return rule.model_dump(mode="json", exclude_none=True, exclude_defaults=True)


def load_rule_files(directory: Path, external_flags: Iterable[str] = (), **context) -> list[Rule]:
    """Validate every <id>.json in a directory as one rule set. Raises RuleFormatError."""
    rules, problems = [], []
    for path in sorted(Path(directory).glob("*.json")):
        try:
            rule = parse_rule(path.read_text(encoding="utf-8"), **context)
        except ValueError as exc:
            problems.append(f"{path.name}: {exc}")
            continue
        if rule.id != path.stem:
            problems.append(f"{path.name}: file name must match rule id {rule.id!r}")
        rules.append(rule)
    problems += check_rule_set(rules, external_flags)
    if problems:
        raise RuleFormatError(problems)
    return rules
