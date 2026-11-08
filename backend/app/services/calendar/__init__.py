"""A heads-up when a similar campus event is on at the same time.

Events come from Eagle Hub's public calendar feed: the one Eagle Hub offers for "add to my
calendar". It needs no sign-in or key. RIPPLE reads it at most once a day, at a set time, and
keeps a trimmed copy: title, host, event type, tags, times and link. It never stores
descriptions. The feed hides most locations unless you sign in, so similarity comes from type
and time, not distance.

A clash is only a heads-up. It never changes a verdict, a date, a task or the money.
"""

import asyncio
import json
import logging
import os
import quopri
import re
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from app.db import DATA
from app.services import evaluation_guard

log = logging.getLogger("ripple.calendar")
CENTRAL = ZoneInfo("America/Chicago")
FEED_URL = os.getenv("RIPPLE_CALENDAR_URL", "https://usm.campusgroups.com/ical/usm/ical_usm.ics")
# Local time of the daily refresh, "HH:MM"; "off" turns automatic refreshing off.
REFRESH_AT = os.getenv("RIPPLE_CALENDAR_REFRESH", "05:00")
CACHE = DATA / "calendar.json"
MAX_FEED_BYTES = 25 * 1024 * 1024

SOCIAL = "Social & Entertainment"
CULTURE = "Faith, Culture & Identity"
SPORTS = "Sports, Recreation & Competition"
WORKSHOPS = "Workshops, Training & Skill-Building"
TALKS = "Speakers, Lectures & Discussions"
FAIRS = "Fairs, Expos & Tabling"
SERVICE = "Service & Philanthropy"
ARTS = "Arts, Performances & Exhibits"
TRADITIONS = "Ceremonies, Traditions & Recognition"
MEETINGS = "Meetings, Practices, & Info Sessions"

# What kind of event the plan is, from words in its name.
KIND_WORDS = [
    (
        r"\b(cultur\w*|heritage|international|diwali|holi|lunar|africa\w*|india\w*|asian|"
        r"latin\w*|hispanic|caribbean|pride|faith|worship|gospel)\b",
        CULTURE,
    ),
    (
        r"\b(tournament|watch party|sports?|5k|basketball|football|soccer|volleyball|"
        r"esports|kickball|pickleball)\b",
        SPORTS,
    ),
    (r"\b(workshop|training|resume|career|skills?)\b", WORKSHOPS),
    (r"\b(speaker|lecture|panel|talk|discussion|forum|town hall)\b", TALKS),
    (r"\b(fair|expo|tabling|market)\b", FAIRS),
    (r"\b(service|volunteer\w*|drive|philanthrop\w*|charity|fundraiser)\b", SERVICE),
    (r"\b(concert|show|arts?|perform\w*|talent|exhibit\w*|gallery|theat\w*|recital)\b", ARTS),
]
# Hosts whose social events and traditions draw the whole campus.
CAMPUS_HOSTS = re.compile(
    r"student government|activities council|division of student affairs|dean of students|"
    r"student life|homecoming",
    re.I,
)


def _unescape(value: str, quoted_printable: bool) -> str:
    if quoted_printable:
        value = quopri.decodestring(value.encode()).decode("utf-8", "replace")
    value = re.sub(r"\\([,;\\])", r"\1", value).replace("\\n", " ").replace("\\N", " ")
    return " ".join(value.split())


def _when(value: str, params: str) -> datetime | None:
    try:
        if value.endswith("Z"):
            return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        if "T" in value:
            tz = re.search(r"TZID=([^;:]+)", params)
            zone = ZoneInfo(tz[1]) if tz else CENTRAL
            return datetime.strptime(value, "%Y%m%dT%H%M%S").replace(tzinfo=zone)
        return datetime.strptime(value, "%Y%m%d").replace(tzinfo=CENTRAL)
    except (ValueError, KeyError):
        return None


