"""Explicit maintenance command; private uploads expire, fixture PDFs never get deleted."""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, select

from app.db import DATA, SessionLocal
from app.models import AuditEvent, Document, TaskEvidence


def purge_expired(dry_run=True):
    cutoff = datetime.now(timezone.utc) - timedelta(days=int(os.getenv("RETENTION_DAYS", "365")))
    affected = []
    with SessionLocal() as db:
        for doc in db.scalars(select(Document).where(Document.created_at < cutoff)):
            path = Path(doc.path).resolve()
            if path.parent != DATA.resolve():
                continue
            affected.append(doc.id)
            if not dry_run:
                db.execute(delete(TaskEvidence).where(TaskEvidence.document_id == doc.id))
                db.add(
                    AuditEvent(
                        org_id=doc.org_id,
                        event_id=doc.event_id,
                        user_id=None,
                        action="retention_expired",
                        detail={"document_id": doc.id},
                    )
                )
                path.unlink(missing_ok=True)
                db.delete(doc)
        if not dry_run:
            db.commit()
    return {"dry_run": dry_run, "expired_document_ids": affected}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="RIPPLE private-upload retention maintenance")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Delete expired uploaded evidence and its links. Defaults to dry run.",
    )
    print(purge_expired(dry_run=not parser.parse_args().apply))
