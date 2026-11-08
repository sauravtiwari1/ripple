from sqlalchemy import select

from app.models import AuditEvent, WorkflowTask

EVIDENCE = {
    "official": "The office's written approval (email, memo, or signed form)",
    "preparation": "A revised quote or a written decision, uploaded as evidence",
    "question": "The office's written answer, recorded in Knowledge and verified by the advisor",
}


def task_specs(requirements):
    """The tasks an analysis implies: one per actionable requirement, with real prerequisites.
    Pure, so a policy impact preview can compare task lists without touching the database."""
    specs = [
        {
            "key": "facts",
            "title": "Confirm the plan",
            "type": "facts",
            "owner": "treasurer",
            "deps": [],
            "evidence": "Confirmed plan and quote facts",
            "office": "Your organization",
            "due": "",
            "basis": None,
            "answered": False,
        }
    ]
    for r in requirements:
        if not r["task_type"]:
            continue
        answered = r["verdict"] == "ANSWERED"
        # Tasks use the same words as the assistant's answer ("Submit the Eagle Hub event form").
        specs.append(
            {
                "key": r["id"],
                "title": r.get("asked") or r.get("short") or r["title"],
                "type": r["task_type"],
                "owner": "treasurer",
                "deps": ["facts", *r["depends_on"]],
                "evidence": r.get("evidence") or EVIDENCE[r["task_type"]],
                "office": r["office"],
                "due": "" if answered else r["due_date"] or "",
                "basis": r["lead_basis"],
                "answered": answered,
            }
        )
        if answered:
            # The question is done; doing what the office asked is the next step, with its date.
            specs.append(
                {
                    "key": f"{r['id']}:follow",
                    "title": r["short"],
                    "type": "preparation",
                    "owner": "treasurer",
                    "deps": [r["id"]],
                    "evidence": "What you sent the office, or their reply that it's complete",
                    "office": r["office"],
                    "due": r["due_date"] or "",
                    "basis": r["lead_basis"],
                    "answered": False,
                }
            )
    specs.append(
        {
            "key": "advisor",
            "title": "Advisor plan review",
            "type": "internal_review",
            "owner": "advisor",
            "deps": ["facts"],
            "evidence": "Internal review acknowledgment; not university approval",
            "office": "Advisor",
            "due": "",
            "basis": None,
            "answered": False,
        }
    )
    return specs


def sync_tasks(db, event, analysis):
    """Tasks follow the requirements: one per actionable requirement, with real prerequisites."""
    tasks = list(db.scalars(select(WorkflowTask).where(WorkflowTask.event_id == event.id)))
    by_key = {t.key: t for t in tasks}
    specs = task_specs(analysis["requirements"])
    active = {s["key"] for s in specs}
    for t in tasks:
        t.active = t.key in active
    for s in specs:
        task = by_key.get(s["key"])
        if not task:
            task = WorkflowTask(
                event_id=event.id,
                key=s["key"],
                title=s["title"],
                task_type=s["type"],
                owner_role=s["owner"],
                dependencies=[],
                required_evidence=s["evidence"],
                due_date=s["due"],
                status="DRAFT",
            )
            db.add(task)
            db.flush()
            by_key[s["key"]] = task
        task.active = True
        task.title = s["title"]
        task.task_type = s["type"]
        task.required_evidence = s["evidence"]
        task.office = s["office"]
        task.due_date = s["due"]
        task.lead_basis = s["basis"]
        task.dependencies = [by_key[d].id for d in s["deps"] if d in by_key and d in active]
        if s["key"] == "facts":
            task.status = "COMPLETED" if event.confirmed else "READY"
        elif s["type"] == "question":
            # Only a verified office answer closes a question; nobody can tick it off.
            if s["answered"]:
                task.status = "COMPLETED"
            elif task.status == "COMPLETED":
                task.status = "DRAFT"
    db.flush()
    recalculate(db, event.id)
    return list(
        db.scalars(
            select(WorkflowTask).where(
                WorkflowTask.event_id == event.id, WorkflowTask.active.is_(True)
            )
        )
    )


def recalculate(db, event_id):
    tasks = list(
        db.scalars(
            select(WorkflowTask).where(
                WorkflowTask.event_id == event_id, WorkflowTask.active.is_(True)
            )
        )
    )
    by_id = {t.id: t for t in tasks}
    for t in tasks:
        unmet = any(by_id.get(d) and by_id[d].status != "COMPLETED" for d in t.dependencies)
        if unmet and t.status not in ("COMPLETED", "REJECTED"):
            t.status = "BLOCKED"
        elif not unmet and t.status in ("DRAFT", "BLOCKED"):
            t.status = "READY"


def audit(db, event, user, action, detail=None):
    db.add(
        AuditEvent(
            org_id=event.org_id,
            event_id=event.id,
            user_id=user["id"] if user else None,
            action=action,
            detail=detail or {},
        )
    )


def invalidate(db, event, user):
    for t in db.scalars(select(WorkflowTask).where(WorkflowTask.event_id == event.id)):
        if t.key != "facts":
            t.status = "DRAFT"
    audit(
        db,
        event,
        user,
        "workflow_invalidated",
        {"reason": "Facts changed; prior review is not carried forward."},
    )
