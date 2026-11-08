import asyncio
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from sqlalchemy import and_, delete, or_, select, update

from app.auth import (
    COOKIE,
    digest,
    document_access,
    event_access,
    identity,
    issue,
    member,
    policy_reviewer,
)
from app.db import DATA, get_db
from app.models import (
    AuditEvent,
    Document,
    EventFacts,
    EventInstance,
    EventTemplate,
    Guidance,
    Membership,
    Organization,
    PolicyChange,
    PolicyProposal,
    PolicyReviewTask,
    PolicyRule,
    PolicySource,
    PolicySourceSnapshot,
    Session,
    TaskEvidence,
    User,
    WorkflowTask,
)
from app.schemas import (
    PLAN_FIELDS,
    Assignment,
    AssistantRequest,
    DemoSession,
    EventCreate,
    EventRename,
    FactUpdate,
    GuidanceCreate,
    PolicyApproval,
    PolicyDecision,
    PolicyDraftCreate,
    PolicyPreviewRequest,
    PolicyProposalDraft,
    PolicyProposalRequest,
    PolicyPublish,
    PolicyRollback,
    PolicyRollbackPreview,
    PolicyTaskDecision,
    QuoteFacts,
    Transition,
)
from app.schemas.responses import (
    AnalysisResponse,
    EventResponse,
    EventSummaryResponse,
    MeResponse,
    TaskResponse,
)
from app.seed import DEMO_USERS, SAMPLES, SCENARIO_DATE, initialize, initialize_policy
from app.services import calendar as campus_calendar
from app.services.assistant import llm
from app.services.assistant.package import apply_wording, build_package
from app.services.assistant.parser import local_parse, merge
from app.services.documents.packet import compile_packet
from app.services.extraction.parser import extract_pdf
from app.services.policy import proposals, review, rule_store, watcher
from app.services.policy.engine import evaluate
from app.services.policy.rule_store import PolicyStoreError
from app.services.requirements.engine import LEVELS, RULES, applicable, evaluate_plan, joined
from app.services.security.documents import MAX_UPLOAD, inspect_pdf, safe_filename, validate_pdf
from app.services.workflow.engine import audit, invalidate, recalculate, sync_tasks

ENV = os.getenv("RIPPLE_ENV", "development")


@asynccontextmanager
async def lifespan(app):
    if ENV == "development":
        initialize()
    else:
        # Policy records (sources, rule versions) are needed to evaluate; demo data is not.
        initialize_policy()
    # Eagle Hub's public calendar: refreshed on start if a day old, then daily at a set time.
    refresher = (
        asyncio.create_task(campus_calendar.keep_fresh())
        if campus_calendar.auto_refresh()
        else None
    )
    yield
    if refresher:
        refresher.cancel()


app = FastAPI(
    title="RIPPLE Procurement Preflight",
    version="1.0.0",
    lifespan=lifespan,
    description="Scoped, unverified demo policy checks. No official authorization is granted.",
)
origins = os.getenv("FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def protect(request, call_next):
    if request.method in ("POST", "PATCH", "DELETE", "PUT"):
        origin = request.headers.get("origin")
        if origin and origin not in origins:
            return Response("Origin not permitted", status_code=403)
        limit = MAX_UPLOAD + 65536 if request.url.path.endswith("/documents") else 65536
        try:
            if int(request.headers.get("content-length", "0")) > limit:
                return JSONResponse(
                    {"detail": "Request exceeds the permitted size."}, status_code=413
                )
        except ValueError:
            return JSONResponse({"detail": "Invalid request size."}, status_code=400)
        chunks = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                return JSONResponse(
                    {"detail": "Request exceeds the permitted size."}, status_code=413
                )
            chunks.append(chunk)
        request._body = b"".join(chunks)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Pydantic's default error includes the submitted input, which may itself be a secret.
    errors = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()
    ]
    return JSONResponse({"detail": errors}, status_code=422)


def dev_only():
    if ENV != "development":
        raise HTTPException(404, "Demo endpoints are disabled outside development.")


def dump(obj):
    return {
        c.name: (
            getattr(obj, c.name).isoformat()
            if isinstance(getattr(obj, c.name), datetime)
            else getattr(obj, c.name)
        )
        for c in obj.__table__.columns
    }


def sources(db):
    return [dump(s) for s in db.scalars(select(PolicySource))]


def next_fiscal_year_start(day: date) -> str:
    """Office answers are re-checked each fiscal year (USM's starts July 1)."""
    return str(date(day.year if day < date(day.year, 7, 1) else day.year + 1, 7, 1))


def visible_guidance(db, org_id):
    """Own organization's knowledge, plus verified answers other organizations chose to share."""
    names = {u.id: u.name for u in db.scalars(select(User))}
    orgs = {o.id: o.name for o in db.scalars(select(Organization))}
    rows = db.scalars(
        select(Guidance)
        .where(
            or_(
                Guidance.org_id == org_id,
                and_(Guidance.visibility == "campus", Guidance.verified_by.is_not(None)),
            )
        )
        .order_by(Guidance.id)
    )
    return [
        {
            **dump(g),
            "level_label": LEVELS[g.level],
            "own_org": g.org_id == org_id,
            "org_name": orgs.get(g.org_id),
            "recorded_by_name": names.get(g.recorded_by),
            "verified_by_name": names.get(g.verified_by),
            # Another organization's evidence file never crosses the boundary.
            "evidence_document_id": g.evidence_document_id if g.org_id == org_id else None,
        }
        for g in rows
    ]


def analyze(db, event, changed=None):
    facts = QuoteFacts.model_validate(db.get(EventFacts, event.id).data)
    result = evaluate(facts, SCENARIO_DATE, visible_guidance(db, event.org_id), changed)
    result["event_date"] = str(facts.event_date) if facts.event_date else None
    result["telemetry"]["event_llm_calls"] = event.llm_calls
    sync_tasks(db, event, result)
    return result


def keep_reasons(db, event):
    """Why an event must stay. A mistaken, empty event has no reasons and can be deleted."""
    reasons = []
    if db.scalar(select(Document.id).where(Document.event_id == event.id).limit(1)):
        reasons.append("uploaded documents")
    if db.scalar(select(Guidance.id).where(Guidance.event_id == event.id).limit(1)):
        reasons.append("recorded answers")
    if db.scalar(
        select(WorkflowTask.id)
        .where(WorkflowTask.event_id == event.id, WorkflowTask.status == "COMPLETED")
        .where(WorkflowTask.key != "facts")
        .limit(1)
    ):
        reasons.append("recorded approvals")
    if db.scalar(select(EventInstance.id).where(EventInstance.previous_id == event.id).limit(1)):
        reasons.append("a next-year plan built from it")
    return reasons


