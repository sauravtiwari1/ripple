import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from app.db import get_db
from app.models import Document, EventInstance, Membership, Session

COOKIE = "ripple_session"
# Policy is campus-wide: only this office's reviewers may change rule versions.
POLICY_OFFICE, POLICY_ROLE = "usm-policy", "policy_admin"


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(db, user_id):
    token = secrets.token_urlsafe(32)
    db.add(
        Session(
            token_hash=digest(token),
            user_id=user_id,
            expires=datetime.now(timezone.utc) + timedelta(hours=8),
        )
    )
    db.commit()
    return token


def identity(request: Request, db=Depends(get_db)):
    if os.getenv("RIPPLE_ENV", "development") != "development":
        raise HTTPException(
            401,
            "Production identity integration is not configured. Development sessions are not accepted.",
        )
    token = request.cookies.get(COOKIE, "")
    session = db.get(Session, digest(token))
    if not session or session.expires.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        raise HTTPException(401, "Sign in with a seeded demo identity.")
    memberships = list(
        db.scalars(
            select(Membership).where(
                Membership.user_id == session.user_id, Membership.active.is_(True)
            )
        )
    )
    if not memberships:
        raise HTTPException(403, "Membership has been revoked.")
    return {"id": session.user_id, "memberships": memberships}


def member(user, org_id):
    m = next((m for m in user["memberships"] if m.org_id == org_id), None)
    if not m:
        raise HTTPException(403, "This resource belongs to another organization.")
    return m


def event_access(db, user, event_id, write=False):
    event = db.get(EventInstance, event_id)
    if not event:
        raise HTTPException(404, "Event not found.")
    m = member(user, event.org_id)
    if write and m.role == "incoming_treasurer" and event.year < 2027:
        raise HTTPException(
            403,
            "Incoming officers can read the historical playbook and edit their new replay; the prior event is read-only.",
        )
    return event, m


def document_access(db, user, doc_id):
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(404, "Document not found.")
    m = member(user, doc.org_id)
    new_year_officer = (
        m.role == "incoming_treasurer" and db.get(EventInstance, doc.event_id).year >= 2027
    )
    if doc.zone == 3 and m.role not in ("treasurer", "advisor") and not new_year_officer:
        raise HTTPException(
            403,
            "Restricted: last year's receipts are locked for your role.",
        )
    return doc


def policy_reviewer(user):
    """Campus policy reviewers only; an org role (advisor, treasurer) never reviews policy."""
    if not any(m.org_id == POLICY_OFFICE and m.role == POLICY_ROLE for m in user["memberships"]):
        raise HTTPException(403, "Only the campus policy reviewer can review policy rules.")
    return user
