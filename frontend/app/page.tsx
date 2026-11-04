import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import TaskDetail from "@/components/task-detail";
import Assistant from "@/components/assistant";
import Dialog from "@/components/dialog";
import {
  WorkspaceSkeleton,
  DemoGuide,
  ConnectionBanner,
  HandoverStrip,
} from "@/components/workspace-states";
import { z } from "zod";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  BadgeCheck,
  Ban,
  BookOpen,
  CalendarDays,
  Check,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  CircleHelp,
  Clock3,
  FileCheck2,
  FileText,
  History,
  Info,
  Layers3,
  Loader2,
  LockKeyhole,
  Mail,
  NotebookPen,
  Plus,
  Send,
  Share2,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  Users,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  post,
  type EventView,
  type EventSummary,
  type Facts,
  type Me,
  type Doc,
  type Task,
  type Requirement,
  type Package,
  type AssistantReply,
  type Guidance,
  type Activity,
  verdictLabel,
  verdictTone,
} from "@/components/types";
const LazyGraph = lazy(() => import("@/components/workflow-graph"));
const Graph = (props: React.ComponentProps<typeof LazyGraph>) => (
  <Suspense
    fallback={
      <div className="panel graph-panel loading">
        <Loader2 className="spin" /> Loading…
      </div>
    }
  >
    <LazyGraph {...props} />
  </Suspense>
);
const demoUsers = [
  { id: "rha-treasurer", label: "Maya · RHA Treasurer" },
  { id: "rha-advisor", label: "Jordan · RHA Advisor" },
  { id: "rha-incoming", label: "Alex · Incoming Treasurer" },
  { id: "ieee-officer", label: "Sam · IEEE Officer" },
];
const activityOptions: { id: Activity; label: string }[] = [
  { id: "food", label: "Food" },
  { id: "giveaway_apparel", label: "Giveaway shirts" },
  { id: "gift_cards", label: "Gift card prizes" },
  { id: "inflatable", label: "Inflatable" },
  { id: "tent_or_stage", label: "Tent or stage" },
  { id: "performer", label: "DJ or speaker" },
  { id: "printing", label: "Printed flyers" },
];
const venueOptions = [
  { id: "outdoor_space", label: "Outdoor lawn" },
  { id: "union_complex", label: "Union Complex" },
  { id: "residence_hall", label: "Residence hall" },
  { id: "campus_building", label: "Other building" },
];
const verdictRank = {
  NOT_WITH_FUNDS: 0,
  ASK: 1,
  ACTION: 2,
  ANSWERED: 3,
  INFO: 4,
};
const prettyDate = (d: string | null | undefined, year = false) =>
  d
    ? new Date(d + "T12:00:00").toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        ...(year ? { year: "numeric" } : {}),
      })
    : "—";
type AnswerForm = {
  topic: string;
  question: string;
  answer: string;
  level: 2 | 3 | 4;
  office: string;
  lead_days: string;
  venue: string;
  fictional: boolean;
};
// Clearly labeled fictional evidence for the walkthrough. Never presented as a USM decision.
const demoAnswer = {
  topic: "inflatable",
  question:
    "Can we use a rented inflatable on an outdoor campus lawn for Fall Fest Carnival, and what do you need from us and the vendor?",
  answer:
    "FICTIONAL DEMO REPLY, not a real USM decision. Event Services: an inflatable on an outdoor lawn can be considered with Event Services and Physical Plant approval. Send the vendor's certificate of insurance, the anchoring plan (weights or stakes), and the rental agreement for Procurement contract review. Please allow 14 days.",
  level: 2 as const,
  office: "Event Services",
  lead_days: 14,
  scope: { venue: "outdoor_space" },
  fictional: true,
};
// Read aloud in the walkthrough; the date is 12 days out on purpose.
const demoDescription =
  "Fall Fest Carnival on the lawn Nov 15, about 120 students and families. Food from Pine & Plate, free t-shirts, gift card prizes and a bounce house. It's a larger event paid with SGA funds.";
const currency = (v: string | null | undefined) =>
  v == null
    ? "Unknown"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(Number(v));
const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});
const moneyInput = z
  .string()
  .regex(
    /^\d+(\.\d{1,2})?$/,
    "Use a non-negative amount with at most two decimal places.",
  )
  .refine((v) => Number(v) <= 1000000, "Amount must be at most $1,000,000.")
  .nullable();
