"""Event plan -> requirements: policies, offices, approvals, and deadlines.

Policy rules are decision tables in policy_data/usm/rules/; this module holds the published
citations (level-1 evidence), the stable rule-ID catalog, and the evaluation entry point.

Every verdict is deterministic. A requirement is either backed by a cited, published
USM source (evidence level 1) or by a recorded answer from an office (level 2+).
When neither exists, the verdict is ASK: RIPPLE never guesses a policy outcome.
"""

from collections.abc import Iterable
from datetime import date
from functools import cache
from pathlib import Path

from app.schemas import QuoteFacts
from app.services import evaluation_guard
from app.services.policy import rule_store
from app.services.requirements import rule_format as rf
from app.services.requirements.calculators import joined, money  # noqa: F401  (re-exported)
from app.services.requirements.evaluator import evaluate_plan_from_rules
from app.services.requirements.facts import (  # noqa: F401  (re-exported for existing callers)
    DINING_ADJACENT,
    VENUES,
    activities,
    food_route,
    is_eagle,
    special_reasons,
)
from app.services.requirements.outputs import (  # noqa: F401  (re-exported for existing callers)
    applicable,
    apply_deadlines,
    apply_office_answers,
    business_days_before,
    feasibility,
    finish,
    office_name,
)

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

# Requirement keys and the plan facts they read. Used for telemetry and the policy catalog.
RULES = {
    "funding": ("Confirm whose money pays", ["funding_source"]),
    "register": (
        "Register the event in Eagle Hub",
        [
            "event_date",
            "attendee_count",
            "scale",
            "outside_guests",
            "money_collected",
            "alcohol",
            "venue",
        ],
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


# The rules themselves are data: one validated JSON decision table per rule ID, version-controlled
# here and seeded into the rule store (policy_rules), which is what evaluation reads.
RULES_DIR = Path(__file__).resolve().parents[2] / "policy_data" / "usm" / "rules"


@cache
def file_rules() -> tuple[rf.Rule, ...]:
    """The version-controlled rule files (the rule store's seed), validated once per process."""
    return tuple(rf.load_rule_files(RULES_DIR))


def evaluate_plan(
    f: QuoteFacts,
    today: date,
    guidance: list[dict] | None = None,
    rules: Iterable[rf.Rule] | None = None,
) -> dict:
    """Plan -> requirements, feasibility and telemetry, from the active decision tables.

    Validated plan -> registered facts (facts.py) -> rule versions active and in effect on `today`
    (evaluator.py) -> Python output layer (outputs.py). `rules` defaults to the active versions in
    the rule store (services/policy/rule_store.py). Nothing here calls a model, the network, or
    anything random.
    """
    with evaluation_guard.evaluation_only():
        if rules is None:
            rules = rule_store.current_rules()
        return evaluate_plan_from_rules(f, today, guidance, rules)
