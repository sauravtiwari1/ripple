import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { ArrowLeft, Eye, History, RotateCcw, ShieldCheck } from "lucide-react";
import { api, ApiError, post, type Me } from "./types";
import PolicyProposals, { type Proposal } from "./policy-proposals";
import PolicySources from "./policy-sources";
import { Mark } from "./workspace-states";

// The campus policy reviewer's screen: rule versions, source passages, impact previews,
// approval and rollback. Every decision goes through the server, which checks the reviewer
// role and that the approval quotes the exact preview shown here.

type RuleDefinition = Record<string, unknown> & { id: string; title: string };
type RuleSummary = {
  rule_id: string;
  title: string;
  order: number | null;
  in_effect_version: number | null;
  effective_from: string | null;
  versions: number;
  drafts: number;
  scheduled: number;
  source_changes: number;
};
type Version = {
  id: number;
  version: number;
  status: string;
  state: string;
  effective_from: string;
  origin: string;
  created_by: string;
  approved_by: string | null;
  approval_note: string | null;
  activated_at: string | null;
  definition: RuleDefinition;
};
type HistoryEntry = {
  id: number;
  version: number;
  action: string;
  actor: string;
  note: string | null;
  created_at: string;
};
type Passage = {
  id: string;
  name: string;
  version: string;
  url: string | null;
  passage: string;
  changed_since: boolean;
};
type RuleDetail = {
  rule_id: string;
  today: string;
  versions: Version[];
  history: HistoryEntry[];
  passages: Passage[];
  proposals: Proposal[];
};
type FieldChange = { before: unknown; after: unknown };
type RequirementChange = {
  rule_id: string;
  change: "added" | "removed" | "changed";
  fields?: Record<string, FieldChange>;
  before?: Record<string, unknown>;
  after?: Record<string, unknown>;
};
type TaskRow = { key: string; title: string; due: string };
type EventImpact = {
  event_id: number;
  event_name: string;
  org_name: string;
  event_date: string | null;
  requirements: RequirementChange[];
  feasibility: Record<string, FieldChange>;
  tasks: {
    added: TaskRow[];
    removed: TaskRow[];
    changed: { key: string; fields: Record<string, FieldChange> }[];
  };
};
type Preview = {
  kind: "activate" | "rollback";
  rule_id: string;
  version: number;
  version_id: number;
  effective_from: string;
  compared_with_version: number | null;
  diff: { path: string; before: unknown; after: unknown }[];
  passages: Passage[];
  impact: {
    as_of: string;
    problems: string[];
    events_checked: number;
    events_affected: number;
    totals: Record<string, number>;
    events: EventImpact[];
  };
  digest: string;
};

const REVIEWER = "policy-admin";
const SOURCES = "__sources"; // the source-changes view, not a rule
const FIELD_LABELS: Record<string, string> = {
  verdict: "Verdict",
  due_date: "Due",
  late: "Late",
  lead_days: "Lead time (days)",
  lead_basis: "Lead time basis",
  amount: "Amount",
  money_bucket: "Money",
  title: "Title",
  summary: "Summary",
  action: "Action",
  office: "Office",
  short: "Task wording",
  status: "Status",
  headline: "Headline",
  earliest_feasible_date: "Earliest date",
  not_with_funds: "Not with funds",
  money: "Money totals",
  due: "Due",
  type: "Type",
};
const STATE_TAG: Record<string, string> = {
  in_effect: "pass",
  scheduled: "action",
  draft: "unknown",
  approved: "unknown",
  rejected: "fail",
};

const show = (value: unknown) =>
  value === null || value === undefined || value === ""
    ? "—"
    : typeof value === "boolean"
      ? value
        ? "yes"
        : "no"
      : typeof value === "object"
        ? JSON.stringify(value)
        : String(value);