def calendar_heads_up(db, event, plan, analysis):
    """Similar campus events at the same time, from Eagle Hub's public calendar. Only a
    heads-up: it doesn't touch the verdict. When the date has to move anyway, its suggested
    date is the first one that meets the deadlines and avoids similar events, so the answer
    offers one date to move to, not two."""
    earliest = (
        date.fromisoformat(analysis["feasibility"]["earliest_feasible_date"])
        if analysis["feasibility"]["status"] == "NOT_FEASIBLE_AS_PLANNED"
        and analysis["feasibility"].get("earliest_feasible_date")
        else None
    )
    guidance = visible_guidance(db, event.org_id)
    rules = rule_store.current_rules(db)  # once for every candidate date

    def date_works(day):
        check = evaluate_plan(
            plan.model_copy(update={"event_date": day}), SCENARIO_DATE, guidance, rules
        )
        return check["feasibility"]["status"] != "NOT_FEASIBLE_AS_PLANNED" and not any(
            r["late"] for r in check["requirements"]
        )

    org = db.get(Organization, event.org_id)
    return campus_calendar.heads_up(
        plan, event.name, org.name if org else "", SCENARIO_DATE, date_works, earliest
    )


def event_view(db, event, user):
    analysis = analyze(db, event)
    tasks = list(
        db.scalars(
            select(WorkflowTask).where(
                WorkflowTask.event_id == event.id, WorkflowTask.active.is_(True)
            )
        )
    )
    f = db.get(EventFacts, event.id)
    plan = QuoteFacts.model_validate(f.data)
    role = member(user, event.org_id).role
    restricted_allowed = role in ("treasurer", "advisor") or (
        role == "incoming_treasurer" and event.year >= 2027
    )
    documents = [
        {
            "id": d.id,
            "filename": d.filename
            if d.zone != 3 or restricted_allowed
            else "Restricted historical evidence",
            "zone": d.zone,
            "category": d.category,
            "suspicious": d.suspicious if d.zone != 3 or restricted_allowed else [],
            "restricted": d.zone == 3 and not restricted_allowed,
        }
        for d in db.scalars(select(Document).where(Document.event_id == event.id))
    ]
    template = db.get(EventTemplate, event.template_id) if event.template_id else None
    audits = list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.event_id == event.id)
            .order_by(AuditEvent.id.desc())
            .limit(20)
        )
    )
    completed = len([t for t in tasks if t.status == "COMPLETED"])
    done = {t.key for t in tasks if t.status == "COMPLETED"}
    analysis["feasibility"]["money"]["cleared"] = format(
        sum(
            (
                Decimal(r["amount"])
                for r in analysis["requirements"]
                if r["money_bucket"] == "needs_approval" and r["amount"] and r["id"] in done
            ),
            Decimal(0),
        ),
        ".2f",
    )
    return {
        **dump(event),
        "facts": f.data,
        "provenance": f.provenance,
        "analysis": analysis,
        "tasks": [dump(t) for t in tasks],
        "documents": documents,
        "sources": sources(db),
        "playbook": dump(template) if template else None,
        "audit": [dump(a) for a in audits],
        "guidance": [
            {**g, "applies": applicable(g, plan)}
            for g in sorted(
                visible_guidance(db, event.org_id), key=lambda g: (g["level"], -g["id"])
            )
        ],
        "package": build_package(analysis, f.data),
        "calendar": calendar_heads_up(db, event, plan, analysis),
        "can_delete": not keep_reasons(db, event),
        "packet_completeness": round(completed / max(1, len(tasks)) * 100),
        "scenario_date": str(SCENARIO_DATE),
    }


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "mode": ENV,
        "local_extraction": True,
        "hosted_extraction_enabled": os.getenv("RIPPLE_OFFLINE", "0") != "1",
    }


@app.post("/api/demo/session")
def demo_session(body: DemoSession, response: Response, request: Request, db=Depends(get_db)):
    dev_only()
    if body.user_id not in DEMO_USERS or not db.get(User, body.user_id):
        raise HTTPException(403, "Only explicitly seeded synthetic identities are permitted.")
    previous = request.cookies.get(COOKIE)
    if previous:
        db.execute(delete(Session).where(Session.token_hash == digest(previous)))
    token = issue(db, body.user_id)
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=ENV != "development",
        max_age=28800,
        path="/",
    )
    return {"user_id": body.user_id, "demo_only": True}


@app.get("/api/me", response_model=MeResponse)
def me(user=Depends(identity), db=Depends(get_db)):
    return {
        "id": user["id"],
        "name": db.get(User, user["id"]).name,
        "memberships": [dump(m) for m in user["memberships"]],
        "demo_only": ENV == "development",
    }


@app.get("/api/organizations")
def orgs(user=Depends(identity), db=Depends(get_db)):
    return [dump(db.get(Organization, m.org_id)) for m in user["memberships"]]


@app.get("/api/organizations/{org_id}")
def organization(org_id: str, user=Depends(identity), db=Depends(get_db)):
    member(user, org_id)
    return {
        **dump(db.get(Organization, org_id)),
        "members": [
            {"user_id": m.user_id, "role": m.role}
            for m in db.scalars(
                select(Membership).where(Membership.org_id == org_id, Membership.active.is_(True))
            )
        ],
    }


@app.get("/api/policies")
def policies(user=Depends(identity), db=Depends(get_db)):
    """Cited sources and every stored rule version, with its state on the demo's "today"."""
    current = {r.id for r in rule_store.in_effect(db, SCENARIO_DATE).values()}
    return {
        "today": SCENARIO_DATE.isoformat(),
        "sources": sources(db),
        "rules": [
            {**dump(r), "state": rule_store.state(r, current, SCENARIO_DATE)}
            for r in db.scalars(select(PolicyRule).order_by(PolicyRule.rule_id, PolicyRule.version))
        ],
    }


# Policy review: campus policy reviewer only. Reading and previewing never change a rule;
# approval and rollback must quote the digest of the preview the reviewer saw.


def reviewer(user=Depends(identity)):
    return policy_reviewer(user)


def refused(exc: PolicyStoreError):
    return HTTPException(409, "; ".join(exc.problems))


def guidance_for(db):
    return lambda org_id: visible_guidance(db, org_id)


def checked_preview(preview: dict, quoted: str):
    if preview["digest"] != quoted:
        raise HTTPException(
            409, "The impact has changed since you previewed it. Preview again before deciding."
        )
    if preview["impact"]["problems"]:
        raise HTTPException(409, "; ".join(preview["impact"]["problems"]))


