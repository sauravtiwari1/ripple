from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.db import DATA, SessionLocal
from app.models import Document
from app.services.security.documents import safe_filename
from app.services.security.retention import purge_expired


def test_generated_file_retention(client):
    with SessionLocal() as db:
        doc = db.scalar(select(Document).where(Document.category == "quote"))
        p = DATA / "expired-test.pdf"
        p.write_bytes(Path(doc.path).read_bytes())
        created = Document(
            event_id=doc.event_id,
            org_id=doc.org_id,
            filename="expired.pdf",
            path=str(p),
            category="evidence",
            zone=3,
            created_at=datetime.now(timezone.utc) - timedelta(days=400),
        )
        db.add(created)
        db.commit()
        id = created.id
    assert id in purge_expired()["expired_document_ids"]
    assert p.exists()
    assert id in purge_expired(dry_run=False)["expired_document_ids"]
    assert not p.exists()
    assert safe_filename("../../x.pdf") == "x.pdf"
    assert safe_filename("..\\..\\x.pdf") == "x.pdf"
