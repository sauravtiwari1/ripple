"""Response contracts used by the API and its generated OpenAPI reference."""

from typing import Any

from pydantic import BaseModel, ConfigDict

from app.schemas import QuoteFacts


class Extensible(BaseModel):
    model_config = ConfigDict(extra="allow")


class RequirementResponse(Extensible):
    id: str
    title: str
    verdict: str
    summary: str
    action: str
    office: str
    source_ids: list[str]
    evidence_level: int | None
    due_date: str | None
    late: bool
    guidance: list[dict[str, Any]]


class BudgetResponse(Extensible):
    total: str | None
    so_far: str | None = None
    missing: list[str] = []
    gratuity: str | None
    potential_avoidable_charge: str
    restricted_purchase_amount: str
    cost_requiring_review: str | None
    confirmed_savings: str


class TelemetryResponse(Extensible):
    evaluation_ms: float
    rules_evaluated: int
    affected_rules: int
    llm_calls: int
    llm_tokens: int | None
    event_llm_calls: int


class AnalysisResponse(Extensible):
    requirements: list[RequirementResponse]
    feasibility: dict[str, Any]
    budget: BudgetResponse
    telemetry: TelemetryResponse


class TaskResponse(Extensible):
    id: int
    event_id: int
    key: str
    title: str
    task_type: str
    owner_role: str
    assigned_user_id: str | None
    dependencies: list[int]
    status: str
    due_date: str
    required_evidence: str
    security_zone: int


class SourceResponse(BaseModel):
    id: str
    name: str
    version: str
    source_url: str | None
    passage: str
    review_status: str


class EventSummaryResponse(Extensible):
    id: int
    org_id: str
    name: str
    year: int
    previous_id: int | None


class EventResponse(EventSummaryResponse):
    confirmed: bool
    revision: int
    facts: QuoteFacts
    provenance: list[dict[str, Any]]
    analysis: AnalysisResponse
    tasks: list[TaskResponse]
    sources: list[SourceResponse]
    documents: list[dict[str, Any]]
    audit: list[dict[str, Any]]
    playbook: dict[str, Any] | None
    guidance: list[dict[str, Any]]
    package: dict[str, Any]
    can_delete: bool
    packet_completeness: int
    scenario_date: str


class MeResponse(BaseModel):
    id: str
    name: str
    memberships: list[dict[str, Any]]
    demo_only: bool
