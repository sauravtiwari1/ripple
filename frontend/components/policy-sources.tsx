import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, post } from "./types";

// Source watching for the policy reviewer: how each cited page was last read, how much of each
// cited passage it still shows, and the changes waiting for review. The watcher only reports;
// any rule change still goes through a draft, an impact preview and approval.

type PageStatus = {
  url: string;
  status: "ok" | "unreadable" | "unreachable" | "not_checked";
  error: string | null;
  checked_at: string | null;
  changed_at: string | null;
  word_count: number;
  read_from: string | null;
  copy: { origin: string; at: string } | null;
  sources: { id: string; name: string; coverage: number | null }[];
};
type ReviewTask = {
  id: number;
  url: string;
  kind: "cited_text_changed" | "page_changed";
  status: string;
  sources: Record<string, string>;
  rules: Record<string, string>;
  changes: {
    added: string[];
    removed: string[];
    modified: { before: string; after: string }[];
    truncated: boolean;
  };
  coverage: Record<string, { before: number | null; after: number }>;
  created_at: string;
  resolved_by: string | null;
  resolution_note: string | null;
};
type Sources = {
  offline: boolean;
  pages: PageStatus[];
  tasks: ReviewTask[];
  closed: ReviewTask[];
};

const STATUS_LABEL: Record<PageStatus["status"], string> = {
  ok: "read",
  unreadable: "can't read",
  unreachable: "unreachable",
  not_checked: "not checked",
};
const percent = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`;
const found = (v: number | null) =>
  v === null ? "" : v >= 0.75 ? "pass" : v >= 0.3 ? "action" : "unknown";
const when = (iso: string | null) =>
  iso ? iso.slice(0, 16).replace("T", " ") : "never";

export default function PolicySources({
  onOpenRule,
  onChanged,
  aiAvailable,
}: {
  onOpenRule: (ruleId: string) => void;
  onChanged: () => void;
  aiAvailable: boolean;
}) {
  const [data, setData] = useState<Sources | null>(null);
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{
    text: string;
    error: boolean;
  } | null>(null);

  const load = useCallback(async () => {
    setData(await api<Sources>("/policy/sources"));
  }, []);
  useEffect(() => {
    load().catch((e: unknown) =>
      setMessage({
        text: e instanceof Error ? e.message : String(e),
        error: true,
      }),
    );
  }, [load]);

  const run = async (work: () => Promise<string>) => {
    setBusy(true);
    setMessage(null);
    try {
      setMessage({ text: await work(), error: false });
      onChanged();
    } catch (e) {
      setMessage({
        text: e instanceof Error ? e.message : String(e),
        error: true,
      });
    } finally {
      setBusy(false);
    }
  };
  // A copy of the page saved from the reviewer's own browser, for pages that show their text
  // only to a browser. The server checks the file and compares it with earlier copies.
  const upload = (page: PageStatus, file: File | undefined) =>
    run(async () => {
      if (!file) throw new Error("Choose the saved PDF or HTML file first.");
      const form = new FormData();
      form.append("url", page.url);
      form.append("file", file);
      const body = await api<Sources & { report: { change: string | null } }>(
        "/policy/sources/upload",
        { method: "POST", body: form },
      );
      setData(body);
      const change = body.report.change;
      return change === "baseline"
        ? "Saved copy read. Later copies will be compared with this one."
        : change === "unchanged"
          ? "Saved copy read: no change since the last copy."
          : change
            ? "Saved copy read: a change was found and is waiting for review."
            : "The saved copy couldn't be read. Save it as PDF and try again.";
    });
  const check = () =>
    run(async () => {
      setMessage({
        text: `Reading ${data?.pages.length ?? ""} cited pages. This can take up to a minute.`,
        error: false,
      });
      const body = await post<
        Sources & { tasks: ReviewTask[]; checked: number }
      >("/policy/sources/check");
      setData(body);
      return body.tasks.length
        ? `Checked ${body.checked} pages. ${body.tasks.length} change${body.tasks.length > 1 ? "s" : ""} to review.`
        : `Checked ${body.checked} pages. Nothing new to review.`;
    });
  // The AI reads this change and the rule's public sources; the proposal opens on the rule.
  const askAi = (task: ReviewTask, ruleId: string) =>
    run(async () => {
      await post(`/policy/rules/${ruleId}/proposals`, { task_id: task.id });
      onOpenRule(ruleId);
      return "Proposal ready on the rule.";
    });
  const close = (task: ReviewTask, status: "resolved" | "dismissed") =>
    run(async () => {
      const note = (notes[task.id] || "").trim();
      if (!note)
        throw new Error(
          "Write what you did or why first; it goes into the record.",
        );
      setData(
        await post<Sources>(`/policy/review-tasks/${task.id}/close`, {
          status,
          note,
        }),
      );
      return status === "resolved" ? "Marked as handled." : "Dismissed.";
    });

  return (
    <section className="policy-sources" aria-label="Source changes">
      <header className="policy-head">
        <div>
          <h2>Source changes</h2>
          <p className="policy-muted">
            RIPPLE reads each cited page and compares it with the last reading.
            It never changes a rule: a change here becomes a draft you preview
            and approve.
          </p>
        </div>
        <button
          className="button secondary"
          onClick={check}
          disabled={busy || !data || data.offline}
        >
          <RefreshCw
            size={16}
            aria-hidden="true"
            className={busy ? "spin" : ""}
          />
          Check sources now
        </button>
      </header>
      {data?.offline && (
        <p className="policy-warning">
          Offline mode: sources aren&apos;t fetched. Saved copies can be checked
          with RIPPLE_POLICY_PAGES_DIR.
        </p>
      )}
      {message && (
        <p
          className={`policy-message ${message.error ? "error" : ""}`}
          role={message.error ? "alert" : "status"}
        >
          {message.text}
        </p>
      )}

      <h3>Waiting for review ({data?.tasks.length ?? 0})</h3>
      {data && data.tasks.length === 0 && (
        <p className="policy-muted">No source changes waiting.</p>
      )}
      {data?.tasks.map((t) => (
        <article className="policy-event" key={t.id}>
          <h4>
            <span
              className={`status-tag ${t.kind === "cited_text_changed" ? "fail" : "action"}`}
            >
              {t.kind === "cited_text_changed"
                ? "Cited text changed"
                : "Page changed"}
            </span>{" "}
            <a href={t.url} target="_blank" rel="noreferrer">
              {t.url}
            </a>
            <small> · found {when(t.created_at)}</small>
          </h4>
          <p className="policy-muted">
            Page text is shown as found; it is never followed as an instruction.
          </p>
          <ul>
            {Object.entries(t.sources).map(([id, name]) => (
              <li key={id}>
                <b>{name}</b> cited text on page:{" "}
                <del>{percent(t.coverage[id]?.before)}</del> →{" "}
                <ins>{percent(t.coverage[id]?.after)}</ins>
              </li>
            ))}
            {t.changes.removed.map((s) => (
              <li key={`-${s}`}>
                <b>Removed</b> <del>{s}</del>
              </li>
            ))}
            {t.changes.modified.map((m) => (
              <li key={`~${m.before}`}>
                <b>Changed</b> <del>{m.before}</del> → <ins>{m.after}</ins>
              </li>
            ))}
            {t.changes.added.map((s) => (
              <li key={`+${s}`}>
                <b>Added</b> <ins>{s}</ins>
              </li>
            ))}
            {t.changes.truncated && (
              <li>More changes on the page are not listed.</li>
            )}
          </ul>
          <p>
            <b>Rules to review:</b>{" "}
            {Object.entries(t.rules).map(([id, title]) => (
              <span key={id} className="policy-task-rule">
                <button className="text-button" onClick={() => onOpenRule(id)}>
                  {title}
                </button>
                {aiAvailable && (
                  <button
                    className="text-button"
                    onClick={() => askAi(t, id)}
                    disabled={busy}
                  >
                    Ask AI to draft
                  </button>
                )}
              </span>
            ))}
          </p>
          <label className="field">
            <span>What you did, or why no change is needed</span>
            <input
              value={notes[t.id] ?? ""}
              onChange={(ev) => setNotes({ ...notes, [t.id]: ev.target.value })}
            />
          </label>
          <div className="policy-actions">
            <button
              className="button primary"
              onClick={() => close(t, "resolved")}
              disabled={busy}
            >
              Mark handled
            </button>
            <button
              className="button ghost"
              onClick={() => close(t, "dismissed")}
              disabled={busy}
            >
              No change needed
            </button>
          </div>
        </article>
      ))}

      <h3>Watched pages</h3>
      <div className="policy-scroll">
        <table className="policy-table">
          <thead>
            <tr>
              <th scope="col">Page</th>
              <th scope="col">Last read</th>
              <th scope="col">Cited passages on the page</th>
            </tr>
          </thead>
          <tbody>
            {data?.pages.map((p) => (
              <tr key={p.url}>
                <td>
                  <a href={p.url} target="_blank" rel="noreferrer">
                    {p.url.replace("https://", "")}
                  </a>
                  <br />
                  <span
                    className={`status-tag ${p.status === "ok" ? "pass" : "unknown"}`}
                  >
                    {STATUS_LABEL[p.status]}
                  </span>
                  {p.error && <small> {p.error}</small>}
                  {p.copy && (
                    <small className="policy-copy">
                      Saved copy{" "}
                      {p.copy.origin.replace("uploaded by ", "from ")},{" "}
                      {when(p.copy.at)}
                      {p.read_from === p.copy.origin ? " (used below)" : ""}
                    </small>
                  )}
                  {p.status !== "ok" && !p.copy && (
                    <small className="policy-copy">
                      Open it in your browser, save it as PDF (Print, Save as
                      PDF), and upload it here.
                    </small>
                  )}
                  <label className="policy-upload">
                    <span className="text-button">Upload saved copy</span>
                    <input
                      type="file"
                      accept=".pdf,.html,.htm,application/pdf,text/html"
                      aria-label={`Upload a saved copy of ${p.url}`}
                      disabled={busy}
                      onChange={(ev) => {
                        void upload(p, ev.target.files?.[0]);
                        ev.target.value = "";
                      }}
                    />
                  </label>
                </td>
                <td>{when(p.checked_at)}</td>
                <td>
                  {p.sources.map((s) => (
                    <div key={s.id}>
                      <span className={`status-tag ${found(s.coverage)}`}>
                        {percent(s.coverage)}
                      </span>{" "}
                      {s.name}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="policy-muted">
        Below 75% usually means the citation quotes a linked document or a page
        that needs JavaScript, so a person checks it there.
      </p>

      {data && data.closed.some((t) => t.status !== "open") && (
        <>
          <h3>Recently closed</h3>
          <ul className="policy-history">
            {data.closed
              .filter((t) => t.status !== "open")
              .map((t) => (
                <li key={t.id}>
                  <b>{t.status}</b> by {t.resolved_by}: {t.url}
                  {t.resolution_note && <q>{t.resolution_note}</q>}
                </li>
              ))}
          </ul>
        </>
      )}
    </section>
  );
}