def parse_ics(text: str) -> list[dict]:
    """The events in an iCalendar feed, trimmed to what the heads-up needs."""
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold continuation lines
    events = []
    for block in text.split("BEGIN:VEVENT")[1:]:
        block = block.split("END:VEVENT")[0]
        e: dict = {"tags": []}
        for line in block.splitlines():
            head, sep, value = line.partition(":")
            if not sep:
                continue
            name, _, params = head.partition(";")
            qp = "QUOTED-PRINTABLE" in params.upper()
            if name == "SUMMARY":
                e["title"] = _unescape(value, qp)[:120]
            elif name == "ORGANIZER":
                cn = re.search(r'CN="?([^";:]*)', params)
                e["host"] = _unescape(cn[1], False)[:80] if cn else ""
            elif name == "CATEGORIES":
                kind = re.search(r"X-CG-CATEGORY=([a-z_]+)", params)
                if kind and kind[1] == "event_type":
                    e["type"] = _unescape(value, qp)[:60]
                elif kind and kind[1] == "event_tags":
                    e["tags"] = [t.strip() for t in _unescape(value, qp).split(",") if t.strip()][
                        :8
                    ]
            elif name in ("DTSTART", "DTEND"):
                e[name] = _when(value.strip(), params)
            elif name == "URL" and value.startswith("https://usm.campusgroups.com/"):
                e["url"] = value.strip()[:200]
            elif name == "UID":
                e["uid"] = value.strip()[:160]
        start = e.pop("DTSTART", None)
        end = e.pop("DTEND", None)
        if not start or not e.get("title"):
            continue
        e["start"] = start.astimezone(CENTRAL).isoformat()
        e["end"] = (end or start + timedelta(hours=2)).astimezone(CENTRAL).isoformat()
        e.setdefault("host", "")
        e.setdefault("type", "")
        events.append(e)
    return events


def refresh(url: str = FEED_URL) -> dict:
    """Download the feed and replace the local copy. Keeps the old copy if anything fails."""
    evaluation_guard.assert_outside_evaluation("A campus calendar download")
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        r = client.get(url, headers={"User-Agent": "RIPPLE student-org prototype (daily refresh)"})
    r.raise_for_status()
    if len(r.content) > MAX_FEED_BYTES or "BEGIN:VCALENDAR" not in r.text[:500]:
        raise ValueError("The calendar feed didn't look like an iCalendar file.")
    cutoff = (datetime.now(CENTRAL) - timedelta(days=1)).isoformat()
    events = [e for e in parse_ics(r.text) if e["end"] >= cutoff]
    data = {
        "source": url,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "count": len(events),
        "events": events,
    }
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    tmp.replace(CACHE)
    _loaded.clear()
    log.info("Campus calendar refreshed: %s events", len(events))
    return data


_loaded: dict = {}


def load() -> dict | None:
    """The local copy of the feed, re-read only when the file changes."""
    try:
        mtime = CACHE.stat().st_mtime
    except FileNotFoundError:
        return None
    if _loaded.get("mtime") != mtime:
        data = json.loads(CACHE.read_text())
        # Weekly practices, Bible studies and open hours don't split a one-off audience.
        repeats = Counter((e["title"].lower(), e["host"].lower()) for e in data["events"])
        for e in data["events"]:
            e["recurring"] = repeats[(e["title"].lower(), e["host"].lower())] >= 3
        _loaded.clear()
        _loaded.update(mtime=mtime, data=data)
    return _loaded["data"]


def plan_kinds(name: str) -> set[str]:
    words = (name or "").lower()
    kinds = {kind for pattern, kind in KIND_WORDS if re.search(pattern, words)}
    # A cultural night or a show is also a night out; anything else defaults to social.
    if not kinds or kinds & {CULTURE, ARTS}:
        kinds.add(SOCIAL)
    return kinds