@app.get("/api/policy/rules")
def policy_rules(user=Depends(reviewer), db=Depends(get_db)):
    return {
        "today": SCENARIO_DATE.isoformat(),
        "ai_available": proposals.available(),
        "rules": review.rules_overview(db, SCENARIO_DATE),
    }


@app.get("/api/policy/rules/{rule_id}")
def policy_rule(rule_id: str, user=Depends(reviewer), db=Depends(get_db)):
    if rule_id not in RULES:
        raise HTTPException(404, "Rule not found.")
    return review.rule_detail(db, rule_id, SCENARIO_DATE)


@app.post("/api/policy/rules/{rule_id}/drafts")
def policy_draft(rule_id: str, body: PolicyDraftCreate, user=Depends(reviewer), db=Depends(get_db)):
    if rule_id not in RULES:
        raise HTTPException(404, "Rule not found.")
    if body.definition.get("id") != rule_id:
        raise HTTPException(409, "The draft's id must match the rule it revises.")
    try:
        row = rule_store.create_draft(
            db,
            body.definition,
            actor=user["id"],
            note=body.note,
            based_on=body.based_on,
            effective_from=body.effective_from or SCENARIO_DATE,
        )
    except PolicyStoreError as exc:
        db.rollback()
        raise refused(exc) from exc
    db.commit()
    return {"version_id": row.id, **review.rule_detail(db, rule_id, SCENARIO_DATE)}


@app.post("/api/policy/rules/{rule_id}/proposals")
def policy_propose(
    rule_id: str, body: PolicyProposalRequest, user=Depends(reviewer), db=Depends(get_db)
):
    """Ask the AI to draft a change. The proposal is recorded for review; it is not a rule."""
    if rule_id not in RULES:
        raise HTTPException(404, "Rule not found.")
    try:
        row = proposals.propose(
            db,
            rule_id=rule_id,
            actor=user["id"],
            today=SCENARIO_DATE,
            task_id=body.task_id,
            note=body.note,
        )
    except proposals.ProposalError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    detail = review.rule_detail(db, rule_id, SCENARIO_DATE)
    return {"proposal": next(p for p in detail["proposals"] if p["id"] == row.id), **detail}


def proposal_rule(db, proposal_id: int):
    row = db.get(PolicyProposal, proposal_id)
    if row is None:
        raise HTTPException(404, "Proposal not found.")
    return row


@app.post("/api/policy/proposals/{proposal_id}/check")
def policy_proposal_check(proposal_id: int, user=Depends(reviewer), db=Depends(get_db)):
    """Re-run the deterministic checks against the rules and sources as they are now."""
    row = proposal_rule(db, proposal_id)
    proposals.recheck(db, row, SCENARIO_DATE)
    db.commit()
    return review.rule_detail(db, row.rule_id, SCENARIO_DATE)


@app.post("/api/policy/proposals/{proposal_id}/draft")
def policy_proposal_draft(
    proposal_id: int, body: PolicyProposalDraft, user=Depends(reviewer), db=Depends(get_db)
):
    """A proposal that passes every check becomes an AI-authored draft. It still needs the
    reviewer's impact preview and approval before it can run."""
    row = proposal_rule(db, proposal_id)
    try:
        draft = proposals.to_draft(
            db,
            proposal_id,
            actor=user["id"],
            today=SCENARIO_DATE,
            acknowledge_warnings=body.acknowledge_warnings,
        )
    except proposals.ProposalError as exc:
        db.commit()  # keep the refreshed check results
        raise HTTPException(409, str(exc)) from exc
    db.commit()
    return {"version_id": draft.id, **review.rule_detail(db, row.rule_id, SCENARIO_DATE)}


@app.post("/api/policy/versions/{version_id}/preview")
def policy_preview(
    version_id: int, body: PolicyPreviewRequest, user=Depends(reviewer), db=Depends(get_db)
):
    try:
        return review.activation_preview(
            db, version_id, body.effective_from, SCENARIO_DATE, guidance_for(db)
        )
    except PolicyStoreError as exc:
        raise refused(exc) from exc
    finally:
        db.rollback()  # previewing never writes


@app.post("/api/policy/versions/{version_id}/approve")
def policy_approve(
    version_id: int, body: PolicyApproval, user=Depends(reviewer), db=Depends(get_db)
):
    try:
        preview = review.activation_preview(
            db, version_id, body.effective_from, SCENARIO_DATE, guidance_for(db)
        )
        checked_preview(preview, body.preview_digest)
        row = rule_store.approve(
            db, version_id, actor=user["id"], effective_from=body.effective_from, note=body.note
        )
        if body.publish:
            rule_store.activate(db, version_id, actor=user["id"], note=body.note)
    except PolicyStoreError as exc:
        db.rollback()
        raise refused(exc) from exc
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    return review.rule_detail(db, row.rule_id, SCENARIO_DATE)


@app.post("/api/policy/versions/{version_id}/publish")
def policy_publish(
    version_id: int, body: PolicyPublish, user=Depends(reviewer), db=Depends(get_db)
):
    """Publish a version that was approved without publishing."""
    try:
        preview = review.activation_preview(db, version_id, None, SCENARIO_DATE, guidance_for(db))
        checked_preview(preview, body.preview_digest)
        row = rule_store.activate(db, version_id, actor=user["id"], note=body.note)
    except PolicyStoreError as exc:
        db.rollback()
        raise refused(exc) from exc
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    return review.rule_detail(db, row.rule_id, SCENARIO_DATE)


@app.post("/api/policy/versions/{version_id}/reject")
def policy_reject(
    version_id: int, body: PolicyDecision, user=Depends(reviewer), db=Depends(get_db)
):
    try:
        row = rule_store.reject(db, version_id, actor=user["id"], note=body.note)
    except PolicyStoreError as exc:
        db.rollback()
        raise refused(exc) from exc
    db.commit()
    return review.rule_detail(db, row.rule_id, SCENARIO_DATE)


@app.post("/api/policy/rules/{rule_id}/rollback/preview")
def policy_rollback_preview(
    rule_id: str, body: PolicyRollbackPreview, user=Depends(reviewer), db=Depends(get_db)
):
    try:
        return review.rollback_preview(
            db, rule_id, body.to_version, SCENARIO_DATE, guidance_for(db)
        )
    except PolicyStoreError as exc:
        raise refused(exc) from exc
    finally:
        db.rollback()


