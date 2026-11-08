"""Understand a student's description of their event.

`PlanDraft` is the only thing the assistant may produce: plan facts. It has no
fields for approvals, evidence, or policy, so neither the local parser nor an LLM
can grant anything. The local parser is deterministic and needs no network.
"""

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import Activity, FoodSource, Funding, Venue

MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
NUMBER_WORDS = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


class PlanDraft(BaseModel):
    """What the student told us. Every field is optional; unknown stays null."""

    model_config = ConfigDict(extra="ignore")
    event_name: str | None = Field(None, max_length=120, description="Short event name")
    event_date: date | None = Field(None, description="ISO date of the event")
    start_time: str | None = Field(
        None,
        pattern=r"^([01]\d|2[0-3]):[0-5]\d$",
        description="24-hour start time if the student said one, e.g. 19:00 for 7 pm",
    )
    location: Literal["on_campus", "off_campus"] | None = None
    venue: Venue | None = Field(None, description="Only if the student said where on campus")
    venue_name: str | None = Field(
        None, max_length=80, description="A named campus place, e.g. Thad Cochran Center"
    )
    scale: Literal["small", "large"] | None = Field(
        None, description="Only if the student called it small/smaller or large/larger"
    )
    attendee_count: int | None = Field(None, ge=1, le=100000)
    outside_guests: bool | None = Field(
        None, description="True if open to the public, families, kids, or non-students"
    )
    members_only: bool | None = Field(
        None, description="True for a meeting or anything only for the organization's members"
    )
    money_collected: bool | None = Field(
        None, description="True if tickets, admission, or sales; false if said to be free"
    )
    alcohol: bool | None = Field(None, description="True only if alcohol will be served")
    food_source: FoodSource | None = Field(
        None,
        description="eagle_dining = Eagle Dining/Aramark; caterer = another business; "
        "donated = given by a business; homemade = members make it",
    )
    funding_source: Funding | None = Field(
        None,
        description="sga = SGA Student Organizational Funding; university = department or "
        "other university funds; org_account = dues, fundraising, own account",
    )
    activities: list[Activity] = Field(default_factory=list)
    removed_activities: list[Activity] = Field(
        default_factory=list, description="Activities the student said they no longer want"
    )
    vendor_name: str | None = Field(None, max_length=160)


# Whole-word patterns, so "committee" isn't a tee and "content" isn't a tent.
KEYWORDS: dict[str, str] = {
    "food": r"\b(food|pizza|cater(ing|er|ed)?|snacks?|breakfast|lunch|dinner|bbq|cookies?|"
    r"drinks|tacos?|meals?|refreshments|popcorn|donuts?|ice cream|hot chocolate|cocoa|"
    r"sandwich(es)?|wings|chicken|burgers?|hot dogs?|cupcakes?|desserts?|baked goods|treats)\b",
    "giveaway_apparel": r"\b(t-?shirts?|shirts?|tees|hoodies?|merch|apparel)\b",
    "gift_cards": r"\bgift[- ]?cards?\b",
    "inflatable": r"\b(bounce house|bouncy|inflatables?|moonwalk|obstacle course)\b",
    "tent_or_stage": r"\b(tents?|stage|canopy|canopies)\b",
    "performer": r"\b(dj|band|speakers?|performers?|comedian|magician|photographer)\b",
    "printing": r"\b(flyers?|posters?|banners?|printed|printing)\b",
    "movie": r"\b(movies?|films?|screenings?|watch part(y|ies))\b",
    "raffle": r"\b(raffles?|lotter(y|ies)|50/50|prize drawings?)\b",
    "bake_sale": r"\bbake sales?\b",
}
# Named campus places, most specific first: (pattern, name, venue).
PLACES = [
    (r"\bbaptist student union\b|\bbsu\b", "BSU", None),
    (r"\bwesley( foundation| center)?\b", "Wesley", None),
    (r"\bthad cochran( center)?\b|\btcc\b", "Thad Cochran Center", "union_complex"),
    (r"\bunion plaza\b", "Union Plaza", "outdoor_space"),
    (
        r"\b(r\.?\s?c\.? )?cook union\b|\bstudent union\b|\bthe union\b|\bunion lobby\b",
        "RC Cook Union",
        "union_complex",
    ),
    (r"\bthe hub\b", "The Hub", "union_complex"),
    (r"\btrent lott\b", "Trent Lott Center", "union_complex"),
    (r"\bcentennial (lawn|green)\b", "Centennial Lawn", "outdoor_space"),
    (r"\bweathersby lawn\b", "Weathersby Lawn", "outdoor_space"),
    (r"\bspirit park\b", "Spirit Park", "outdoor_space"),
    (r"\bshoemaker square\b", "Shoemaker Square", "outdoor_space"),
    (r"\bpride field\b", "Pride Field", "outdoor_space"),
    (r"\bpayne center\b", "Payne Center", "campus_building"),
    (r"\brha center\b", "RHA Center", "residence_hall"),
    (r"\bcook library\b", "Cook Library", "campus_building"),
    (r"\bbennett auditorium\b", "Bennett Auditorium", "campus_building"),
]
VENUES = [
    ("union_complex", r"\b(union|thad cochran|the hub|trent lott)\b"),
    ("residence_hall", r"\b(residence hall|res hall|dorms?|rha center)\b"),
    ("outdoor_space", r"\b(lawn|outdoors?|outside|field|park|plaza|quad)\b"),
    ("academic_building", r"\b(classroom|lecture hall|academic building)\b"),
    ("campus_building", r"\b(auditorium|library|ballroom)\b"),
]


