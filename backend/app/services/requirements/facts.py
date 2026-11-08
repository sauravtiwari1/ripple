"""Event facts: the only things policy rules are allowed to read.

Each fact has a stable name, a documented return type, and a documented meaning for missing
information. Facts are derived in Python from a validated `QuoteFacts` plan; decision-table rules
reference them by name and never see the plan itself.

Unknown information is explicit:
- Input facts copy the validated field, so an unanswered question stays `None`.
- A few derived facts deliberately resolve unknowns to the *stricter* reading (unknown location ->
  on campus; unknown funding -> university money), exactly as the requirements engine always has.
  Each such default is written in the fact's `unknown` text.
- Derived booleans built from tri-state inputs (e.g. `special_event_reasons`) count only answers
  that are actually `True`; the questions still unanswered are listed separately
  (`special_unconfirmed`) so a rule can plan for the stricter case until they're answered.

A rule that needs information RIPPLE doesn't collect (say, an event end time) must be reported as
`needs_new_fact`: `unregistered(["end_time"]) == ["end_time"]`. Never approximate it.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from types import MappingProxyType, NoneType
from typing import Any, Literal, get_args, get_origin

from app.schemas import FoodSource, QuoteFacts

# What a fact holds, for the rule validator:
#   bool     True/False, never unknown          tribool  True/False/None
#   enum     one of `values`, or None if nullable
#   number   Decimal/int, or None if nullable   (the only kind `>` `>=` `<` `<=` accept)
#   text     a string, or None if nullable      set      activities (read with has_activity)
#   list     a list of strings; usable only as text in placeholders, never in conditions
KINDS = ("bool", "tribool", "enum", "number", "text", "set", "list")

# Display names for venue types, used in rule text.
VENUES = {
    "union_complex": "Union Complex",
    "outdoor_space": "outdoor campus space",
    "residence_hall": "residence hall space",
    "academic_building": "academic building",
    "campus_building": "campus building",
}
# Buildings where campus dining operates. The Snack Policy bans handing out non-Eagle Dining food
# in and around them.
DINING_ADJACENT = {"Thad Cochran Center", "RC Cook Union"}


# Shared calculations, kept as plain functions so existing callers can import them.


def activities(f: QuoteFacts) -> set[str]:
    """Officer-selected activities plus those implied by quoted line items."""
    found = set(f.activities)
    if f.food_amount:
        found.add("food")
    if f.gift_card_amount:
        found.add("gift_cards")
    if f.apparel_amount and "giveaway_apparel" not in found:
        found.add("apparel")
    return found


def is_eagle(name: str | None) -> bool:
    return any(k in (name or "").lower() for k in ("eagle dining", "aramark"))


def food_route(f: QuoteFacts) -> str | None:
    """Where the food comes from: what the officer said, else what the vendor implies."""
    if f.food_source:
        return f.food_source
    if is_eagle(f.vendor.name):
        return "eagle_dining"
    return "caterer" if f.vendor.name else None


def special_reasons(f: QuoteFacts) -> list[str]:
    """Why LSI counts this as a "special event" that needs four weeks (manual, May 2026)."""
    reasons = []
    if f.attendee_count is not None and f.attendee_count > 100:
        reasons.append("more than 100 people")
    elif f.attendee_count is None and f.scale == "large":
        reasons.append("a larger event")
    if f.outside_guests:
        reasons.append("guests from outside the university")
    if f.money_collected:
        reasons.append("money collected")
    if f.alcohol:
        reasons.append("alcohol")
    return reasons


@dataclass(frozen=True)
class Fact:
    name: str
    returns: str
    description: str
    unknown: str
    derive: Callable[[QuoteFacts, Mapping[str, Any]], Any]
    kind: str
    values: tuple[str, ...] = ()
    nullable: bool = False


_REGISTRY: list[Fact] = []
# Kinds of derived facts, read from their documented return type.
_KIND_OF_RETURN = {"bool": "bool", "str": "text", "list[str]": "list", "frozenset[str]": "set"}


def _fact(name: str, returns: str, description: str, unknown: str, **typed):
    def register(fn: Callable[[QuoteFacts, Mapping[str, Any]], Any]):
        kind = typed.pop("kind", None) or _KIND_OF_RETURN[returns]
        _REGISTRY.append(Fact(name, returns, description, unknown, fn, kind, **typed))
        return fn

    return register


def _input_type(name: str) -> dict:
    """Kind, allowed values and nullability of a plan field, read from QuoteFacts itself."""
    annotation = QuoteFacts.model_fields[name].annotation
    args = get_args(annotation)
    nullable = NoneType in args
    inner = [a for a in args if a is not NoneType] if args else [annotation]
    if get_origin(annotation) is Literal:
        return {"kind": "enum", "values": tuple(args), "nullable": False}
    if len(inner) == 1 and get_origin(inner[0]) is Literal:
        return {"kind": "enum", "values": tuple(get_args(inner[0])), "nullable": nullable}
    kind = {bool: "tribool" if nullable else "bool", Decimal: "number", int: "number",
            str: "text", date: "text"}[inner[0]]  # fmt: skip
    return {"kind": kind, "values": (), "nullable": nullable}


def _field(name: str, returns: str, description: str):
    """An input fact: the validated plan field, unchanged. None means the officer didn't say."""
    _REGISTRY.append(
        Fact(
            name,
            returns,
            description,
            "None: not stated",
            lambda f, _x: getattr(f, name),
            **_input_type(name),
        )
    )


