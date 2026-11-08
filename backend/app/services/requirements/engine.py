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
# The LSI Policy, Procedures and Guidelines Manual is a download linked from this page.
LSI_POLICIES = "https://usm.campusgroups.com/lsi/forms-and-policies/"
LSI_ADVISORS = "https://usm.campusgroups.com/lsi/advisor-resources/"
EAGLE_HUB = "https://usm.campusgroups.com/"
SGA_SOF = "https://www.southernmisssga.org/new-page-26"
SNACK_POLICY = "https://usm.policystat.com/policy/18618776/latest"
CATERING_POLICY = "https://usm.policystat.com/policy/18618772/latest"
PCARD_MANUAL = (
    "https://www.usm.edu/procurement-contract-services/_documents/pcard_manual_06072024.pdf"
)
FOOD_FORM = "https://www.usm.edu/procurement-contract-services/_documents/foodpurchaseformupdated9072025.pdf"
CONTRACTS = "https://www.usm.edu/procurement-contract-services/contract-services-0.php"
PURCHASING_101 = (
    "https://www.usm.edu/procurement-contract-services/_documents/purchasing101handout.pdf"
)

PPM = "LSI Policy, Procedures and Guidelines Manual"
PPM_VERSION = "Leadership & Student Involvement · updated May 13, 2026"
POLICYSTAT_VERSION = "USM PolicyStat · USM sign-in required · quoted by an RHA officer, Nov 2026"
SGA_VERSION = "Southern Miss SGA · Student Organizational Funding page · retrieved Nov 2026"

