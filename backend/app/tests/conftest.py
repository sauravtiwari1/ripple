import os
import tempfile

os.environ["RIPPLE_DATA_DIR"] = tempfile.mkdtemp(prefix="ripple-test-")
os.environ["RIPPLE_ENV"] = "development"
# Tests never download the campus calendar; calendar tests write their own small copy.
os.environ["RIPPLE_CALENDAR_REFRESH"] = "off"
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Document, EventFacts, EventInstance
from app.schemas import QuoteFacts
from app.seed import EVENT_NAME, HERO_DATE, HERO_PLAN, SAMPLES, initialize
from app.services.extraction.parser import extract_pdf


def describe_hero_event():
    """The demo starts as a blank new event. Most tests start after the officer has
    described it and added the caterer's quote, so do both directly (the assistant and
    reset tests go through the steps themselves)."""
    with SessionLocal() as db:
        event = db.scalar(select(EventInstance).where(EventInstance.template_id.is_not(None)))
        event.name = EVENT_NAME
        doc = Document(
            event_id=event.id,
            org_id=event.org_id,
            filename="rha_quote.pdf",
            path=str(SAMPLES / "rha_quote.pdf"),
            category="quote",
            zone=2,
        )
        db.add(doc)
        db.flush()
        parsed = extract_pdf((SAMPLES / "rha_quote.pdf").read_bytes(), doc.id)
        facts = db.get(EventFacts, event.id)
        facts.data = QuoteFacts.model_validate(
            {
                **parsed.facts.model_dump(mode="json"),
                **HERO_PLAN,
                "event_date": HERO_DATE.isoformat(),
                "attendee_count": 120,
                "location": "on_campus",
            }
        ).model_dump(mode="json")
        facts.provenance = [p.model_dump() for p in parsed.provenance]
        db.commit()


@pytest.fixture(scope="session", autouse=True)
def seeded_database():
    """Evaluation reads rule versions from the database, so seed it once before any test runs."""
    Base.metadata.drop_all(engine)
    initialize()


@pytest.fixture
def client():
    Base.metadata.drop_all(engine)
    initialize()
    describe_hero_event()
    with TestClient(app) as c:
        c.post("/api/demo/session", json={"user_id": "rha-treasurer"})
        yield c


def login(client, user):
    assert client.post("/api/demo/session", json={"user_id": user}).status_code == 200