# Input facts (validated plan fields). Derived facts below may read these and earlier facts.
_field("funding_source", "'university'|'sga'|'org_account'|'unknown'", "Who pays")
_field("location", "'on_campus'|'off_campus'|None", "On or off campus, as stated")
_field("venue", "venue type|None", "Kind of space on campus")
_field("venue_name", "str|None", "Named place, e.g. 'Thad Cochran Center'")
_field("attendee_count", "int|None", "Expected head count")
_field("scale", "'small'|'large'|None", "Size as the officer described it")
_field("members_only", "bool|None", "Only the organization's own members attend")
_field("outside_guests", "bool|None", "People from outside the university attend")
_field("money_collected", "bool|None", "Money changes hands (tickets, sales)")
_field("alcohol", "bool|None", "Alcohol is served")
_field("contract_terms", "bool|None", "The vendor's quote includes booking or contract terms")
_field("food_amount", "Decimal|None", "Quoted food subtotal")
_field("gratuity_percent", "Decimal|None", "Quoted gratuity percentage")
_field("sales_tax", "Decimal|None", "Quoted sales tax")
_field("apparel_amount", "Decimal|None", "Quoted apparel subtotal")
_field("gift_card_amount", "Decimal|None", "Quoted gift-card subtotal")


@_fact(
    "activities",
    "frozenset[str]",
    "Selected activities plus those implied by quote amounts (food, gift cards, apparel)",
    "Empty set: nothing selected or quoted",
)
def _activities(f, _x):
    return frozenset(activities(f))


@_fact(
    "university_money",
    "bool",
    "University-held money pays: university funds, SGA, or not yet stated",
    "Unknown funding counts as university money (the stricter rules apply)",
)
def _university_money(f, _x):
    return f.funding_source in ("university", "sga", "unknown")


@_fact("sga", "bool", "SGA Student Organizational Funding pays", "False when unknown")
def _sga(f, _x):
    return f.funding_source == "sga"


@_fact("own_account", "bool", "The organization's own account pays", "False when unknown")
def _own_account(f, _x):
    return f.funding_source == "org_account"


@_fact("funding_unknown", "bool", "Who pays hasn't been stated", "True when not stated")
def _funding_unknown(f, _x):
    return f.funding_source == "unknown"


@_fact(
    "on_campus",
    "bool",
    "The event is on campus",
    "Unknown location counts as on campus (the stricter rules apply)",
)
def _on_campus(f, _x):
    return f.location != "off_campus"


@_fact("venue_label", "str", "Display name for the venue type", "'the venue' when not stated")
def _venue_label(f, _x):
    return VENUES.get(f.venue or "", "the venue")


@_fact("vendor_label", "str", "Vendor name for text", "'the vendor' when not stated")
def _vendor_label(f, _x):
    return f.vendor.name or "the vendor"


@_fact("eagle_vendor", "bool", "The vendor is Eagle Dining / Aramark", "False when no vendor")
def _eagle_vendor(f, _x):
    return is_eagle(f.vendor.name)


@_fact(
    "near_dining",
    "bool",
    "On campus at a building where campus dining operates",
    "False when the place isn't named",
)
def _near_dining(f, x):
    return x["on_campus"] and f.venue_name in DINING_ADJACENT


@_fact("academic_space", "bool", "On campus in an academic building", "False when venue unknown")
def _academic_space(f, x):
    return x["on_campus"] and f.venue == "academic_building"


@_fact(
    "food_route",
    "'eagle_dining'|'caterer'|'donated'|'homemade'|None",
    "Where the food comes from: stated source, else implied by the vendor; only when food is planned",
    "None: no food, or food with no stated source and no vendor",
    kind="enum",
    values=get_args(FoodSource),
    nullable=True,
)
def _food_route(f, x):
    return food_route(f) if "food" in x["activities"] else None


@_fact(
    "quote_food",
    "bool",
    "The quote's food lines are payable food: an outside caterer, or Eagle Dining's own quote",
    "False when the food route is unknown",
)
def _quote_food(f, x):
    route = x["food_route"]
    return route == "caterer" or (route == "eagle_dining" and x["eagle_vendor"])


@_fact(
    "special_event_reasons",
    "list[str]",
    "Why LSI counts it as a special event: >100 people (or 'larger' when no count), outside "
    "guests, money collected, alcohol",
    "Only answers that are True add a reason; unknown ones are listed in special_unconfirmed",
)
def _special_event_reasons(f, _x):
    return special_reasons(f)