# Words that end a leading event name ("Mugs and Movies inside the RHA center…").
NAME_STOP = re.compile(
    r"\b(on|in|at|inside|outside|near|for|with|this|next|tomorrow|tonight|today|from|during|"
    r"after|before|around|about|is|are|will|was|by)\b|\d",
    re.I,
)
NOT_A_NAME = re.compile(
    r"^(we|i|our|us|it|its|there|this|that|the|a|an|my|your|you|they|he|she|planning|hosting|"
    r"having|doing|can|could|should|would|how|what|when|where|actually|also|yes|no|ok|okay|"
    r"hi|hello|hey|so|and|but|please|need|want|let|not|add|remove|drop|skip|cancel|change|"
    r"make|move|switch|update|use|maybe|just|only|now|instead|still)\b",
    re.I,
)
# "no bounce house", "without gift cards", "not doing the DJ" — but not "not sure about the DJ".
NEGATION = re.compile(
    r"\b(no|not|without|skip(?:ping)?|drop(?:ping)?|remove|cancel(?:l?ing)?|instead of|"
    r"n't)\b(?:\s+\S+){0,3}\s*$"
)
UNSURE = re.compile(r"\bnot\s+(sure|certain|decided|yet)\b")


def _clause_before(t: str, start: int) -> str:
    return re.split(r"[.,;!?]|\b(?:and|but|plus|also)\b", t[max(0, start - 48) : start])[-1]


def _said(pattern: str, t: str) -> bool | None:
    """True if mentioned, False if only mentioned negatively ("not using SGA"), else None."""
    result = None
    for m in re.finditer(pattern, t):
        clause = _clause_before(t, m.start())
        if UNSURE.search(clause):
            continue
        result = not NEGATION.search(clause.replace("n't", " n't"))
    return result


def _name(text: str) -> str | None:
    """A short leading event name, or None when the description doesn't start with one."""
    first = re.split(r"[.,;:!?\n(]|\s[—–-]\s", text.strip(), maxsplit=1)[0]
    stop = NAME_STOP.search(first)
    phrase = (first[: stop.start()] if stop else first).strip(" '\"“”‘’")
    words = phrase.split()
    if (
        not 1 <= len(words) <= 6
        or NOT_A_NAME.match(phrase)
        or not re.search(r"[A-Za-z]{3}", phrase)
    ):
        return None
    # A lone activity word ("Pizza", "Catered") describes the event rather than naming it.
    if len(words) == 1 and any(re.search(p, phrase.lower()) for p in KEYWORDS.values()):
        return None
    return phrase[0].upper() + phrase[1:]


def _activities(t: str) -> tuple[list[str], list[str]]:
    """Activities mentioned, split into wanted and no-longer-wanted by the words just before."""
    last: dict[str, bool] = {}
    for activity, pattern in KEYWORDS.items():
        for m in re.finditer(pattern, t):
            clause = _clause_before(t, m.start())
            if UNSURE.search(clause):
                continue
            last[activity] = not NEGATION.search(clause)
    wanted = [a for a in KEYWORDS if last.get(a) is True]
    removed = [a for a in KEYWORDS if last.get(a) is False]
    return wanted, removed


