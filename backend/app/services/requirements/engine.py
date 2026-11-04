"""Event plan -> requirements: policies, offices, approvals, and deadlines.

Every verdict is deterministic. A requirement is either backed by a cited, published
USM source (evidence level 1) or by a recorded answer from an office (level 2+).
When neither exists, the verdict is ASK: RIPPLE never guesses a policy outcome.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from time import perf_counter_ns

from app.schemas import QuoteFacts

LSI_BOOKING = "https://usm.campusgroups.com/lsi/booking-spaces-for-events/"
LSI_FAQ = "https://usm.campusgroups.com/lsi/faqs/"
PCARD_MANUAL = (
    "https://www.usm.edu/procurement-contract-services/_documents/pcard_manual_06072024.pdf"
)
FOOD_FORM = "https://www.usm.edu/procurement-contract-services/_documents/foodpurchaseformupdated9072025.pdf"
CONTRACTS = "https://www.usm.edu/procurement-contract-services/contract-services-0.php"
PURCHASING_101 = (
    "https://www.usm.edu/procurement-contract-services/_documents/purchasing101handout.pdf"
)

# Level 1 evidence: published USM sources. Passages are short excerpts of the
# public documents, retrieved November 2026. They are pointers to the source,
# not a substitute for reading it.
CITATIONS = {
    "lsi-lead-time": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "Smaller scale events require at least a 2-week lead time and larger scale events "
        "at least a 4-week lead time from submission to the event. All event form "
        "information must be complete and approved at least one week (7 days) before the event.",
    ),
    "lsi-registration": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "All on campus events for student organizations must be registered through the "
        "Eagle Hub event registration form. Union Complex spaces are also booked in myMazevo.",
    ),
    "lsi-org-registered": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "Organizations must be fully registered for the academic year in which the event "
        "will be held. Registration opens each spring semester for the next academic year.",
    ),
    "lsi-offices": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "If an outside space is reserved, the University Physical Plant will be notified. "
        "Housing and Residence Life is notified for housing spaces.",
    ),
    "lsi-food": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "If food is needed it is expected that Eagle Dining will be used. Outside food needs "
        "a first right of refusal from Eagle Dining. The snack policy cannot be used to feed "
        "other student or community members at events.",
    ),
    "lsi-police": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "UPD will be notified of all student organization events held on campus. Larger "
        "events or events with outside guests, minors, or alcohol may need an officer. "
        "There is a cost associated with this step.",
    ),
    "lsi-banking": (
        "Leadership & Student Involvement FAQs",
        "LSI · page undated, retrieved Nov 2026",
        LSI_FAQ,
        "LSI does not manage or set up bank accounts or banking information for student "
        "organizations. Funding is offered through SGA Student Organization Funding.",
    ),
    "pcard-eligibility": (
        "Procurement Card Manual §10.5",
        "Procurement & Contract Services · 06/07/2024",
        PCARD_MANUAL,
        "Grad students, student workers, and contractors are not eligible to be assigned a "
        "role in the P-Card program. Cardholders must be USM faculty or staff.",
    ),
    "pcard-food": (
        "Procurement Card Manual §12.1",
        "Procurement & Contract Services · 06/07/2024",
        PCARD_MANUAL,
        "Generally, ALL Food/Drink purchases are prohibited with the P-Card; special exceptions "
        "require prior written approval from Procurement, a fully signed and certified Food "
        "Purchase Form, and itemized receipts.",
    ),
    "food-form-aramark": (
        "Food Purchase Form",
        "Procurement & Contract Services · updated 09/2025",
        FOOD_FORM,
        "USM campus has a contract requiring Aramark to be used for all on-campus events "
        "needing catering. Over $200, Aramark must provide a First Right of Refusal memo, "
        "attached to the form. The form needs two different signatures before purchase.",
    ),
    "food-form-gratuity": (
        "Food Purchase Form",
        "Procurement & Contract Services · updated 09/2025",
        FOOD_FORM,
        "Any gratuity over 20% requires written justification.",
    ),
    "food-form-tax": (
        "Food Purchase Form",
        "Procurement & Contract Services · updated 09/2025",
        FOOD_FORM,
        "No tax. Please notify the vendor of tax-exempt status before purchase.",
    ),
    "pcard-printing": (
        "Procurement Card Manual §12.2",
        "Procurement & Contract Services · 06/07/2024",
        PCARD_MANUAL,
        "Printing is not an allowable purchase on the P-Card without prior approval from the "
        "Office of University Communications (UC).",
    ),
    "pcard-apparel": (
        "Procurement Card Manual §12.3",
        "Procurement & Contract Services · 06/07/2024",
        PCARD_MANUAL,
        "Only clothing worn for identification, not suitable for everyday wear, and retained "
        "by the University can be bought with University funds. Event apparel must be turned "
        "back in after the event. Apparel Purchase Form approval is required first.",
    ),
    "pcard-gift-cards": (
        "Procurement Card Manual §12.4",
        "Procurement & Contract Services · 06/07/2024",
        PCARD_MANUAL,
        "Gift cards are only an allowable purchase for IRB approved research projects.",
    ),
    "contract-signature": (
        "Contract Services · P-Card Manual §12.5",
        "Procurement & Contract Services · retrieved Nov 2026",
        CONTRACTS,
        "No employee may sign a contract on behalf of the University without authority "
        "delegated by the President. Cardholders may sign for receipt and payment ONLY.",
    ),
    "contract-review": (
        "Contract Services",
        "Procurement & Contract Services · retrieved Nov 2026",
        CONTRACTS,
        "Event agreements and rental agreements are contracts. Initial review could take up "
        "to 5 business days. A fully executed contract must be in place before purchase.",
    ),
    "purchasing-101-contractors": (
        "Purchasing 101 handout",
        "Procurement & Contract Services · 03/2026",
        PURCHASING_101,
        "Services performed by non-corporate entities must be reviewed and approved by "
        "USM's Tax Compliance department and include a signed PSA.",
    ),
    "staked-items": (
        "Outdoor event setup guidance",
        "Posted USM guidance supplied by an RHA officer · source link to be confirmed",
        None,
        "Tents, stages, flooring, inflatables or other items requiring stakes require the "
        "approval and guidance of Event Services and Physical Plant.",
    ),
}

LEVELS = {
    1: "Published policy",
    2: "Office answer",
    3: "Organization outcome",
    4: "Officer recollection",
}

VENUES = {
    "union_complex": "Union Complex",
    "outdoor_space": "outdoor campus space",
    "residence_hall": "residence hall space",
    "campus_building": "campus building",
}

# Requirement keys and the plan facts they read. Used for telemetry and the policy catalog.
RULES = {
    "funding": ("Confirm whose money pays", ["funding_source"]),
    "register": ("Register the event in Eagle Hub", ["event_date", "scale", "venue"]),
    "org_registration": ("Organization registered for the year", ["event_date"]),
    "food": ("Food and catering approval", ["food_amount", "vendor", "funding_source"]),
    "gratuity": ("Gratuity over 20%", ["gratuity_percent", "food_amount"]),
    "tax": ("Remove quoted sales tax", ["sales_tax"]),
    "apparel": ("Event shirts", ["apparel_amount", "activities", "funding_source"]),
    "gift": ("Gift cards", ["gift_card_amount", "activities", "funding_source"]),
    "inflatable": ("Inflatable approval", ["activities", "venue"]),
    "structures": ("Tent or stage approval", ["activities", "venue"]),
    "contract": ("Vendor agreements and signatures", ["contract_terms", "activities"]),
    "performer": ("Paying a performer or speaker", ["activities"]),
    "printing": ("Printed flyers and banners", ["activities", "funding_source"]),
    "police": ("Campus police staffing", ["outside_guests", "scale"]),
}

D = Decimal

# One plain line per requirement, for the student-facing package.
SHORT = {
    "funding": "Confirm who's paying",
    "register": "Submit the Eagle Hub event form",
    "org_registration": "Re-register your org each spring",
    "gratuity": "Get gratuity to 20% or justify it",
    "tax": "Ask the vendor to remove sales tax",
    "inflatable": "Ask Event Services about the inflatable",
    "structures": "Ask Event Services about the tent or stage",
    "contract": "Send vendor agreements to Procurement",
    "performer": "Send performer details to Tax Compliance",
    "printing": "Get your flyer design approved",
    "police": "Ask LSI if police are needed",
}
SHORT_BY_VERDICT = {
    ("apparel", "NOT_WITH_FUNDS"): "Pay for the shirts another way",
    ("apparel", "ASK"): "Ask your advisor how to fund shirts",
    ("apparel", "ACTION"): "Get the Apparel Purchase Form approved",
    ("gift", "NOT_WITH_FUNDS"): "Drop gift cards or fund them another way",
    ("gift", "ASK"): "Ask your advisor how to fund prizes",
}


def short_line(r: dict, eagle: bool) -> str:
    if r["id"] == "food":
        return "Order through Eagle Dining" if eagle else "Get Eagle Dining's written release"
    return SHORT_BY_VERDICT.get((r["id"], r["verdict"])) or SHORT.get(r["id"], r["title"])


def business_days_before(day: date, n: int) -> date:
    while n > 0:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            n -= 1
    return day


def money(v) -> str:
    return format(D(v).quantize(D(".01"), rounding=ROUND_HALF_UP), ".2f")


def activities(f: QuoteFacts) -> set[str]:
    """Officer-selected activities plus those implied by quoted line items."""
    found = set(f.activities)
    if f.food_amount:
        found.add("food")
    if f.gift_card_amount:
        found.add("gift_cards")
    if f.apparel_amount and "giveaway_apparel" not in found:
        found.add("apparel")
    return found


def applicable(g: dict, f: QuoteFacts) -> bool:
    """A recorded answer applies only inside its scope and before its re-check date."""
    scope = g.get("scope") or {}
    if scope.get("venue") and f.venue and scope["venue"] != f.venue:
        return False
    if g.get("valid_until") and f.event_date and str(f.event_date) > g["valid_until"]:
        return False
    return True


def evaluate_plan(f: QuoteFacts, today: date, guidance: list[dict] | None = None):
    start = perf_counter_ns()
    acts = activities(f)
    university = f.funding_source in ("university", "unknown")
    vendor = f.vendor.name or "the vendor"
    venue = VENUES.get(f.venue or "", "the venue")
    out: list[dict] = []

    def add(key, verdict, summary, action, office, sources, **extra):
        out.append(
            {
                "id": key,
                "title": RULES[key][0],
                "verdict": verdict,
                "summary": summary,
                "action": action,
                "office": office,
                "source_ids": sources,
                "evidence_level": 1 if verdict != "ASK" else None,
                "lead_days": None,
                "lead_basis": "unknown",
                "lead_note": None,
                "due_date": None,
                "late": False,
                "amount": None,
                "money_bucket": None,
                "alternative": None,
                "note": None,
                "task_type": None,
                "depends_on": [],
                "guidance": [],
                **extra,
            }
        )

    if f.funding_source == "unknown":
        add(
            "funding",
            "ASK",
            "University purchasing rules are written for university-held funds. Your "
            "organization's own account is managed differently. Until this is confirmed, "
            "RIPPLE applies the university rules.",
            "Ask your advisor which account pays for each item.",
            "Advisor",
            ["lsi-banking", "pcard-eligibility"],
            task_type="question",
        )

    if f.location != "off_campus":
        large = f.scale == "large"
        lead = 28 if large else 14
        offices = ["Leadership & Student Involvement"]
        if f.venue == "outdoor_space":
            offices.append("Physical Plant (notified)")
        if f.venue == "residence_hall":
            offices.append("Housing & Residence Life (notified)")
        if f.venue == "union_complex":
            offices.append("Southern Miss Events (myMazevo)")
        add(
            "register",
            "ACTION",
            f"Register in Eagle Hub at least {lead // 7} weeks before a "
            f"{'larger' if large else 'smaller'} event. The form must be approved 7 days before."
            + ("" if f.scale else " Event size is unconfirmed; larger events need 4 weeks."),
            "Submit the Eagle Hub event registration form"
            + (" and book the space in myMazevo" if f.venue == "union_complex" else "")
            + ".",
            " · ".join(offices),
            ["lsi-lead-time", "lsi-registration", "lsi-offices"],
            lead_days=lead,
            lead_basis="published",
            lead_note=f"{lead // 7}-week minimum from submission (LSI)",
            task_type="official",
        )
        add(
            "org_registration",
            "INFO",
            "Your organization must be registered for the academic year the event falls in. "
            "Registration opens each spring for the next year.",
            "Re-register the organization each spring, before planning next year's events.",
            "Leadership & Student Involvement",
            ["lsi-org-registered"],
        )

    if "food" in acts and f.location != "off_campus":
        eagle = any(k in vendor.lower() for k in ("eagle dining", "aramark"))
        steps = (
            "Order through Eagle Dining catering."
            if eagle
            else f"Request Eagle Dining's written first right of refusal before using {vendor}."
        )
        if university:
            steps += (
                " Then get the Food Purchase Form signed by two people and approved by "
                "Procurement before anything is bought."
            )
        amount = (f.food_amount or D(0)) + (
            (f.food_amount or D(0)) * (f.gratuity_percent or D(0)) / D(100)
        ).quantize(D(".01"), rounding=ROUND_HALF_UP)
        add(
            "food",
            "ACTION",
            "Eagle Dining is expected for on-campus food. Outside caterers need Eagle Dining's "
            "release, and the snack policy can't be used to feed attendees."
            + (
                " Food on university funds also needs prior written approval." if university else ""
            ),
            steps,
            "Eagle Dining" + (" → Procurement (P-Card)" if university else ""),
            ["lsi-food", "food-form-aramark"] + (["pcard-food"] if university else []),
            amount=money(amount),
            money_bucket="needs_approval",
            note="An older P-Card manual (06/2024) still lists $150; the Food Purchase Form "
            "(09/2025) is the newer document.",
            task_type="official",
        )

    if (
        "food" in acts
        and f.gratuity_percent is not None
        and f.gratuity_percent > D(20)
        and f.food_amount
    ):
        excess = (f.food_amount * (f.gratuity_percent - D(20)) / D(100)).quantize(
            D(".01"), rounding=ROUND_HALF_UP
        )
        add(
            "gratuity",
            "ACTION",
            f"The quote adds {f.gratuity_percent.normalize()}% gratuity. Anything over 20% needs "
            "written justification.",
            f"Ask {vendor} to quote gratuity at 20% or less, or write the justification.",
            "Your treasurer (with the vendor)",
            ["food-form-gratuity"],
            amount=money(excess),
            task_type="preparation",
        )

    if f.sales_tax:
        add(
            "tax",
            "ACTION",
            f"The quote includes ${money(f.sales_tax)} sales tax. USM is tax-exempt.",
            f"Send {vendor} USM's tax-exemption certificate and ask for a revised quote.",
            "Your treasurer (with the vendor)",
            ["food-form-tax"],
            amount=money(f.sales_tax),
            money_bucket="avoidable",
            task_type="preparation",
        )

    if "giveaway_apparel" in acts or "apparel" in acts:
        amount = money(f.apparel_amount) if f.apparel_amount else None
        if f.funding_source == "org_account":
            add(
                "apparel",
                "ASK",
                "University apparel rules cover university funds. Your own account may be "
                "different.",
                "Confirm with your advisor what applies to shirts paid from your own account.",
                "Advisor",
                ["pcard-apparel", "lsi-banking"],
                amount=amount,
                task_type="question",
            )
        elif "giveaway_apparel" in acts:
            add(
                "apparel",
                "NOT_WITH_FUNDS",
                "Giveaway shirts don't meet the university apparel rules: clothing bought "
                "with university funds must be worn for identification and returned after "
                "the event.",
                "Decide how to handle the shirts before ordering.",
                "Your treasurer and advisor",
                ["pcard-apparel"],
                amount=amount,
                money_bucket="not_with_funds",
                alternative="Pay from your organization's own account, or make them "
                "staff/volunteer shirts collected after the event. Confirm with your advisor.",
                task_type="preparation",
            )
        else:
            add(
                "apparel",
                "ACTION",
                "Staff or volunteer shirts can qualify if they show the event name, are worn "
                "for identification, and are collected and inventoried after the event.",
                "Get the Apparel Purchase Form approved before ordering.",
                "Procurement (P-Card Administrator)",
                ["pcard-apparel"],
                amount=amount,
                money_bucket="needs_approval",
                task_type="official",
            )

    if "gift_cards" in acts:
        amount = money(f.gift_card_amount) if f.gift_card_amount else None
        if f.funding_source == "org_account":
            add(
                "gift",
                "ASK",
                "The university gift-card limit applies to the P-Card. Your own account may be "
                "different.",
                "Confirm with your advisor whether your own account can cover prizes.",
                "Advisor",
                ["pcard-gift-cards", "lsi-banking"],
                amount=amount,
                task_type="question",
            )
        else:
            add(
                "gift",
                "NOT_WITH_FUNDS",
                "Gift cards can't be bought on the P-Card except for IRB-approved research.",
                "Remove the gift cards or change how prizes are funded.",
                "Your treasurer and advisor",
                ["pcard-gift-cards"],
                amount=amount,
                money_bucket="not_with_funds",
                alternative="Drop them, or ask your advisor whether your organization's own "
                "account can fund prizes.",
                task_type="preparation",
            )

    structures = acts & {"inflatable", "tent_or_stage"}
    if structures:
        key = "inflatable" if "inflatable" in structures else "structures"
        what = "an inflatable" if key == "inflatable" else "a tent or stage"
        add(
            key,
            "ASK",
            f"Posted USM guidance says {what} needs Event Services and Physical Plant approval. "
            f"No published rule says whether it's allowed at the {venue}, or what anchoring, "
            "insurance, or notice they need.",
            f"Ask Event Services and Physical Plant whether {what} can be used at the {venue} "
            "on your date, and what they need from you and the vendor.",
            "Event Services · Physical Plant",
            ["staked-items"],
            task_type="question",
        )

    agreements = []
    if f.contract_terms:
        agreements.append(f"{vendor}'s booking terms")
    if "inflatable" in acts:
        agreements.append("the inflatable rental agreement")
    if "tent_or_stage" in acts:
        agreements.append("the tent or stage rental agreement")
    if "performer" in acts:
        agreements.append("the performer agreement")
    if agreements:
        add(
            "contract",
            "ACTION",
            "Students and cardholders can't sign vendor agreements. Procurement reviews and "
            "signs them, and it must be fully signed before anything is purchased.",
            "Email " + joined(agreements) + " to Procurement & Contract Services with the "
            "subject “Contract Review”.",
            "Procurement & Contract Services (214 Bond Hall)",
            ["contract-signature", "contract-review"],
            lead_days=5,
            lead_basis="published_business_days",
            lead_note="initial review up to 5 business days; negotiation can take longer",
            task_type="official",
            depends_on=["inflatable"] if "inflatable" in acts else [],
        )

    if "performer" in acts:
        add(
            "performer",
            "ACTION",
            "Paying an individual (a DJ, speaker, or photographer who isn't a company) needs "
            "Tax Compliance review and a signed personal services agreement (PSA).",
            "Send the performer's details to Tax Compliance and prepare the PSA.",
            "Tax Compliance · Procurement",
            ["purchasing-101-contractors"],
            task_type="official",
        )

    if "printing" in acts and university:
        add(
            "printing",
            "ACTION",
            "Printed items paid with university funds need University Communications "
            "approval before purchase.",
            "Send the design to University Communications for approval.",
            "University Communications",
            ["pcard-printing"],
            task_type="official",
        )

    if f.outside_guests or f.scale == "large":
        add(
            "police",
            "ASK",
            "UPD is notified of every event. Larger events, or events with outside guests, "
            "minors, or alcohol, may need an officer, and that has a cost.",
            "Ask LSI whether an officer is required and what it will cost.",
            "University Police (via LSI)",
            ["lsi-police"],
            evidence_level=1,
            task_type="question",
        )

    eagle = any(k in vendor.lower() for k in ("eagle dining", "aramark"))
    for r in out:
        r["short"] = short_line(r, eagle)

    # Recorded answers: level 2 (verified office answer) can settle an ASK and
    # supply a lead time. Lower levels are shown as context, never as permission.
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
                r["short"] = f"Follow {owner}{suffix} answer"
            if answer.get("lead_days") and r["lead_basis"] == "unknown":
                r["lead_days"] = answer["lead_days"]
                r["lead_basis"] = "office_answer"
                r["lead_note"] = f"{answer['lead_days']} days, per {answer['office']}"

    for r in out:
        if f.event_date and r["lead_days"]:
            due = (
                business_days_before(f.event_date, r["lead_days"])
                if r["lead_basis"] == "published_business_days"
                else f.event_date - timedelta(days=r["lead_days"])
            )
            r["due_date"] = str(due)
            r["late"] = due < today

    return {
        "requirements": out,
        "feasibility": feasibility(f, today, out),
        "telemetry_rules": len(RULES),
        "evaluation_ms": (perf_counter_ns() - start) / 1_000_000,
    }


def office_name(part: str) -> str:
    name = part.split(" (")[0].strip()
    return "Procurement & Contract Services" if name.startswith("Procurement") else name


def joined(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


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
    result = {
        "today": str(today),
        "event_date": str(f.event_date) if f.event_date else None,
        "days_until": (f.event_date - today).days if f.event_date else None,
        "required_lead_days": register["lead_days"] if register else None,
        "submit_by": register["due_date"] if register else None,
        "form_approved_by": str(f.event_date - timedelta(days=7)) if f.event_date else None,
        "earliest_feasible_date": None,
        "late": [r["id"] for r in reqs if r["late"]],
        "open_questions": [r["id"] for r in reqs if r["verdict"] == "ASK"],
        "not_with_funds": [r["id"] for r in reqs if r["verdict"] == "NOT_WITH_FUNDS"],
        "offices": offices,
        "money": {k: money(v) for k, v in buckets.items()},
    }
    if not f.event_date:
        result["status"] = "INCOMPLETE"
        result["headline"] = "Add an event date to see what it takes and by when."
    elif register and result["days_until"] < register["lead_days"]:
        result["status"] = "NOT_FEASIBLE_AS_PLANNED"
        result["earliest_feasible_date"] = str(today + timedelta(days=register["lead_days"]))
        result["headline"] = (
            f"{result['days_until']} days is shorter than LSI's "
            f"{register['lead_days'] // 7}-week minimum for a "
            f"{'larger' if f.scale == 'large' else 'smaller'} event."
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