// Numbers an administrator can change without touching wording or logic: comparison
// thresholds, calculator limits and lead times.
type NumberField = { keys: (string | number)[]; label: string; value: string };
const NUMERIC_KEYS = new Set([">", ">=", "<", "<=", "days", "limit"]);
function numberFields(
  value: unknown,
  keys: (string | number)[] = [],
  label = "",
  out: NumberField[] = [],
): NumberField[] {
  if (Array.isArray(value)) {
    value.forEach((item, i) => {
      const named =
        item && typeof item === "object" && "label" in item
          ? `[${String((item as { label: unknown }).label)}]`
          : `[${i}]`;
      numberFields(item, [...keys, i], label + named, out);
    });
  } else if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) {
      const path = label ? `${label}.${key}` : key;
      const numeric =
        typeof item === "number" ||
        (typeof item === "string" && /^\d+(\.\d+)?$/.test(item));
      if (NUMERIC_KEYS.has(key) && numeric)
        out.push({ keys: [...keys, key], label: path, value: String(item) });
      else numberFields(item, [...keys, key], path, out);
    }
  }
  return out;
}
function withNumber(
  definition: RuleDefinition,
  keys: (string | number)[],
  text: string,
): RuleDefinition {
  const copy = structuredClone(definition);
  let node = copy as Record<string | number, unknown>;
  keys.slice(0, -1).forEach((k) => {
    node = node[k] as Record<string | number, unknown>;
  });
  const last = keys[keys.length - 1];
  node[last] = typeof node[last] === "number" ? Number(text) : text;
  return copy;
}

