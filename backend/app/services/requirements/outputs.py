"""The output layer: deterministic Python that turns rule outcomes into the final answer.

Rules (legacy Python or decision tables) only decide *which* requirements apply and supply their
parameters (lead days, money buckets, text). Everything computed from those outcomes lives here and
is shared by both engines: office-answer overrides, due dates (calendar days, business days, after
the event), the feasibility verdict, the offices involved, and the Decimal money buckets.
"""

from datetime import date, timedelta
from decimal import Decimal

from app.schemas import QuoteFacts
from app.services.requirements.calculators import money

D = Decimal


def finish(out: list[dict], f: QuoteFacts, today: date, guidance: list[dict] | None) -> dict:
    """Apply office answers and deadlines to the outcomes, then compute feasibility."""
    apply_office_answers(out, f, guidance)
    apply_deadlines(out, f, today)
    return {"requirements": out, "feasibility": feasibility(f, today, out)}


# Deadline bases counted after the event (close-out steps); the rest count back from it.
AFTER_EVENT = ("after_event", "after_event_business_days")


def business_days_before(day: date, n: int) -> date:
    while n > 0:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def business_days_after(day: date, n: int) -> date:
    while n > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def applicable(g: dict, f: QuoteFacts) -> bool:
    """A recorded answer applies only inside its scope and before its re-check date. An answer
    scoped to a venue applies only once the plan's venue is known to be that venue."""
    scope = g.get("scope") or {}
    if scope.get("venue") and scope["venue"] != f.venue:
        return False
    if g.get("valid_until") and f.event_date and str(f.event_date) > g["valid_until"]:
        return False
    return True


def apply_office_answers(out: list[dict], f: QuoteFacts, guidance: list[dict] | None) -> None:
    """Recorded answers: level 2 (verified office answer) can settle an ASK and supply a lead
    time. Lower levels are shown as context, never as permission. Shared by both engines."""
    by_topic: dict[str, list[dict]] = {}
    for g in guidance or []:
        by_topic.setdefault(g["topic"], []).append(g)
    for r in out:
        entries = sorted(by_topic.get(r["id"], []), key=lambda g: (g["level"], -g["id"]))
        r["guidance"] = [{**g, "applies": applicable(g, f)} for g in entries]
        answer = next(
            (g for g in r["guidance"] if g["level"] == 2 and g.get("verified_by") and g["applies"]),
            None,
        )
        if answer:
            if r["verdict"] == "ASK":
                r["verdict"] = "ANSWERED"
                r["evidence_level"] = 2
                r["summary"] = (
                    f"{answer['office']} answered in writing, and your advisor verified it. "
                    "The answer covers this venue and date until it's re-checked."
                )
                r["action"] = (
                    f"Do what {answer['office']} asked in their answer below, and keep it "
                    "with your records."
                )
                owner = answer["office"]
                suffix = "'" if owner.endswith("s") else "'s"
                # Keep the question's wording for the task list: the question is done, and
                # following the answer becomes the next step.
                r["asked"] = r["short"]
                r["short"] = f"Follow {owner}{suffix} answer"
            if answer.get("lead_days") and r["lead_basis"] == "unknown":
                r["lead_days"] = answer["lead_days"]
                r["lead_basis"] = "office_answer"
                r["lead_note"] = f"{answer['lead_days']} days, per {answer['office']}"


def apply_deadlines(out: list[dict], f: QuoteFacts, today: date) -> None:
    """Due dates counted from the event: before it (calendar or business days) or after it."""
    for r in out:
        if f.event_date and r["lead_days"]:
            if r["lead_basis"] == "after_event":
                due = f.event_date + timedelta(days=r["lead_days"])
            elif r["lead_basis"] == "after_event_business_days":
                due = business_days_after(f.event_date, r["lead_days"])
            elif r["lead_basis"] == "published_business_days":
                due = business_days_before(f.event_date, r["lead_days"])
            else:
                due = f.event_date - timedelta(days=r["lead_days"])
            r["due_date"] = str(due)
            r["late"] = due < today


def office_name(part: str) -> str:
    name = part.split(" (")[0].strip()
    return "Procurement & Contract Services" if name.startswith("Procurement") else name


def feasibility(f: QuoteFacts, today: date, reqs: list[dict]):
    register = next((r for r in reqs if r["id"] == "register"), None)
    offices = sorted(
        {
            office_name(part)
            for r in reqs
            if r["verdict"] != "INFO"
            for part in r["office"].replace("→", "·").split("·")
            if not part.strip().startswith(("Your", "Advisor"))
        }
    )
    buckets = {"not_with_funds": D(0), "needs_approval": D(0), "avoidable": D(0)}
    for r in reqs:
        if r["money_bucket"] and r["amount"]:
            buckets[r["money_bucket"]] += D(r["amount"])
    blocked = [r["id"] for r in reqs if r["verdict"] == "NOT_ALLOWED"]
    result = {
        "today": str(today),
        "event_date": str(f.event_date) if f.event_date else None,
        "days_until": (f.event_date - today).days if f.event_date else None,
        "required_lead_days": register["lead_days"] if register else None,
        "submit_by": register["due_date"] if register else None,
        # The approval lead time is policy data on the register rule (LSI: 7 days).
        "form_approved_by": str(f.event_date - timedelta(days=register["approved_days_before"]))
        if f.event_date and register and register.get("approved_days_before")
        else None,
        "earliest_feasible_date": None,
        "late": [r["id"] for r in reqs if r["late"] and r["lead_basis"] not in AFTER_EVENT],
        "open_questions": [r["id"] for r in reqs if r["verdict"] == "ASK"],
        "not_with_funds": [r["id"] for r in reqs if r["verdict"] == "NOT_WITH_FUNDS"],
        "not_allowed": blocked,
        "offices": offices,
        "money": {k: money(v) for k, v in buckets.items()},
    }
    lead = register["lead_days"] if register else None
    if not f.event_date:
        result["status"] = "INCOMPLETE"
        result["headline"] = "Add an event date to see what it takes and by when."
    elif lead and result["days_until"] < lead:
        result["status"] = "NOT_FEASIBLE_AS_PLANNED"
        result["earliest_feasible_date"] = str(today + timedelta(days=lead))
        reasons = register.get("special_reasons") or []
        unconfirmed = register.get("special_unconfirmed") or []
        days = result["days_until"]
        result["headline"] = (
            f"{days} day{'' if days == 1 else 's'} is shorter than LSI's {lead // 7}-week "
            "minimum for "
            + (
                f"a special event ({reasons[0]})."
                if reasons
                else f"a possible special event (still to confirm: {unconfirmed[0]})."
                if unconfirmed
                else "off-campus events."
                if f.location == "off_campus"
                else "smaller events."
            )
        )
    elif blocked:
        result["status"] = "CHANGES_NEEDED"
        result["headline"] = (
            "Part of the plan isn't allowed on campus. Change it first."
            if len(blocked) == 1
            else f"{len(blocked)} parts of the plan aren't allowed on campus. Change them first."
        )
    elif result["late"]:
        result["status"] = "AT_RISK"
        n = len(result["late"])
        result["headline"] = f"{n} step{'s are' if n > 1 else ' is'} already past its deadline."
    elif result["open_questions"]:
        result["status"] = "OPEN_QUESTIONS"
        n = len(result["open_questions"])
        result["headline"] = (
            f"On schedule, with {n} question{'s' if n > 1 else ''} to answer first."
        )
    else:
        result["status"] = "ON_TRACK"
        result["headline"] = "On schedule. Keep each approval moving before its date."
    return result