@_fact("special_event", "bool", "At least one special-event reason applies", "See reasons")
def _special_event(f, x):
    return bool(x["special_event_reasons"])


@_fact(
    "size_known",
    "bool",
    "Enough is known about size to rule out an unexpected special event",
    "False when neither head count nor scale is stated and no reason applies",
)
def _size_known(f, x):
    return x["special_event"] or f.attendee_count is not None or f.scale is not None


@_fact(
    "special_unconfirmed",
    "list[str]",
    "Special-event questions still unanswered, when no reason applies yet: size, outside guests, "
    "money collected, alcohol",
    "Empty once it is a special event, or once all four are answered",
)
def _special_unconfirmed(f, x):
    if x["special_event"]:
        return []
    open_questions = []
    if f.attendee_count is None and f.scale is None:
        open_questions.append("how many people come")
    if f.outside_guests is None:
        open_questions.append("whether guests from outside the university come")
    if f.money_collected is None:
        open_questions.append("whether money is collected")
    if f.alcohol is None:
        open_questions.append("whether alcohol is served")
    return open_questions


@_fact(
    "special_event_possible",
    "bool",
    "Not a special event on what is known, but an unanswered question could make it one",
    "True while any of size, outside guests, money collected or alcohol is unknown",
)
def _special_event_possible(f, x):
    return bool(x["special_unconfirmed"])


@_fact(
    "staff_shirts",
    "bool",
    "University money buys quoted apparel that isn't a giveaway (staff or volunteer shirts)",
    "False when the apparel amount is unknown or zero",
)
def _staff_shirts(f, x):
    acts = x["activities"]
    return bool(
        x["university_money"]
        and "apparel" in acts
        and "giveaway_apparel" not in acts
        and f.apparel_amount
    )


@_fact(
    "agreements",
    "list[str]",
    "Agreements someone must sign: non-Eagle vendor terms, inflatable, tent/stage, performer",
    "Vendor terms count only when contract_terms is True",
)
def _agreements(f, x):
    acts = x["activities"]
    found = []
    if f.contract_terms and not x["eagle_vendor"]:
        found.append(f"{x['vendor_label']}'s booking terms")
    if "inflatable" in acts:
        found.append("the inflatable rental agreement")
    if "tent_or_stage" in acts:
        found.append("the tent or stage rental agreement")
    if "performer" in acts:
        found.append("the performer agreement")
    return found


@_fact("has_agreements", "bool", "At least one agreement needs signing", "See agreements")
def _has_agreements(f, x):
    return bool(x["agreements"])


@_fact(
    "sga_outside_costs",
    "list[str]",
    "Costs SGA won't pay up front: off-campus costs, inflatable, tent/stage, performer, movie",
    "Empty when none apply",
)
def _sga_outside_costs(f, x):
    acts = x["activities"]
    return [
        *(["off-campus costs"] if not x["on_campus"] else []),
        *(["the inflatable rental"] if "inflatable" in acts else []),
        *(["the tent or stage rental"] if "tent_or_stage" in acts else []),
        *(["the performer"] if "performer" in acts else []),
        *(["the movie license"] if "movie" in acts else []),
    ]


@_fact(
    "has_sga_outside_costs",
    "bool",
    "At least one cost SGA won't pay up front applies",
    "See sga_outside_costs",
)
def _has_sga_outside_costs(f, x):
    return bool(x["sga_outside_costs"])


@_fact(
    "academic_problems",
    "list[str]",
    "What an academic building doesn't allow from this plan: food or drink, amplified sound",
    "Empty when none apply",
)
def _academic_problems(f, x):
    acts = x["activities"]
    return [
        *(["food or drink"] if "food" in acts or "bake_sale" in acts else []),
        *(["amplified sound"] if "performer" in acts else []),
    ]


FACTS: Mapping[str, Fact] = MappingProxyType({fact.name: fact for fact in _REGISTRY})
assert len(FACTS) == len(_REGISTRY), "duplicate fact name"


def derive(f: QuoteFacts) -> Mapping[str, Any]:
    """Every registered fact for one plan, as a read-only mapping."""
    values: dict[str, Any] = {}
    for fact in _REGISTRY:
        values[fact.name] = fact.derive(f, values)
    return MappingProxyType(values)


def unregistered(names: Iterable[str]) -> list[str]:
    """Fact names a rule or proposal uses that RIPPLE doesn't derive: `needs_new_fact`."""
    return sorted({name for name in names if name not in FACTS})


def describe() -> list[dict[str, Any]]:
    """The registry as plain data, for validators, the review screen and AI prompts."""
    return [
        {
            "name": f.name,
            "kind": f.kind,
            "values": list(f.values),
            "nullable": f.nullable,
            "returns": f.returns,
            "description": f.description,
            "unknown": f.unknown,
        }
        for f in _REGISTRY
    ]
