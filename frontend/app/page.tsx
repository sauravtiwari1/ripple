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
import EagleHubPanel from "@/components/eagle-hub";
import Dialog from "@/components/dialog";
import {
  WorkspaceSkeleton,
  DemoGuide,
  ConnectionBanner,
  HandoverStrip,
  Mark,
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
  ChevronsUpDown,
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
  MapPin,
  NotebookPen,
  Pencil,
  Plus,
  Send,
  Share2,
  Trash2,
  ShieldCheck,
  Sparkles,
  UploadCloud,
  Users,
  Wallet,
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
  taskStatus,
  verdictLabel,
  verdictTone,
} from "@/components/types";
const LazyGraph = lazy(() => import("@/components/workflow-graph"));
const Graph = (props: React.ComponentProps<typeof LazyGraph>) => (
  <Suspense
    fallback={
      <div className="panel graph-panel loading">
        <Loader2 className="spin" aria-hidden="true" /> Loading…
      </div>
    }
  >
    <LazyGraph {...props} />
  </Suspense>
);
// Which demo step the saved data has reached: 0 describe, 1 fix the date, 2 add the quote,
// 3 track, 4 ask, 5 verify, 6 hand over, 7 done. Describe and fix the date are safe to repeat.
const demoStageFrom = (
  view: EventView,
  collection: EventSummary[] = [],
  role?: string,
) => {
  if (
    role === "incoming_treasurer" ||
    view.year >= 2027 ||
    collection.some((x) => x.year >= 2027)
  )
    return 7;
  const asked = view.guidance.filter(
    (g) => g.level === 2 && g.own_org && g.topic === "inflatable",
  );
  if (asked.some((g) => g.verified_by)) return 6;
  if (asked.length) return 5;
  if (view.confirmed) return 4;
  // A blank new event hasn't been described; a described one may still need its date fixed,
  // then its quote.
  if (!view.facts.event_date) return 0;
  if (view.analysis.feasibility.status === "NOT_FEASIBLE_AS_PLANNED") return 1;
  if (!view.documents.some((d) => d.category === "quote")) return 2;
  return 3;
};
const demoUsers = [
  { id: "rha-treasurer", label: "Maya · RHA Treasurer" },
  { id: "rha-advisor", label: "Jordan · RHA Advisor" },
  { id: "rha-incoming", label: "Alex · Incoming Treasurer" },
  { id: "ieee-officer", label: "Sam · IEEE Officer" },
  { id: "policy-admin", label: "Riley · Policy reviewer" },
];
const activityOptions: { id: Activity; label: string }[] = [
  { id: "food", label: "Food" },
  { id: "giveaway_apparel", label: "Giveaway shirts" },
  { id: "gift_cards", label: "Gift card prizes" },
  { id: "inflatable", label: "Inflatable" },
  { id: "tent_or_stage", label: "Tent or stage" },
  { id: "performer", label: "DJ or speaker" },
  { id: "printing", label: "Printed flyers" },
  { id: "movie", label: "Movie showing" },
  { id: "raffle", label: "Raffle" },
  { id: "bake_sale", label: "Bake sale" },
];
// Plan facts that change the rules, shown as chips beside the activities.
const factChips = [
  { field: "outside_guests", label: "Open to the community" },
  { field: "members_only", label: "Members only" },
  { field: "money_collected", label: "Selling tickets or items" },
  { field: "alcohol", label: "Alcohol" },
] as const;
const venueOptions = [
  { id: "outdoor_space", label: "Outdoor lawn" },
  { id: "union_complex", label: "Union Complex" },
  { id: "residence_hall", label: "Residence hall" },
  { id: "academic_building", label: "Classroom or academic building" },
  { id: "campus_building", label: "Other building" },
];
const foodOptions = [
  { id: "eagle_dining", label: "Eagle Dining" },
  { id: "caterer", label: "Another caterer" },
  { id: "donated", label: "Donated" },
  { id: "homemade", label: "Made by members" },
];
const verdictRank = {
  NOT_ALLOWED: 0,
  NOT_WITH_FUNDS: 1,
  ASK: 2,
  ACTION: 3,
  ANSWERED: 4,
  INFO: 5,
};
const prettyDate = (d: string | null | undefined, year = false) =>
  d
    ? new Intl.DateTimeFormat("en-US", {
        month: "short",
        day: "numeric",
        ...(year ? { year: "numeric" } : {}),
      })
        .format(new Date(d + "T12:00:00"))
        .replace(" ", "\u00a0")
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
// A made-up office reply for the walkthrough. It's saved as fictional, the header says
// "Demo data", and the presenter says it out loud.
const demoAnswer = {
  topic: "inflatable",
  question:
    "Can we use a rented inflatable on an outdoor campus lawn for Fall Fest Carnival, and what do you need from us and the vendor?",
  answer:
    "An inflatable on the lawn can be approved under our supervision. Send the vendor's certificate of insurance, the anchoring plan (weights or stakes), and the rental agreement for Procurement contract review. Please allow 14 days.",
  level: 2 as const,
  office: "Physical Plant",
  lead_days: 14,
  scope: { venue: "outdoor_space" },
  fictional: true,
};
// Read aloud in the walkthrough. Dec 2 is on purpose: 23 days from the Nov 9 demo is under
// LSI's 4-week minimum, and on the real campus calendar it's the evening of SGA's
// "Lighting the Way for the Holidays". One click moves it to a date that fixes both.
const demoDescription =
  "Fall Fest Carnival on the lawn Dec 2 at 6 pm, about 120 students and families. Food from Pine & Plate, free t-shirts, gift card prizes and a bounce house. It's a larger event paid with SGA funds.";
