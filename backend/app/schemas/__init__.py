from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.security.documents import ensure_safe_text

Money = Decimal
Activity = Literal[
    "food",
    "giveaway_apparel",
    "gift_cards",
    "inflatable",
    "tent_or_stage",
    "performer",
    "printing",
    "movie",
    "raffle",
    "bake_sale",
]
Venue = Literal[
    "union_complex",
    "outdoor_space",
    "residence_hall",
    "academic_building",
    "campus_building",
]
FoodSource = Literal["eagle_dining", "caterer", "donated", "homemade"]
Funding = Literal["university", "sga", "org_account"]


class Vendor(BaseModel):
    name: str | None = Field(None, max_length=160)
    address: str | None = Field(None, max_length=400)
    _screen = field_validator("name", "address")(ensure_safe_text)


class Event(BaseModel):
    location: Literal["on_campus", "off_campus"] | None = None
    attendee_count: int | None = Field(None, ge=1, le=100000)
    event_date: date | None = None


class LineItem(BaseModel):
    description: str = Field(max_length=500)
    category: str = Field(max_length=80)
    _screen = field_validator("description", "category")(ensure_safe_text)
    quantity: Decimal | None = None
    unit_price: Money | None = None
    subtotal: Money | None = None


class DocumentProvenance(BaseModel):
    field: str
    document_id: int | None = None
    page: int
    passage: str
    bbox: list[float] | None = None
    status: str = "extracted_unconfirmed"


class QuoteFacts(Event):
    model_config = ConfigDict(extra="forbid")
    vendor: Vendor = Field(default_factory=Vendor)
    food_amount: Money | None = Field(None, ge=0, le=1000000, decimal_places=2)
    apparel_amount: Money | None = Field(None, ge=0, le=1000000, decimal_places=2)
    gift_card_amount: Money | None = Field(None, ge=0, le=1000000, decimal_places=2)
    sales_tax: Money | None = Field(None, ge=0, le=1000000, decimal_places=2)
    gratuity_percent: Decimal | None = Field(None, ge=0, le=100)
    funding_route: Literal["pcard", "purchase_order", "unknown"] = "unknown"
    apparel_funding: Literal["university", "foundation", "unknown"] = "unknown"
    shipping_address_type: Literal["campus", "personal", "unknown"] = "unknown"
    personal_merchant_account: bool | None = None
    contract_terms: bool | None = None
    receipt_available: bool | None = None
    evidence_available: bool = False
    line_items: list[LineItem] = Field(default_factory=list, max_length=100)
    # The plan, as the officer describes it. Vendor quotes never set these.
    venue: Venue | None = None
    # A named place ("Thad Cochran Center"); some rules depend on the exact spot.
    venue_name: str | None = Field(None, max_length=80)
    # Start time, 24-hour "HH:MM". Only the campus-calendar heads-up uses it.
    start_time: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    scale: Literal["small", "large"] | None = None
    outside_guests: bool | None = None
    # A meeting or event only for the organization's own members.
    members_only: bool | None = None
    money_collected: bool | None = None
    alcohol: bool | None = None
    food_source: FoodSource | None = None
    activities: list[Activity] = Field(default_factory=list, max_length=16)
    funding_source: Literal["university", "sga", "org_account", "unknown"] = "unknown"
    _screen_place = field_validator("venue_name")(ensure_safe_text)

    @field_validator("activities")
    @classmethod
    def unique_activities(cls, value):
        return list(dict.fromkeys(value))


PLAN_FIELDS = (
    "venue",
    "venue_name",
    "start_time",
    "scale",
    "outside_guests",
    "members_only",
    "money_collected",
    "alcohol",
    "food_source",
    "activities",
    "funding_source",
)


class ExtractionResult(BaseModel):
    facts: QuoteFacts
    provenance: list[DocumentProvenance]
    suspicious: list[str]
    redactions: int
    provider: str = "deterministic_local"
    llm_calls: int = 0
    llm_tokens: int | None = 0
    llm_latency_ms: float | None = None


