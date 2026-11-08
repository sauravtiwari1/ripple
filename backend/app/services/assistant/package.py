"""The student-facing package: a short, ordered answer built only from engine output."""

import re

from app.services.assistant.parser import missing
from app.services.requirements.outputs import AFTER_EVENT

STATUS = {
    "NOT_FEASIBLE_AS_PLANNED": "Not possible on this date",
    "CHANGES_NEEDED": "Change the plan first",
    "AT_RISK": "Behind schedule",
    "OPEN_QUESTIONS": "Doable, with questions to ask",
    "ON_TRACK": "On track",
    "INCOMPLETE": "Tell me more",
}


def office(r: dict) -> str:
    first = re.split(r"→|·", r["office"])[0].strip()
    return first.split(" (")[0]


def build_package(analysis: dict, facts: dict) -> dict:
    f = analysis["feasibility"]
    reqs = [r for r in analysis["requirements"] if r["verdict"] != "INFO"]
    # Late first, then by date; steps that happen after the event come last.
    do_next = sorted(
        (r for r in reqs if r["verdict"] in ("ACTION", "ANSWERED")),
        key=lambda r: (
            not r["late"],
            r["lead_basis"] in AFTER_EVENT,
            r["due_date"] or "9999-12-31",
        ),
    )
    return {
        "status": f["status"],
        "title": STATUS[f["status"]],
        "headline": f["headline"],
        "earliest_date": f["earliest_feasible_date"],
        "event_date": f["event_date"],
        "days_until": f["days_until"],
        "money": f["money"],
        "do_next": [
            {
                "id": r["id"],
                "text": r["short"],
                "due": r["due_date"],
                "late": r["late"],
                "office": office(r),
            }
            for r in do_next
        ],
        # Can't happen as planned: banned on campus first, then what university money can't pay.
        "not_allowed": [
            {
                "id": r["id"],
                "text": r["short"],
                "kind": "campus" if r["verdict"] == "NOT_ALLOWED" else "funds",
                "amount": r["amount"],
                "alternative": r["alternative"],
            }
            for r in sorted(reqs, key=lambda r: r["verdict"] != "NOT_ALLOWED")
            if r["verdict"] in ("NOT_ALLOWED", "NOT_WITH_FUNDS")
        ],
        "ask_first": [
            {
                "id": r["id"],
                "text": r["short"],
                "office": office(r),
                "recheck": any(g["level"] == 2 and not g["applies"] for g in r["guidance"]),
            }
            for r in reqs
            if r["verdict"] == "ASK"
        ],
        "missing": missing(facts),
        "wording": "rules",
    }


NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?")


def apply_wording(package: dict, headline: str | None, lines: dict[str, str]) -> dict:
    """Accept reworded lines only if they keep to the facts already in the package.

    A line may not introduce a number, date, or amount that wasn't in its original
    (or, for the headline, anywhere in the package). Unknown ids are ignored.
    """
    allowed_everywhere = set(NUMBER.findall(str(package)))
    out = {**package}
    for section in ("do_next", "not_allowed", "ask_first"):
        updated = []
        for item in package[section]:
            new = (lines.get(item["id"]) or "").strip()
            ok = 0 < len(new) <= 80 and set(NUMBER.findall(new)) <= set(
                NUMBER.findall(item["text"])
            )
            updated.append({**item, "text": new} if ok else item)
        out[section] = updated
    if headline:
        headline = headline.strip()
        if 0 < len(headline) <= 160 and set(NUMBER.findall(headline)) <= allowed_everywhere:
            out["headline"] = headline
    out["wording"] = "assistant"
    return out
