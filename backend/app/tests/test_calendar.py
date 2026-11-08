import json
from datetime import date, datetime, timedelta

import httpx
import pytest

from app.schemas import QuoteFacts
from app.services import calendar as cal
from app.services.assistant.parser import local_parse
from app.tests.test_api import E, confirm, view

FEED = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
    "BEGIN:VEVENT\r\n"
    'ORGANIZER;CN="Student Government Association":mailto:noreply@usm.campusgroups.com\r\n'
    "CATEGORIES;X-CG-CATEGORY=event_type:Ceremonies, Traditions & Recognition\r\n"
    "CATEGORIES;X-CG-CATEGORY=event_tags:Tradition,Free Food\r\n"
    "DTSTART:20261203T000000Z\r\nDTEND:20261203T020000Z\r\n"
    # A long line folded onto the next one, as iCalendar allows.
    "SUMMARY;ENCODING=QUOTED-PRINTABLE:Lighting the Way for the Holi\r\n days\r\n"
    "LOCATION: Sign in to download the location\r\n"
    "URL:https://usm.campusgroups.com/rsvp?id=1\r\n"
    "DESCRIPTION:Long text RIPPLE never keeps\\, even with commas.\r\n"
    "END:VEVENT\r\n"
    "BEGIN:VEVENT\r\n"
    'ORGANIZER;CN="Chess Club":mailto:noreply@usm.campusgroups.com\r\n'
    "CATEGORIES;X-CG-CATEGORY=event_type:Sports, Recreation & Competition\r\n"
    "DTSTART:20261203T000000Z\r\nDTEND:20261203T030000Z\r\n"
    "SUMMARY:Winter Chess Open\r\nURL:https://example.com/elsewhere\r\n"
    "END:VEVENT\r\nEND:VCALENDAR\r\n"
)


def event(title, host, kind, start, hours=2, **extra):
    begin = datetime.fromisoformat(start).replace(tzinfo=cal.CENTRAL)
    return {
        "title": title,
        "host": host,
        "type": kind,
        "tags": [],
        "start": begin.isoformat(),
        "end": (begin + timedelta(hours=hours)).isoformat(),
        **extra,
    }


EVENTS = [
    event(
        "Lighting the Way for the Holidays",
        "Division of Student Affairs",
        cal.SOCIAL,
        "2026-12-02T18:00",
    ),
    event(
        "Lighting the Way for the Holidays",
        "Student Government Association",
        cal.TRADITIONS,
        "2026-12-02T18:00",
    ),
    event("Queens Cozy Christmas", "Queens Uplifted", cal.SOCIAL, "2026-12-02T17:30"),
    event("Bible Study", "Cru", cal.SOCIAL, "2026-12-02T18:00", recurring=True),
    event("General Body Meeting", "SAPA", cal.MEETINGS, "2026-12-02T18:00"),
    event("RHA Movie Night", "Residence Hall Association", cal.SOCIAL, "2026-12-02T18:00"),
    event("Pickup Basketball", "Campus Recreation", cal.SPORTS, "2026-12-02T18:30"),
    event("Morning Social", "Some Club", cal.SOCIAL, "2026-12-02T08:00"),
    event("Diwali Night", "Indian Student Association", cal.CULTURE, "2026-12-04T19:00"),
    event("Winter Social", "Some Club", cal.SOCIAL, "2026-12-10T18:00"),
]


@pytest.fixture
def campus_copy():
    cal.CACHE.write_text(
        json.dumps(
            {
                "source": "test",
                "fetched_at": "2026-11-06T11:00:00+00:00",
                "count": len(EVENTS),
                "events": EVENTS,
            }
        )
    )
    cal._loaded.clear()
    yield
    cal.CACHE.unlink(missing_ok=True)
    cal._loaded.clear()


def test_the_feed_is_trimmed_to_what_the_heads_up_needs():
    lighting, chess = cal.parse_ics(FEED)
    assert lighting["title"] == "Lighting the Way for the Holidays"
    assert lighting["host"] == "Student Government Association"
    assert lighting["type"] == "Ceremonies, Traditions & Recognition"
    assert lighting["tags"] == ["Tradition", "Free Food"]
    # 00:00 UTC on Dec 3 is 6 pm on Dec 2 in Hattiesburg.
    assert lighting["start"] == "2026-12-02T18:00:00-06:00"
    assert lighting["url"] == "https://usm.campusgroups.com/rsvp?id=1"
    assert "description" not in json.dumps(lighting).lower()
    # Only links back to Eagle Hub are kept.
    assert "url" not in chess


def test_similar_events_only_count_one_off_events_like_this_one():
    found = cal.similar_events(
        date(2026, 12, 2), "18:00", "Fall Fest Carnival", "Residence Hall Association", EVENTS
    )
    # Campus-wide first, co-hosts on one line. Not: a weekly study, a meeting, our own event,
    # a basketball game, or a morning event.
    assert [c["title"] for c in found] == [
        "Lighting the Way for the Holidays",
        "Queens Cozy Christmas",
    ]
    assert found[0]["host"] == "Division of Student Affairs and Student Government Association"
    assert found[0]["campus_wide"] and found[0]["time"] == "6 PM"
    # A chess tournament doesn't compete with a carnival; basketball is the closest kind.
    chess = cal.similar_events(date(2026, 12, 2), "18:00", "Chess Tournament", "", EVENTS)
    assert [c["title"] for c in chess] == ["Pickup Basketball"]
    # Without a time, anything like it that day counts.
    assert "Morning Social" in [
        c["title"]
        for c in cal.similar_events(
            date(2026, 12, 2), None, "Fall Fest Carnival", "Residence Hall Association", EVENTS
        )
    ]
    assert cal.plan_kinds("Indian Cultural Night") == {cal.CULTURE, cal.SOCIAL}