class DemoSession(BaseModel):
    user_id: str


class FactUpdate(BaseModel):
    facts: QuoteFacts
    confirmed: bool = False
    expected_revision: int | None = None


class EventCreate(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    org_id: str


class EventRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    _screen = field_validator("name")(ensure_safe_text)


class Transition(BaseModel):
    status: Literal[
        "IN_PROGRESS",
        "AWAITING_EVIDENCE",
        "AWAITING_EXTERNAL_REVIEW",
        "COMPLETED",
        "REJECTED",
    ]
    evidence_document_id: int | None = None


class Assignment(BaseModel):
    user_id: str


class GuidanceScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    venue: str | None = Field(None, max_length=40)
    event_date: date | None = None
    vendor: str | None = Field(None, max_length=160)
    _screen = field_validator("vendor")(ensure_safe_text)


class GuidanceCreate(BaseModel):
    """A recorded answer. Level 2 = an office's written reply; 3 = what happened to
    this organization; 4 = something an officer remembers."""

    model_config = ConfigDict(extra="forbid")
    topic: str = Field(min_length=1, max_length=40)
    question: str = Field(min_length=1, max_length=1000)
    answer: str = Field(min_length=1, max_length=3000)
    level: Literal[2, 3, 4]
    office: str | None = Field(None, max_length=120)
    lead_days: int | None = Field(None, ge=1, le=120)
    scope: GuidanceScope = Field(default_factory=GuidanceScope)
    evidence_document_id: int | None = None
    fictional: bool = False
    _screen = field_validator("question", "answer", "office")(ensure_safe_text)


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=3, max_length=2000)
    _screen = field_validator("text")(ensure_safe_text)


# Policy review (campus policy reviewer only)

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class PolicyDraftCreate(BaseModel):
    """A new draft version of an existing rule, in the decision-table format (rule_format.py)."""

    model_config = ConfigDict(extra="forbid")
    definition: dict
    note: str | None = Field(None, max_length=500)
    based_on: int | None = None
    # Proposed date; the reviewer confirms or changes it when approving. Defaults to today.
    effective_from: date | None = None
    _screen = field_validator("note")(ensure_safe_text)


class PolicyPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effective_from: date | None = None


class PolicyApproval(BaseModel):
    """Approve (and by default publish) exactly the impact preview the reviewer saw."""

    model_config = ConfigDict(extra="forbid")
    effective_from: date | None = None
    note: str | None = Field(None, max_length=500)
    preview_digest: Digest
    publish: bool = True
    _screen = field_validator("note")(ensure_safe_text)


class PolicyPublish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(None, max_length=500)
    preview_digest: Digest
    _screen = field_validator("note")(ensure_safe_text)


class PolicyDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=500)
    _screen = field_validator("note")(ensure_safe_text)


class PolicyRollbackPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to_version: int = Field(ge=1)


class PolicyRollback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to_version: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=500)
    preview_digest: Digest
    _screen = field_validator("note")(ensure_safe_text)


class PolicyTaskDecision(BaseModel):
    """Close a source-change review task: resolved (handled, e.g. a draft was written) or
    dismissed (no policy change needed). The reason goes into the record."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["resolved", "dismissed"]
    note: str = Field(min_length=1, max_length=500)
    _screen = field_validator("note")(ensure_safe_text)


class PolicyProposalRequest(BaseModel):
    """Ask the AI for a proposal: from an open source-change task, or with the reviewer's question."""

    model_config = ConfigDict(extra="forbid")
    task_id: int | None = None
    note: str | None = Field(None, max_length=1000)
    _screen = field_validator("note")(ensure_safe_text)


class PolicyProposalDraft(BaseModel):
    """Turn a checked AI proposal into a draft. Warnings must be acknowledged explicitly."""

    model_config = ConfigDict(extra="forbid")
    acknowledge_warnings: bool = False