@app.post("/api/policy/rules/{rule_id}/rollback")
def policy_rollback(rule_id: str, body: PolicyRollback, user=Depends(reviewer), db=Depends(get_db)):
    try:
        preview = review.rollback_preview(
            db, rule_id, body.to_version, SCENARIO_DATE, guidance_for(db)
        )
        checked_preview(preview, body.preview_digest)
        rule_store.rollback(db, rule_id, body.to_version, actor=user["id"], note=body.note)
    except PolicyStoreError as exc:
        db.rollback()
        raise refused(exc) from exc
    except HTTPException:
        db.rollback()
        raise
    db.commit()
    return review.rule_detail(db, rule_id, SCENARIO_DATE)


@app.get("/api/policy/sources")
def policy_sources(user=Depends(reviewer), db=Depends(get_db)):
    """Watched source pages and open source-change review tasks."""
    return {
        "offline": watcher.default_fetcher() is None,
        "pages": review.watched_sources(db),
        "tasks": review.review_tasks(db, "open"),
        "closed": review.review_tasks(db, None)[:20],
    }


@app.post("/api/policy/sources/check")
def policy_sources_check(user=Depends(reviewer), db=Depends(get_db)):
    """Read every cited source now. Writes snapshots and review tasks; never changes a rule."""
    fetch = watcher.default_fetcher()
    if fetch is None:
        raise HTTPException(
            409, "Offline: sources can't be checked. Set RIPPLE_POLICY_PAGES_DIR for saved copies."
        )
    result = watcher.run(db, fetch)
    db.commit()
    return {**result, **policy_sources(user, db)}


@app.post("/api/policy/sources/upload")
async def policy_source_upload(
    url: str = Form(...),
    file: UploadFile = File(...),
    user=Depends(reviewer),
    db=Depends(get_db),
):
    """A copy of a cited page saved from the reviewer's own browser (for pages that show their
    text only to a browser). Read, compared with earlier copies and tracked like any reading."""
    if url not in watcher.watched_urls():
        raise HTTPException(404, "That isn't one of the cited source pages.")
    data = await file.read(MAX_UPLOAD + 1)
    name = (file.filename or "").lower()
    if data.startswith(b"%PDF-"):
        validate_pdf(data)
        inspect_pdf(data, file.filename or "page.pdf")
        content_type = "application/pdf"
    elif name.endswith((".html", ".htm")) or (file.content_type or "").startswith("text/html"):
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "The saved page is larger than 8 MB.")
        content_type = "text/html"
    else:
        raise HTTPException(415, "Upload the page saved as PDF (Print, Save as PDF) or as HTML.")
    report = watcher.check_saved_copy(db, url, data, content_type, f"uploaded by {user['id']}")
    db.commit()
    return {"report": report, **policy_sources(user, db)}


@app.post("/api/policy/review-tasks/{task_id}/close")
def policy_task_close(
    task_id: int, body: PolicyTaskDecision, user=Depends(reviewer), db=Depends(get_db)
):
    try:
        review.close_task(db, task_id, actor=user["id"], status=body.status, note=body.note)
    except PolicyStoreError as exc:
        db.rollback()
        raise refused(exc) from exc
    db.commit()
    return policy_sources(user, db)


@app.get("/api/events", response_model=list[EventSummaryResponse])
def events(user=Depends(identity), db=Depends(get_db)):
    return [
        dump(e)
        for e in db.scalars(
            select(EventInstance)
            .where(EventInstance.org_id.in_([m.org_id for m in user["memberships"]]))
            .order_by(EventInstance.id)
        )
    ]


@app.post("/api/events", response_model=EventResponse)
def create(body: EventCreate, user=Depends(identity), db=Depends(get_db)):
    m = member(user, body.org_id)
    if m.role == "incoming_treasurer":
        raise HTTPException(403, "Use replay to create your new-year planning workspace.")
    event = EventInstance(name=body.name, org_id=body.org_id, year=SCENARIO_DATE.year)
    db.add(event)
    db.flush()
    db.add(EventFacts(event_id=event.id, data=QuoteFacts().model_dump(mode="json"), provenance=[]))
    db.flush()
    audit(db, event, user, "event_created")
    view = event_view(db, event, user)
    db.commit()
    return view


PLACEHOLDER_NAMES = {"new event", "new student event"}


@app.post("/api/events/{event_id}/rename", response_model=EventResponse)
def rename_event(event_id: int, body: EventRename, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id, True)
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(422, "Give the event a name.")
    if name != event.name:
        audit(db, event, user, "event_renamed", {"from": event.name, "to": name})
        event.name = name
    view = event_view(db, event, user)
    db.commit()
    return view


@app.delete("/api/events/{event_id}", status_code=204)
def delete_event(event_id: int, user=Depends(identity), db=Depends(get_db)):
    """Removes an event created by mistake. Events with records are kept for future officers."""
    event, _ = event_access(db, user, event_id, True)
    reasons = keep_reasons(db, event)
    if reasons:
        raise HTTPException(
            409, f"This event has {joined(reasons)}, so it stays on record for future officers."
        )
    task_ids = select(WorkflowTask.id).where(WorkflowTask.event_id == event.id)
    db.execute(delete(TaskEvidence).where(TaskEvidence.task_id.in_(task_ids)))
    db.execute(delete(WorkflowTask).where(WorkflowTask.event_id == event.id))
    db.execute(delete(EventFacts).where(EventFacts.event_id == event.id))
    # The trail survives the event: earlier lines are detached and the deletion is logged.
    db.execute(update(AuditEvent).where(AuditEvent.event_id == event.id).values(event_id=None))
    db.add(
        AuditEvent(
            org_id=event.org_id,
            event_id=None,
            user_id=user["id"],
            action="event_deleted",
            detail={"event_id": event.id, "name": event.name},
        )
    )
    db.delete(event)
    db.commit()
    return Response(status_code=204)


@app.get("/api/events/{event_id}", response_model=EventResponse)
def get_event(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id)
    view = event_view(db, event, user)
    db.commit()
    return view


def update_facts(db, event, user, body):
    if body.expected_revision is not None and body.expected_revision != event.revision:
        raise HTTPException(409, "Event changed in another window. Refresh before editing.")
    old = db.get(EventFacts, event.id)
    new = body.facts.model_dump(mode="json")
    changed = [k for k, v in new.items() if old.data.get(k) != v]
    if changed or (event.confirmed and not body.confirmed):
        invalidate(db, event, user)
        old.provenance = list(old.provenance) + [
            {
                "field": k,
                "page": 0,
                "passage": f"User correction by {user['id']}: {new[k]}",
                "bbox": None,
                "status": "user_confirmed" if body.confirmed else "user_edited",
                "document_id": None,
            }
            for k in changed
        ]
    old.data = new
    event.confirmed = body.confirmed
    event.revision += 1
    audit(
        db,
        event,
        user,
        "facts_confirmed" if body.confirmed else "what_if_updated",
        {"fields": changed},
    )
    analysis = analyze(db, event, changed)
    return analysis