export default function PolicyReview() {
  const [me, setMe] = useState<Me | null>(null);
  const [denied, setDenied] = useState<string | null>(null);
  const [rules, setRules] = useState<RuleSummary[]>([]);
  const [today, setToday] = useState("");
  const [aiAvailable, setAiAvailable] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<RuleDetail | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [effective, setEffective] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState<RuleDefinition | null>(null);
  const [jsonText, setJsonText] = useState("");
  const [message, setMessage] = useState<{
    text: string;
    error: boolean;
  } | null>(null);
  const [busy, setBusy] = useState(false);

  const isReviewer = me?.memberships.some((m) => m.role === "policy_admin");

  const loadRules = useCallback(async () => {
    const body = await api<{
      today: string;
      ai_available: boolean;
      rules: RuleSummary[];
    }>("/policy/rules");
    setRules(body.rules);
    setToday(body.today);
    setAiAvailable(body.ai_available);
  }, []);
  const loadRule = useCallback(async (ruleId: string) => {
    setDetail(await api<RuleDetail>(`/policy/rules/${ruleId}`));
  }, []);

  useEffect(() => {
    api<Me>("/me")
      .then(setMe)
      .catch((e: unknown) =>
        setDenied(
          e instanceof ApiError && e.status === 401 ? "signin" : String(e),
        ),
      );
  }, []);
  useEffect(() => {
    if (!isReviewer) return;
    loadRules().catch((e: unknown) => setDenied(String(e)));
  }, [isReviewer, loadRules]);
  useEffect(() => {
    if (!isReviewer || !selected || selected === SOURCES) return;
    loadRule(selected).catch((e: unknown) =>
      setMessage({ text: String(e), error: true }),
    );
  }, [isReviewer, selected, loadRule]);

  const run = async (work: () => Promise<void>, done?: string) => {
    setBusy(true);
    setMessage(null);
    try {
      await work();
      if (done) setMessage({ text: done, error: false });
    } catch (e) {
      setMessage({
        text: e instanceof Error ? e.message : String(e),
        error: true,
      });
    } finally {
      setBusy(false);
    }
  };
  const signInAsReviewer = () =>
    run(async () => {
      await post("/demo/session", { user_id: REVIEWER });
      setDenied(null);
      setMe(await api<Me>("/me"));
    });
  const backToWorkspace = () =>
    run(async () => {
      await post("/demo/session", { user_id: "rha-treasurer" });
      location.assign("/");
    });
  const choose = (ruleId: string) => {
    setSelected(ruleId);
    setPreview(null);
    setEditing(null);
    setNote("");
    setMessage(null);
  };

  const current = detail?.versions.find((v) => v.state === "in_effect") ?? null;
  const numbers = useMemo(
    () => (editing ? numberFields(editing) : []),
    [editing],
  );
  const startEdit = () => {
    if (!current) return;
    setEditing(current.definition);
    setJsonText(JSON.stringify(current.definition, null, 2));
    setPreview(null);
  };
  const setNumber = (field: NumberField, text: string) => {
    if (!editing) return;
    const next = withNumber(editing, field.keys, text);
    setEditing(next);
    setJsonText(JSON.stringify(next, null, 2));
  };
  const saveDraft = () =>
    run(async () => {
      let definition: RuleDefinition;
      try {
        definition = JSON.parse(jsonText) as RuleDefinition;
      } catch {
        throw new Error("The rule definition isn't valid JSON.");
      }
      const body = await post<RuleDetail & { version_id: number }>(
        `/policy/rules/${selected}/drafts`,
        { definition, note: note || null, effective_from: effective || null },
      );
      setDetail(body);
      setEditing(null);
      await loadRules();
      await previewVersion(body.version_id);
    }, "Draft saved. Review its impact before approving.");

  const previewVersion = async (versionId: number) => {
    const p = await post<Preview>(`/policy/versions/${versionId}/preview`, {
      effective_from: effective || null,
    });
    setPreview(p);
  };
  const previewRollback = (version: number) =>
    run(async () => {
      setPreview(
        await post<Preview>(`/policy/rules/${selected}/rollback/preview`, {
          to_version: version,
        }),
      );
    });
  const decide = (action: "approve" | "reject" | "rollback") =>
    run(
      async () => {
        if (!preview) return;
        if ((action === "reject" || action === "rollback") && !note.trim())
          throw new Error("Write the reason first; it goes into the history.");
        const body =
          action === "rollback"
            ? await post<RuleDetail>(`/policy/rules/${selected}/rollback`, {
                to_version: preview.version,
                note,
                preview_digest: preview.digest,
              })
            : action === "approve"
              ? await post<RuleDetail>(
                  `/policy/versions/${preview.version_id}/approve`,
                  {
                    effective_from: preview.effective_from,
                    note: note || null,
                    preview_digest: preview.digest,
                  },
                )
              : await post<RuleDetail>(
                  `/policy/versions/${preview.version_id}/reject`,
                  {
                    note,
                  },
                );
        setDetail(body);
        setPreview(null);
        setNote("");
        await loadRules();
      },
      action === "approve"
        ? "Approved and published."
        : action === "reject"
          ? "Draft rejected."
          : "Rolled back.",
    );

  if (denied === "signin" || (me && !isReviewer))
    return (
      <Frame me={me} onBack={backToWorkspace} busy={busy}>
        <section className="policy-gate">
          <ShieldCheck size={28} aria-hidden="true" />
          <h1>Policy review</h1>
          <p>
            Only the campus policy reviewer can review and publish rule changes.
            Student officers and advisors can't.
          </p>
          <button
            className="button primary"
            onClick={signInAsReviewer}
            disabled={busy}
          >
            Sign in as the demo policy reviewer
          </button>
          {message && <p role="alert">{message.text}</p>}
        </section>
      </Frame>
    );
  if (denied)
    return (
      <Frame me={me} onBack={backToWorkspace} busy={busy}>
        <p role="alert" className="policy-gate">
          {denied}
        </p>
      </Frame>
    );
  if (!me)
    return (
      <Frame me={null} onBack={backToWorkspace} busy={busy}>
        <p className="policy-gate">Loading…</p>
      </Frame>
    );

  return (
    <Frame me={me} onBack={backToWorkspace} busy={busy}>
      <main id="policy-main" className="policy-layout">
        <nav className="policy-list" aria-label="Rules">
          <h1>Policy rules</h1>
          <p className="policy-muted">In effect on {today} (demo date)</p>
          <button
            className={`policy-rule ${selected === SOURCES ? "active" : ""}`}
            aria-current={selected === SOURCES ? "true" : undefined}
            onClick={() => choose(SOURCES)}
          >
            <span>Source changes</span>
            <small>Check cited pages for changes</small>
          </button>
          <ul>
            {rules.map((r) => (
              <li key={r.rule_id}>
                <button
                  className={`policy-rule ${selected === r.rule_id ? "active" : ""}`}
                  aria-current={selected === r.rule_id ? "true" : undefined}
                  onClick={() => choose(r.rule_id)}
                >
                  <span>{r.title}</span>
                  <small>
                    v{r.in_effect_version ?? "—"}
                    {r.drafts ? ` · ${r.drafts} draft` : ""}
                    {r.scheduled ? ` · ${r.scheduled} scheduled` : ""}
                    {r.source_changes
                      ? ` · ${r.source_changes} source change${r.source_changes > 1 ? "s" : ""}`
                      : ""}
                  </small>
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <section className="policy-panel" aria-live="polite">
          {message && (
            <p
              className={`policy-message ${message.error ? "error" : ""}`}
              role={message.error ? "alert" : "status"}
            >
              {message.text}
            </p>
          )}
          {selected === SOURCES ? (
            <PolicySources
              onOpenRule={choose}
              aiAvailable={aiAvailable}
              onChanged={() => void loadRules()}
            />
          ) : !detail || !selected || detail.rule_id !== selected ? (
            <p className="policy-muted">
              Choose a rule to see its versions, sources and history.
            </p>
          ) : (
            <>
              <header className="policy-head">
                <div>
                  <h2>{current?.definition.title ?? selected}</h2>
                  <code>{selected}</code>
                </div>
                <button
                  className="button secondary"
                  onClick={startEdit}
                  disabled={busy || !current}
                >
                  New draft
                </button>
              </header>

              <h3>Versions</h3>
              <div className="policy-scroll">
                <table className="policy-table versions">
                  <thead>
                    <tr>
                      <th scope="col">Version</th>
                      <th scope="col">State</th>
                      <th scope="col">Effective</th>
                      <th scope="col">Written by</th>
                      <th scope="col">Approved by</th>
                      <th scope="col">
                        <span className="sr-only">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.versions.map((v) => (
                      <tr key={v.id}>
                        <td>v{v.version}</td>
                        <td>
                          <span
                            className={`status-tag ${STATE_TAG[v.state] ?? ""}`}
                          >
                            {v.state.replace("_", " ")}
                          </span>
                        </td>
                        <td>{v.effective_from}</td>
                        <td>
                          {v.origin === "ai"
                            ? `AI · ${v.created_by.replace(/^ai:/, "")}`
                            : v.created_by}
                        </td>
                        <td>{v.approved_by ?? "—"}</td>
                        <td>
                          {v.status === "draft" || v.status === "approved" ? (
                            <button
                              className="text-button"
                              onClick={() => run(() => previewVersion(v.id))}
                              disabled={busy}
                            >
                              <Eye size={14} aria-hidden="true" /> Preview
                              impact
                            </button>
                          ) : v.activated_at &&
                            v.state !== "in_effect" &&
                            v.state !== "scheduled" ? (
                            <button
                              className="text-button"
                              onClick={() => previewRollback(v.version)}
                              disabled={busy}
                            >
                              <RotateCcw size={14} aria-hidden="true" /> Roll
                              back to v{v.version}
                            </button>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <label className="field policy-date">
                <span>
                  Effective from (for previews and approval; blank keeps the
                  draft's date)
                </span>
                <input
                  type="date"
                  value={effective}
                  min={today}
                  onChange={(ev) => {
                    setEffective(ev.target.value);
                    setPreview(null); // a different date is a different decision: preview again
                  }}
                />
              </label>

              {editing && (
                <section className="policy-editor" aria-label="New draft">
                  <h3>New draft of v{current?.version}</h3>
                  <p className="policy-muted">
                    Change a number, or edit the full rule below. Only
                    registered facts, operators and sources are accepted; the
                    server validates every draft.
                  </p>
                  <p className="policy-warning">
                    Wording isn't updated with a number. If a summary or note
                    states the old value (for example "4-week minimum"), edit it
                    in the rule below too; the preview lists every changed
                    field.
                  </p>
                  <div className="policy-numbers">
                    {numbers.map((f) => (
                      <label className="field" key={f.label}>
                        <span>
                          <code>{f.label}</code>
                        </span>
                        <input
                          inputMode="decimal"
                          value={f.value}
                          onChange={(ev) => setNumber(f, ev.target.value)}
                        />
                      </label>
                    ))}
                  </div>
                  <label className="field">
                    <span>Rule definition (JSON)</span>
                    <textarea
                      rows={14}
                      spellCheck={false}
                      value={jsonText}
                      onChange={(ev) => setJsonText(ev.target.value)}
                    />
                  </label>
                  <label className="field">
                    <span>Why (goes into the history)</span>
                    <input
                      value={note}
                      onChange={(ev) => setNote(ev.target.value)}
                    />
                  </label>
                  <div className="policy-actions">
                    <button
                      className="button primary"
                      onClick={saveDraft}
                      disabled={busy}
                    >
                      Save draft and preview
                    </button>
                    <button
                      className="button ghost"
                      onClick={() => setEditing(null)}
                      disabled={busy}
                    >
                      Cancel
                    </button>
                  </div>
                </section>
              )}

              {preview && (
                <PreviewPanel
                  preview={preview}
                  note={note}
                  setNote={setNote}
                  busy={busy}
                  onDecide={decide}
                />
              )}

              <PolicyProposals
                ruleId={selected}
                proposals={detail.proposals}
                aiAvailable={aiAvailable}
                onAsked={(body) => {
                  setDetail(body as RuleDetail);
                  void loadRules();
                }}
                onDrafted={(versionId, body) =>
                  run(async () => {
                    setDetail(body as RuleDetail);
                    await loadRules();
                    await previewVersion(versionId);
                  }, "AI draft created. Review its impact before approving.")
                }
                onEdit={(definition) => {
                  setEditing(definition as RuleDefinition);
                  setJsonText(JSON.stringify(definition, null, 2));
                  setPreview(null);
                }}
              />

              <h3>Source passages</h3>
              <ul className="policy-passages">
                {detail.passages.map((p) => (
                  <li key={p.id}>
                    <b>{p.name}</b>{" "}
                    <small>
                      version {p.version}
                      {p.url && (
                        <>
                          {" · "}
                          <a href={p.url} target="_blank" rel="noreferrer">
                            source
                          </a>
                        </>
                      )}
                    </small>
                    {p.changed_since && (
                      <span className="status-tag fail">
                        Changed since written
                      </span>
                    )}
                    <blockquote>{p.passage}</blockquote>
                  </li>
                ))}
              </ul>

              <h3>
                <History size={16} aria-hidden="true" /> History
              </h3>
              <ol className="policy-history">
                {detail.history.map((h) => (
                  <li key={h.id}>
                    <b>
                      v{h.version} {h.action.replace("_", " ")}
                    </b>{" "}
                    by {h.actor}
                    <small>
                      {" "}
                      · {h.created_at.slice(0, 16).replace("T", " ")}
                    </small>
                    {h.note && <q>{h.note}</q>}
                  </li>
                ))}
              </ol>
            </>
          )}
        </section>
      </main>
    </Frame>
  );
}

function PreviewPanel({
  preview,
  note,
  setNote,
  busy,
  onDecide,
}: {
  preview: Preview;
  note: string;
  setNote: (v: string) => void;
  busy: boolean;
  onDecide: (action: "approve" | "reject" | "rollback") => void;
}) {
  const { impact } = preview;
  const rollback = preview.kind === "rollback";
  return (
    <section className="policy-preview" aria-label="Impact preview">
      <h3>
        {rollback
          ? `Roll back to v${preview.version}`
          : `Impact of v${preview.version}`}{" "}
        <small>
          compared with v{preview.compared_with_version ?? "—"}, as of{" "}
          {impact.as_of}
        </small>
      </h3>
      <p className="policy-muted">
        Preview only: nothing is published until you approve. RIPPLE never
        approves anything for a student organization; it only updates what their
        plans say they need.
      </p>
      {impact.problems.length > 0 && (
        <div className="policy-problems" role="alert">
          <b>This change can't be published:</b>
          <ul>
            {impact.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      )}
      <dl className="policy-totals">
        <div>
          <dt>Events checked</dt>
          <dd>{impact.events_checked}</dd>
        </div>
        <div>
          <dt>Events affected</dt>
          <dd>{impact.events_affected}</dd>
        </div>
        <div>
          <dt>Verdicts</dt>
          <dd>{impact.totals.verdicts}</dd>
        </div>
        <div>
          <dt>Deadlines</dt>
          <dd>{impact.totals.deadlines}</dd>
        </div>
        <div>
          <dt>Money</dt>
          <dd>{impact.totals.money}</dd>
        </div>
        <div>
          <dt>Tasks</dt>
          <dd>{impact.totals.tasks}</dd>
        </div>
      </dl>

      <h4>What changes in the rule</h4>
      <table className="policy-table diff">
        <thead>
          <tr>
            <th scope="col">Field</th>
            <th scope="col">Before</th>
            <th scope="col">After</th>
          </tr>
        </thead>
        <tbody>
          {preview.diff.length === 0 && (
            <tr>
              <td colSpan={3}>No difference in the rule text.</td>
            </tr>
          )}
          {preview.diff.map((d) => (
            <tr key={d.path}>
              <td>
                <code>{d.path}</code>
              </td>
              <td>
                <del>{show(d.before)}</del>
              </td>
              <td>
                <ins>{show(d.after)}</ins>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <h4>Exact source passages</h4>
      <ul className="policy-passages">
        {preview.passages.map((p) => (
          <li key={p.id}>
            <b>{p.name}</b> <small>version {p.version}</small>
            {p.changed_since && (
              <span className="status-tag fail">Changed since written</span>
            )}
            <blockquote>{p.passage}</blockquote>
          </li>
        ))}
      </ul>

      <h4>Affected events</h4>
      {impact.events.length === 0 ? (
        <p className="policy-muted">No recorded event changes.</p>
      ) : (
        impact.events.map((e) => (
          <article className="policy-event" key={e.event_id}>
            <h5>
              {e.event_name}{" "}
              <small>
                {e.org_name} · {e.event_date ?? "no date"}
              </small>
            </h5>
            <ul>
              {e.requirements.map((r) => (
                <li key={r.rule_id}>
                  <b>{r.rule_id}</b>{" "}
                  {r.change === "changed"
                    ? Object.entries(r.fields ?? {}).map(([f, c]) => (
                        <span className="policy-change" key={f}>
                          {FIELD_LABELS[f] ?? f}: <del>{show(c.before)}</del> →{" "}
                          <ins>{show(c.after)}</ins>
                        </span>
                      ))
                    : r.change === "added"
                      ? `now applies (${show(r.after?.verdict)})`
                      : `no longer applies (was ${show(r.before?.verdict)})`}
                </li>
              ))}
              {Object.entries(e.feasibility).map(([f, c]) => (
                <li key={f}>
                  <b>Plan</b>{" "}
                  <span className="policy-change">
                    {FIELD_LABELS[f] ?? f}: <del>{show(c.before)}</del> →{" "}
                    <ins>{show(c.after)}</ins>
                  </span>
                </li>
              ))}
              {e.tasks.added.map((t) => (
                <li key={`+${t.key}`}>
                  <b>New task</b> {t.title}
                </li>
              ))}
              {e.tasks.removed.map((t) => (
                <li key={`-${t.key}`}>
                  <b>Task removed</b> {t.title}
                </li>
              ))}
              {e.tasks.changed.map((t) => (
                <li key={`~${t.key}`}>
                  <b>Task {t.key}</b>{" "}
                  {Object.entries(t.fields).map(([f, c]) => (
                    <span className="policy-change" key={f}>
                      {FIELD_LABELS[f] ?? f}: <del>{show(c.before)}</del> →{" "}
                      <ins>{show(c.after)}</ins>
                    </span>
                  ))}
                </li>
              ))}
            </ul>
          </article>
        ))
      )}

      <label className="field">
        <span>
          {rollback ? "Reason for the rollback (required)" : "Note or reason"}
        </span>
        <input value={note} onChange={(ev) => setNote(ev.target.value)} />
      </label>
      <div className="policy-actions">
        {rollback ? (
          <button
            className="button primary"
            onClick={() => onDecide("rollback")}
            disabled={busy || impact.problems.length > 0}
          >
            <RotateCcw size={16} aria-hidden="true" /> Roll back
          </button>
        ) : (
          <>
            <button
              className="button primary"
              onClick={() => onDecide("approve")}
              disabled={busy || impact.problems.length > 0}
            >
              Approve and publish from {preview.effective_from}
            </button>
            <button
              className="button danger"
              onClick={() => onDecide("reject")}
              disabled={busy}
            >
              Reject
            </button>
          </>
        )}
      </div>
    </section>
  );
}

function Frame({
  me,
  onBack,
  busy,
  children,
}: {
  me: Me | null;
  onBack: () => void;
  busy: boolean;
  children: ReactNode;
}) {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#policy-main">
        Skip to content
      </a>
      <header className="topbar dark-theme">
        <div className="topbar-inner">
          <a className="brand" href="/">
            <Mark />
            <span translate="no">RIPPLE</span>
          </a>
          <span className="org-name">
            Policy review
            <small>Southern Miss</small>
          </span>
          <div className="topbar-right">
            <span className="demo-badge">Demo data</span>
            {me && (
              <span className="profile-display">
                <b>{me.name}</b>
              </span>
            )}
            <button className="button ghost" onClick={onBack} disabled={busy}>
              <ArrowLeft size={16} aria-hidden="true" /> Back to RIPPLE
            </button>
          </div>
        </div>
      </header>
      {children}
    </div>
  );
}
