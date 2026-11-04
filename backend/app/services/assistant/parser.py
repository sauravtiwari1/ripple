"""Understand a student's description of their event.

`PlanDraft` is the only thing the assistant may produce: plan facts. It has no
fields for approvals, evidence, or policy, so neither the local parser nor an LLM
can grant anything. The local parser is deterministic and needs no network.
"""

import re
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas import Activity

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


class PlanDraft(BaseModel):
    """What the student told us. Every field is optional; unknown stays null."""

    model_config = ConfigDict(extra="ignore")
    event_name: str | None = Field(None, max_length=120, description="Short event name")
    event_date: date | None = Field(None, description="ISO date of the event")
    location: Literal["on_campus", "off_campus"] | None = None
    venue: Literal["union_complex", "outdoor_space", "residence_hall", "campus_building"] | None = (
        Field(None, description="Only if the student said where on campus")
    )
    scale: Literal["small", "large"] | None = Field(
        None, description="Only if the student called it small/smaller or large/larger"
    )
    attendee_count: int | None = Field(None, ge=1, le=100000)
    outside_guests: bool | None = Field(
        None, description="True if open to the public, families, kids, or non-students"
    )
    funding_source: Literal["university", "org_account"] | None = Field(
        None, description="university = SGA or department funds; org_account = dues/fundraising"
    )
    activities: list[Activity] = Field(default_factory=list)
    vendor_name: str | None = Field(None, max_length=160)


# Whole-word patterns, so "committee" isn't a tee and "content" isn't a tent.
KEYWORDS: dict[str, str] = {
    "food": r"\b(food|pizza|cater(ing|er|ed)?|snacks?|breakfast|lunch|dinner|bbq|cookies?|"
    r"drinks|tacos?|meals?)\b",
    "giveaway_apparel": r"\b(t-?shirts?|shirts?|tees|hoodies?|merch|apparel)\b",
    "gift_cards": r"\bgift[- ]?cards?\b",
    "inflatable": r"\b(bounce house|bouncy|inflatables?|moonwalk|obstacle course)\b",
    "tent_or_stage": r"\b(tents?|stage|canopy|canopies)\b",
    "performer": r"\b(dj|band|speakers?|performers?|comedian|magician|photographer)\b",
    "printing": r"\b(flyers?|posters?|banners?|printed|printing)\b",
}
VENUES = [
    ("union_complex", r"\b(student union|union|thad cochran|the hub|trent lott)\b"),
    ("residence_hall", r"\b(residence hall|res hall|dorms?|rha center)\b"),
    ("outdoor_space", r"\b(lawn|outdoors?|outside|field|park|plaza|quad)\b"),
    ("campus_building", r"\b(classroom|auditorium|library|lecture hall)\b"),
]


def _date(text: str, today: date) -> date | None:
    t = text.lower()
    m = re.search(r"\bin (\d{1,3}) (day|week)s?\b", t)
    if m:
        n = int(m[1]) * (7 if m[2] == "week" else 1)
        return today + timedelta(days=n)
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
    if not parts:
        return None
    month, day, year = parts
    year = int(year) + (2000 if year and len(year) == 2 else 0) if year else today.year
    try:
        found = date(year, month, day)
    except ValueError:
        return None
    if not parts[2] and found < today:
        found = found.replace(year=found.year + 1)
    return found


def local_parse(text: str, today: date) -> PlanDraft:
    t = " " + text.lower() + " "
    draft = PlanDraft(event_date=_date(text, today))
    m = re.search(
        r"(\d{2,5})\s*(?:\+\s*)?(?:people|students|attendees|guests|residents|members|folks)", t
    )
    if m:
        draft.attendee_count = int(m[1])
    draft.venue = next((v for v, pattern in VENUES if re.search(pattern, t)), None)
    if re.search(r"off[- ]campus|downtown|restaurant|hotel|bowling", t):
        draft.location = "off_campus"
        draft.venue = None
    elif draft.venue:
        draft.location = "on_campus"
    if re.search(r"\b(large|larger|big|huge)\b", t):
        draft.scale = "large"
    elif re.search(r"\b(small|smaller|little)\b", t):
        draft.scale = "small"
    if re.search(r"\b(public|community|families|kids|children|alumni|non-students)\b", t):
        draft.outside_guests = True
    if re.search(r"\bsga\b|student government|university fund|department|allocation", t):
        draft.funding_source = "university"
    elif re.search(r"our own|\bdues\b|fundrais|our account|org account|bank account", t):
        draft.funding_source = "org_account"
    draft.activities = [a for a, pattern in KEYWORDS.items() if re.search(pattern, t)]
    m = re.search(
        r"\b(?:from|by|with|catered by)\s+([A-Z][\w'.]*(?:\s+(?:&|and|[A-Z][\w'.]*)){0,4})", text
    )
    if m and m[1].split()[0].lower() not in MONTHS:
        draft.vendor_name = m[1].strip()
    return draft


QUESTIONS = {
    "event_date": "When is it?",
    "scale": "Is it a smaller or larger event?",
    "venue": "Where on campus?",
    "funding_source": "Who's paying: university funds or your own account?",
    "attendee_count": "About how many people?",
}


def missing(facts: dict) -> list[dict]:
    gaps = [k for k in ("event_date", "scale", "attendee_count") if facts.get(k) is None]
    if facts.get("location") != "off_campus" and not facts.get("venue"):
        gaps.insert(1, "venue")
    if facts.get("funding_source") in (None, "unknown"):
        gaps.append("funding_source")
    return [{"field": k, "question": QUESTIONS[k]} for k in gaps]


def merge(facts: dict, draft: PlanDraft) -> dict:
    """What the student just said wins; anything they didn't mention is kept."""
    merged = dict(facts)
    values = draft.model_dump(mode="json", exclude={"event_name", "vendor_name", "activities"})
    merged.update({k: v for k, v in values.items() if v is not None})
    if draft.activities:
        merged["activities"] = list(dict.fromkeys(draft.activities))
    if draft.vendor_name and not (facts.get("vendor") or {}).get("name"):
        merged["vendor"] = {**(facts.get("vendor") or {}), "name": draft.vendor_name}
    return merged