def _date(text: str, today: date) -> date | None:
    t = text.lower()
    m = re.search(
        r"\bin (\d{1,3}|" + "|".join(NUMBER_WORDS) + r") (day|week)s?\b",
        t,
    )
    if m:
        n = int(m[1]) if m[1].isdigit() else NUMBER_WORDS[m[1]]
        return today + timedelta(days=n * (7 if m[2] == "week" else 1))
    m = re.search(
        r"\b("
        + "|".join(sorted(MONTHS, key=len, reverse=True))
        + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?"
        r"(?:,?\s+(\d{4}))?\b",
        t,
    )
    parts = (MONTHS[m[1]], int(m[2]), m[3]) if m else None
    if not parts:
        m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", t)
        parts = (int(m[1]), int(m[2]), m[3]) if m else None
    if parts:
        month, day, year = parts
        year = int(year) + (2000 if year and len(year) == 2 else 0) if year else today.year
        try:
            found = date(year, month, day)
        except ValueError:
            return None
        if not parts[2] and found < today:
            found = found.replace(year=found.year + 1)
        return found
    if re.search(r"\btomorrow\b", t):
        return today + timedelta(days=1)
    if re.search(r"\b(today|tonight)\b", t):
        return today
    # "on Friday", "this Saturday", "next Friday" (the one in the following week).
    m = re.search(r"\b(on|this|next|coming)\s+(" + "|".join(WEEKDAYS) + r")\b", t)
    if m:
        ahead = (WEEKDAYS.index(m[2]) - today.weekday()) % 7 or 7
        if m[1] == "next" and ahead < 7:
            ahead += 7
        return today + timedelta(days=ahead)
    return None


def _time(t: str) -> str | None:
    """ "7 pm", "6:30pm", "at 7:30 p.m.", "noon" -> "19:00". A bare "at 7" is too vague to use."""
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s?m\b\.?", t)
    if m:
        hour, minute = int(m[1]), int(m[2] or 0)
        if 1 <= hour <= 12 and minute < 60:
            return f"{hour % 12 + (12 if m[3] == 'p' else 0):02d}:{minute:02d}"
    if re.search(r"\bnoon\b", t):
        return "12:00"
    return None


def _count(t: str) -> int | None:
    noun = r"(?:people|students|attendees|guests|residents|members|folks)"
    m = re.search(r"(\d{2,5})\s*(?:\+\s*)?" + noun, t)
    if m:
        return int(m[1])
    m = re.search(r"\b(a|one|two|three|four|five) hundred\b", t)
    return NUMBER_WORDS[m[1]] * 100 if m else None