@app.patch("/api/events/{event_id}", response_model=EventResponse)
@app.post("/api/events/{event_id}/simulate", response_model=EventResponse)
def simulate(event_id: int, body: FactUpdate, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id, True)
    analysis = update_facts(db, event, user, body)
    view = event_view(db, event, user)
    view["analysis"] = analysis
    db.commit()
    return view


@app.post("/api/events/{event_id}/assistant")
def assistant(event_id: int, body: AssistantRequest, user=Depends(identity), db=Depends(get_db)):
    """The student describes the event; RIPPLE updates the plan and answers with a package.

    An LLM (if configured) may only read the description into plan facts and reword
    the package. Every verdict, date, and amount still comes from the rules engine."""
    event, _ = event_access(db, user, event_id, True)
    meta = {"source": "rules", "model": None, "llm_calls": 0, "note": None}
    draft = None
    # The student never waits longer than the assistant budget for the model; after that RIPPLE
    # answers with its built-in parser. Verdicts come from the rules either way.
    deadline = time.monotonic() + llm.assistant_budget()
    if llm.assistant_enabled():
        try:
            meta["llm_calls"] += 1
            draft = llm.within(deadline - time.monotonic(), llm.extract, body.text, SCENARIO_DATE)
            meta.update(source="assistant", model=llm.model())
        except llm.TooSlow:
            meta["note"] = "The online assistant was slow, so RIPPLE read it directly."
        except Exception:
            meta["note"] = "The online assistant was unavailable, so RIPPLE read it directly."
    if draft is None:
        draft = local_parse(body.text, SCENARIO_DATE)
    if draft.event_name and event.name.strip().lower() in PLACEHOLDER_NAMES:
        name = " ".join(draft.event_name.split())[:120]
        audit(db, event, user, "event_renamed", {"from": event.name, "to": name, "by": "assistant"})
        event.name = name
    facts = db.get(EventFacts, event.id).data
    planned = QuoteFacts.model_validate(merge(facts, draft))
    update_facts(db, event, user, FactUpdate(facts=planned, confirmed=False))
    view = event_view(db, event, user)
    package = view["package"]
    remaining = deadline - time.monotonic()
    if llm.assistant_enabled() and meta["source"] == "assistant" and remaining >= 2:
        try:
            meta["llm_calls"] += 1
            wording = llm.within(remaining, llm.reword, package)
            package = apply_wording(
                package, wording.headline, {line.id: line.text for line in wording.lines}
            )
        except Exception:
            pass
    event.llm_calls += meta["llm_calls"]
    audit(
        db,
        event,
        user,
        "assistant_planned",
        {"source": meta["source"], "llm_calls": meta["llm_calls"]},
    )
    db.commit()
    understood = draft.model_dump(mode="json", exclude_none=True)
    if not understood.get("activities"):
        understood.pop("activities", None)
    return {"view": view, "package": package, "understood": understood, "assistant": meta}


@app.get("/api/assistant/status")
def assistant_status(user=Depends(identity)):
    online = llm.assistant_enabled()
    return {"online": online, "model": llm.model() if online else None}


@app.post("/api/events/{event_id}/analyze", response_model=AnalysisResponse)
def analysis(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id)
    result = analyze(db, event)
    db.commit()
    return result


async def store_document(event_id, file, user, db, category="quote"):
    event, _ = event_access(db, user, event_id, True)
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(415, "Upload a PDF document.")
    data = await file.read(MAX_UPLOAD + 1)
    validate_pdf(data)
    inspect_pdf(data, file.filename or "document.pdf")
    try:
        extraction = extract_pdf(data)
    except Exception:
        raise HTTPException(
            422,
            "Could not extract this PDF. Use an unencrypted, text-based PDF of at most 40 pages.",
        )
    if extraction.redactions:
        raise HTTPException(
            422,
            "Sensitive fields detected. The file was not saved. Remove card numbers, credentials, or personal identifiers and retry.",
        )
    path = DATA / (secrets.token_hex(24) + ".pdf")
    path.write_bytes(data)
    doc = Document(
        event_id=event.id,
        org_id=event.org_id,
        filename=safe_filename(file.filename or "quote.pdf"),
        path=str(path),
        category=category,
        zone=3 if category == "evidence" else 2,
        suspicious=extraction.suspicious,
    )
    db.add(doc)
    db.flush()
    audit(
        db,
        event,
        user,
        "private_document_uploaded",
        {"document_id": doc.id, "suspicious_count": len(extraction.suspicious)},
    )
    db.commit()
    return dump(doc) | {"path": None}


@app.post("/api/events/{event_id}/documents")
async def upload(
    event_id: int,
    file: UploadFile = File(...),
    category: str = "quote",
    user=Depends(identity),
    db=Depends(get_db),
):
    if category not in ("quote", "evidence"):
        raise HTTPException(422, "Category must be quote or evidence.")
    return await store_document(event_id, file, user, db, category)


@app.get("/api/documents/{doc_id}")
def document(doc_id: int, user=Depends(identity), db=Depends(get_db)):
    doc = document_access(db, user, doc_id)
    return {
        "id": doc.id,
        "filename": doc.filename,
        "zone": doc.zone,
        "category": doc.category,
        "suspicious": doc.suspicious,
        "retention_days": int(os.getenv("RETENTION_DAYS", "365")),
    }


@app.get("/api/documents/{doc_id}/download")
def download(doc_id: int, user=Depends(identity), db=Depends(get_db)):
    doc = document_access(db, user, doc_id)
    e = db.get(EventInstance, doc.event_id)
    audit(db, e, user, "private_document_read", {"document_id": doc.id})
    db.commit()
    return FileResponse(
        doc.path,
        media_type="application/pdf",
        filename=doc.filename,
        content_disposition_type="inline",
        headers={"Content-Security-Policy": "sandbox"},
    )