const financialInputs = z.object({
  food_amount: moneyInput,
  apparel_amount: moneyInput,
  gift_card_amount: moneyInput,
  sales_tax: moneyInput,
});
export default function Home() {
  return (
    <QueryClientProvider client={queryClient}>
      <Workspace />
    </QueryClientProvider>
  );
}
function Workspace() {
  const qc = useQueryClient();
  const [eventId, setEventId] = useState<number | null>(null);
  const [tab, setTab] = useState<
    "assistant" | "details" | "playbook" | "audit"
  >("assistant");
  const [demoStage, setDemoStage] = useState(0);
  const [askText, setAskText] = useState("");
  const [assistantResult, setAssistantResult] = useState<{
    revision: number;
    package: Package;
  } | null>(null);
  const [connected, setConnected] = useState(true);
  const [identityPending, setIdentityPending] = useState(false);
  const [modal, setModal] = useState<
    | "requirement"
    | "answer"
    | "preview"
    | "email"
    | "comparison"
    | "task"
    | null
  >(null);
  const [reqId, setReqId] = useState<string | null>(null);
  const [answerForm, setAnswerForm] = useState<AnswerForm | null>(null);
  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(null);
  const [preview, setPreview] = useState<Doc | null>(null);
  const [toast, setToast] = useState<{ text: string; error: boolean } | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [comparison, setComparison] = useState<{
    label: string;
    changes: {
      id: string;
      title: string;
      before: string;
      after: string;
      detail: string;
    }[];
    carried_knowledge: {
      topic: string;
      level: number;
      level_label: string;
      applies_to_new_date: boolean;
      valid_until: string | null;
    }[];
    tasks_before: string[];
    tasks_after: string[];
  } | null>(null);
  const [email, setEmail] = useState("");
  const [draft, setDraft] = useState<Facts | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<Me>("/me");
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 401) throw e;
        const health = await api<{ mode: string }>("/health");
        if (health.mode !== "development") throw e;
        await post("/demo/session", { user_id: "rha-treasurer" });
        return api<Me>("/me");
      }
    },
  });
  const events = useQuery({
    queryKey: ["events", me.data?.id],
    queryFn: ({ signal }) => api<EventSummary[]>("/events", { signal }),
    enabled: !!me.data,
  });
  useEffect(() => {
    if (
      events.data?.length &&
      (!eventId || !events.data.some((e) => e.id === eventId))
    ) {
      const saved = Number(localStorage.getItem("ripple-event"));
      setEventId(
        events.data.some((e) => e.id === saved) ? saved : events.data[0].id,
      );
    }
  }, [events.data, eventId]);
  const current = useQuery({
    queryKey: ["event", eventId, me.data?.id],
    queryFn: ({ signal }) => api<EventView>(`/events/${eventId}`, { signal }),
    enabled:
      !!eventId &&
      !!me.data &&
      !!events.data?.some((item) => item.id === eventId),
  });
  const e = current.data;
  const role = me.data?.memberships[0]?.role;
  const org = me.data?.memberships[0]?.org_id;
  const readOnly =
    !connected || (role === "incoming_treasurer" && !!e && e.year < 2027);
  useEffect(() => {
    const check = async () => {
      try {
        await api("/health");
        // Restoring writes requires the explicit reconnect flow, which verifies identity.
      } catch {
        setConnected(false);
      }
    };
    // Browser internet status does not determine whether localhost is reachable.
    const offline = check;
    window.addEventListener("offline", offline);
    window.addEventListener("online", check);
    const interval = setInterval(check, 10000);
    return () => {
      clearInterval(interval);
      window.removeEventListener("offline", offline);
      window.removeEventListener("online", check);
    };
  }, []);
  useEffect(() => {
    if (e) {
      setDraft(e.facts);
      localStorage.setItem("ripple-event", String(e.id));
      if (e.year >= 2027) setDemoStage(5);
    }
  }, [e]);
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => setToast(null), 6500);
      return () => clearTimeout(t);
    }
  }, [toast]);
  const notify = (text: string, error = false) => setToast({ text, error });
  const perform = async <T,>(
    action: () => Promise<T>,
    message?: string,
  ): Promise<T | undefined> => {
    setBusy(true);
    try {
      const result = await action();
      if (message) notify(message);
      return result;
    } catch (err) {
      if (err instanceof TypeError) setConnected(false);
      if (err instanceof ApiError && (err.status >= 500 || err.status === 401))
        setConnected(false);
      if (err instanceof ApiError && err.status === 409) void refresh();
      notify(
        err instanceof Error ? err.message : "Something went wrong.",
        true,
      );
    } finally {
      setBusy(false);
      setIdentityPending(false);
    }
  };
  const updateCache = (value: EventView) => {
    qc.setQueryData(["event", value.id, me.data?.id], value);
  };
  const refresh = () => qc.invalidateQueries({ queryKey: ["event", eventId] });
  const simulate = async (facts: Facts, confirmed = false) => {
    if (!e || readOnly) return;
    const validation = financialInputs.safeParse(facts);
    if (!validation.success) {
      notify(validation.error.issues[0].message, true);
      return;
    }
    return await perform(
      async () => {
        const updated = await post<EventView>(`/events/${e.id}/simulate`, {
          facts,
          confirmed,
          expected_revision: e.revision,
        });
        updateCache(updated);
        return updated;
      },
      confirmed ? "Plan confirmed." : undefined,
    );
  };
  const change = (field: keyof Facts, value: unknown, save = true) => {
    if (!draft) return;
    const next = { ...draft, [field]: value };
    setDraft(next);
    if (save) void simulate(next);
  };
  const openRequirement = useCallback((r: Requirement) => {
    setReqId(r.id);
    setModal("requirement");
  }, []);
  const openTask = useCallback((task: Task) => {
    setSelectedTaskId(task.id);
    setModal("task");
  }, []);
  const askAssistant = async (text: string, target = e) => {
    if (!target) return;
    const reply = await perform(async () => {
      const result = await post<AssistantReply>(
        `/events/${target.id}/assistant`,
        { text },
      );
      updateCache(result.view);
      setAssistantResult({
        revision: result.view.revision,
        package: result.package,
      });
      if (result.assistant.note) notify(result.assistant.note);
      return result;
    });
    return reply;
  };
  const newEvent = async () => {
    if (!org) return;
    const created = await perform(async () => {
      const view = await post<EventView>("/events", {
        name: "New event",
        org_id: org,
      });
      qc.setQueryData(["event", view.id, me.data?.id], view);
      await qc.invalidateQueries({ queryKey: ["events"] });
      return view;
    });
    if (created) {
      setEventId(created.id);
      setAskText("");
      setTab("assistant");
    }
  };
  const commitWorkspace = (
    user: Me,
    collection: EventSummary[],
    view: EventView,
  ) => {
    qc.removeQueries({ predicate: (query) => query.queryKey[0] !== "me" });
    qc.setQueryData(["events", user.id], collection);
    qc.setQueryData(["event", view.id, user.id], view);
    qc.setQueryData(["me"], user);
    setEventId(view.id);
    setDraft(view.facts);
    setConnected(true);
    setModal(null);
  };
  const authenticatedWorkspace = async (id: string) => {
    setIdentityPending(true);
    await qc.cancelQueries();
    await post("/demo/session", { user_id: id });
    const user = await api<Me>("/me");
    const collection = await api<EventSummary[]>("/events");
    const selected =
      collection.find((item) => item.id === eventId) || collection[0];
    if (!selected) throw new Error("No organization event is available.");
    const view = await api<EventView>(`/events/${selected.id}`);
    return { user, collection, view };
  };
  const switchUser = async (id: string) =>
    perform(async () => {
      try {
        const next = await authenticatedWorkspace(id);
        commitWorkspace(next.user, next.collection, next.view);
        return next;
      } catch (error) {
        qc.clear();
        setEventId(null);
        throw error;
      }
    }, "Switched person.");
  const resetDemo = async () =>
    perform(async () => {
      setIdentityPending(true);
      await qc.cancelQueries();
      await post("/demo/session", { user_id: "rha-treasurer" });
      await post("/demo/reset");
      const next = await authenticatedWorkspace("rha-treasurer");
      localStorage.removeItem("ripple-event");
      commitWorkspace(next.user, next.collection, next.view);
      setTab("assistant");
      setDemoStage(0);
      setAskText("");
      setAssistantResult(null);
    }, "Demo restarted.");
  const runDemoBeat = async () => {
    if (!e) return;
    if (demoStage === 0) {
      setTab("assistant");
      setAskText(demoDescription);
      if (await askAssistant(demoDescription)) setDemoStage(1);
    } else if (demoStage === 1) {
      const earliest = e.analysis.feasibility.earliest_feasible_date;
      if (!earliest || (await simulate({ ...e.facts, event_date: earliest })))
        setDemoStage(2);
    } else if (demoStage === 2) {
      const saved = await perform(async () => {
        const updated = await post<EventView>(`/events/${e.id}/guidance`, {
          ...demoAnswer,
          scope: { ...demoAnswer.scope, event_date: e.facts.event_date },
        });
        updateCache(updated);
        return updated;
      }, "Answer saved. Waiting for advisor.");
      if (saved) setDemoStage(3);
    } else if (demoStage === 3) {
      await perform(async () => {
        const next = await authenticatedWorkspace("rha-advisor");
        const pending = next.view.guidance.find(
          (g) => g.level === 2 && g.own_org && !g.verified_by,
        );
        if (pending) await post(`/guidance/${pending.id}/verify`);
        const view = await api<EventView>(`/events/${next.view.id}`);
        commitWorkspace(next.user, next.collection, view);
        setDemoStage(4);
      }, "Verified by advisor.");
    } else {
      await perform(async () => {
        const next = await authenticatedWorkspace("rha-incoming");
        const priorId = next.view.previous_id || next.view.id;
        const view =
          next.view.year >= 2027
            ? next.view
            : await post<EventView>(`/events/${priorId}/replay`);
        const collection = await api<EventSummary[]>("/events");
        commitWorkspace(next.user, collection, view);
        setTab("assistant");
        setDemoStage(5);
      }, "Next year's plan created.");
    }
  };
  const saveAnswer = async () => {
    if (!e || !answerForm) return;
    const saved = await perform(
      async () => {
        const updated = await post<EventView>(`/events/${e.id}/guidance`, {
          topic: answerForm.topic,
          question: answerForm.question,
          answer: answerForm.answer,
          level: answerForm.level,
          office: answerForm.office || null,
          lead_days: answerForm.lead_days ? Number(answerForm.lead_days) : null,
          scope: {
            venue: answerForm.venue || null,
            event_date: e.facts.event_date,
          },
          fictional: answerForm.fictional,
        });
        updateCache(updated);
        return updated;
      },
      answerForm.level === 2 ? "Saved. Waiting for advisor." : "Saved.",
    );
    if (saved) setModal("requirement");
  };
  const advisorAction = async (g: Guidance, action: "verify" | "share") => {
    await perform(
      () => post(`/guidance/${g.id}/${action}`),
      action === "verify" ? "Verified." : "Shared.",
    );
    await refresh();
  };
  const openAnswer = (r: Requirement) => {
    setReqId(r.id);
    setAnswerForm({
      topic: r.id,
      question: r.action,
      answer: "",
      level: 2,
      office: r.office.split(/·|→/)[0].trim(),
      lead_days: "",
      venue: e?.facts.venue ?? "",
      fictional: false,
    });
    setModal("answer");
  };
  const draftQuestion = (r: Requirement) => {
    setEmail(
      `To: ${r.office}\nSubject: Question about ${r.title.toLowerCase()} for ${e?.name}\n\nHello,\n\nWe're planning ${e?.name} on ${prettyDate(e?.facts.event_date, true)} at an ${venueOptions.find((v) => v.id === e?.facts.venue)?.label.toLowerCase() ?? "on-campus venue"}, for about ${e?.facts.attendee_count ?? "—"} people.\n\n${r.action}\n\nWe aren't assuming any approval. A written reply helps us keep a record for future officers.\n\nThank you,\n${me.data?.name}`,
    );
    setModal("email");
  };
  const upload = async (file: File) => {
    if (!e || busy || readOnly) return;
    await perform(async () => {
      const form = new FormData();
      form.append("file", file);
      const doc = await api<Doc>(`/events/${e.id}/documents`, {
        method: "POST",
        body: form,
      });
      const updated = await post<EventView>(
        `/events/${e.id}/extract?document_id=${doc.id}`,
      );
      updateCache(updated);
      return updated;
    }, "Quote read.");
  };
  const replay = async () => {
    if (!e) return;
    const result = await perform(
      () => post<EventView>(`/events/${e.id}/replay`),
      "Next year's plan created.",
    );
    if (result) {
      qc.setQueryData<EventSummary[]>(["events", me.data?.id], (old) => [
        ...(old ?? []),
        result,
      ]);
      qc.setQueryData(["event", result.id, me.data?.id], result);
      setEventId(result.id);
      await qc.invalidateQueries({ queryKey: ["events"] });
      setTab("assistant");
    }
  };
  const exportPacket = async () => {
    if (!e) return;
    await perform(async () => {
      await post(`/events/${e.id}/compile-packet`);
      const response = await fetch(`/api/events/${e.id}/packet`);
      if (!response.ok) throw new Error("Packet export was denied.");
      const url = URL.createObjectURL(await response.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `ripple-${e.id}-draft.zip`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      return true;
    }, "Packet downloaded.");
  };
  const transition = async (
    taskId: number,
    status: string,
    evidenceId?: number,
  ) => {
    await perform(
      () =>
        post(`/events/${e?.id}/tasks/${taskId}/transition`, {
          status,
          evidence_document_id: evidenceId,
        }),
      "Updated.",
    );
    await refresh();
  };
  const uploadEvidence = async (file: File) => {
    if (!e) return;
    await perform(async () => {
      const form = new FormData();
      form.append("file", file);
      await api(`/events/${e.id}/documents?category=evidence`, {
        method: "POST",
        body: form,
      });
      await refresh();
    }, "File added.");
  };
  if (me.isPending || events.isPending || (!e && current.isPending))
    return <WorkspaceSkeleton />;
  if (!e && (me.error || events.error || current.error))
    return (
      <div className="startup">
        <CircleAlert />
        <h2>We couldn’t open the workspace</h2>
        <p>{(me.error || events.error || current.error)?.message}</p>
        <p>Start the FastAPI backend on port 8000, then retry.</p>
        <button className="button primary" onClick={() => location.reload()}>
          Retry connection
        </button>
      </div>
    );
  if (!e || !draft)
    return (
      <div className="startup">
        <h2>No events yet</h2>
        <button
          className="button primary"
          onClick={() =>
            perform(async () => {
              await post("/events", { name: "New student event", org_id: org });
              await qc.invalidateQueries({ queryKey: ["events"] });
            })
          }
        >
          Create event
        </button>
      </div>
    );
  const requirements = [...e.analysis.requirements].sort(
    (a, b) =>
      Number(b.late) - Number(a.late) ||
      verdictRank[a.verdict] - verdictRank[b.verdict],
  );
  const actionCount = requirements.filter((r) => r.verdict !== "INFO").length;
  const suspicious = e.documents.some((d) => d.suspicious.length > 0);
  const requirement = requirements.find((r) => r.id === reqId) ?? null;
  const taskFor = (key: string) => e.tasks.find((t) => t.key === key);
  const compare = async () => {
    const result = await perform(() =>
      api<NonNullable<typeof comparison>>(`/events/${e.id}/comparison`),
    );
    if (result) {
      setComparison(result);
      setModal("comparison");
    }
  };
  const toggleActivity = (id: Activity) =>
    change(
      "activities",
      draft.activities.includes(id)
        ? draft.activities.filter((a) => a !== id)
        : [...draft.activities, id],
    );
  const orgName =
    org === "rha"
      ? "Residence Hall Association"
      : org === "ieee"
        ? "IEEE Student Chapter"
        : "Student Government Association";
  const pkg =
    assistantResult && assistantResult.revision === e.revision
      ? assistantResult.package
      : e.package;
  return (
    <div className="app-shell">
      <a className="skip-link" href="#workspace-main">
        Skip to content
      </a>
      <div className="application">
        <header className="topbar">
          <a className="brand" href="/">
            RIPPLE
            <span className="brand-divider" />
          </a>
          <div className="org-select">
            <span className="org-icon">
              <Users size={15} />
            </span>
            <span>
              {orgName}
              <small>Southern Miss</small>
            </span>
          </div>
          <div className="topbar-right">
            <div className="profile-display">
              <span>
                <b>{me.data?.name}</b>
                <small>{role?.replaceAll("_", " ")}</small>
              </span>
              <span className="avatar">
                {me.data?.name
                  .split(" ")
                  .map((p) => p[0])
                  .slice(0, 2)
                  .join("")}
              </span>
            </div>
          </div>
        </header>
        <main id="workspace-main" tabIndex={-1}>
          {!connected && (
            <ConnectionBanner
              onRetry={() =>
                perform(async () => {
                  await api("/health");
                  const verified = await api<Me>("/me");
                  const collection = await api<EventSummary[]>("/events");
                  const selected =
                    collection.find((item) => item.id === eventId) ||
                    collection[0];
                  const view = await api<EventView>(`/events/${selected.id}`);
                  commitWorkspace(verified, collection, view);
                })
              }
            />
          )}
          <div className="event-heading">
            <div>
              <div className="event-switch">
                {(events.data?.length ?? 0) > 1 && (
                  <select
                    className="event-picker"
                    aria-label="Current event"
                    value={eventId ?? ""}
                    onChange={(ev) => setEventId(Number(ev.target.value))}
                  >
                    {events.data?.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.year} · {item.name}
                      </option>
                    ))}
                  </select>
                )}
                {role !== "incoming_treasurer" && (
                  <button
                    className="text-button"
                    disabled={busy || !connected}
                    onClick={newEvent}
                  >
                    <Plus size={13} />
                    New event
                  </button>
                )}
                {me.data?.demo_only && (
                  <span className="demo-badge">DEMO DATA</span>
                )}
              </div>
              <h1>{e.name}</h1>
              <div className="event-meta">
                <span>
                  <CalendarDays size={14} />
                  {e.facts.event_date
                    ? prettyDate(e.facts.event_date, true)
                    : "No date"}
                </span>
                <span>
                  <Users size={14} />
                  {e.facts.attendee_count ?? "—"} people
                </span>
              </div>
            </div>
            <div className="heading-actions">
              <button
                className="button quiet"
                onClick={exportPacket}
                disabled={busy || !connected}
              >
                <ArrowDownToLine size={15} />
                Download packet
              </button>
            </div>
          </div>
          {me.data?.demo_only && (
            <DemoGuide
              stage={demoStage}
              busy={busy || !connected}
              onAction={runDemoBeat}
              onReset={resetDemo}
            />
          )}
          <div className="workspace-bar">
            <div className="tabs">
              {(
                [
                  ["assistant", "Assistant", <Sparkles key="a" size={15} />],
                  ["details", "Details", <Layers3 key="d" size={15} />],
                  ["playbook", "Knowledge", <BookOpen key="k" size={15} />],
                  ["audit", "History", <History key="h" size={15} />],
                ] as const
              ).map(([id, label, icon]) => (
                <button
                  key={id}
                  className={tab === id ? "active" : ""}
                  aria-pressed={tab === id}
                  onClick={() => setTab(id)}
                >
                  {icon}
                  {label}
                </button>
              ))}
            </div>
            {me.data?.demo_only && (
              <div className="perspective">
                <select
                  aria-label="Demo perspective"
                  value={me.data?.id}
                  onChange={(ev) => switchUser(ev.target.value)}
                  disabled={busy}
                >
                  {demoUsers.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.label}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
          {role === "incoming_treasurer" && e.year < 2027 && (
            <div className="info-banner">
              <LockKeyhole size={17} />
              Last year&apos;s event is read-only.
              <button onClick={replay} disabled={busy}>
                Plan next year&apos;s event <ArrowRight size={14} />
              </button>
            </div>
          )}
          {e.year >= 2027 && tab === "assistant" && (
            <HandoverStrip
              lessons={e.playbook?.knowledge.lessons ?? []}
              onCompare={compare}
            />
          )}
          {tab === "assistant" ? (
            <Assistant
              pkg={pkg}
              busy={busy}
              readOnly={readOnly}
              text={askText}
              onText={setAskText}
              onAsk={() => void askAssistant(askText)}
              onMove={(date) => void simulate({ ...draft, event_date: date })}
              onOpen={(id) => {
                const r = requirements.find((x) => x.id === id);
                if (r) openRequirement(r);
              }}
            />
          ) : tab === "details" ? (
            <>
              <div className="workspace-grid">
                <section className="panel intake-panel">
                  <div className="panel-heading">
                    <div>
                      <h2>Plan</h2>
                    </div>
                  </div>
                  <div className="intake-body">
                    <div className="plan-grid">
                      <label className="field">
                        <span>Event date</span>
                        <input
                          type="date"
                          aria-label="Event date"
                          value={draft.event_date ?? ""}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("event_date", ev.target.value || null)
                          }
                        />
                      </label>
                      <label className="field">
                        <span>Size</span>
                        <select
                          aria-label="Event size"
                          value={draft.scale ?? ""}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("scale", ev.target.value || null)
                          }
                        >
                          <option value="">Not sure</option>
                          <option value="small">Smaller event</option>
                          <option value="large">Larger event</option>
                        </select>
                      </label>
                      <label className="field">
                        <span>Where</span>
                        <select
                          aria-label="Venue"
                          value={draft.venue ?? ""}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("venue", ev.target.value || null)
                          }
                        >
                          <option value="">Not decided</option>
                          {venueOptions.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.label}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="field">
                        <span>Who pays</span>
                        <select
                          aria-label="Who pays"
                          value={draft.funding_source}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("funding_source", ev.target.value)
                          }
                        >
                          <option value="unknown">Not sure yet</option>
                          <option value="university">University funds</option>
                          <option value="org_account">Our own account</option>
                        </select>
                      </label>
                    </div>
                    <div className="section-label">ACTIVITIES</div>
                    <div
                      className="activity-chips"
                      role="group"
                      aria-label="Activities"
                    >
                      {activityOptions.map((a) => (
                        <label
                          key={a.id}
                          className={`chip ${draft.activities.includes(a.id) ? "on" : ""}`}
                        >
                          <input
                            type="checkbox"
                            checked={draft.activities.includes(a.id)}
                            disabled={readOnly || busy}
                            onChange={() => toggleActivity(a.id)}
                          />
                          {a.label}
                        </label>
                      ))}
                      <label
                        className={`chip ${draft.outside_guests ? "on" : ""}`}
                      >
                        <input
                          type="checkbox"
                          checked={!!draft.outside_guests}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("outside_guests", ev.target.checked)
                          }
                        />
                        Open to the community
                      </label>
                    </div>
                    <div className="section-label">QUOTE</div>
                    <button
                      type="button"
                      disabled={readOnly || busy}
                      className={`upload-zone ${readOnly ? "disabled" : ""}`}
                      aria-label="Upload vendor quote PDF"
                      onClick={() =>
                        !readOnly && !busy && fileRef.current?.click()
                      }
                      onDragOver={(ev) => ev.preventDefault()}
                      onDrop={(ev) => {
                        ev.preventDefault();
                        if (!readOnly && !busy && ev.dataTransfer.files[0])
                          void upload(ev.dataTransfer.files[0]);
                      }}
                    >
                      <span className="upload-icon">
                        <UploadCloud size={22} />
                      </span>
                      <strong>Drop a quote PDF</strong>
                      <p>
                        or <span>browse</span>
                      </p>
                    </button>
                    <input
                      type="file"
                      disabled={readOnly || busy}
                      ref={fileRef}
                      accept="application/pdf"
                      hidden
                      onChange={(ev) => {
                        if (ev.target.files?.[0])
                          void upload(ev.target.files[0]);
                        ev.target.value = "";
                      }}
                    />
                    {e.documents
                      .filter((d) => d.category === "quote")
                      .slice(-1)
                      .map((doc) => (
                        <button
                          key={doc.id}
                          className="document-card"
                          onClick={() => {
                            setPreview(doc);
                            setModal("preview");
                          }}
                        >
                          <div className="pdf-icon">PDF</div>
                          <span>
                            <strong>{doc.filename}</strong>
                            <small>Quote</small>
                          </span>
                          <ArrowUpRight size={15} />
                        </button>
                      ))}
                    {suspicious && (
                      <div className="poison-notice">
                        <ShieldCheck size={15} />
                        <span>
                          <b>Vendor instructions ignored</b>
                        </span>
                      </div>
                    )}
                    <div className="section-label">
                      FROM THE QUOTE{" "}
                      <span className="soft-badge">Verify values</span>
                    </div>
                    <label className="field">
                      <span>Vendor</span>
                      <input
                        value={draft.vendor.name ?? ""}
                        placeholder="Unknown"
                        disabled={readOnly || busy}
                        onChange={(ev) =>
                          setDraft({
                            ...draft,
                            vendor: {
                              ...draft.vendor,
                              name: ev.target.value || null,
                            },
                          })
                        }
                        onBlur={() =>
                          draft.vendor.name !== e.facts.vendor.name &&
                          simulate(draft)
                        }
                      />
                    </label>
                    <div className="line-items">
                      {(
                        [
                          {
                            field: "food_amount",
                            label: "Food & catering",
                            category: "Food",
                          },
                          {
                            field: "apparel_amount",
                            label: "Custom apparel",
                            category: "Apparel",
                          },
                          {
                            field: "gift_card_amount",
                            label: "Gift cards",
                            category: "Restricted",
                          },
                        ] as const
                      ).map((item) => (
                        <div className="line-item" key={item.field}>
                          <span>
                            <b>{item.label}</b>
                            <small>{item.category}</small>
                          </span>
                          <label className="money-field">
                            <span>$</span>
                            <input
                              aria-label={item.label + " amount"}
                              type="number"
                              min="0"
                              step="0.01"
                              value={draft[item.field] ?? ""}
                              disabled={busy || readOnly}
                              onChange={(ev) =>
                                change(
                                  item.field,
                                  ev.target.value || null,
                                  false,
                                )
                              }
                              onBlur={() =>
                                draft[item.field] !== e.facts[item.field] &&
                                simulate(draft)
                              }
                            />
                          </label>
                        </div>
                      ))}
                      <div className="quote-extra">
                        <label>
                          Sales tax{" "}
                          <input
                            aria-label="Sales tax"
                            type="number"
                            step="0.01"
                            min="0"
                            value={draft.sales_tax ?? ""}
                            disabled={readOnly || busy}
                            onChange={(ev) =>
                              change(
                                "sales_tax",
                                ev.target.value || null,
                                false,
                              )
                            }
                            onBlur={() =>
                              draft.sales_tax !== e.facts.sales_tax &&
                              simulate(draft)
                            }
                          />
                        </label>
                        <span>
                          Gratuity ({e.facts.gratuity_percent ?? "?"}%){" "}
                          <b>{currency(e.analysis.budget.gratuity)}</b>
                        </span>
                      </div>
                      <div className="quote-total">
                        <span>Quote total</span>
                        <strong data-testid="quote-total">
                          {currency(e.analysis.budget.total)}
                        </strong>
                      </div>
                    </div>
                    <details className="provenance">
                      <summary>
                        <FileText size={12} />
                        Where these came from <ChevronDown size={12} />
                      </summary>
                      {e.provenance.slice(-8).map((p, i) => (
                        <div key={i}>
                          <b>
                            {p.field.replaceAll("_", " ")} ·{" "}
                            {p.page ? `page ${p.page}` : "user entry"}
                          </b>
                          <p>{p.passage}</p>
                          <small>
                            {p.status}
                            {p.bbox ? " · page coordinates recorded" : ""}
                          </small>
                        </div>
                      ))}
                    </details>
                    <label className="field">
                      <span>On or off campus</span>
                      <select
                        aria-label="Event location"
                        value={draft.location ?? "unknown"}
                        disabled={busy || readOnly}
                        onChange={(ev) =>
                          change(
                            "location",
                            ev.target.value === "unknown"
                              ? null
                              : ev.target.value,
                          )
                        }
                      >
                        <option value="unknown">Unknown</option>
                        <option value="on_campus">On campus</option>
                        <option value="off_campus">Off campus</option>
                      </select>
                    </label>
                  </div>
                  <div className="intake-footer">
                    <button
                      className={`button full ${e.confirmed ? "confirmed" : "primary"}`}
                      disabled={busy || readOnly || e.confirmed}
                      onClick={() => simulate(draft, true)}
                    >
                      <Check size={15} />
                      {e.confirmed ? "Plan confirmed" : "Confirm the plan"}
                    </button>
                  </div>
                </section>
                <Graph
                  event={e}
                  onRequirement={openRequirement}
                  onTask={openTask}
                />
                <section className="panel action-panel" id="action-center">
                  <div className="panel-heading">
                    <div>
                      <h2>
                        What it takes{" "}
                        <span className="count">{actionCount}</span>
                      </h2>
                    </div>
                  </div>
                  <div className="action-body">
                    <div className="action-list">
                      {requirements.map((r) => (
                        <button
                          className={`finding-row ${r.verdict === "INFO" ? "info-row" : ""}`}
                          key={r.id}
                          onClick={() => openRequirement(r)}
                        >
                          <span
                            className={`finding-indicator ${r.late ? "fail" : verdictTone[r.verdict]}`}
                          >
                            {r.verdict === "NOT_WITH_FUNDS" ? (
                              <Ban size={13} />
                            ) : r.verdict === "ASK" ? (
                              <CircleHelp size={13} />
                            ) : r.verdict === "ANSWERED" ? (
                              <BadgeCheck size={13} />
                            ) : r.verdict === "INFO" ? (
                              <Info size={13} />
                            ) : (
                              <Clock3 size={13} />
                            )}
                          </span>
                          <span>
                            <b>{r.title}</b>
                            <small>
                              {r.late
                                ? `Past deadline · was due ${prettyDate(r.due_date)}`
                                : r.verdict === "NOT_WITH_FUNDS"
                                  ? `${currency(r.amount)} · not with university funds`
                                  : r.verdict === "ASK"
                                    ? `Ask ${r.office.split(/·|→|\(/)[0].trim()}`
                                    : r.verdict === "ANSWERED"
                                      ? "Office answered · verified"
                                      : r.due_date
                                        ? `Due ${prettyDate(r.due_date)} · ${r.office.split(/·|→|\(/)[0].trim()}`
                                        : r.office.split(/·|→|\(/)[0].trim()}
                            </small>
                          </span>
                          <ChevronRight size={13} />
                        </button>
                      ))}
                    </div>
                    <div className="review-box">
                      <span>
                        <ShieldCheck size={16} />
                        <strong>Advisor review</strong>
                      </span>
                      <p>
                        {taskFor("advisor")?.status === "COMPLETED"
                          ? "Internal review recorded"
                          : e.confirmed
                            ? "Not reviewed yet"
                            : "Waiting for the plan to be confirmed"}
                      </p>
                      {role === "advisor" && (
                        <button
                          className="button small full"
                          disabled={
                            busy ||
                            readOnly ||
                            !e.confirmed ||
                            taskFor("advisor")?.status === "COMPLETED"
                          }
                          onClick={() =>
                            transition(taskFor("advisor")!.id, "COMPLETED")
                          }
                        >
                          Record internal review
                          <LockKeyhole size={12} />
                        </button>
                      )}
                    </div>
                  </div>
                </section>
              </div>
              <section className="panel task-panel">
                <div className="task-heading">
                  <div>
                    <h2>
                      Tasks{" "}
                      <span className="count">{e.tasks.length} tasks</span>
                    </h2>
                  </div>
                </div>
                <div className="task-table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>TASK</th>
                        <th>OFFICE</th>
                        <th>DUE</th>
                        <th>OWNER</th>
                        <th>STATUS</th>
                        <th>NEXT</th>
                      </tr>
                    </thead>
                    <tbody>
                      {e.tasks.map((t) => (
                        <tr key={t.id}>
                          <td>
                            <span
                              className={`task-symbol ${t.status === "COMPLETED" ? "completed" : ""}`}
                            >
                              {t.status === "COMPLETED" ? (
                                <Check size={13} />
                              ) : t.task_type === "official" ? (
                                <LockKeyhole size={12} />
                              ) : (
                                <FileCheck2 size={13} />
                              )}
                            </span>
                            <b>{t.title}</b>
                            {t.task_type === "question" && (
                              <small className="authority-label">
                                Question
                              </small>
                            )}
                          </td>
                          <td className="office-cell">{t.office ?? "—"}</td>
                          <td>
                            {t.due_date ? (
                              <span
                                className={`due ${t.due_date < e.scenario_date && t.status !== "COMPLETED" ? "late" : ""}`}
                              >
                                {prettyDate(t.due_date)}
                                {t.due_date < e.scenario_date &&
                                  t.status !== "COMPLETED" &&
                                  " · late"}
                              </span>
                            ) : t.task_type === "official" ||
                              t.task_type === "question" ? (
                              <span className="due unknown">Ask them</span>
                            ) : (
                              <span className="due">—</span>
                            )}
                          </td>
                          <td>
                            <select
                              className="owner-select"
                              aria-label={`Assign ${t.title}`}
                              disabled={busy || readOnly}
                              value={t.assigned_user_id ?? ""}
                              onChange={(ev) =>
                                perform(async () => {
                                  await post(
                                    `/events/${e.id}/tasks/${t.id}/assign`,
                                    { user_id: ev.target.value },
                                  );
                                  await refresh();
                                }, "Assigned.")
                              }
                            >
                              <option value="">
                                {t.owner_role.replaceAll("_", " ")}
                              </option>
                              {demoUsers
                                .filter((u) =>
                                  org === "ieee"
                                    ? u.id.startsWith("ieee")
                                    : u.id.startsWith("rha"),
                                )
                                .map((u) => (
                                  <option key={u.id} value={u.id}>
                                    {u.label.split(" · ")[0]}
                                  </option>
                                ))}
                            </select>
                          </td>
                          <td>
                            <span
                              className={`task-status ${t.status.toLowerCase()}`}
                            >
                              {t.status.replaceAll("_", " ")}
                            </span>
                          </td>
                          <td>
                            {t.key === "facts" ? (
                              <span className="success-text">
                                {e.confirmed ? "Done" : "—"}
                              </span>
                            ) : t.status === "COMPLETED" ? (
                              <span className="success-text">
                                {t.task_type === "internal_review"
                                  ? "Internal review recorded"
                                  : t.task_type === "official"
                                    ? "Approval recorded"
                                    : t.task_type === "question"
                                      ? "Answered"
                                      : "Done"}
                              </span>
                            ) : (
                              <button
                                className="text-button"
                                disabled={readOnly || busy}
                                onClick={() => openTask(t)}
                              >
                                {t.task_type === "question" ? "Ask" : "Open"}
                                <ArrowRight size={12} />
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          ) : tab === "playbook" ? (
            <section className="memory-layout">
              <div className="panel memory-main">
                <h2>What we know</h2>
                {e.guidance.length ? (
                  e.guidance.map((g) => (
                    <KnowledgeEntry
                      key={g.id}
                      g={g}
                      role={role}
                      busy={busy}
                      onAction={advisorAction}
                    />
                  ))
                ) : (
                  <div className="empty-state">Nothing yet.</div>
                )}
                <h3>Lessons</h3>
                {(e.playbook?.knowledge.lessons ?? []).map((lesson, i) => (
                  <div className="lesson" key={lesson}>
                    <span>0{i + 1}</span>
                    <p>{lesson}</p>
                  </div>
                ))}
                <h3>Lead times</h3>
                <div className="lead-times">
                  {e.playbook?.knowledge.lead_times?.map((v) => (
                    <div key={v.step}>
                      <Clock3 size={18} />
                      <b>{v.days} days</b>
                      <span>{v.step}</span>
                      <small>{v.label}</small>
                    </div>
                  ))}
                </div>
              </div>
              {e.documents.some((d) => d.zone === 3) && (
                <div className="panel memory-aside">
                  <h3>Protected files</h3>
                  {e.documents
                    .filter((d) => d.zone === 3)
                    .map((d) => (
                      <button
                        className="restricted-document"
                        key={d.id}
                        onClick={() =>
                          perform(async () => {
                            await api(`/documents/${d.id}`);
                            setPreview(d);
                            setModal("preview");
                          })
                        }
                      >
                        <LockKeyhole size={15} />
                        <span>
                          {d.filename}
                          <small>{d.restricted ? "Locked" : "Open"}</small>
                        </span>
                        <ArrowUpRight size={14} />
                      </button>
                    ))}
                </div>
              )}
            </section>
          ) : (
            <section className="panel audit-panel">
              <h2>History</h2>
              {e.audit.length ? (
                e.audit.map((a) => (
                  <div className="audit-row" key={a.id}>
                    <span>
                      <History size={16} />
                    </span>
                    <div>
                      <b>{a.action.replaceAll("_", " ")}</b>
                      <small>{a.user_id ?? "System"}</small>
                    </div>
                    <time>{new Date(a.created_at).toLocaleString()}</time>
                  </div>
                ))
              ) : (
                <div className="empty-state">Nothing yet.</div>
              )}
            </section>
          )}
        </main>
      </div>
      {identityPending && (
        <div className="privacy-curtain" role="status">
          <ShieldCheck size={26} />
          <strong>Verifying workspace access</strong>
          <span>Changing the authenticated demo identity…</span>
        </div>
      )}
      {busy && (
        <div className="working-indicator" role="status">
          <Loader2 size={14} className="spin" />
          Updating workspace…
        </div>
      )}
      {toast && !modal && (
        <div
          className={`toast ${toast.error ? "error" : ""}`}
          role={toast.error ? "alert" : "status"}
        >
          {toast.error ? <CircleAlert size={18} /> : <Check size={18} />}
          <span>{toast.text}</span>
          <button
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
          >
            <X size={15} />
          </button>
        </div>
      )}
      {modal && (
        <Dialog
          wide={modal === "preview"}
          onClose={() => setModal(null)}
          label={
            modal === "requirement"
              ? "Requirement details"
              : modal === "answer"
                ? "Record an answer"
                : modal === "preview"
                  ? "Private PDF preview"
                  : modal === "task"
                    ? "Workflow task details"
                    : modal === "comparison"
                      ? "Compared with last year"
                      : "Draft message"
          }
        >
          {modal === "requirement" && requirement && (
            <>
              <h2>{requirement.title}</h2>
              <span
                className={`status-tag ${requirement.late ? "fail" : verdictTone[requirement.verdict]}`}
              >
                {requirement.late
                  ? "PAST DEADLINE"
                  : verdictLabel[requirement.verdict].toUpperCase()}
              </span>
              <p className="modal-lead">{requirement.summary}</p>
              <div className="remediation">
                <b>Do this</b>
                <p>{requirement.action}</p>
              </div>
              <div className="req-meta">
                <span>
                  <small>WHO DECIDES</small>
                  {requirement.office}
                </span>
                <span>
                  <small>BY WHEN</small>
                  {requirement.due_date
                    ? `${prettyDate(requirement.due_date, true)} · ${requirement.lead_note ?? ""}`
                    : "Ask them"}
                </span>
                {requirement.amount && (
                  <span>
                    <small>AMOUNT</small>
                    {currency(requirement.amount)}
                  </span>
                )}
              </div>
              {requirement.alternative && (
                <div className="alternative">
                  <b>Or</b>
                  <p>{requirement.alternative}</p>
                </div>
              )}
              {requirement.note && (
                <p className="tiny-note">{requirement.note}</p>
              )}
              <h3>Sources</h3>
              {requirement.source_ids.map((id) => {
                const source = e.sources.find((src) => src.id === id);
                return source ? (
                  <div className="source-card" key={id}>
                    <div>
                      <FileText size={17} />
                      <b>{source.name}</b>
                    </div>
                    <p>{source.passage}</p>
                    <small>{source.version}</small>
                    {source.source_url ? (
                      <a
                        href={source.source_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open the source <ArrowUpRight size={11} />
                      </a>
                    ) : (
                      <small className="pending-link">Link pending</small>
                    )}
                  </div>
                ) : null;
              })}
              <h3>What we know</h3>
              {requirement.guidance.length ? (
                requirement.guidance.map((g) => (
                  <KnowledgeEntry
                    key={g.id}
                    g={g}
                    role={role}
                    busy={busy}
                    onAction={advisorAction}
                  />
                ))
              ) : (
                <p className="tiny-note">Nothing yet.</p>
              )}
              {requirement.verdict !== "INFO" && (
                <div className="task-detail-actions">
                  <button
                    className="button quiet"
                    onClick={() => draftQuestion(requirement)}
                  >
                    <Send size={14} />
                    Draft the question
                  </button>
                  <button
                    className="button primary"
                    disabled={readOnly || busy}
                    onClick={() => openAnswer(requirement)}
                  >
                    <NotebookPen size={14} />
                    Record an answer
                  </button>
                </div>
              )}
            </>
          )}
          {modal === "answer" && answerForm && (
            <>
              <h2>Record an answer</h2>

              <div
                className="level-picker"
                role="radiogroup"
                aria-label="Evidence level"
              >
                {([2, 3, 4] as const).map((level) => (
                  <label
                    key={level}
                    className={`chip ${answerForm.level === level ? "on" : ""}`}
                  >
                    <input
                      type="radio"
                      name="level"
                      checked={answerForm.level === level}
                      onChange={() => setAnswerForm({ ...answerForm, level })}
                    />
                    {level === 2
                      ? "Office replied in writing"
                      : level === 3
                        ? "It happened to us"
                        : "Someone remembers"}
                  </label>
                ))}
              </div>
              <label className="field">
                <span>Office or person</span>
                <input
                  value={answerForm.office}
                  onChange={(ev) =>
                    setAnswerForm({ ...answerForm, office: ev.target.value })
                  }
                />
              </label>
              <label className="field">
                <span>Question</span>
                <textarea
                  className="email-editor short"
                  value={answerForm.question}
                  onChange={(ev) =>
                    setAnswerForm({ ...answerForm, question: ev.target.value })
                  }
                />
              </label>
              <label className="field">
                <span>Their answer</span>
                <textarea
                  className="email-editor short"
                  aria-label="Answer"
                  value={answerForm.answer}
                  onChange={(ev) =>
                    setAnswerForm({ ...answerForm, answer: ev.target.value })
                  }
                />
              </label>
              <div className="sim-grid">
                <label className="field">
                  <span>Notice needed (days)</span>
                  <input
                    type="number"
                    min="1"
                    max="120"
                    value={answerForm.lead_days}
                    onChange={(ev) =>
                      setAnswerForm({
                        ...answerForm,
                        lead_days: ev.target.value,
                      })
                    }
                  />
                </label>
                <label className="field">
                  <span>Applies to</span>
                  <select
                    value={answerForm.venue}
                    onChange={(ev) =>
                      setAnswerForm({ ...answerForm, venue: ev.target.value })
                    }
                  >
                    <option value="">Any venue</option>
                    {venueOptions.map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {answerForm.topic === "inflatable" && me.data?.demo_only && (
                <button
                  className="text-button"
                  onClick={() =>
                    setAnswerForm({
                      ...answerForm,
                      question: demoAnswer.question,
                      answer: demoAnswer.answer,
                      office: demoAnswer.office,
                      lead_days: String(demoAnswer.lead_days),
                      venue: demoAnswer.scope.venue,
                      level: 2,
                      fictional: true,
                    })
                  }
                >
                  Use demo reply
                </button>
              )}
              <div className="task-detail-actions">
                <button
                  className="button primary"
                  disabled={
                    busy ||
                    !answerForm.answer.trim() ||
                    !answerForm.question.trim()
                  }
                  onClick={saveAnswer}
                >
                  <NotebookPen size={14} />
                  Save to knowledge
                </button>
              </div>
              <p className="tiny-note">No passwords or card numbers.</p>
            </>
          )}
          {modal === "preview" && preview && (
            <>
              <h2>{preview.filename}</h2>
              <iframe
                title="Private quote PDF"
                src={`/api/documents/${preview.id}/download`}
              />
            </>
          )}
          {modal === "email" && (
            <>
              <h2>Draft</h2>
              <textarea
                className="email-editor"
                aria-label="Draft vendor email"
                value={email}
                onChange={(ev) => setEmail(ev.target.value)}
              />
              <button
                className="button primary"
                onClick={() =>
                  perform(
                    () => navigator.clipboard.writeText(email),
                    "Copied.",
                  )
                }
              >
                <Mail size={15} />
                Copy
              </button>
            </>
          )}
          {modal === "task" && e.tasks.find((t) => t.id === selectedTaskId) && (
            <TaskDetail
              task={e.tasks.find((t) => t.id === selectedTaskId)!}
              event={e}
              busy={busy}
              readOnly={readOnly}
              onTransition={transition}
              onUpload={uploadEvidence}
              onAnswer={() => {
                const task = e.tasks.find((t) => t.id === selectedTaskId);
                const r = requirements.find((x) => x.id === task?.key);
                if (r) openAnswer(r);
              }}
            />
          )}
          {modal === "comparison" && comparison && (
            <>
              <h2>Compared with last year</h2>
              <h3>Carried forward</h3>
              {comparison.carried_knowledge.length ? (
                comparison.carried_knowledge.map((k, i) => (
                  <div className="comparison-row" key={`${k.topic}-${i}`}>
                    <b>{k.topic.replaceAll("_", " ")}</b>
                    <span className={`level-badge l${k.level}`}>
                      {k.level} · {k.level_label}
                    </span>
                    <p>
                      {k.applies_to_new_date
                        ? "Still applies to the new date."
                        : `Re-check needed${k.valid_until ? `: it was valid until ${k.valid_until}` : ""}.`}
                    </p>
                  </div>
                ))
              ) : (
                <p className="tiny-note">No saved answers yet.</p>
              )}
              {comparison.changes.length > 0 && <h3>What changed</h3>}
              {comparison.changes.map((c) => (
                <div className="comparison-row" key={c.id}>
                  <b>{c.title}</b>
                  <span className="status-tag">{c.before}</span>
                  <ArrowRight size={15} />
                  <span className="status-tag">{c.after}</span>
                  <p>{c.detail}</p>
                </div>
              ))}
            </>
          )}
          {toast && (
            <div
              className={`dialog-toast ${toast.error ? "error" : ""}`}
              role={toast.error ? "alert" : "status"}
            >
              {toast.error ? <CircleAlert size={17} /> : <Check size={17} />}
              <span>{toast.text}</span>
              <button
                aria-label="Dismiss notification"
                onClick={() => setToast(null)}
              >
                <X size={14} />
              </button>
            </div>
          )}
        </Dialog>
      )}
    </div>
  );
}
function KnowledgeEntry({
  g,
  role,
  busy,
  onAction,
}: {
  g: Guidance;
  role?: string;
  busy: boolean;
  onAction: (g: Guidance, action: "verify" | "share") => void;
}) {
  return (
    <div className={`knowledge-entry l${g.level}`}>
      <div className="knowledge-top">
        <span className={`level-badge l${g.level}`}>
          {g.level} · {g.level_label}
        </span>
        {g.fictional && <span className="fiction-badge">Fictional demo</span>}
        {g.applies === false && (
          <span className="recheck-badge">Re-check for this event</span>
        )}
        {!g.own_org && (
          <span className="shared-badge">Shared by {g.org_name}</span>
        )}
      </div>
      <b>{g.question}</b>
      <p>{g.answer}</p>
      <small>
        {g.office ? `${g.office} · ` : ""}recorded by{" "}
        {g.recorded_by_name ?? g.recorded_by}
        {g.verified_by
          ? ` · verified by ${g.verified_by_name ?? g.verified_by}`
          : g.level === 2
            ? " · awaiting advisor verification"
            : " · unverified"}
        {g.scope?.venue
          ? ` · scope: ${g.scope.venue.replaceAll("_", " ")}`
          : ""}
        {g.valid_until ? ` · re-check by ${g.valid_until}` : ""}
        {g.visibility === "campus" ? " · shared campus-wide" : ""}
      </small>
      {role === "advisor" && g.own_org && (
        <div className="knowledge-actions">
          {g.level === 2 && !g.verified_by && (
            <button
              className="button small"
              disabled={busy}
              onClick={() => onAction(g, "verify")}
            >
              <BadgeCheck size={13} /> Verify
            </button>
          )}
          {g.level === 2 && g.verified_by && g.visibility === "org" && (
            <button
              className="button small quiet"
              disabled={busy}
              onClick={() => onAction(g, "share")}
            >
              <Share2 size={13} /> Share with other orgs
            </button>
          )}
        </div>
      )}
    </div>
  );
}