def local_parse(text: str, today: date) -> PlanDraft:
    t = " " + text.lower().replace("’", "'") + " "
    draft = PlanDraft(event_date=_date(text, today), start_time=_time(t), attendee_count=_count(t))
    place = next(((name, venue) for p, name, venue in PLACES if re.search(p, t)), None)
    if place:
        draft.venue_name, draft.venue = place
    else:
        draft.venue = next((v for v, pattern in VENUES if re.search(pattern, t)), None)
    if re.search(r"off[- ]campus|downtown|restaurant|hotel|bowling", t) or (
        place and place[1] is None
    ):
        # SGA treats BSU and Wesley as off-campus.
        draft.location = "off_campus"
        draft.venue = None
    elif draft.venue or re.search(r"\bon[- ]campus\b", t):
        draft.location = "on_campus"
    if re.search(r"\b(large|larger|big|huge)\b", t):
        draft.scale = "large"
    elif re.search(r"\b(small|smaller|little)\b", t):
        draft.scale = "small"
    if re.search(r"\b(public|community|families|kids|children|alumni|non-students)\b", t):
        draft.outside_guests = True
    if re.search(
        r"\b(members[- ]only|only (for )?(our )?members|for our members|general (body )?meeting|"
        r"gbm|(officer|board|chapter|member|members'?|weekly|monthly|exec) meetings?)\b",
        t,
    ) or (
        re.search(r"\bmeetings?\b", t)
        and not re.search(r"\b(interest|info(rmation(al)?)?|open|town hall) meetings?\b", t)
    ):
        draft.members_only = True
    if re.search(
        r"\bfree (admission|entry|event|to attend)\b|\bno (tickets?|admission|cover)\b", t
    ):
        draft.money_collected = False
    elif re.search(
        r"\b(tickets?|admission|entry fee|cover charge|selling|sell|for sale|fundraiser|"
        r"charg(?:e|ing) (?:\$|admission|students|people|guests|a fee|an entry))\b",
        t,
    ):
        draft.money_collected = True
    draft.alcohol = _said(r"\b(alcohol|beer|wine|liquor|cocktails?|open bar)\b", t)
    if re.search(r"\b(alcohol[- ]free|dry event)\b", t):
        draft.alcohol = False
    sga = _said(r"\bsga\b|student government|\bsofs?\b|student organi[sz]ation(al)? funding", t)
    if sga:
        draft.funding_source = "sga"
    elif _said(r"\b(university (funds?|money)|department(al)? (funds?|budget)|allocation)\b", t):
        draft.funding_source = "university"
    elif re.search(
        r"our own|\bdues\b|fundraising (money|funds)|from (our )?fundraising|our account|"
        r"org account|bank account|own (funds|money)",
        t,
    ):
        draft.funding_source = "org_account"
    draft.activities, draft.removed_activities = _activities(t)
    draft.event_name = _name(text)
    if re.search(r"\b(eagle dining|aramark)\b", t):
        # Campus dining in any capitalization ("Food from Eagle dining").
        draft.vendor_name = "Eagle Dining"
        draft.food_source = "eagle_dining"
    else:
        # "Food from Pine & Plate", "catered by Raising Cane's": the food has a named source.
        named = r"([A-Z][\w'.&-]*(?:\s+(?:&|and|[A-Z][\w'.&-]*)){0,4})"
        food = re.search(
            r"\b(?:[Ff]ood|[Cc]atering|[Cc]atered|[Mm]eals?|[Ll]unch|[Dd]inner|[Bb]reakfast|"
            r"[Pp]izza|[Ss]nacks?|BBQ|[Tt]acos?)\b(?:\s+\w+){0,2}?\s+(?:from|by)\s+" + named,
            text,
        )
        m = food or re.search(r"\b(?:from|by|with|catered by)\s+" + named, text)
        if m and m[1].split()[0].lower() not in MONTHS:
            draft.vendor_name = m[1].strip()
            if food:
                draft.food_source = "caterer"
    if re.search(r"\bdonat(e|ed|es|ing|ion|ions)\b", t) and "food" in draft.activities:
        draft.food_source = "donated"
    elif re.search(
        r"\b(home-?made|potluck|we('ll| will| are going to) (cook|bake|make|grill)|"
        r"(cook|bake|make|grill)(ing)? (it |them |the food )?ourselves|members (will )?"
        r"(cook|bake|make|grill))\b",
        t,
    ):
        draft.food_source = "homemade"
    return draft


QUESTIONS = {
    "event_date": "When is it?",
    "venue": "Where on campus?",
    "attendee_count": "About how many people?",
    "food_source": "Where's the food from: Eagle Dining, another caterer, donated, or made by "
    "members?",
    "funding_source": "Who's paying: SGA funding, other university funds, or your own account?",
}


def missing(facts: dict) -> list[dict]:
    gaps = ["event_date"] if facts.get("event_date") is None else []
    if facts.get("location") != "off_campus" and not facts.get("venue"):
        gaps.append("venue")
    if facts.get("attendee_count") is None and facts.get("scale") is None:
        gaps.append("attendee_count")
    food = "food" in (facts.get("activities") or []) or facts.get("food_amount")
    if food and not facts.get("food_source") and not (facts.get("vendor") or {}).get("name"):
        gaps.append("food_source")
    if facts.get("funding_source") in (None, "unknown"):
        gaps.append("funding_source")
    return [{"field": k, "question": QUESTIONS[k]} for k in gaps]


def merge(facts: dict, draft: PlanDraft) -> dict:
    """What the student just said wins; anything they didn't mention is kept."""
    merged = dict(facts)
    values = draft.model_dump(
        mode="json", exclude={"event_name", "vendor_name", "activities", "removed_activities"}
    )
    merged.update({k: v for k, v in values.items() if v is not None})
    if draft.location == "off_campus":
        # Moving off campus leaves no campus venue behind (BSU and Wesley keep their name).
        merged["venue"], merged["venue_name"] = None, draft.venue_name
    elif draft.venue and not draft.venue_name:
        # A new kind of place without a name replaces the old named spot.
        merged["venue_name"] = None
    # Follow-ups add to the plan; "no …" takes an activity out. Nothing else is dropped.
    removed = set(draft.removed_activities)
    kept = [a for a in facts.get("activities", []) if a not in removed]
    merged["activities"] = list(
        dict.fromkeys([*kept, *(a for a in draft.activities if a not in removed)])
    )
    if draft.vendor_name and not (facts.get("vendor") or {}).get("name"):
        merged["vendor"] = {**(facts.get("vendor") or {}), "name": draft.vendor_name}
    return merged