@app.post("/api/events/{event_id}/extract", response_model=EventResponse)
def extract(
    event_id: int,
    document_id: int,
    provider: str = "local",
    user=Depends(identity),
    db=Depends(get_db),
):
    event, _ = event_access(db, user, event_id, True)
    doc = document_access(db, user, document_id)
    if doc.event_id != event.id or doc.category != "quote":
        raise HTTPException(403, "Only this event’s quote can supply extracted facts.")
    result = extract_pdf(Path(doc.path).read_bytes(), doc.id)
    metrics = {"llm_calls": 0, "llm_tokens": 0, "llm_latency_ms": None}
    if provider == "hosted":
        if os.getenv("RIPPLE_OFFLINE", "0") == "1":
            raise HTTPException(
                503,
                "Local-only mode is enabled. Use deterministic local extraction; no hosted call was made.",
            )
        import pymupdf as fitz

        from app.services.extraction.provider import HostedJSONExtractor

        with fitz.open(doc.path) as pdf:
            text = "\n".join(p.get_text() for p in pdf)
        # Count the attempt even if the provider fails; failures never mutate facts.
        event.llm_calls += 1
        db.commit()
        try:
            result.facts, metrics = HostedJSONExtractor().extract(text)
            result.provider = "hosted_json"
            result.llm_calls = metrics["llm_calls"]
            result.llm_tokens = metrics["llm_tokens"]
            result.llm_latency_ms = metrics["llm_latency_ms"]
        except Exception:
            raise HTTPException(
                503,
                "Hosted extraction unavailable. Retry with local extraction; no facts or approvals changed.",
            )
    elif provider != "local":
        raise HTTPException(422, "Provider must be local or hosted.")
    invalidate(db, event, user)
    row = db.get(EventFacts, event.id)
    extracted = result.facts.model_dump(mode="json")
    # A quote describes the vendor's offer. The officer's plan (venue, size, who pays,
    # activities) is never overwritten by a document.
    for key in PLAN_FIELDS:
        if key in row.data:
            extracted[key] = row.data[key]
    # The date, place, and headcount the officer already set win over the vendor's copy.
    for key in ("event_date", "location", "attendee_count"):
        if row.data.get(key) is not None:
            extracted[key] = row.data[key]
    row.data = QuoteFacts.model_validate(extracted).model_dump(mode="json")
    row.provenance = [p.model_dump() for p in result.provenance]
    event.confirmed = False
    event.revision += 1
    doc.suspicious = result.suspicious
    audit(
        db,
        event,
        user,
        "quote_extracted",
        {
            "document_id": doc.id,
            "provider": provider,
            "suspicious_count": len(result.suspicious),
        },
    )
    view = event_view(db, event, user)
    view["extraction"] = result.model_dump(mode="json")
    view["analysis"]["telemetry"].update(metrics)
    db.commit()
    return view


@app.post("/api/events/{event_id}/demo-quote")
async def demo_quote(
    event_id: int, poisoned: bool = False, user=Depends(identity), db=Depends(get_db)
):
    dev_only()
    name = "poisoned_quote.pdf" if poisoned else "rha_quote.pdf"
    file = UploadFile(
        filename=name,
        file=BytesIO((SAMPLES / name).read_bytes()),
        headers={"content-type": "application/pdf"},
    )
    doc = await store_document(event_id, file, user, db)
    return extract(event_id, doc["id"], "local", user, db)


@app.get("/api/events/{event_id}/tasks", response_model=list[TaskResponse])
def tasks(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id)
    analyze(db, event)
    result = [
        dump(t)
        for t in db.scalars(
            select(WorkflowTask).where(
                WorkflowTask.event_id == event_id, WorkflowTask.active.is_(True)
            )
        )
    ]
    db.commit()
    return result


@app.post("/api/events/{event_id}/tasks/{task_id}/assign")
def assign(
    event_id: int,
    task_id: int,
    body: Assignment,
    user=Depends(identity),
    db=Depends(get_db),
):
    event, m = event_access(db, user, event_id, True)
    task = db.get(WorkflowTask, task_id)
    if not task or task.event_id != event_id or not task.active:
        raise HTTPException(404, "Task not found.")
    target = db.scalar(
        select(Membership).where(
            Membership.org_id == event.org_id,
            Membership.user_id == body.user_id,
            Membership.active.is_(True),
        )
    )
    if not target:
        raise HTTPException(403, "Assignee must be an active member of this organization.")
    if task.task_type == "internal_review" and target.role != "advisor":
        raise HTTPException(403, "Only an advisor can own internal review.")
    task.assigned_user_id = target.user_id
    audit(
        db,
        event,
        user,
        "task_assigned",
        {"task_id": task_id, "assignee": target.user_id},
    )
    db.commit()
    return dump(task)


@app.post("/api/events/{event_id}/tasks/{task_id}/transition")
def transition(
    event_id: int,
    task_id: int,
    body: Transition,
    user=Depends(identity),
    db=Depends(get_db),
):
    event, m = event_access(db, user, event_id, True)
    task = db.get(WorkflowTask, task_id)
    if not task or task.event_id != event_id or not task.active:
        raise HTTPException(404, "Task not found.")
    if task.key == "facts":
        raise HTTPException(
            409,
            "Use fact confirmation; extracted facts cannot be approved through a task shortcut.",
        )
    if task.task_type == "question" and body.status == "COMPLETED":
        raise HTTPException(
            409,
            "Record the office's written answer in Knowledge. The question closes when your advisor verifies it.",
        )
    if task.task_type == "internal_review" and m.role != "advisor":
        raise HTTPException(
            403,
            "Only the advisor can record internal review. This is not official university approval.",
        )
    if task.assigned_user_id and task.assigned_user_id != user["id"] and m.role != "advisor":
        raise HTTPException(403, "Only the assigned owner or advisor can transition this task.")
    if task.status in ("COMPLETED", "REJECTED"):
        raise HTTPException(409, "Closed task. Change facts to create a fresh review cycle.")
    if any(db.get(WorkflowTask, d).status != "COMPLETED" for d in task.dependencies):
        raise HTTPException(409, "Complete the prerequisite tasks first.")
    allowed = {
        "READY": {
            "IN_PROGRESS",
            "AWAITING_EVIDENCE",
            "AWAITING_EXTERNAL_REVIEW",
            "COMPLETED",
            "REJECTED",
        },
        "IN_PROGRESS": {
            "AWAITING_EVIDENCE",
            "AWAITING_EXTERNAL_REVIEW",
            "COMPLETED",
            "REJECTED",
        },
        "AWAITING_EVIDENCE": {"IN_PROGRESS", "COMPLETED", "REJECTED"},
        "AWAITING_EXTERNAL_REVIEW": {"IN_PROGRESS", "COMPLETED", "REJECTED"},
    }
    if body.status not in allowed.get(task.status, set()):
        raise HTTPException(409, "This workflow transition is not allowed.")
    if body.status == "COMPLETED" and task.task_type in ("preparation", "official"):
        if body.evidence_document_id is None:
            raise HTTPException(
                409,
                "Attach the office's written approval to record it. RIPPLE records approvals; it never grants them."
                if task.task_type == "official"
                else "Attach an event evidence document before completing preparation. This does not confer authorization.",
            )
        doc = document_access(db, user, body.evidence_document_id)
        if doc.event_id != event_id or doc.category != "evidence":
            raise HTTPException(
                403,
                "Evidence must belong to this event and be categorized as evidence.",
            )
        db.add(TaskEvidence(task_id=task.id, document_id=doc.id, verified_by=None))
    task.status = body.status
    task.updated_at = datetime.now(timezone.utc)
    message = (
        "Internal review recorded"
        if task.task_type == "internal_review" and body.status == "COMPLETED"
        else "Office approval recorded"
        if task.task_type == "official" and body.status == "COMPLETED"
        else "Task state updated"
    )
    audit(db, event, user, message, {"task_id": task.id, "status": task.status})
    db.flush()
    recalculate(db, event.id)
    db.commit()
    return {"task": dump(task), "message": message}