// The question each office is asked, in plain words, when the rules can't settle it.
const officeQuestions: Record<string, string> = {
  inflatable:
    "Can we have a rented inflatable on the lawn for this event? If so, what do you need from us and from the vendor, and how far ahead should we ask?",
  structures:
    "Can we set up a tent or stage for this event? What do you need from us, and how far ahead should we ask?",
  police:
    "Does this event need a University Police officer? If it does, how do we arrange and pay for one?",
  contract: "Who should sign the vendor agreements for this event?",
  food: "Can our members serve food they make themselves at this event? What do we need to do first?",
  apparel: "How can we pay for shirts for this event?",
  gift: "How can we pay for prizes for this event?",
};
const placePhrase: Record<string, string> = {
  outdoor_space: "on an outdoor lawn on campus",
  union_complex: "in the Union",
  residence_hall: "in a residence hall",
  academic_building: "in an academic building",
  campus_building: "in a campus building",
};
// "18:30" -> "6:30 PM"
const clockLabel = (t: string) => {
  const [h, m] = t.split(":").map(Number);
  return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "AM" : "PM"}`;
};
const currency = (v: string | null | undefined) =>
  v == null
    ? "Unknown"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(Number(v));
const stamp = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});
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
  gratuity_percent: z
    .string()
    .regex(/^\d+(\.\d{1,2})?$/, "Use a gratuity percent like 0, 18, or 20.")
    .refine((v) => Number(v) <= 100, "Gratuity must be at most 100%.")
    .nullable(),
});
// What the quote total is still waiting for, in plain words.
const totalNeeds: Record<string, string> = {
  food_amount: "food & catering",
  apparel_amount: "custom apparel",
  gift_card_amount: "gift cards",
  gratuity_percent: "gratuity %",
  sales_tax: "sales tax",
};
const listOf = (items: string[]) =>
  items.length < 2
    ? items.join("")
    : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
export default function Home() {
  return (
    <QueryClientProvider client={queryClient}>
      <Workspace />
    </QueryClientProvider>
  );
}
const tabs = [
  ["assistant", "Assistant", Sparkles],
  ["details", "Details", Layers3],
  ["knowledge", "Knowledge", BookOpen],
  ["history", "History", History],
] as const;
type Tab = (typeof tabs)[number][0];
const tabFromUrl = (): Tab => {
  const value = new URLSearchParams(location.search).get("tab");
  return tabs.find(([id]) => id === value)?.[0] ?? "assistant";
};
function Workspace() {
  const qc = useQueryClient();
  const [eventId, setEventId] = useState<number | null>(null);
  const [tab, setTabState] = useState<Tab>(tabFromUrl);
  // The open tab lives in the URL so a reload or a shared link lands in the same place.
  const setTab = useCallback((next: Tab) => {
    setTabState(next);
    const url = new URL(location.href);
    if (next === "assistant") url.searchParams.delete("tab");
    else url.searchParams.set("tab", next);
    if (url.href !== location.href) history.replaceState(null, "", url);
  }, []);
  const [demoStage, setDemoStage] = useState(0);
  const [askText, setAskText] = useState("");
  const [said, setSaid] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [nameDraft, setNameDraft] = useState("");
  const cancelRename = useRef(false);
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
    | "delete"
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
    // The campus policy reviewer has no student events; their screen is /policy.
    if (role === "policy_admin") location.assign("/policy");
  }, [role]);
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
  const stageSynced = useRef(false);
  useEffect(() => {
    if (e) {
      setDraft(e.facts);
      localStorage.setItem("ripple-event", String(e.id));
      if (e.year >= 2027) setDemoStage(7);
      else if (!stageSynced.current && e.playbook)
        // The demo bar's step lives in this page, but its results live on the server.
        // After a reload, continue from the saved data instead of starting over.
        setDemoStage(demoStageFrom(e, events.data, role));
      stageSynced.current = true;
    }
  }, [e, events.data, role]);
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
        err instanceof Error ? err.message : "Something went wrong. Try again.",
        true,
      );
    } finally {
      setBusy(false);
      setIdentityPending(false);
    }
  };
  const updateCache = (value: EventView) => {
    qc.setQueryData(["event", value.id, me.data?.id], value);
    qc.setQueryData<EventSummary[]>(["events", me.data?.id], (old) =>
      old?.map((item) =>
        item.id === value.id ? { ...item, name: value.name } : item,
      ),
    );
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
  // Opens a requirement for the demo. After asking, it scrolls to the new office answer;
  // after verifying, it stays at the top, where the verdict and the new due date are.
  const showAnswer = (id: string, scrollToAnswer = true) => {
    setReqId(id);
    setModal("requirement");
    if (!scrollToAnswer) return;
    requestAnimationFrame(() =>
      requestAnimationFrame(() =>
        document
          .querySelector("dialog .knowledge-entry.l2")
          ?.scrollIntoView({ block: "nearest" }),
      ),
    );
  };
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
      // Like any assistant: the message moves into the answer and the box is ready for the next one.
      setSaid(text);
      setAskText("");
      if (result.assistant.note) notify(result.assistant.note);
      return result;
    });
    return reply;
  };
  const renameEvent = async (value: string) => {
    setRenaming(false);
    if (cancelRename.current) {
      cancelRename.current = false;
      return;
    }
    const name = value.trim().replace(/\s+/g, " ");
    if (!e || !name || name === e.name) return;
    await perform(async () => {
      updateCache(await post<EventView>(`/events/${e.id}/rename`, { name }));
    }, "Renamed.");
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
      setSaid(null);
      setTab("assistant");
    }
  };
  const deleteEvent = async () => {
    if (!e) return;
    const id = e.id;
    const done = await perform(async () => {
      await api(`/events/${id}`, { method: "DELETE" });
      return true;
    }, "Event deleted.");
    if (!done) return;
    setModal(null);
    setSaid(null);
    setAskText("");
    setAssistantResult(null);
    localStorage.removeItem("ripple-event");
    qc.setQueryData<EventSummary[]>(["events", me.data?.id], (old) =>
      (old ?? []).filter((item) => item.id !== id),
    );
    qc.removeQueries({ queryKey: ["event", id] });
    setEventId(null);
    setTab("assistant");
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
    if (user.id !== me.data?.id) setSaid(null);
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
      if (id === "policy-admin") {
        // Campus policy review is its own page; the reviewer has no student events.
        await post("/demo/session", { user_id: id });
        location.assign("/policy");
        return;
      }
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
      setSaid(null);
      setAssistantResult(null);
    }, "Demo restarted.");
  const runDemoBeat = async () => {
    if (!e) return;
    if (demoStage === 0) {
      setTab("assistant");
      setAskText(demoDescription);
      if (await askAssistant(demoDescription)) setDemoStage(1);
    } else if (demoStage === 1) {
      // The same date the answer's own button offers: the first that meets the deadline
      // and, when the campus calendar is loaded, has no similar events.
      const target =
        e.calendar?.suggested_date ??
        e.analysis.feasibility.earliest_feasible_date;
      if (!target || (await simulate({ ...e.facts, event_date: target })))
        setDemoStage(2);
    } else if (demoStage === 2) {
      // Details: the caterer's quote goes in (or was dropped in by hand), and its prices
      // show up in what it takes, the graph and the tasks.
      setTab("details");
      if (e.documents.some((d) => d.category === "quote")) setDemoStage(3);
      else {
        const updated = await perform(
          () => post<EventView>(`/events/${e.id}/demo-quote`),
          "Quote read.",
        );
        if (updated) {
          updateCache(updated);
          setDemoStage(3);
        }
      }
    } else if (demoStage === 3) {
      // Confirm the plan, then show the tasks it unlocked.
      if (e.confirmed || (await simulate(e.facts, true))) {
        showTasks();
        setDemoStage(4);
      }
    } else if (demoStage === 4) {
      // Ask once, on screen: the inflatable opens with its rule, last year's note,
      // and the office's (fictional) reply. Nothing is saved twice.
      const inflatable = e.analysis.requirements.find(
        (r) => r.id === "inflatable",
      );
      const open = inflatable?.verdict === "ASK";
      const alreadyAsked = e.guidance.some(
        (g) => g.level === 2 && g.own_org && g.topic === "inflatable",
      );
      const saved =
        !open ||
        alreadyAsked ||
        (await perform(async () => {
          const updated = await post<EventView>(`/events/${e.id}/guidance`, {
            ...demoAnswer,
            scope: { ...demoAnswer.scope, event_date: e.facts.event_date },
          });
          updateCache(updated);
          return updated;
        }, "Answer saved. Waiting for advisor."));
      if (saved) {
        if (inflatable) showAnswer("inflatable");
        setDemoStage(5);
      }
    } else if (demoStage === 5) {
      await perform(async () => {
        const next = await authenticatedWorkspace("rha-advisor");
        const pending = next.view.guidance.find(
          (g) => g.level === 2 && g.own_org && !g.verified_by,
        );
        if (pending) await post(`/guidance/${pending.id}/verify`);
        const view = await api<EventView>(`/events/${next.view.id}`);
        commitWorkspace(next.user, next.collection, view);
        // The same dialog now shows the answer verified and the question settled.
        showAnswer("inflatable", false);
        setDemoStage(6);
      }, "Verified by advisor.");
    } else {
      // Hand over: next year's treasurer opens what the org knows. Last year's event is
      // read-only; "Plan next year's event" is there to click live if you want it.
      await perform(async () => {
        const next = await authenticatedWorkspace("rha-incoming");
        commitWorkspace(next.user, next.collection, next.view);
        setTab("knowledge");
        // Start at the top, where the read-only notice and "What we know" are.
        requestAnimationFrame(() => window.scrollTo({ top: 0 }));
        setDemoStage(7);
      }, "Signed in as Alex, next year's treasurer.");
    }
  };
  // On stage, a presentation clicker (PageDown or →) runs the next demo step. The first
  // press closes an open dialog and the next one moves on. Typing is never intercepted.
  const demoKey = useRef({ run: runDemoBeat, ready: false });
  demoKey.current = {
    run: runDemoBeat,
    ready: !busy && connected && !!e && demoStage < 7,
  };
  useEffect(() => {
    if (!me.data?.demo_only) return;
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key !== "PageDown" && ev.key !== "ArrowRight") return;
      const target = ev.target as HTMLElement | null;
      if (
        target?.closest(
          "input, textarea, select, [contenteditable], [role=tablist], .react-flow",
        )
      )
        return;
      ev.preventDefault();
      if (document.querySelector("dialog[open]")) setModal(null);
      else if (demoKey.current.ready) void demoKey.current.run();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [me.data?.demo_only]);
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
      role === "advisor" && answerForm.level !== 4
        ? "Saved and verified."
        : answerForm.level === 2
          ? "Saved. Waiting for advisor."
          : "Saved.",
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
  // An email to the office that asks its question in the office's terms. The requirement's
  // "Do this" line is written to the student, so it never goes in the email.
  const draftQuestion = (r: Requirement) => {
    if (!e) return;
    const f = e.facts;
    const place = f.venue_name
      ? `at ${f.venue_name}`
      : f.location === "off_campus"
        ? "off campus"
        : (placePhrase[f.venue ?? ""] ?? "on campus");
    const when = f.event_date
      ? `on ${prettyDate(f.event_date, true)}${f.start_time ? ` at ${clockLabel(f.start_time)}` : ""}`
      : "on a date we haven't set yet";
    const people = f.attendee_count
      ? `, for about ${f.attendee_count} people`
      : "";
    const question =
      officeQuestions[r.id] ??
      `What do we need to do about ${r.title.toLowerCase()} for this event, and how far ahead should we start?`;
    setEmail(
      `To: ${r.office}\nSubject: ${r.title} for ${e.name}\n\nHello,\n\nThe ${orgName} is planning ${e.name} ${when}, ${place}${people}.\n\n${question}\n\nCould you reply in writing? We keep answers for the officers who come after us.\n\nThank you,\n${me.data?.name}\n${orgName}`,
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
      // Dropping the quote in by hand counts as the demo's "Add the caterer's quote" step.
      setDemoStage((stage) => (stage === 2 ? 3 : stage));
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
      // Switch the event and the tab together, so a reload never lands in between.
      setEventId(result.id);
      setTab("assistant");
      setSaid(null);
      await qc.invalidateQueries({ queryKey: ["events"] });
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
        <CircleAlert aria-hidden="true" />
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
  const tasksDone = e.tasks.filter((t) => t.status === "COMPLETED").length;
  // A new event shows only the question until its plan is described (in words or on Details).
  const described = !!said || !!e.facts.event_date;
  const showTasks = () => {
    setTab("details");
    // Wait for the Details tab to render, then bring the task list into view.
    requestAnimationFrame(() =>
      requestAnimationFrame(() =>
        document.getElementById("tasks")?.scrollIntoView({
          behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
            ? "auto"
            : "smooth",
          block: "start",
        }),
      ),
    );
  };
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
  const initials = (me.data?.name ?? "")
    .split(" ")
    .map((p) => p[0])
    .slice(0, 2)
    .join("");
  const venueLabel =
    e.facts.venue_name ??
    venueOptions.find((v) => v.id === e.facts.venue)?.label;
  const payer =
    e.facts.funding_source === "sga"
      ? "SGA funding"
      : e.facts.funding_source === "university"
        ? "University funds"
        : e.facts.funding_source === "org_account"
          ? "Own account"
          : null;
  // Arrow keys, Home and End move between tabs (WAI-ARIA tabs pattern).
  const moveTab = (ev: React.KeyboardEvent, index: number) => {
    const target: Record<string, number> = {
      ArrowRight: index + 1,
      ArrowLeft: index - 1,
      Home: 0,
      End: tabs.length - 1,
    };
    if (!(ev.key in target)) return;
    ev.preventDefault();
    const next = tabs[(target[ev.key] + tabs.length) % tabs.length][0];
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  };
  return (
    <div className={`app-shell ${me.data?.demo_only ? "has-dock" : ""}`}>
      <a className="skip-link" href="#workspace-main">
        Skip to content
      </a>
      <header className="topbar dark-theme">
        <div className="topbar-inner">
          <a className="brand" href="/">
            <Mark />
            <span translate="no">RIPPLE</span>
          </a>
          <span className="org-name">
            {orgName}
            <small>Southern Miss</small>
          </span>
          <div className="topbar-right">
            {me.data?.demo_only && (
              <span className="demo-badge">Demo data</span>
            )}
            <span className="avatar" aria-hidden="true">
              {initials}
            </span>
            {me.data?.demo_only ? (
              <span className="person-select">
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
                <ChevronsUpDown size={14} aria-hidden="true" />
              </span>
            ) : (
              <span className="profile-display">
                <b>{me.data?.name}</b>
                <small>{role?.replaceAll("_", " ")}</small>
              </span>
            )}
          </div>
        </div>
      </header>
      <section className="masthead dark-theme" aria-label="Event">
        <svg
          className="masthead-ripple"
          viewBox="0 0 720 260"
          preserveAspectRatio="xMaxYMid slice"
          aria-hidden="true"
          focusable="false"
        >
          <g
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
          >
            {[40, 82, 124, 166, 208].map((y, i) => (
              <path
                key={y}
                d={`M-20 ${y} c40 -20 80 -20 120 0 s80 20 120 0 s80 -20 120 0 s80 20 120 0 s80 -20 120 0 s80 20 120 0 s80 -20 120 0`}
                strokeOpacity={1 - i * 0.18}
              />
            ))}
          </g>
        </svg>
        <div className="masthead-inner">
          <div className="event-heading">
            <div className="event-title">
              {(events.data?.length ?? 0) > 1 && (
                <select
                  className="event-picker"
                  aria-label="Current event"
                  value={eventId ?? ""}
                  onChange={(ev) => {
                    setEventId(Number(ev.target.value));
                    setSaid(null);
                  }}
                >
                  {events.data?.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.year} · {item.name}
                    </option>
                  ))}
                </select>
              )}
              <div className="title-row">
                {renaming ? (
                  <input
                    className="title-input"
                    aria-label="Event name"
                    name="event_name"
                    autoComplete="off"
                    maxLength={120}
                    value={nameDraft}
                    autoFocus
                    onChange={(ev) => setNameDraft(ev.target.value)}
                    onKeyDown={(ev) => {
                      if (ev.key === "Enter") ev.currentTarget.blur();
                      if (ev.key === "Escape") {
                        cancelRename.current = true;
                        ev.currentTarget.blur();
                      }
                    }}
                    onBlur={() => void renameEvent(nameDraft)}
                  />
                ) : (
                  <h1>{e.name}</h1>
                )}
                {!readOnly && !renaming && (
                  <button
                    className="icon-button rename"
                    aria-label="Rename event"
                    disabled={busy || !connected}
                    onClick={() => {
                      setNameDraft(e.name);
                      setRenaming(true);
                    }}
                  >
                    <Pencil size={16} aria-hidden="true" />
                  </button>
                )}
              </div>
              <div className="event-meta">
                <span>
                  <CalendarDays size={14} aria-hidden="true" />
                  {e.facts.event_date
                    ? prettyDate(e.facts.event_date, true)
                    : "No date"}
                  {e.facts.start_time
                    ? ` · ${clockLabel(e.facts.start_time)}`
                    : ""}
                </span>
                {e.facts.attendee_count != null && (
                  <span>
                    <Users size={14} aria-hidden="true" />
                    {e.facts.attendee_count} people
                  </span>
                )}
                {venueLabel && (
                  <span>
                    <MapPin size={14} aria-hidden="true" />
                    {venueLabel}
                  </span>
                )}
                {payer && (
                  <span>
                    <Wallet size={14} aria-hidden="true" />
                    {payer}
                  </span>
                )}
              </div>
            </div>
            <div className="event-actions">
              {e.can_delete && !readOnly && (
                <button
                  className="button ghost danger-ghost"
                  disabled={busy || !connected}
                  onClick={() => setModal("delete")}
                >
                  <Trash2 size={15} aria-hidden="true" />
                  Delete event
                </button>
              )}
              {role !== "incoming_treasurer" && (
                <button
                  className="button secondary"
                  disabled={busy || !connected}
                  onClick={newEvent}
                >
                  <Plus size={15} aria-hidden="true" />
                  New event
                </button>
              )}
              <button
                className="button secondary"
                onClick={exportPacket}
                disabled={busy || !connected}
              >
                <ArrowDownToLine size={15} aria-hidden="true" />
                Download packet
              </button>
            </div>
          </div>
          <div className="tabs" role="tablist" aria-label="Sections">
            {tabs.map(([id, label, Icon], index) => (
              <button
                key={id}
                id={`tab-${id}`}
                role="tab"
                aria-selected={tab === id}
                aria-controls="tab-panel"
                tabIndex={tab === id ? 0 : -1}
                onClick={() => setTab(id)}
                onKeyDown={(ev) => moveTab(ev, index)}
              >
                <Icon size={15} aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>
        </div>
      </section>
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
        {role === "incoming_treasurer" && e.year < 2027 && (
          <div className="info-banner">
            <LockKeyhole size={16} aria-hidden="true" />
            <span>Last year&apos;s event is read-only.</span>
            <button
              className="button primary small"
              onClick={replay}
              disabled={busy}
            >
              Plan next year&apos;s event
              <ArrowRight size={14} aria-hidden="true" />
            </button>
          </div>
        )}
        <div id="tab-panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
          {e.year >= 2027 && tab === "assistant" && (
            <HandoverStrip
              lessons={e.playbook?.knowledge.lessons ?? []}
              onCompare={compare}
            />
          )}
          {tab === "assistant" ? (
            <>
              <Assistant
                pkg={pkg}
                said={said}
                busy={busy}
                readOnly={readOnly}
                text={askText}
                onText={setAskText}
                onAsk={() => askAssistant(askText)}
                onMove={(date) => void simulate({ ...draft, event_date: date })}
                onOpen={(id) => {
                  const r = requirements.find((x) => x.id === id);
                  if (r) openRequirement(r);
                }}
                tracking={{
                  confirmed: e.confirmed,
                  done: tasksDone,
                  total: e.tasks.length,
                }}
                onTrack={() =>
                  void simulate(e.facts, true).then(
                    (updated) => updated && showTasks(),
                  )
                }
                onShowTasks={showTasks}
                headsUp={e.calendar}
                described={described}
              />
              {/* Eagle Hub's form answers only make sense once there's a workable plan. */}
              {described &&
                e.analysis.feasibility.status !== "NOT_FEASIBLE_AS_PLANNED" && (
                  <EagleHubPanel event={e} />
                )}
            </>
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
                        <span>Start time</span>
                        <input
                          type="time"
                          aria-label="Start time"
                          value={draft.start_time ?? ""}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("start_time", ev.target.value || null, false)
                          }
                          onBlur={() =>
                            (draft.start_time ?? null) !==
                              (e.facts.start_time ?? null) && simulate(draft)
                          }
                        />
                      </label>
                      <label className="field">
                        <span>People</span>
                        <input
                          aria-label="Expected attendance"
                          name="attendee_count"
                          autoComplete="off"
                          inputMode="numeric"
                          type="number"
                          min="1"
                          step="1"
                          placeholder={
                            draft.scale === "large"
                              ? "Larger event"
                              : draft.scale === "small"
                                ? "Smaller event"
                                : "How many?"
                          }
                          value={draft.attendee_count ?? ""}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change(
                              "attendee_count",
                              ev.target.value
                                ? Math.max(
                                    1,
                                    Math.round(Number(ev.target.value)),
                                  )
                                : null,
                              false,
                            )
                          }
                          onBlur={() =>
                            draft.attendee_count !== e.facts.attendee_count &&
                            simulate(draft)
                          }
                        />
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
                          <option value="sga">SGA funding (SOF)</option>
                          <option value="university">
                            Other university funds
                          </option>
                          <option value="org_account">Our own account</option>
                        </select>
                      </label>
                      <label className="field">
                        <span>Food from</span>
                        <select
                          aria-label="Food from"
                          value={draft.food_source ?? ""}
                          disabled={readOnly || busy}
                          onChange={(ev) =>
                            change("food_source", ev.target.value || null)
                          }
                        >
                          <option value="">Not sure or no food</option>
                          {foodOptions.map((o) => (
                            <option key={o.id} value={o.id}>
                              {o.label}
                            </option>
                          ))}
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
                      {factChips.map((c) => (
                        <label
                          key={c.field}
                          className={`chip ${draft[c.field] ? "on" : ""}`}
                        >
                          <input
                            type="checkbox"
                            checked={!!draft[c.field]}
                            disabled={readOnly || busy}
                            onChange={(ev) =>
                              change(c.field, ev.target.checked)
                            }
                          />
                          {c.label}
                        </label>
                      ))}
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
                        <UploadCloud size={22} aria-hidden="true" />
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
                          <ArrowUpRight size={15} aria-hidden="true" />
                        </button>
                      ))}
                    {suspicious && (
                      <div className="poison-notice">
                        <ShieldCheck size={15} aria-hidden="true" />
                        <span>
                          <b>Vendor instructions ignored</b>
                        </span>
                      </div>
                    )}
                    <div className="section-label">
                      COSTS <span className="soft-badge">Verify values</span>
                    </div>
                    <label className="field">
                      <span>Quote from</span>
                      <input
                        value={draft.vendor.name ?? ""}
                        placeholder="Vendor name…"
                        name="vendor"
                        autoComplete="off"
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
                            rule: "food",
                            planned: draft.activities.includes("food"),
                          },
                          {
                            field: "apparel_amount",
                            label: "Custom apparel",
                            category: "Shirts",
                            rule: "apparel",
                            planned:
                              draft.activities.includes("giveaway_apparel"),
                          },
                          {
                            // Gift cards are a checkbox in the plan; a price box only
                            // appears when a quote already lists them.
                            field: "gift_card_amount",
                            label: "Gift cards",
                            category: "Prizes",
                            rule: "gift",
                            planned: false,
                          },
                        ] as const
                      )
                        .filter(
                          (item) => item.planned || e.facts[item.field] != null,
                        )
                        .map((item) => (
                          <div className="line-item" key={item.field}>
                            <span>
                              <b>{item.label}</b>
                              <small>
                                {requirements.find((r) => r.id === item.rule)
                                  ?.verdict === "NOT_WITH_FUNDS"
                                  ? "Not with university money"
                                  : item.category}
                              </small>
                            </span>
                            <label className="money-field">
                              <span>$</span>
                              <input
                                aria-label={item.label + " amount"}
                                name={item.field}
                                autoComplete="off"
                                inputMode="decimal"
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
                            name="sales_tax"
                            autoComplete="off"
                            inputMode="decimal"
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
                        <label>
                          Gratuity{" "}
                          <span className="percent-field">
                            <input
                              aria-label="Gratuity percent"
                              name="gratuity_percent"
                              autoComplete="off"
                              inputMode="decimal"
                              type="number"
                              step="0.5"
                              min="0"
                              max="100"
                              value={draft.gratuity_percent ?? ""}
                              disabled={readOnly || busy}
                              onChange={(ev) =>
                                change(
                                  "gratuity_percent",
                                  ev.target.value || null,
                                  false,
                                )
                              }
                              onBlur={() =>
                                draft.gratuity_percent !==
                                  e.facts.gratuity_percent && simulate(draft)
                              }
                            />
                            %
                          </span>
                          {e.analysis.budget.gratuity && (
                            <b>{currency(e.analysis.budget.gratuity)}</b>
                          )}
                        </label>
                      </div>
                      <div className="quote-total">
                        <span>
                          {e.analysis.budget.total == null &&
                          Number(e.analysis.budget.so_far) > 0
                            ? "Priced so far"
                            : "Total"}
                        </span>
                        <strong data-testid="quote-total">
                          {currency(
                            e.analysis.budget.total ??
                              (Number(e.analysis.budget.so_far) > 0
                                ? e.analysis.budget.so_far
                                : null),
                          )}
                        </strong>
                      </div>
                      {(e.analysis.budget.missing?.length ?? 0) > 0 && (
                        <p className="quote-missing">
                          Add{" "}
                          {listOf(
                            e.analysis.budget.missing!.map(
                              (field) => totalNeeds[field] ?? field,
                            ),
                          )}{" "}
                          (0 if none)
                        </p>
                      )}
                    </div>
                    <details className="provenance">
                      <summary>
                        <FileText size={12} aria-hidden="true" />
                        Where these came from{" "}
                        <ChevronDown size={12} aria-hidden="true" />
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
                      <Check size={15} aria-hidden="true" />
                      {e.confirmed ? "Plan confirmed" : "Confirm the plan"}
                    </button>
                  </div>
                </section>
                <div className="details-side">
                  {!described ? (
                    <section className="panel details-empty">
                      <p>
                        Describe the plan here or on the Assistant tab. What it
                        takes, who&apos;s involved and the tasks show up here.
                      </p>
                    </section>
                  ) : (
                    <>
                      <section
                        className="panel action-panel"
                        id="action-center"
                      >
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
                                  {r.verdict === "NOT_WITH_FUNDS" ||
                                  r.verdict === "NOT_ALLOWED" ? (
                                    <Ban size={13} aria-hidden="true" />
                                  ) : r.verdict === "ASK" ? (
                                    <CircleHelp size={13} aria-hidden="true" />
                                  ) : r.verdict === "ANSWERED" ? (
                                    <BadgeCheck size={13} aria-hidden="true" />
                                  ) : r.verdict === "INFO" ? (
                                    <Info size={13} aria-hidden="true" />
                                  ) : (
                                    <Clock3 size={13} aria-hidden="true" />
                                  )}
                                </span>
                                <span>
                                  <b>{r.title}</b>
                                  <small>
                                    {r.late
                                      ? `Past deadline · was due ${prettyDate(r.due_date)}`
                                      : r.verdict === "NOT_ALLOWED"
                                        ? "Not allowed on campus"
                                        : r.verdict === "NOT_WITH_FUNDS"
                                          ? r.amount
                                            ? `${currency(r.amount)} · not with university funds`
                                            : "Not with university funds"
                                          : r.verdict === "ASK"
                                            ? `Ask ${r.office.split(/·|→|\(/)[0].trim()}`
                                            : r.verdict === "ANSWERED"
                                              ? "Office answered · verified"
                                              : r.due_date
                                                ? `Due ${prettyDate(r.due_date)} · ${r.office.split(/·|→|\(/)[0].trim()}`
                                                : r.office
                                                    .split(/·|→|\(/)[0]
                                                    .trim()}
                                  </small>
                                </span>
                                <ChevronRight size={13} aria-hidden="true" />
                              </button>
                            ))}
                          </div>
                          <div className="review-box">
                            <span>
                              <ShieldCheck size={16} aria-hidden="true" />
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
                                  transition(
                                    taskFor("advisor")!.id,
                                    "COMPLETED",
                                  )
                                }
                              >
                                Record internal review
                                <LockKeyhole size={12} aria-hidden="true" />
                              </button>
                            )}
                          </div>
                        </div>
                      </section>
                      <Graph
                        event={e}
                        onRequirement={openRequirement}
                        onTask={openTask}
                      />
                    </>
                  )}
                </div>
              </div>
              {described && (
                <section className="panel task-panel" id="tasks">
                  <div className="task-heading">
                    <div>
                      <h2>
                        Tasks{" "}
                        <span className="count" data-testid="task-progress">
                          {tasksDone} of {e.tasks.length} done
                        </span>
                      </h2>
                      <div
                        className="task-progress"
                        role="progressbar"
                        aria-label="Tasks done"
                        aria-valuemin={0}
                        aria-valuemax={e.tasks.length}
                        aria-valuenow={tasksDone}
                      >
                        <span
                          style={{
                            width: `${e.tasks.length ? (100 * tasksDone) / e.tasks.length : 0}%`,
                          }}
                        />
                      </div>
                      {!e.confirmed && (
                        <p className="task-hint">
                          Tasks wait until the plan is confirmed. Check the
                          plan, then press &ldquo;Confirm the plan&rdquo; (or
                          &ldquo;Start tracking&rdquo; on the Assistant tab).
                        </p>
                      )}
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
                                  <Check size={13} aria-hidden="true" />
                                ) : t.task_type === "official" ? (
                                  <LockKeyhole size={12} aria-hidden="true" />
                                ) : (
                                  <FileCheck2 size={13} aria-hidden="true" />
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
                                {taskStatus(t.status)}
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
                                  <ArrowRight size={12} aria-hidden="true" />
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </>
          ) : tab === "knowledge" ? (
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
                      <Clock3 size={18} aria-hidden="true" />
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
                        <LockKeyhole size={15} aria-hidden="true" />
                        <span>
                          {d.filename}
                          <small>{d.restricted ? "Locked" : "Open"}</small>
                        </span>
                        <ArrowUpRight size={14} aria-hidden="true" />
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
                      <History size={16} aria-hidden="true" />
                    </span>
                    <div>
                      <b>{a.action.replaceAll("_", " ")}</b>
                      <small>{a.user_id ?? "System"}</small>
                    </div>
                    <time dateTime={a.created_at}>
                      {stamp.format(new Date(a.created_at))}
                    </time>
                  </div>
                ))
              ) : (
                <div className="empty-state">Nothing yet.</div>
              )}
            </section>
          )}
        </div>
      </main>
      {me.data?.demo_only && (
        <DemoGuide
          stage={demoStage}
          busy={busy || !connected}
          onAction={runDemoBeat}
          onReset={resetDemo}
        />
      )}
      {identityPending && (
        <div className="privacy-curtain" role="status">
          <ShieldCheck size={26} aria-hidden="true" />
          <strong>Verifying workspace access</strong>
          <span>Changing the authenticated demo identity…</span>
        </div>
      )}
      {busy && (
        <div className="working-indicator" role="status">
          <span className="sr-only">Updating…</span>
        </div>
      )}
      {toast && !modal && (
        <div
          className={`toast dark-theme ${toast.error ? "error" : ""}`}
          role={toast.error ? "alert" : "status"}
        >
          {toast.error ? (
            <CircleAlert size={18} aria-hidden="true" />
          ) : (
            <Check size={18} aria-hidden="true" />
          )}
          <span>{toast.text}</span>
          <button
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
          >
            <X size={15} aria-hidden="true" />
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
                      : modal === "delete"
                        ? "Delete event"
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
                    : requirement.verdict === "ASK"
                      ? "Ask them"
                      : "No set date"}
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
                      <FileText size={17} aria-hidden="true" />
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
                        Open the source{" "}
                        <ArrowUpRight size={11} aria-hidden="true" />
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
                  {requirement.verdict !== "ANSWERED" && (
                    <button
                      className="button quiet"
                      onClick={() => draftQuestion(requirement)}
                    >
                      <Send size={14} aria-hidden="true" />
                      Draft the question
                    </button>
                  )}
                  <button
                    className="button primary"
                    disabled={readOnly || busy}
                    onClick={() => openAnswer(requirement)}
                  >
                    <NotebookPen size={14} aria-hidden="true" />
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
                  name="office"
                  autoComplete="off"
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
                    name="lead_days"
                    autoComplete="off"
                    inputMode="numeric"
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
                  <NotebookPen size={14} aria-hidden="true" />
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
                  perform(() => navigator.clipboard.writeText(email), "Copied.")
                }
              >
                <Mail size={15} aria-hidden="true" />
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
          {modal === "delete" && (
            <>
              <h2>Delete &ldquo;{e.name}&rdquo;?</h2>
              <p className="modal-lead">
                This removes the event and its plan. It can&rsquo;t be undone.
              </p>
              <div className="task-detail-actions">
                <button className="button" onClick={() => setModal(null)}>
                  Cancel
                </button>
                <button
                  className="button danger"
                  disabled={busy}
                  onClick={deleteEvent}
                >
                  <Trash2 size={15} aria-hidden="true" />
                  Delete event
                </button>
              </div>
            </>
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
                        : `Re-check needed${k.valid_until ? `: it was valid until ${prettyDate(k.valid_until, true)}` : ""}.`}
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
                  <span
                    className={`status-tag ${verdictTone[c.before as Requirement["verdict"]] ?? ""}`}
                  >
                    {c.before}
                  </span>
                  <ArrowRight size={15} aria-hidden="true" />
                  <span
                    className={`status-tag ${verdictTone[c.after as Requirement["verdict"]] ?? ""}`}
                  >
                    {c.after}
                  </span>
                  <p>{c.detail}</p>
                </div>
              ))}
            </>
          )}
          {toast && (
            // A zero-height anchor pinned to the bottom, so the notice floats above the
            // dialog's buttons instead of sliding under them.
            <div className="dialog-toast-anchor">
              <div
                className={`dialog-toast dark-theme ${toast.error ? "error" : ""}`}
                role={toast.error ? "alert" : "status"}
              >
                {toast.error ? (
                  <CircleAlert size={17} aria-hidden="true" />
                ) : (
                  <Check size={17} aria-hidden="true" />
                )}
                <span>{toast.text}</span>
                <button
                  aria-label="Dismiss notification"
                  onClick={() => setToast(null)}
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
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
        {g.office ? `${g.office} · ` : ""}
        {g.verified_by && g.verified_by === g.recorded_by
          ? `recorded and verified by ${g.verified_by_name ?? g.verified_by}`
          : `recorded by ${g.recorded_by_name ?? g.recorded_by}${
              g.verified_by
                ? ` · verified by ${g.verified_by_name ?? g.verified_by}`
                : g.level === 4
                  ? " · unverified"
                  : " · awaiting advisor verification"
            }`}
        {g.scope?.venue
          ? ` · scope: ${g.scope.venue.replaceAll("_", " ")}`
          : ""}
        {g.valid_until
          ? ` · re-check by ${prettyDate(g.valid_until, true)}`
          : ""}
        {g.visibility === "campus" ? " · shared campus-wide" : ""}
      </small>
      {role === "advisor" && g.own_org && (
        <div className="knowledge-actions">
          {(g.level === 2 || g.level === 3) && !g.verified_by && (
            <button
              className="button small"
              disabled={busy}
              onClick={() => onAction(g, "verify")}
            >
              <BadgeCheck size={13} aria-hidden="true" /> Verify
            </button>
          )}
          {g.level === 2 && g.verified_by && g.visibility === "org" && (
            <button
              className="button small quiet"
              disabled={busy}
              onClick={() => onAction(g, "share")}
            >
              <Share2 size={13} aria-hidden="true" /> Share with other orgs
            </button>
          )}
        </div>
      )}
    </div>
  );
}