def test_heads_up_suggests_the_nearest_date_that_avoids_the_clash(campus_copy):
    plan = QuoteFacts(event_date=date(2026, 12, 2), start_time="18:00")
    tip = cal.heads_up(
        plan, "Fall Fest Carnival", "Residence Hall Association", date(2026, 11, 3), lambda d: True
    )
    assert tip["when"] == "the same evening"
    assert tip["clashes"][0]["title"] == "Lighting the Way for the Holidays"
    assert tip["suggested_date"] == "2026-12-03"
    # A date that misses a deadline is never suggested.
    tip = cal.heads_up(
        plan, "Fall Fest Carnival", "", date(2026, 11, 3), lambda d: d != date(2026, 12, 3)
    )
    assert tip["suggested_date"] == "2026-12-01"
    # Members-only meetings don't compete for a general audience.
    members = plan.model_copy(update={"members_only": True})
    assert (
        cal.heads_up(members, "Fall Fest Carnival", "", date(2026, 11, 3), lambda d: True) is None
    )


def test_no_copy_of_the_calendar_means_no_heads_up():
    cal._loaded.clear()
    plan = QuoteFacts(event_date=date(2026, 12, 2), start_time="18:00")
    assert cal.heads_up(plan, "Fall Fest Carnival", "", date(2026, 11, 3), lambda d: True) is None


def test_the_event_view_carries_the_heads_up(client, campus_copy):
    # The demo: Dec 2 is too soon (23 days from Nov 9) and the evening of a campus tradition.
    e = confirm(client, event_date="2026-12-02", start_time="18:00")
    assert e["analysis"]["feasibility"]["status"] == "NOT_FEASIBLE_AS_PLANNED"
    assert e["analysis"]["feasibility"]["earliest_feasible_date"] == "2026-12-07"
    tip = view(client)["calendar"]
    assert tip["clashes"][0]["title"] == "Lighting the Way for the Holidays"
    # One date to move to: the first that meets the deadline and has no similar events.
    assert tip["suggested_date"] == "2026-12-07"
    # A date that only misses the deadline still gets the same single suggestion.
    confirm(client, event_date="2026-11-21")
    assert view(client)["calendar"] == {**view(client)["calendar"], "clashes": []}
    assert view(client)["calendar"]["suggested_date"] == "2026-12-07"
    # A workable date with a clash: the heads-up offers the nearest clear date, and the
    # verdict doesn't change.
    e = confirm(client, event_date="2026-12-10", start_time="18:00")
    assert e["analysis"]["feasibility"]["status"] == "OPEN_QUESTIONS"
    tip = view(client)["calendar"]
    assert tip["clashes"][0]["title"] == "Winter Social"
    assert tip["suggested_date"] == "2026-12-11"
    confirm(client, event_date="2026-12-07")
    assert view(client)["calendar"]["clashes"] == []
    assert client.get(E).status_code == 200


def test_refresh_keeps_upcoming_events_and_rejects_anything_else(monkeypatch):
    soon = (datetime.now(cal.CENTRAL) + timedelta(days=3)).strftime("%Y%m%dT180000Z")
    feed = (
        FEED.replace("20261203T000000Z", soon)
        .replace("20261203T020000Z", soon)
        .replace("20261203T030000Z", soon)
    )
    old = "BEGIN:VEVENT\r\nSUMMARY:Last year\r\nDTSTART:20200101T180000Z\r\nEND:VEVENT\r\n"
    body = {"text": feed.replace("END:VCALENDAR", old + "END:VCALENDAR")}
    real = httpx.Client

    def fake_client(**kwargs):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, text=body["text"]))
        return real(transport=transport, **kwargs)

    monkeypatch.setattr(cal.httpx, "Client", fake_client)
    try:
        data = cal.refresh("https://usm.campusgroups.com/ical/usm/ical_usm.ics")
        assert data["count"] == 2
        assert cal.load()["events"][0]["title"] == "Lighting the Way for the Holidays"
        body["text"] = "<html>Sign in</html>"
        with pytest.raises(ValueError):
            cal.refresh()
        # The good copy stays in use.
        assert cal.load()["count"] == 2
    finally:
        cal.CACHE.unlink(missing_ok=True)
        cal._loaded.clear()


def test_the_start_time_is_read_from_the_description():
    assert (
        local_parse("Diwali night Dec 1 at 7 pm in the Union", date(2026, 11, 3)).start_time
        == "19:00"
    )
    assert (
        local_parse("Mixer at 6:30pm, about 80 students", date(2026, 11, 3)).start_time == "18:30"
    )
    assert local_parse("Lunch and learn at noon", date(2026, 11, 3)).start_time == "12:00"
    # A head count or a bare "at 7" isn't a time.
    assert local_parse("About 120 students at 7", date(2026, 11, 3)).start_time is None