@app.post("/api/events/{event_id}/compile-packet")
def compile(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id)
    analyze(db, event)
    audit(db, event, user, "draft_packet_prepared", {"revision": event.revision})
    db.commit()
    return {
        "download_url": f"/api/events/{event_id}/packet",
        "label": "Draft for review — not an official approval.",
    }


@app.get("/api/events/{event_id}/packet")
def packet(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id)
    analysis = analyze(db, event)
    row = db.get(EventFacts, event.id)
    allowed = []
    for d in db.scalars(select(Document).where(Document.event_id == event.id)):
        try:
            document_access(db, user, d.id)
            allowed.append(d)
        except HTTPException:
            pass
    tasks = list(
        db.scalars(
            select(WorkflowTask).where(
                WorkflowTask.event_id == event.id, WorkflowTask.active.is_(True)
            )
        )
    )
    data = compile_packet(event, row.data, analysis, tasks, sources(db), row.provenance, allowed)
    audit(
        db,
        event,
        user,
        "draft_packet_exported",
        {"included_document_ids": [d.id for d in allowed]},
    )
    db.commit()
    return StreamingResponse(
        BytesIO(data),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="ripple-event-{event.id}-draft.zip"'
        },
    )


@app.post("/api/events/{event_id}/playbook")
def save_playbook(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id, True)
    facts = db.get(EventFacts, event_id).data
    template = db.get(EventTemplate, event.template_id) if event.template_id else None
    if not template:
        template = EventTemplate(org_id=event.org_id, name=event.name, knowledge={})
        db.add(template)
        db.flush()
        event.template_id = template.id
    template.knowledge = {
        **template.knowledge,
        "typical_attendance": facts.get("attendee_count"),
        "vendors": [facts.get("vendor", {}).get("name")],
        "latest_quote": analyze(db, event)["budget"]["total"],
        "preferred_preparation": [
            "Confirm the new year’s facts",
            "Seek source precedence clarification",
            "Collect itemized evidence",
        ],
        "privacy_note": "Restricted evidence and signatures are never copied into the playbook.",
    }
    audit(db, event, user, "reusable_playbook_saved")
    db.commit()
    return dump(template)


@app.get("/api/events/{event_id}/playbook")
def get_playbook(event_id: int, user=Depends(identity), db=Depends(get_db)):
    event, _ = event_access(db, user, event_id)
    template = db.get(EventTemplate, event.template_id) if event.template_id else None
    if not template:
        raise HTTPException(404, "Save this event as a playbook first.")
    return dump(template)


@app.post("/api/events/{event_id}/replay", response_model=EventResponse)
def replay(event_id: int, user=Depends(identity), db=Depends(get_db)):
    prior, m = event_access(db, user, event_id)
    if prior.year >= 2027:
        raise HTTPException(409, "This event is already next year's replay.")
    new = EventInstance(
        org_id=prior.org_id,
        template_id=prior.template_id,
        previous_id=prior.id,
        name=prior.name,
        year=2027,
        confirmed=False,
    )
    db.add(new)
    db.flush()
    facts = QuoteFacts.model_validate(db.get(EventFacts, prior.id).data)
    if facts.event_date:
        facts.event_date = facts.event_date.replace(
            year=2027,
            day=min(facts.event_date.day, 28)
            if facts.event_date.month == 2
            else facts.event_date.day,
        )
    facts.evidence_available = False
    facts.receipt_available = None
    db.add(
        EventFacts(
            event_id=new.id,
            data=facts.model_dump(mode="json"),
            provenance=[
                {
                    "field": "replay",
                    "page": 0,
                    "passage": f"Planning facts copied from event {prior.id}; confirmation required. No evidence or signatures copied.",
                    "status": "unconfirmed_replay",
                    "document_id": None,
                    "bbox": None,
                }
            ],
        )
    )
    db.flush()
    analyze(db, new)
    incoming = db.scalar(
        select(Membership).where(
            Membership.org_id == new.org_id,
            Membership.role == "incoming_treasurer",
            Membership.active.is_(True),
        )
    )
    for t in db.scalars(select(WorkflowTask).where(WorkflowTask.event_id == new.id)):
        if t.owner_role == "treasurer" and incoming:
            t.assigned_user_id = incoming.user_id
    audit(
        db,
        new,
        user,
        "event_replayed",
        {
            "previous_id": prior.id,
            "knowledge_carried": True,
            "old_approvals_copied": False,
        },
    )
    view = event_view(db, new, user)
    db.commit()
    return view


@app.get("/api/events/{event_id}/comparison")
def comparison(event_id: int, user=Depends(identity), db=Depends(get_db)):
    """What the new officer inherits: the same plan re-evaluated now, plus carried knowledge."""
    event, _ = event_access(db, user, event_id)
    if not event.previous_id:
        raise HTTPException(400, "Replay an event to compare it with last year.")
    previous, _ = event_access(db, user, event.previous_id)
    knowledge = visible_guidance(db, event.org_id)
    before = evaluate(
        QuoteFacts.model_validate(db.get(EventFacts, previous.id).data), SCENARIO_DATE, knowledge
    )
    after = evaluate(
        QuoteFacts.model_validate(db.get(EventFacts, event.id).data), SCENARIO_DATE, knowledge
    )
    prior = {r["id"]: r for r in before["requirements"]}
    return {
        "label": "Same plan, new year: approvals start fresh, knowledge carries forward",
        "changes": [
            {
                "id": r["id"],
                "title": r["title"],
                "before": prior[r["id"]]["verdict"],
                "after": r["verdict"],
                "detail": r["summary"],
            }
            for r in after["requirements"]
            if r["id"] in prior and prior[r["id"]]["verdict"] != r["verdict"]
        ],
        "carried_knowledge": [
            {
                "topic": g["topic"],
                "level": g["level"],
                "level_label": g["level_label"],
                "applies_to_new_date": g["applies"],
                "valid_until": g["valid_until"],
            }
            for r in after["requirements"]
            for g in r["guidance"]
        ],
        "tasks_before": [r["id"] for r in before["requirements"] if r["task_type"]],
        "tasks_after": [r["id"] for r in after["requirements"] if r["task_type"]],
        "old_evidence_copied": False,
        "old_approvals_copied": False,
    }