def _clock(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0").replace(":00 ", " ")


def similar_events(
    day: date, start_time: str | None, name: str, own_host: str, events: list[dict]
) -> list[dict]:
    """One-off campus events like this one, at the same time (or the same day if no time)."""
    kinds = plan_kinds(name)
    if start_time:
        begin = datetime.combine(day, time.fromisoformat(start_time), CENTRAL)
        window = (begin - timedelta(hours=1), begin + timedelta(hours=3))
    found = []
    for e in events:
        start, end = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
        if start.date() != day and not (start_time and start < window[1] and end > window[0]):
            continue
        if e["type"] == MEETINGS or e.get("recurring") or end - start > timedelta(hours=10):
            continue
        if own_host and e["host"].lower() == own_host.lower():
            continue
        campus_wide = bool(CAMPUS_HOSTS.search(e["host"])) and e["type"] in (
            SOCIAL,
            TRADITIONS,
            ARTS,
        )
        if not (e["type"] in kinds or (campus_wide and SOCIAL in kinds)):
            continue
        if start_time and not (start < window[1] and end > window[0]):
            continue
        found.append(
            {
                "title": e["title"],
                "host": e["host"],
                "type": e["type"],
                "start": e["start"],
                "time": _clock(start),
                "url": e.get("url"),
                "campus_wide": campus_wide,
            }
        )
    # Campus-wide events first, then the closest in time.
    anchor = datetime.combine(day, time.fromisoformat(start_time or "18:00"), CENTRAL)
    found.sort(
        key=lambda c: (
            not c["campus_wide"],
            abs((datetime.fromisoformat(c["start"]) - anchor).total_seconds()),
        )
    )
    # The same event posted by two co-hosts appears once, naming both hosts.
    unique: dict[tuple[str, str], dict] = {}
    for c in found:
        key = (c["title"].lower(), c["start"])
        if key in unique:
            if c["host"] and c["host"] not in unique[key]["host"]:
                unique[key]["host"] += f" and {c['host']}"
        else:
            unique[key] = c
    return list(unique.values())[:3]


def heads_up(
    facts,
    name: str,
    own_host: str,
    today: date,
    date_works: Callable[[date], bool],
    earliest: date | None = None,
) -> dict | None:
    """Similar events at the same time, and one date to move to that meets every deadline
    and has no similar events. When the date has to move anyway (``earliest`` is the first
    date that meets the deadlines), that's the first such date from there, so the plan gets
    one suggestion, not two. None when there's no local copy of the calendar or no date."""
    data = load()
    if not data or not facts.event_date or facts.members_only:
        return None
    source = {"fetched_at": data["fetched_at"], "count": data["count"]}
    events = data["events"]
    clashes = similar_events(facts.event_date, facts.start_time, name, own_host, events)
    if earliest:
        candidates = [earliest + timedelta(days=i) for i in range(14)]
    elif clashes:
        near = facts.event_date
        candidates = [
            d
            for step in range(1, 8)
            for d in (near + timedelta(days=step), near - timedelta(days=step))
        ]
    else:
        return {"clashes": [], "suggested_date": None, "source": source}
    suggested = next(
        (
            d
            for d in candidates
            if d > today
            and date_works(d)
            and not similar_events(d, facts.start_time, name, own_host, events)
        ),
        None,
    )
    when = (
        "the same evening"
        if facts.start_time and facts.start_time >= "17:00"
        else ("at the same time" if facts.start_time else "the same day")
    )
    return {
        "clashes": clashes,
        "when": when,
        "suggested_date": suggested.isoformat() if suggested else None,
        "source": source,
    }


def _seconds_until(at: str) -> float:
    now = datetime.now(CENTRAL)
    target = datetime.combine(now.date(), time.fromisoformat(at), CENTRAL)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def auto_refresh() -> bool:
    return os.getenv("RIPPLE_OFFLINE", "0") != "1" and REFRESH_AT != "off"


async def keep_fresh():
    """Refresh on start if the copy is a day old or missing, then once a day at REFRESH_AT."""

    async def attempt():
        try:
            await asyncio.to_thread(refresh)
        except Exception as error:  # the old copy stays in use
            log.warning("Campus calendar refresh failed: %s", error)

    data = load()
    fetched = datetime.fromisoformat(data["fetched_at"]) if data else None
    if not fetched or datetime.now(timezone.utc) - fetched > timedelta(hours=23):
        await attempt()
    while True:
        await asyncio.sleep(_seconds_until(REFRESH_AT))
        await attempt()
