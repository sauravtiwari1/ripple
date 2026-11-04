export type Facts = {
  food_amount: string | null;
  apparel_amount: string | null;
  gift_card_amount: string | null;
  sales_tax: string | null;
  gratuity_percent: string | null;
  location: "on_campus" | "off_campus" | null;
  attendee_count: number | null;
  event_date: string | null;
  funding_route: string;
  apparel_funding: string;
  shipping_address_type: string;
  personal_merchant_account: boolean | null;
  contract_terms: boolean | null;
  receipt_available: boolean | null;
  evidence_available: boolean;
  vendor: { name: string | null; address: string | null };
  line_items: unknown[];
  venue: Venue | null;
  scale: "small" | "large" | null;
  outside_guests: boolean | null;
  activities: Activity[];
  funding_source: "university" | "org_account" | "unknown";
};
export type Venue =
  | "union_complex"
  | "outdoor_space"
  | "residence_hall"
  | "campus_building";
export type Activity =
  | "food"
  | "giveaway_apparel"
  | "gift_cards"
  | "inflatable"
  | "tent_or_stage"
  | "performer"
  | "printing";
export type Verdict =
  | "NOT_WITH_FUNDS"
  | "ASK"
  | "ACTION"
  | "ANSWERED"
  | "INFO";
export type Guidance = {
  id: number;
  org_id: string;
  event_id: number | null;
  topic: string;
  question: string;
  answer: string;
  level: 2 | 3 | 4;
  level_label: string;
  office: string | null;
  lead_days: number | null;
  scope: { venue?: string | null; event_date?: string | null; vendor?: string | null };
  recorded_by: string;
  recorded_by_name: string | null;
  verified_by: string | null;
  verified_by_name: string | null;
  visibility: "org" | "campus";
  valid_until: string | null;
  fictional: boolean;
  own_org: boolean;
  org_name: string | null;
  created_at: string;
  applies?: boolean;
};
export type Requirement = {
  id: string;
  title: string;
  verdict: Verdict;
  summary: string;
  action: string;
  office: string;
  source_ids: string[];
  evidence_level: number | null;
  lead_days: number | null;
  lead_basis: string;
  lead_note: string | null;
  due_date: string | null;
  late: boolean;
  amount: string | null;
  money_bucket: string | null;
  alternative: string | null;
  note: string | null;
  task_type: string | null;
  depends_on: string[];
  guidance: Guidance[];
};
export type Feasibility = {
  status:
    | "NOT_FEASIBLE_AS_PLANNED"
    | "AT_RISK"
    | "OPEN_QUESTIONS"
    | "ON_TRACK"
    | "INCOMPLETE";
  headline: string;
  today: string;
  event_date: string | null;
  days_until: number | null;
  required_lead_days: number | null;
  submit_by: string | null;
  form_approved_by: string | null;
  earliest_feasible_date: string | null;
  late: string[];
  open_questions: string[];
  not_with_funds: string[];
  offices: string[];
  money: {
    not_with_funds: string;
    needs_approval: string;
    avoidable: string;
    cleared?: string;
  };
};
export const verdictLabel: Record<Verdict, string> = {
  NOT_WITH_FUNDS: "Not with university funds",
  ASK: "Ask first",
  ACTION: "Steps needed",
  ANSWERED: "Office answered",
  INFO: "Heads up",
};
export const verdictTone: Record<Verdict, string> = {
  NOT_WITH_FUNDS: "fail",
  ASK: "unknown",
  ACTION: "action",
  ANSWERED: "pass",
  INFO: "info",
};
export const levelLabel: Record<number, string> = {
  1: "Published policy",
  2: "Office answer",
  3: "Organization outcome",
  4: "Officer recollection",
};
export type Task = {
  id: number;
  key: string;
  title: string;
  task_type: string;
  owner_role: string;
  assigned_user_id: string | null;
  dependencies: number[];
  status: string;
  due_date: string;
  required_evidence: string;
  office: string | null;
  lead_basis: string | null;
};
export type Source = {
  id: string;
  name: string;
  version: string;
  source_url: string | null;
  passage: string;
  review_status: string;
};
export type Doc = {
  id: number;
  filename: string;
  zone: number;
  category: string;
  suspicious: string[];
  restricted: boolean;
};
export type Provenance = {
  field: string;
  document_id: number | null;
  page: number;
  passage: string;
  status: string;
  bbox: number[] | null;
};
export type Analysis = {
  requirements: Requirement[];
  feasibility: Feasibility;
  budget: {
    total: string | null;
    gratuity: string | null;
    potential_avoidable_charge: string;
    restricted_purchase_amount: string;
    cost_requiring_review: string | null;
    confirmed_savings: string;
  };
  telemetry: {
    evaluation_ms: number;
    rules_evaluated: number;
    affected_rules: number;
    llm_calls: number;
    llm_tokens: number | null;
    event_llm_calls: number;
    llm_latency_ms?: number | null;
  };
};
export type EventSummary = {
  id: number;
  name: string;
  year: number;
  org_id: string;
  previous_id: number | null;
};
export type EventView = EventSummary & {
  confirmed: boolean;
  revision: number;
  facts: Facts;
  analysis: Analysis;
  tasks: Task[];
  documents: Doc[];
  sources: Source[];
  provenance: Provenance[];
  packet_completeness: number;
  scenario_date: string;
  playbook: {
    knowledge: {
      lessons?: string[];
      lead_times?: { step: string; days: number; label: string }[];
      history_label?: string;
      vendors?: string[];
      historical_actual?: string;
      historical_quote?: string;
    };
  } | null;
  audit: { id: number; action: string; user_id: string; created_at: string }[];
  guidance: Guidance[];
  package: Package;
};
export type Me = {
  id: string;
  name: string;
  memberships: { org_id: string; role: string }[];
  demo_only: boolean;
};
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch("/api" + path, {
    credentials: "include",
    ...options,
    headers:
      options?.body instanceof FormData
        ? options.headers
        : { "Content-Type": "application/json", ...options?.headers },
  });
  if (!res.ok) {
    const b = await res.json().catch(() => ({ detail: res.statusText }));
    const detail =
      typeof b.detail === "string"
        ? b.detail
        : Array.isArray(b.detail)
          ? b.detail
              .map(
                (issue: { loc?: string[]; msg?: string }) =>
                  `${issue.loc?.slice(1).join(".") || "Input"}: ${issue.msg || "Invalid value"}`,
              )
              .join("; ")
          : "Request could not be completed.";
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}
export const post = <T>(path: string, body?: unknown) =>
  api<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
export type PackageItem = {
  id: string;
  text: string;
  due?: string | null;
  late?: boolean;
  office?: string;
  amount?: string | null;
  alternative?: string | null;
  recheck?: boolean;
};
export type Package = {
  status: Feasibility["status"];
  title: string;
  headline: string;
  earliest_date: string | null;
  event_date: string | null;
  days_until: number | null;
  money: Feasibility["money"];
  do_next: PackageItem[];
  not_allowed: PackageItem[];
  ask_first: PackageItem[];
  missing: { field: string; question: string }[];
  wording: "rules" | "assistant";
};
export type AssistantReply = {
  view: EventView;
  package: Package;
  understood: Record<string, unknown>;
  assistant: {
    source: "rules" | "assistant";
    model: string | null;
    llm_calls: number;
    note: string | null;
  };
};