@app.post("/api/events/{event_id}/guidance")
def record_guidance(
    event_id: int, body: GuidanceCreate, user=Depends(identity), db=Depends(get_db)
):
    event, m = event_access(db, user, event_id, True)
    if body.topic not in RULES:
        raise HTTPException(422, "Unknown requirement topic.")
    if body.level == 2 and not body.office:
        raise HTTPException(422, "Name the office that gave this answer.")
    if body.evidence_document_id is not None:
        doc = document_access(db, user, body.evidence_document_id)
        if doc.org_id != event.org_id:
            raise HTTPException(403, "Evidence must belong to this organization.")
    # The same answer from the same office, saved again, updates the one already kept
    # instead of adding a second copy to Knowledge.
    same = db.scalar(
        select(Guidance).where(
            Guidance.org_id == event.org_id,
            Guidance.topic == body.topic,
            Guidance.level == body.level,
            Guidance.office == body.office,
            Guidance.question == body.question,
            Guidance.answer == body.answer,
        )
    )
    if same:
        same.scope = body.scope.model_dump(mode="json")
        same.lead_days = body.lead_days
        if body.evidence_document_id is not None:
            same.evidence_document_id = body.evidence_document_id
        if m.role == "advisor" and body.level in (2, 3) and not same.verified_by:
            same.verified_by = user["id"]
            audit(db, event, user, "knowledge_verified", {"guidance_id": same.id})
        audit(db, event, user, "knowledge_updated", {"guidance_id": same.id})
        view = event_view(db, event, user)
        db.commit()
        return view
    g = Guidance(
        org_id=event.org_id,
        event_id=event.id,
        topic=body.topic,
        question=body.question,
        answer=body.answer,
        level=body.level,
        office=body.office,
        lead_days=body.lead_days,
        scope=body.scope.model_dump(mode="json"),
        evidence_document_id=body.evidence_document_id,
        recorded_by=user["id"],
        visibility="org",
        valid_until=next_fiscal_year_start(SCENARIO_DATE) if body.level == 2 else None,
        fictional=body.fictional,
        # The advisor is the verifier: their own office answer or outcome counts as verified.
        # Answers students record still wait for the advisor.
        verified_by=user["id"] if m.role == "advisor" and body.level in (2, 3) else None,
    )
    db.add(g)
    db.flush()
    audit(db, event, user, "knowledge_recorded", {"guidance_id": g.id, "level": g.level})
    if g.verified_by:
        audit(db, event, user, "knowledge_verified", {"guidance_id": g.id})
    view = event_view(db, event, user)
    db.commit()
    return view


def advisor_guidance(db, user, guidance_id):
    g = db.get(Guidance, guidance_id)
    if not g:
        raise HTTPException(404, "Knowledge entry not found.")
    if member(user, g.org_id).role != "advisor":
        raise HTTPException(403, "Only this organization's advisor can verify or share knowledge.")
    return g


@app.post("/api/guidance/{guidance_id}/verify")
def verify_guidance(guidance_id: int, user=Depends(identity), db=Depends(get_db)):
    g = advisor_guidance(db, user, guidance_id)
    if g.level not in (2, 3):
        raise HTTPException(
            409, "A recollection can't be verified. Record the office's written answer instead."
        )
    g.verified_by = user["id"]
    event = db.get(EventInstance, g.event_id) if g.event_id else None
    if event:
        audit(db, event, user, "knowledge_verified", {"guidance_id": g.id})
    db.commit()
    return {"id": g.id, "verified_by": g.verified_by, "valid_until": g.valid_until}


@app.post("/api/guidance/{guidance_id}/share")
def share_guidance(guidance_id: int, user=Depends(identity), db=Depends(get_db)):
    g = advisor_guidance(db, user, guidance_id)
    if g.level != 2 or not g.verified_by:
        raise HTTPException(
            409, "Only a verified office answer can be shared with other organizations."
        )
    g.visibility = "campus"
    event = db.get(EventInstance, g.event_id) if g.event_id else None
    if event:
        audit(db, event, user, "knowledge_shared", {"guidance_id": g.id, "scope": g.scope})
    db.commit()
    return {"id": g.id, "visibility": g.visibility, "scope": g.scope}


@app.get("/api/demo/security-check")
def security_check(user=Depends(identity), db=Depends(get_db)):
    dev_only()
    doc = db.scalar(select(Document).where(Document.org_id == "rha", Document.zone == 3))
    if not doc:
        raise HTTPException(404, "Seeded security fixture unavailable.")
    try:
        document_access(db, user, doc.id)
        code = 200
        detail = "Current role may access restricted evidence."
    except HTTPException as exc:
        code = exc.status_code
        detail = exc.detail
    return {
        "identity": user["id"],
        "resource": "RHA synthetic prior-year restricted receipt",
        "document_id": doc.id,
        "actual_authorization_result": code,
        "detail": detail,
        "role_headers_trusted": False,
    }


@app.post("/api/demo/reset")
def reset(user=Depends(identity), db=Depends(get_db)):
    dev_only()
    if user["id"] != "rha-treasurer":
        raise HTTPException(403, "Reset requires the seeded RHA treasurer identity.")
    # Preserve identities/sessions and policy records. Remove demo event state in FK order.
    for model in (TaskEvidence, AuditEvent, WorkflowTask, Guidance, Document, EventFacts):
        db.execute(delete(model))
    db.execute(delete(EventInstance).where(EventInstance.previous_id.is_not(None)))
    db.execute(delete(EventInstance))
    db.execute(delete(EventTemplate))
    db.execute(delete(Membership))
    db.execute(delete(Session))
    db.execute(delete(User))
    db.execute(delete(PolicyProposal))
    db.execute(delete(PolicyReviewTask))
    db.execute(delete(PolicySourceSnapshot))
    db.execute(delete(PolicyChange))
    db.execute(delete(PolicyRule))
    db.execute(delete(PolicySource))
    db.execute(delete(Organization))
    db.commit()
    initialize()
    return {"reset": True, "sign_in_required": True}
