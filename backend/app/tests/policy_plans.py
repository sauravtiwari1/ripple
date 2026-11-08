"""Seeded event-plan generator for policy-engine equivalence checks.

Produces thousands of varied, valid plans (plus office-answer sets and "today" values) so the
legacy engine and any refactor can be compared field by field. Deterministic: the same seed and
count always yield the same plans. Not a test module itself (no `test_` prefix).
"""

import random
from datetime import date, timedelta

from app.schemas import QuoteFacts

TODAYS = (date(2026, 11, 3), date(2026, 11, 9))
ACTIVITIES = (
    "food",
    "giveaway_apparel",
    "gift_cards",
    "inflatable",
    "tent_or_stage",
    "performer",
    "printing",
    "movie",
    "raffle",
    "bake_sale",
)
TRI = (None, True, False)


def answer(**kwargs) -> dict:
    """An office answer shaped like main.visible_guidance() rows that the engine reads."""
    return {
        "id": 9,
        "topic": "inflatable",
        "level": 2,
        "office": "Event Services",
        "verified_by": "rha-advisor",
        "lead_days": 14,
        "scope": {"venue": "outdoor_space"},
        "valid_until": "2027-07-01",
        **kwargs,
    }


GUIDANCE_SETS = (
    [],
    [answer()],
    [answer(scope={"venue": "residence_hall"})],
    [answer(valid_until="2026-11-01")],
    [answer(verified_by=None)],
    [answer(level=4)],
    [answer(id=11, topic="police", office="University Police", lead_days=10, scope={})],
    [answer(id=12, topic="structures", office="Physical Plant", lead_days=None, scope={})],
    [
        answer(),
        answer(id=13, topic="food", office="Leadership & Student Involvement", scope={}),
        answer(id=14, topic="contract", office="Advisor", level=3, scope={}),
    ],
)


def _date_choices(today: date) -> list[date | None]:
    return [
        None,
        today + timedelta(days=3),
        today + timedelta(days=12),
        today + timedelta(days=14),
        today + timedelta(days=20),
        today + timedelta(days=28),
        today + timedelta(days=35),
        date(2026, 11, 28),  # a Saturday, around Thanksgiving
        date(2027, 7, 2),  # after a July 1 re-check date
        today - timedelta(days=2),  # already past
    ]


def _plan(rng: random.Random, today: date) -> dict:
    return {
        "funding_source": rng.choice(("university", "sga", "org_account", "unknown")),
        "location": rng.choice(("on_campus", "off_campus", None)),
        "venue": rng.choice(
            (
                None,
                "union_complex",
                "outdoor_space",
                "residence_hall",
                "academic_building",
                "campus_building",
            )
        ),
        "venue_name": rng.choice((None, "Thad Cochran Center", "RC Cook Union", "Payne Center")),
        "activities": [a for a in ACTIVITIES if rng.random() < 0.35],
        "attendee_count": rng.choice((None, 20, 100, 101, 500)),
        "scale": rng.choice((None, "small", "large")),
        "outside_guests": rng.choice(TRI),
        "members_only": rng.choice(TRI),
        "money_collected": rng.choice(TRI),
        "alcohol": rng.choice(TRI),
        "contract_terms": rng.choice(TRI),
        "food_source": rng.choice((None, "eagle_dining", "caterer", "donated", "homemade")),
        "vendor": {
            "name": rng.choice(
                (
                    None,
                    "Pine & Plate Demo Catering",
                    "Eagle Dining",
                    "Aramark Catering",
                    "Southern Sound DJs",
                )
            )
        },
        "food_amount": rng.choice((None, "0", "150.00", "200.00", "200.01", "260.00")),
        "gratuity_percent": rng.choice((None, "18", "20", "22", "22.5")),
        "sales_tax": rng.choice((None, "0", "18.20")),
        "apparel_amount": rng.choice((None, "0", "340.00")),
        "gift_card_amount": rng.choice((None, "0", "50.00")),
        "event_date": rng.choice(_date_choices(today)),
    }


def generate(count: int = 6000, seed: int = 20261109):
    """Yield (QuoteFacts, today, guidance) triples. Deterministic for a given seed and count."""
    rng = random.Random(seed)
    for _ in range(count):
        today = rng.choice(TODAYS)
        yield (
            QuoteFacts.model_validate(_plan(rng, today)),
            today,
            [dict(g) for g in rng.choice(GUIDANCE_SETS)],
        )