# Level 1 evidence: published USM sources. Passages are short excerpts of the
# documents, retrieved November 2026. They are pointers to the source, not a
# substitute for reading it.
CITATIONS = {
    "lsi-lead-time": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "Smaller scale events require at least a 2-week lead time and larger scale events "
        "at least a 4-week lead time from submission to the event. All event form "
        "information must be complete and approved at least one week (7 days) before the event.",
    ),
    "ppm-special-event": (
        f"{PPM}: Request Space on Campus",
        PPM_VERSION,
        LSI_POLICIES,
        "Event requests for smaller events, tabling, and group meetings are due two (2) weeks "
        "– 14 days in advance of the requested event date and the event form must be approved "
        "at least 1 week (7 days) before the event date. Events that are considered “special "
        "events” (i.e., more than 100 people in attendance, people from outside the "
        "university in attendance, or events where money is collected, or alcohol is served) "
        "should be booked at least four (4) weeks from the expected event date.",
    ),
    "ppm-space-booking": (
        f"{PPM}: Helpful Hints",
        PPM_VERSION,
        LSI_POLICIES,
        "Note: The Eagle Hub form is the event request, not the booking for spaces. The "
        "organization will still need to book all event spaces through the respective venue.",
    ),
    "ppm-appeal": (
        f"{PPM}: Time, Place, and Manner",
        PPM_VERSION,
        LSI_POLICIES,
        "When the activity is not approved, the sponsoring organization may make an appeal to "
        "the Dean of Students. This may be done by making a request in writing within 24 hours "
        "after the original approval is denied.",
    ),
    "lsi-registration": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "All on campus events for student organizations must be registered through the "
        "Eagle Hub event registration form. Union Complex spaces are also booked in myMazevo.",
    ),
    "lsi-faq-event-form": (
        "Leadership & Student Involvement FAQs",
        "LSI · page undated, retrieved Nov 2026",
        LSI_FAQ,
        "Yes, student organization must submit event forms for all events, meetings, and "
        "activities.",
    ),
    "eaglehub-notice": (
        "Notice on the Eagle Hub event form",
        "Eagle Hub · USM sign-in required · seen by an RHA officer, Nov 2026",
        EAGLE_HUB,
        "Attention: Student Orgs must submit events to Eagle Hub at least two weeks in advance.",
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
    "ppm-catering": (
        f"{PPM}: Helpful Hints",
        PPM_VERSION,
        LSI_POLICIES,
        "All on-campus events are required to use Eagle Dining for catering services and to "
        "adhere to the University snack policy.",
    ),
    "catering-policy": (
        "University Catering Policy (PolicyStat 18618772)",
        POLICYSTAT_VERSION,
        CATERING_POLICY,
        "All on-campus events shall use Eagle Dining for their catering needs. University "
        "departments and organizations cannot use university funds to purchase food from "
        "off-campus vendors for events held on the Hattiesburg and Gulf Park campuses. … "
        "Auxiliary Services reserves the right to grant exceptions to the policy when "
        "necessary and will provide approval in writing.",
    ),
    "lsi-snack": (
        "Leadership & Student Involvement FAQs",
        "LSI · page undated, retrieved Nov 2026",
        LSI_FAQ,
        "For food costs under $200, student organizations may utilize the University Snack "
        "Policy. This policy is only to be used for events or meetings exclusively for your "
        "group. If you are serving food to guests that are not members of your student "
        "organization, you must use Eagle Dining's catering services.",
    ),
    "snack-meetings": (
        "University Snack Policy (PolicyStat 18618776): Meetings",
        POLICYSTAT_VERSION,
        SNACK_POLICY,
        "All Registered student organizations and departments are allowed to bring in snack "
        "food and beverages not totaling more than $200.00 to organizational and departmental "
        "meetings. … *Delivery by vendor to organization/department meeting required [for "
        "pizza and sandwiches]. … The use of appliances that require an electrical supply "
        "(coffeepots, crock pots) is not permitted. No food preparation is allowed in meeting "
        "rooms on campus.",
    ),
    "snack-locations": (
        "University Snack Policy (PolicyStat 18618776): Location Limitations",
        POLICYSTAT_VERSION,
        SNACK_POLICY,
        "No food products can be distributed (sold, given away, sampled, etc.) near a food "
        "service operation, food kiosk, or directly adjacent to a facility containing a food "
        "service operation or food kiosk. Prohibited areas to include the following: Thad "
        "Cochran Center and surrounding space; RC Cook Union and surrounding space …",
    ),
    "snack-bake-sales": (
        "University Snack Policy (PolicyStat 18618776): Small Bake Sales",
        POLICYSTAT_VERSION,
        SNACK_POLICY,
        "Snack Policy food products may be sold on campus by student organizations … pizza, "
        "sandwiches, and drinks may not be sold. The products must be individually wrapped "
        "for sale. No portioning at the point of sale is allowed.",
    ),
    "snack-donated": (
        "University Snack Policy (PolicyStat 18618776): Giving Away of a Donated Product",
        POLICYSTAT_VERSION,
        SNACK_POLICY,
        "Donated food products are allowed from off-campus vendors under the following "
        "circumstances: The product is not resold by the receiving organization, and guests "
        "are not required to make a purchase … The food product is donated by a licensed food "
        "service professional. The donating vendor signs the charitable sales contractual "
        "service agreement … The product is delivered fully prepared, and completely "
        "distributed to guests within two hours of delivery.",
    ),
    "snack-donated-resale": (
        "University Snack Policy (PolicyStat 18618776): Resale of a Donated Product",
        POLICYSTAT_VERSION,
        SNACK_POLICY,
        "One hundred percent of the total proceeds will be remitted to a charity, a "
        "University Foundation account or the organization's national office (for charitable "
        "purposes only). … Student organizations must turn in the completed charitable sales "
        "contractual service agreement to Student Activities Box #5067.",
    ),
    "ppm-food-safety": (
        f"{PPM}: Time, Place, and Manner",
        PPM_VERSION,
        LSI_POLICIES,
        "For groups that plan to prepare food themselves for an event, a person should be on "
        "site for the event and identified as Food Safety certified. Reach out to LSI for any "
        "questions on this process.",
    ),
    "ppm-academic-space": (
        f"{PPM}: Request Space on Campus",
        PPM_VERSION,
        LSI_POLICIES,
        "Meetings or events held in an academic building on campus must have ABSOLUTELY NO "
        "AMPLIFIED SOUND OR FOOD/DRINK as per the Registrar’s Office.",
    ),
    "ppm-noise": (
        f"{PPM}: Time, Place, and Manner",
        PPM_VERSION,
        LSI_POLICIES,
        "It shall be a violation of the University Noise Policy for any person to play, use or "
        "operate any device for reproducing or amplifying sound on university property if the "
        "sound generated is audible at 50 feet from the device producing the sound.",
    ),
    "ppm-upd-money": (
        f"{PPM}: Time, Place, and Manner",
        PPM_VERSION,
        LSI_POLICIES,
        "All events where exchange of money is present require the sponsoring group to pay "
        "for a UPD officer before the event can be approved.",
    ),
    "advisor-upd-cost": (
        "LSI Advisor Manual",
        "Leadership & Student Involvement · retrieved Nov 2026",
        LSI_ADVISORS,
        "If police officers are required for the event, they must be paid for in cash, "
        "cashier’s check or money order at UPD. The cost is $112 an hour with a three-hour "
        "minimum.",
    ),
    "lsi-police": (
        "Booking Spaces for Events (LSI)",
        "Leadership & Student Involvement · page undated, retrieved Nov 2026",
        LSI_BOOKING,
        "UPD will be notified of all student organization events held on campus. Larger "
        "events or events with outside guests, minors, or alcohol may need an officer. "
        "There is a cost associated with this step.",
    ),
    "ppm-advertising": (
        f"{PPM}: Time, Place, and Manner",
        PPM_VERSION,
        LSI_POLICIES,
        "Events cannot be advertised until UPD has been paid (when applicable), the event has "
        "been approved, and the location has been secured. Then, all advertising material and "
        "media must have the sponsoring student organization displayed within the material. "
        "Any printed materials may only be placed in locations designated in the University "
        "Sign Policy.",
    ),
    "ppm-raffles": (
        f"{PPM}: Fundraising Policy",
        PPM_VERSION,
        LSI_POLICIES,
        "Raffles, lotteries and similar activities and terminology are prohibited on campus. "
        "Absolutely no gambling activities, terminology or events are allowed on campus by "
        "student organizations.",
    ),
    "ppm-fundraising": (
        f"{PPM}: Helpful Hints",
        PPM_VERSION,
        LSI_POLICIES,
        "Fundraising on campus must have an educational or philanthropic benefit and cannot "
        "compete with any existing campus vendors (Eagle Dining or Barnes and Noble).",
    ),
    "ppm-movies": (
        f"{PPM}: Movie/Film Viewing Policy",
        PPM_VERSION,
        LSI_POLICIES,
        "Public showings of such audiovisual works will only be permitted to be shown on "
        "campus when the student organization can provide that they have purchased the "
        "licensing rights to view the film on campus during an event or obtained approval to "
        "view the film from the publishing company directly. … LSI uses swank as its vendor "
        "when procuring movie rights.",
    ),
    "lsi-printing": (
        "Leadership & Student Involvement FAQs",
        "LSI · page undated, retrieved Nov 2026",
        LSI_FAQ,
        "All student organizations are allotted 200 pages for printing each academic year. To "
        "print through LSI, submit a request through the LSI Service Form. Please allow 24-48 "
        "hours for your request to be completed. Prints may only be 8.5x11 inches.",
    ),
    "lsi-banking": (
        "Leadership & Student Involvement FAQs",
        "LSI · page undated, retrieved Nov 2026",
        LSI_FAQ,
        "LSI does not manage or set up bank accounts or banking information for student "
        "organizations. Funding is offered through SGA Student Organization Funding.",
    ),
    "lsi-sof": (
        "Leadership & Student Involvement FAQs",
        "LSI · page undated, retrieved Nov 2026",
        LSI_FAQ,
        "SGA offers funding through Student Organization Funding (SOF). Applications for SOFs "
        "open on the first day of each semester and close after one month.",
    ),
    "sof-apply": (
        "Student Organizational Funding (SGA)",
        SGA_VERSION,
        SGA_SOF,
        "August 24–28: Mandatory Informational Meetings. September 1: Funding Applications "
        "Open. October 1: Funding Applications Close. … Attendance at mandatory informational "
        "meetings is required in order to receive any Student Organizational Funding.",
    ),
    "sof-reimburse": (
        "Student Organizational Funding (SGA)",
        SGA_VERSION,
        SGA_SOF,
        "BSU and Wesley are considered off‑campus locations. Any expenses associated with "
        "these locations must be processed as reimbursements, not paid upfront. Student "
        "organizations may only be reimbursed through their Advisor. … If University "
        "Resources are not used, the initial cost must be covered by the organization’s "
        "advisor or sponsoring department. … When University Resources are used, those costs "
        "should be covered upfront through funding.",
    ),
    "sof-fror": (
        "Student Organizational Funding (SGA)",
        SGA_VERSION,
        SGA_SOF,
        "A First Right of Refusal (FROR) form must be attached to your funding application "
        "ONLY if Eagle Dining cannot provide the requested items. If Eagle Dining issues an "
        "FROR, please email SGA to notify us.",
    ),
    "sof-snacks": (
        "Student Organizational Funding (SGA)",
        SGA_VERSION,
        SGA_SOF,
        "The $200 snack policy only applies to snacks purchased through Eagle Dining and ONLY "
        "for non‑event purposes.",
    ),
    "sof-ads": (
        "Student Organizational Funding (SGA)",
        SGA_VERSION,
        SGA_SOF,
        "All event advertisements must include the following disclaimer: “This activity/event "
        "is open to all students at the University of Southern Mississippi.”",
    ),
    "sof-closeout": (
        "Student Organizational Funding (SGA)",
        SGA_VERSION,
        SGA_SOF,
        "No purchases will be made after the date of the event. Copies of all receipts from "
        "purchases made with the grant funding must be submitted to the SGA Advisor no more "
        "than two weeks following the event. A brief report on the event describing the "
        "event’s successes and including pictures must be submitted to the SGA Advisor and "
        "Chief Justice no more than two weeks following the event.",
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
    "lawn-inflatables": (
        "USM policy on lawn space (PolicyStat 16419411)",
        "USM PolicyStat · USM sign-in required · quoted by an RHA officer, Nov 2026",
        "https://usm.policystat.com/policy/16419411/latest",
        "Lawn space may only be utilized for inflatables under the supervision/approval of "
        "Physical Plant.",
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
    "academic_building": "academic building",
    "campus_building": "campus building",
}
# The Snack Policy bans handing out non-Eagle Dining food in and around these buildings.
DINING_ADJACENT = {"Thad Cochran Center", "RC Cook Union"}

# Requirement keys and the plan facts they read. Used for telemetry and the policy catalog.
RULES = {
    "funding": ("Confirm whose money pays", ["funding_source"]),
    "register": (
        "Register the event in Eagle Hub",
        ["event_date", "attendee_count", "scale", "outside_guests", "money_collected", "venue"],
    ),
    "org_registration": ("Organization registered for the year", ["event_date"]),
    "food": (
        "Food and catering",
        ["food_amount", "food_source", "vendor", "funding_source", "members_only", "venue_name"],
    ),
    "gratuity": ("Gratuity over 20%", ["gratuity_percent", "food_amount"]),
    "tax": ("Remove quoted sales tax", ["sales_tax"]),
    "apparel": ("Event shirts", ["apparel_amount", "activities", "funding_source"]),
    "gift": ("Gift cards", ["gift_card_amount", "activities", "funding_source"]),
    "inflatable": ("Inflatable approval", ["activities", "venue"]),
    "structures": ("Tent or stage approval", ["activities", "venue"]),
    "contract": ("Vendor agreements and signatures", ["contract_terms", "activities"]),
    "performer": ("Paying a performer or speaker", ["activities", "funding_source"]),
    "sound": ("Amplified sound outdoors", ["activities", "venue"]),
    "printing": ("Printed flyers and banners", ["activities", "funding_source"]),
    "police": (
        "Campus police",
        ["outside_guests", "scale", "attendee_count", "money_collected", "alcohol"],
    ),
    "academic_space": ("Food and sound in academic buildings", ["venue", "activities"]),
    "raffle": ("Raffles and drawings", ["activities"]),
    "movie": ("Movie license", ["activities"]),
    "bake_sale": ("Bake sale rules", ["activities", "venue_name"]),
    "advertising": ("Advertising your event", ["funding_source", "activities"]),
    "sga_funding": ("SGA funding approval", ["funding_source"]),
    "sga_reimburse": (
        "Paying outside vendors with SGA funds",
        ["funding_source", "activities", "location"],
    ),
    "sga_closeout": ("Receipts and report for SGA", ["funding_source", "event_date"]),
}

D = Decimal
UPD_COST = D("336.00")  # $112 an hour, three-hour minimum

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
    "academic_space": "No food or sound in academic buildings",
    "raffle": "Raffles aren't allowed on campus",
    "movie": "Buy the movie license",
    "bake_sale": "Wrap every bake sale item",
    "advertising": "Advertise only after Eagle Hub approves",
    "sga_funding": "Confirm SGA approved this funding",
    "sga_reimburse": "Have your advisor pay outside vendors",
    "sga_closeout": "Send SGA receipts and a report",
}
SHORT_BY_VERDICT = {
    ("apparel", "NOT_WITH_FUNDS"): "Pay for the shirts another way",
    ("apparel", "ASK"): "Ask your advisor how to fund shirts",
    ("apparel", "ACTION"): "Get the Apparel Purchase Form approved",
    ("gift", "NOT_WITH_FUNDS"): "Drop gift cards or fund them another way",
    ("gift", "ASK"): "Ask your advisor how to fund prizes",
    ("food", "NOT_WITH_FUNDS"): "Switch the food to Eagle Dining",
    ("food", "NOT_ALLOWED"): "No food handouts here",
    ("food", "ASK"): "Ask LSI about food your members make",
    ("contract", "ASK"): "Ask your advisor who signs agreements",
    ("police", "ACTION"): "Pay for a UPD officer",
    ("police", "ASK"): "Ask LSI if police are needed",
    ("bake_sale", "NOT_ALLOWED"): "Move the bake sale away from dining",
}
FOOD_SHORT = {
    "eagle_dining": "Order through Eagle Dining",
    "caterer": "Get Eagle Dining's written release",
    "donated": "Get the donor's charitable agreement signed",
    "homemade": "Have a Food Safety–certified person there",
    "snacks": "Keep meeting snacks under $200",
    "university_offcampus": "Get the Food Purchase Form approved",
}


def short_line(r: dict) -> str:
    if r["id"] == "food" and r["verdict"] == "ACTION":
        return FOOD_SHORT.get(r.get("food_route") or "", "Order through Eagle Dining")
    if r["id"] in ("inflatable", "structures") and r["verdict"] == "ASK":
        # Name the first office that decides, e.g. "Ask Physical Plant about the inflatable".
        office = r["office"].split(" · ")[0]
        return (
            f"Ask {office} about the {'inflatable' if r['id'] == 'inflatable' else 'tent or stage'}"
        )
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


def is_eagle(name: str | None) -> bool:
    return any(k in (name or "").lower() for k in ("eagle dining", "aramark"))


def food_route(f: QuoteFacts) -> str | None:
    """Where the food comes from: what the officer said, else what the vendor implies."""
    if f.food_source:
        return f.food_source
    if is_eagle(f.vendor.name):
        return "eagle_dining"
    return "caterer" if f.vendor.name else None


def special_reasons(f: QuoteFacts) -> list[str]:
    """Why LSI counts this as a "special event" that needs four weeks (manual, May 2026)."""
    reasons = []
    if f.attendee_count is not None and f.attendee_count > 100:
        reasons.append("more than 100 people")
    elif f.attendee_count is None and f.scale == "large":
        reasons.append("a larger event")
    if f.outside_guests:
        reasons.append("guests from outside the university")
    if f.money_collected:
        reasons.append("money collected")
    if f.alcohol:
        reasons.append("alcohol")
    return reasons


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
    university = f.funding_source in ("university", "sga", "unknown")
    sga = f.funding_source == "sga"
    own = f.funding_source == "org_account"
    on_campus = f.location != "off_campus"
    vendor = f.vendor.name or "the vendor"
    eagle_vendor = is_eagle(f.vendor.name)
    venue = VENUES.get(f.venue or "", "the venue")
    near_dining = on_campus and f.venue_name in DINING_ADJACENT
    route = food_route(f) if "food" in acts else None
    academic = on_campus and f.venue == "academic_building"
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

    # Every event needs the Eagle Hub form; LSI's lead times depend on what kind of event it is.
    reasons = special_reasons(f)
    if on_campus:
        lead = 28 if reasons else 14
        sized = bool(reasons) or f.attendee_count is not None or f.scale is not None
        offices = ["Leadership & Student Involvement"]
        booking = {
            "union_complex": " Then book the space in myMazevo.",
            "outdoor_space": " Then reserve the lawn or field with whoever manages it (most "
            "are booked through the Union in myMazevo; Payne Center spaces through Campus "
            "Recreation).",
            "residence_hall": " Housing & Residence Life will contact you about the space.",
            "academic_building": " Note the room on the form and LSI will help book it.",
            "campus_building": " Then book the room with the building that manages it.",
        }.get(f.venue or "", " Then book the space with the venue.")
        if f.venue == "outdoor_space":
            offices.append("Physical Plant (notified)")
        if f.venue == "residence_hall":
            offices.append("Housing & Residence Life")
        if f.venue == "union_complex":
            offices.append("Southern Miss Events (myMazevo)")
        add(
            "register",
            "ACTION",
            (
                f"LSI treats this as a special event ({joined(reasons)}), so the Eagle Hub form "
                "is due 4 weeks ahead."
                if reasons
                else "The Eagle Hub form is due at least 2 weeks ahead."
            )
            + " It must be approved 7 days before the event."
            + (
                ""
                if sized
                else " How many people is still unknown: more than 100 makes it a special "
                "event that needs 4 weeks."
            ),
            "Submit the Eagle Hub event form." + booking,
            " · ".join(offices),
            ["ppm-special-event", "lsi-registration", "ppm-space-booking"]
            + (["lsi-offices"] if f.venue in ("outdoor_space", "residence_hall") else []),
            lead_days=lead,
            lead_basis="published",
            lead_note=f"{lead // 7}-week minimum from submission (LSI)",
            note="The Eagle Hub form is the request, not the booking. If a campus partner "
            "says no, you can appeal to the Dean of Students in writing within 24 hours.",
            special_reasons=reasons,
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
    else:
        add(
            "register",
            "ACTION",
            "LSI requires an Eagle Hub event form for every event, meeting, and activity, "
            "including off-campus ones. Eagle Hub asks for events at least two weeks ahead.",
            "Submit the Eagle Hub event form.",
            "Leadership & Student Involvement",
            ["lsi-faq-event-form", "eaglehub-notice"],
            lead_days=14,
            lead_basis="published",
            lead_note="2 weeks ahead (Eagle Hub)",
            special_reasons=[],
            task_type="official",
        )

    def no_handouts(key: str, what: str):
        add(
            key,
            "NOT_ALLOWED",
            f"The Snack Policy bans selling, giving away, or sampling {what} in or around "
            f"the {f.venue_name}, because campus dining operates there.",
            f"Move the {what} away from the {f.venue_name}.",
            "Auxiliary Services · Leadership & Student Involvement",
            ["snack-locations"],
            alternative="Pick a spot away from campus dining, such as a lawn or a residence "
            "hall, or order from Eagle Dining.",
        )

    # Food: Eagle Dining caters on campus; university money can't buy outside food for it.
    food_amount = f.food_amount or D(0)
    quote_food = route == "caterer" or (route == "eagle_dining" and eagle_vendor)
    with_gratuity = food_amount + (
        (food_amount * (f.gratuity_percent or D(0)) / D(100)).quantize(
            D(".01"), rounding=ROUND_HALF_UP
        )
        if quote_food
        else D(0)
    )
    food_cost = money(with_gratuity) if f.food_amount else None
    snacks_ok = f.members_only and (f.food_amount is None or f.food_amount <= D(200))
    university_food_ok = False
    if academic and ("food" in acts or "bake_sale" in acts or "performer" in acts):
        problems = [
            *(["food or drink"] if "food" in acts or "bake_sale" in acts else []),
            *(["amplified sound"] if "performer" in acts else []),
        ]
        add(
            "academic_space",
            "NOT_ALLOWED",
            "Academic buildings allow no food or drink and no amplified sound "
            "(Registrar's Office).",
            f"Drop the {joined(problems)}, or move the event.",
            "Registrar's Office · Leadership & Student Involvement",
            ["ppm-academic-space"],
            alternative="Hold it in a Union, residence hall, or outdoor space instead.",
        )
    elif "food" in acts and not on_campus:
        # Off campus there's no Eagle Dining rule. SGA reimburses off-campus costs through the
        # advisor (see sga_reimburse); other university money needs the Food Purchase Form.
        if university and not sga:
            add(
                "food",
                "ACTION",
                "Off campus, Eagle Dining isn't required. Food bought with university money "
                "still needs prior written approval.",
                "Get the Food Purchase Form signed by two people and approved by Procurement "
                "before buying food.",
                "Procurement (P-Card)",
                ["pcard-food"],
                amount=food_cost,
                money_bucket="needs_approval",
                food_route="university_offcampus",
                task_type="official",
            )
            university_food_ok = True
    elif "food" in acts and not ("bake_sale" in acts and route is None):
        if route in ("donated", "homemade") and near_dining and not f.members_only:
            no_handouts("food", "food that isn't from Eagle Dining")
        elif route == "donated":
            add(
                "food",
                "ACTION",
                "Donated food is allowed when a licensed food business donates it, it arrives "
                "fully prepared, guests don't have to buy anything, and it's all served "
                "within two hours of delivery."
                + (
                    " If you sell it, every dollar must go to a charity, a University "
                    "Foundation account, or your national office."
                    if f.money_collected
                    else ""
                ),
                "Have the donor sign the charitable sales contractual service agreement (no "
                "payment or ads; you can thank them on programs or T-shirts), and turn it in "
                "to Student Activities, Box #5067.",
                "Student Activities (Box #5067)",
                ["snack-donated"] + (["snack-donated-resale"] if f.money_collected else []),
                title="Donated food",
                food_route="donated",
                task_type="official",
            )
        elif route == "homemade":
            if f.members_only:
                add(
                    "food",
                    "ACTION",
                    "When your group makes its own food for an event, a Food Safety–certified "
                    "person must be on site. Meeting rooms allow no cooking and no crock pots "
                    "or coffeepots.",
                    "Name a Food Safety–certified member who'll be there, and ask LSI if you "
                    "have questions about the process.",
                    "Leadership & Student Involvement",
                    ["ppm-food-safety", "snack-meetings"],
                    title="Food your members make",
                    food_route="homemade",
                    task_type="preparation",
                )
            else:
                add(
                    "food",
                    "ASK",
                    "LSI's manual allows food your group makes if a Food Safety–certified "
                    "person is on site, but LSI's FAQ says food for guests who aren't members "
                    "must come from Eagle Dining. The two don't settle it for this event.",
                    "Ask LSI whether you can serve food your members make to non-members, "
                    "and who must be on site.",
                    "Leadership & Student Involvement",
                    ["ppm-food-safety", "lsi-snack"],
                    title="Food your members make",
                    task_type="question",
                )
        elif route != "eagle_dining" and snacks_ok:
            if sga:
                add(
                    "food",
                    "NOT_WITH_FUNDS",
                    "SGA funding covers the $200 snack policy only for snacks bought through "
                    "Eagle Dining, and not for events.",
                    "Order the snacks through Eagle Dining, or pay from your own account.",
                    "SGA (Chief Justice)",
                    ["sof-snacks"],
                    title="Meeting snacks",
                    amount=food_cost,
                    money_bucket="not_with_funds",
                    alternative="Order through Eagle Dining, or use your organization's own "
                    "account for snacks under $200.",
                    task_type="preparation",
                )
            else:
                add(
                    "food",
                    "ACTION",
                    "For meetings or events only for your members, you can bring in up to $200 "
                    "of approved snacks (like chips, cookies, fruit, pizza, sandwiches, and "
                    "soda) instead of using Eagle Dining."
                    + (
                        " Food on university money also needs prior written approval."
                        if university
                        else ""
                    ),
                    "Keep it under $200 and on the approved list. Pizza and sandwiches must be "
                    "delivered by the vendor. No crock pots or coffeepots, no cooking in the "
                    "room, and clean up after."
                    + (" Get the Food Purchase Form approved before buying." if university else ""),
                    "Your organization" + (" → Procurement (P-Card)" if university else ""),
                    ["lsi-snack", "snack-meetings"] + (["pcard-food"] if university else []),
                    title="Meeting snacks",
                    amount=food_cost,
                    money_bucket="needs_approval" if university else None,
                    food_route="snacks",
                    task_type="official" if university else "preparation",
                )
                university_food_ok = university
        elif route == "caterer":
            if university:
                add(
                    "food",
                    "NOT_WITH_FUNDS",
                    "USM's Catering Policy doesn't allow university money to buy food from an "
                    "off-campus vendor for an event on campus. Eagle Dining caters all "
                    "on-campus events." + (" SGA funding is university money." if sga else ""),
                    f"Switch the food to Eagle Dining, or pay {vendor} another way.",
                    "Eagle Dining · Auxiliary Services",
                    ["catering-policy", "ppm-catering", "food-form-aramark"]
                    + (["sof-fror"] if sga else []),
                    amount=food_cost,
                    money_bucket="not_with_funds",
                    alternative=f"Order from Eagle Dining instead. {vendor} can be used only "
                    "if Eagle Dining declines in writing (a first right of refusal), and "
                    "university money then also needs Auxiliary Services' written exception."
                    + (" If Eagle Dining issues one, email SGA." if sga else ""),
                    task_type="preparation",
                )
            else:
                add(
                    "food",
                    "ACTION",
                    "Eagle Dining caters all on-campus events. Using another caterer needs "
                    "Eagle Dining's written release (a first right of refusal) first.",
                    f"Ask Eagle Dining for a written first right of refusal before booking "
                    f"{vendor}.",
                    "Eagle Dining",
                    ["catering-policy", "lsi-food"],
                    amount=food_cost,
                    money_bucket="needs_approval",
                    food_route="caterer",
                    task_type="official",
                )
        elif own:
            # Campus dining with the organization's own money: LSI's expectation is met,
            # no release is needed, and the university's food purchase approval doesn't apply.
            add(
                "food",
                "ACTION",
                "Eagle Dining is the expected caterer for on-campus events, so no release is "
                "needed. Your organization pays with its own funds.",
                "Place the catering order with Eagle Dining.",
                "Eagle Dining",
                ["catering-policy", "lsi-food"],
                title="Catering order with Eagle Dining",
                amount=food_cost,
                food_route="eagle_dining",
                note=None if route else "Tell RIPPLE if the food comes from somewhere else.",
                task_type="preparation",
            )
        else:
            add(
                "food",
                "ACTION",
                "Eagle Dining caters on-campus events."
                + (
                    " SGA pays university resources like Eagle Dining up front from your "
                    "approved funding."
                    if sga
                    else " Food on university money also needs prior written approval."
                ),
                "Order through Eagle Dining's catering site with your usm.edu email."
                + (
                    ""
                    if sga
                    else " Then get the Food Purchase Form signed by two people and approved "
                    "by Procurement before the order is final."
                ),
                "Eagle Dining" + ("" if sga else " → Procurement (P-Card)"),
                ["catering-policy", "ppm-catering"]
                + (["sof-reimburse"] if sga else ["food-form-aramark", "pcard-food"]),
                amount=food_cost,
                money_bucket="needs_approval",
                food_route="eagle_dining",
                note=None if route else "Tell RIPPLE if the food comes from somewhere else.",
                task_type="official",
            )
            university_food_ok = True

    if "bake_sale" in acts and on_campus and not academic:
        if near_dining:
            no_handouts("bake_sale", "bake sale items")
        else:
            add(
                "bake_sale",
                "ACTION",
                "Student organizations can sell Snack Policy items if each one is individually "
                "wrapped. No pizza, sandwiches, or drinks, and no slicing or serving from a "
                "tray. Fundraising must have an educational or charitable purpose and can't "
                "compete with Eagle Dining.",
                "Wrap every item individually before the sale, and leave out pizza, "
                "sandwiches, and drinks.",
                "Your organization",
                ["snack-bake-sales", "ppm-fundraising"],
                task_type="preparation",
            )

    # Gratuity and tax rules come from the university's Food Purchase Form and tax exemption,
    # so they matter only for quote lines that university money can actually pay.
    if (
        "food" in acts
        and university_food_ok
        and quote_food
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

    staff_shirts = (
        university and "apparel" in acts and "giveaway_apparel" not in acts and f.apparel_amount
    )
    if f.sales_tax and university and ((university_food_ok and quote_food) or staff_shirts):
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
        if own:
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
        if own:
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

    if "raffle" in acts and on_campus:
        add(
            "raffle",
            "NOT_ALLOWED",
            "LSI's manual bans raffles, lotteries, and anything similar on campus, including "
            "the words themselves.",
            "Take the raffle out of the plan.",
            "Leadership & Student Involvement",
            ["ppm-raffles"],
            alternative="Ask LSI how you can give out prizes. Anything that works like a "
            "raffle or a lottery is banned too.",
        )

    structures = acts & {"inflatable", "tent_or_stage"}
    if structures and "inflatable" in structures and f.venue == "outdoor_space":
        # USM policy names Physical Plant for inflatables on lawn space. It doesn't say whether
        # your inflatable is approved, what they need, or how far ahead, so it's still a question.
        add(
            "inflatable",
            "ASK",
            "USM policy says lawn space may be used for inflatables only under Physical Plant's "
            "supervision and approval. It doesn't say what they need from you or how far ahead.",
            "Ask Physical Plant to approve and supervise the inflatable on the lawn for your date, "
            "and what they need from you and the vendor.",
            "Physical Plant",
            ["lawn-inflatables"],
            task_type="question",
        )
    elif structures:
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
    if f.contract_terms and not eagle_vendor:
        agreements.append(f"{vendor}'s booking terms")
    if "inflatable" in acts:
        agreements.append("the inflatable rental agreement")
    if "tent_or_stage" in acts:
        agreements.append("the tent or stage rental agreement")
    if "performer" in acts:
        agreements.append("the performer agreement")
    if agreements and own:
        add(
            "contract",
            "ASK",
            "University contract rules cover agreements paid with university money. Your own "
            "account may be handled differently.",
            f"Ask your advisor who reviews and signs {joined(agreements)} when your own account "
            "pays.",
            "Advisor",
            ["contract-signature", "lsi-banking"],
            task_type="question",
        )
    elif agreements:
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

    if "performer" in acts and university:
        add(
            "performer",
            "ACTION",
            "Paying an individual (a DJ, speaker, or photographer who isn't a company) with "
            "university money needs Tax Compliance review and a signed personal services "
            "agreement (PSA).",
            "Send the performer's details to Tax Compliance and prepare the PSA.",
            "Tax Compliance · Procurement",
            ["purchasing-101-contractors"],
            task_type="official",
        )
    if "performer" in acts and on_campus and f.venue == "outdoor_space":
        add(
            "sound",
            "INFO",
            "Amplified sound that can be heard 50 feet away breaks the Noise Policy unless "
            "it's approved for your event.",
            "List your sound needs (DJ, speakers, times) on the Eagle Hub form.",
            "Leadership & Student Involvement",
            ["ppm-noise"],
        )

    if "movie" in acts and on_campus:
        add(
            "movie",
            "ACTION",
            "Showing a movie at an event needs public performance rights. LSI allows it only "
            "when you've bought the license or have the studio's written permission.",
            "Buy the public performance license before the event (LSI uses Swank Motion "
            "Pictures), and keep the receipt.",
            "Swank Motion Pictures (LSI's vendor)",
            ["ppm-movies"],
            task_type="preparation",
        )

    if "printing" in acts and university:
        add(
            "printing",
            "ACTION",
            "Printed items paid with university funds need University Communications "
            "approval before purchase.",
            "Send the design to University Communications for approval.",
            "University Communications",
            ["pcard-printing", "lsi-printing"],
            alternative="Use LSI's free printing instead: 200 pages a year per organization, "
            "8.5×11 only, requested on the LSI Service Form (allow 24–48 hours).",
            task_type="official",
        )

    # Campus police: required when money changes hands; otherwise a question for big events.
    upd = (
        "$112 an hour with a three-hour minimum ($336), paid at UPD in cash, cashier's check, "
        "or money order"
    )
    if on_campus and f.money_collected:
        add(
            "police",
            "ACTION",
            "Money changes hands at this event, so LSI requires you to pay for a UPD officer "
            "before the event can be approved.",
            f"Book and pay for a UPD officer: {upd}.",
            "University Police (UPD)",
            ["ppm-upd-money", "advisor-upd-cost"],
            title="Campus police officer",
            amount=money(UPD_COST),
            lead_days=7,
            lead_basis="published",
            lead_note="paid before the Eagle Hub form is approved, 7 days before the event",
            task_type="official",
        )
    elif on_campus and "bake_sale" in acts:
        add(
            "police",
            "ASK",
            "LSI's manual says any event where money changes hands needs a paid UPD officer, "
            "but it also lists bake sales as smaller events. It doesn't settle which applies.",
            f"Ask LSI whether your bake sale needs an officer. If it does, it's {upd}.",
            "University Police (via LSI)",
            ["ppm-upd-money", "advisor-upd-cost"],
            task_type="question",
        )
    elif on_campus and reasons:
        add(
            "police",
            "ASK",
            "UPD is notified of every event. Larger events, or events with outside guests, "
            "minors, or alcohol, may need an officer, and that has a cost.",
            f"Ask LSI whether an officer is required. If one is, it's {upd}.",
            "University Police (via LSI)",
            ["lsi-police", "advisor-upd-cost"],
            evidence_level=1,
            task_type="question",
        )

    # SGA's Student Organizational Funding has its own steps before and after the event.
    if sga:
        add(
            "sga_funding",
            "ACTION",
            "SGA's Student Organizational Funding needs a mandatory info meeting and an "
            "application. Applications open the first day of each semester and close a month "
            "later (this fall: Sep 1 to Oct 1).",
            "Make sure SGA approved funding for this event, and keep the approval with your "
            "records.",
            "SGA (Chief Justice)",
            ["sof-apply", "lsi-sof"],
            task_type="official",
        )
        outside = [
            *(["off-campus costs"] if not on_campus else []),
            *(["the inflatable rental"] if "inflatable" in acts else []),
            *(["the tent or stage rental"] if "tent_or_stage" in acts else []),
            *(["the performer"] if "performer" in acts else []),
            *(["the movie license"] if "movie" in acts else []),
        ]
        if outside:
            add(
                "sga_reimburse",
                "ACTION",
                "SGA pays up front only for university resources, like Eagle Dining, Union and "
                "Thad Cochran rooms, University Photography, and the Payne Center. Anything "
                "else is paid first by your advisor or sponsoring department, then "
                "reimbursed, and only your advisor can be reimbursed. BSU and Wesley count as "
                "off-campus.",
                f"Ask your advisor to pay for {joined(outside)} and file for reimbursement (a "
                "Staff Reimbursement Voucher or an Interdepartmental Invoice).",
                "Advisor → SGA",
                ["sof-reimburse"],
                task_type="preparation",
            )
        add(
            "sga_closeout",
            "ACTION",
            "Nothing can be bought after the event date. Within two weeks after the event, SGA "
            "needs copies of every receipt and a short report with photos.",
            "Send the receipts to the SGA Advisor, and the report with photos to the SGA "
            "Advisor and the Chief Justice. Then save the report in RIPPLE (Record an answer, "
            "It happened to us), so next year's officer sees what worked.",
            "SGA (SGA Advisor and Chief Justice)",
            ["sof-closeout"],
            lead_days=14,
            lead_basis="after_event",
            lead_note="2 weeks after the event",
            evidence="The email that sent SGA your receipts and report",
            # Sending the report is the group's own step, not an office approval.
            task_type="preparation",
        )

    # Advertising waits for approval; SGA-funded ads carry SGA's line.
    police_paid = any(r["id"] == "police" and r["verdict"] == "ACTION" for r in out)
    add(
        "advertising",
        "ACTION",
        "Don't advertise until Eagle Hub shows the event as Approved"
        + (", UPD is paid," if police_paid else "")
        + " and the space is booked. Every flyer and post must name your organization, and "
        "printed signs can only go where the Sign Policy allows."
        + (
            " SGA-funded events must say: “This activity/event is open to all students at "
            "the University of Southern Mississippi.”"
            if sga
            else ""
        ),
        "Wait for Eagle Hub's approval before posting or printing anything."
        + (" Add SGA's open-to-all-students line to every ad." if sga else ""),
        "Your organization",
        ["ppm-advertising"]
        + (["sof-ads"] if sga else [])
        + (["lsi-printing"] if "printing" in acts else []),
        note="LSI prints 200 pages a year for each organization for free (8.5×11, LSI Service "
        "Form, allow 24–48 hours)."
        if "printing" in acts
        else None,
    )

    for r in out:
        r["short"] = short_line(r)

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
                # Keep the question's wording for the task list: the question is done, and
                # following the answer becomes the next step.
                r["asked"] = r["short"]
                r["short"] = f"Follow {owner}{suffix} answer"
            if answer.get("lead_days") and r["lead_basis"] == "unknown":
                r["lead_days"] = answer["lead_days"]
                r["lead_basis"] = "office_answer"
                r["lead_note"] = f"{answer['lead_days']} days, per {answer['office']}"

    for r in out:
        if f.event_date and r["lead_days"]:
            if r["lead_basis"] == "after_event":
                due = f.event_date + timedelta(days=r["lead_days"])
            elif r["lead_basis"] == "published_business_days":
                due = business_days_before(f.event_date, r["lead_days"])
            else:
                due = f.event_date - timedelta(days=r["lead_days"])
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
    blocked = [r["id"] for r in reqs if r["verdict"] == "NOT_ALLOWED"]
    result = {
        "today": str(today),
        "event_date": str(f.event_date) if f.event_date else None,
        "days_until": (f.event_date - today).days if f.event_date else None,
        "required_lead_days": register["lead_days"] if register else None,
        "submit_by": register["due_date"] if register else None,
        "form_approved_by": str(f.event_date - timedelta(days=7)) if f.event_date else None,
        "earliest_feasible_date": None,
        "late": [r["id"] for r in reqs if r["late"] and r["lead_basis"] != "after_event"],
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
        days = result["days_until"]
        result["headline"] = (
            f"{days} day{'' if days == 1 else 's'} is shorter than LSI's {lead // 7}-week "
            "minimum for "
            + (
                f"a special event ({reasons[0]})."
                if reasons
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
