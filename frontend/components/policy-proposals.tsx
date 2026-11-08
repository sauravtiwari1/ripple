import { useState } from "react";
import { Sparkles } from "lucide-react";
import { post } from "./types";

// AI-drafted proposals for one rule. A proposal is a suggestion with quotes for the reviewer to
// judge. Deterministic checks run on the server; only a proposal that passes them can become a
// draft, and a draft still needs the reviewer's impact preview and approval.

export type Proposal = {
  id: number;
  task_id: number | null;
  trigger: "source_change" | "reviewer_request";
  requested_by: string;
  request_note: string | null;
  model: string;
  based_on_version: number;
  outcome:
    "proposal" | "no_change" | "needs_new_fact" | "cannot_express" | null;
  summary: string | null;
  quotes: { source_id: string; text: string }[];
  ambiguities: string[];
  new_facts: { name: string; description: string; values: string[] }[];
  reason: string | null;
  status: "proposed" | "failed" | "drafted";
  error: string | null;
  created_at: string;
  diff: { path: string; before: unknown; after: unknown }[];
  checks: {
    ok?: boolean;
    problems?: Finding[];
    warnings?: Finding[];
    checked_at?: string;
  };
  draft_version_id: number | null;
  definition: Record<string, unknown> | null;
  validated: boolean;
};
type Finding = { code: string; message: string; path?: string };

const OUTCOME: Record<string, [string, string]> = {
  proposal: ["Proposed change", "action"],
  no_change: ["No change needed", "pass"],
  needs_new_fact: ["Needs information RIPPLE doesn't collect", "unknown"],
  cannot_express: ["Can't be written as a rule", "unknown"],
};
const show = (v: unknown) =>
  v === null || v === undefined
    ? "—"
    : typeof v === "object"
      ? JSON.stringify(v)
      : String(v);

export default function PolicyProposals({
  ruleId,
  proposals,
  aiAvailable,
  onAsked,
  onDrafted,
  onEdit,
}: {
  ruleId: string;
  proposals: Proposal[];
  aiAvailable: boolean;
  onAsked: (detail: unknown) => void;
  onDrafted: (versionId: number, detail: unknown) => void;
  onEdit: (definition: Record<string, unknown>) => void;
}) {
  const [note, setNote] = useState("");
  const [acknowledged, setAcknowledged] = useState<Record<number, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ask = async () => {
    setBusy(true);
    setError(null);
    try {
      onAsked(await post(`/policy/rules/${ruleId}/proposals`, { note }));
      setNote("");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const recheck = (p: Proposal) =>
    act(async () => onAsked(await post(`/policy/proposals/${p.id}/check`)));
  const draft = (p: Proposal) =>
    act(async () => {
      const body = await post<{ version_id: number }>(
        `/policy/proposals/${p.id}/draft`,
        { acknowledge_warnings: !!acknowledged[p.id] },
      );
      onDrafted(body.version_id, body);
    });

  return (
    <section className="policy-proposals" aria-label="AI proposals">
      <h3>
        <Sparkles size={16} aria-hidden="true" /> AI proposals
      </h3>
      <p className="policy-muted">
        The AI reads only this rule and its public sources, and proposes a
        change with quotes. It never changes a rule: you decide, after a
        preview.
      </p>
      {aiAvailable ? (
        <div className="policy-ask">
          <label className="field">
            <span>
              Ask about this rule (for example, what changed in a source)
            </span>
            <input value={note} onChange={(ev) => setNote(ev.target.value)} />
          </label>
          <button
            className="button secondary"
            onClick={ask}
            disabled={busy || note.trim().length < 10}
          >
            {busy ? "Asking…" : "Ask AI for a proposal"}
          </button>
        </div>
      ) : (
        <p className="policy-warning">
          AI proposals are off (no OpenRouter key, or offline mode). Write a
          draft by hand with “New draft”.
        </p>
      )}
      {error && (
        <p className="policy-message error" role="alert">
          {error}
        </p>
      )}
      {proposals.length === 0 && (
        <p className="policy-muted">No proposals yet.</p>
      )}
      {proposals.map((p) => (
        <article className="policy-event" key={p.id}>
          <h4>
            {p.status === "failed" ? (
              <span className="status-tag fail">Request failed</span>
            ) : (
              <span
                className={`status-tag ${OUTCOME[p.outcome ?? ""]?.[1] ?? ""}`}
              >
                {OUTCOME[p.outcome ?? ""]?.[0] ?? p.outcome}
              </span>
            )}
            <small>
              {p.trigger === "source_change"
                ? "from a source change"
                : "asked by"}{" "}
              {p.requested_by} · {p.model} · based on v{p.based_on_version} ·{" "}
              {p.created_at.slice(0, 16).replace("T", " ")}
            </small>
          </h4>
          {p.request_note && <q>{p.request_note}</q>}
          {p.error && <p className="policy-muted">{p.error}</p>}
          {p.summary && <p>{p.summary}</p>}
          {p.reason && <p className="policy-muted">{p.reason}</p>}
          {p.diff.length > 0 && (
            <div className="policy-scroll">
              <table className="policy-table diff">
                <thead>
                  <tr>
                    <th scope="col">Field</th>
                    <th scope="col">Now</th>
                    <th scope="col">Proposed</th>
                  </tr>
                </thead>
                <tbody>
                  {p.diff.map((d) => (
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
            </div>
          )}
          {p.quotes.length > 0 && (
            <ul className="policy-passages">
              {p.quotes.map((q, i) => (
                <li key={i}>
                  <small>{q.source_id}</small>
                  <blockquote>{q.text}</blockquote>
                </li>
              ))}
            </ul>
          )}
          {p.new_facts.length > 0 && (
            <ul>
              {p.new_facts.map((f) => (
                <li key={f.name}>
                  <code>{f.name}</code>: {f.description}
                </li>
              ))}
            </ul>
          )}
          {p.ambiguities.length > 0 && (
            <div className="policy-warning">
              <b>Unclear in the sources:</b>
              <ul>
                {p.ambiguities.map((a) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
          )}
          {(p.checks.problems?.length ?? 0) > 0 && (
            <div className="policy-problems">
              <b>Checks found problems, so this can&apos;t become a draft:</b>
              <ul>
                {p.checks.problems!.map((f, i) => (
                  <li key={i}>{f.message}</li>
                ))}
              </ul>
            </div>
          )}
          {(p.checks.warnings?.length ?? 0) > 0 && (
            <div className="policy-warning">
              <b>Check before drafting:</b>
              <ul>
                {p.checks.warnings!.map((f, i) => (
                  <li key={i}>{f.message}</li>
                ))}
              </ul>
            </div>
          )}
          {p.status === "drafted" && (
            <p>
              <span className="status-tag pass">Drafted</span> Now a draft
              version: preview its impact and approve or reject it above.
            </p>
          )}
          {p.validated && (
            <p className="policy-muted">
              Passed every check: format, facts, operators, quotes found in the
              sources, sources and rule unchanged since.
            </p>
          )}
          <div className="policy-actions">
            {p.validated && (p.checks.warnings?.length ?? 0) > 0 && (
              <label className="policy-ack">
                <input
                  type="checkbox"
                  checked={!!acknowledged[p.id]}
                  onChange={(ev) =>
                    setAcknowledged({
                      ...acknowledged,
                      [p.id]: ev.target.checked,
                    })
                  }
                />
                I&apos;ve read the warnings
              </label>
            )}
            {p.validated && (
              <button
                className="button primary"
                onClick={() => draft(p)}
                disabled={
                  busy ||
                  ((p.checks.warnings?.length ?? 0) > 0 && !acknowledged[p.id])
                }
              >
                Create AI draft
              </button>
            )}
            {p.definition && p.status !== "drafted" && (
              <button
                className="button ghost"
                onClick={() => onEdit(p.definition!)}
                disabled={busy}
              >
                Edit as my own draft
              </button>
            )}
            {p.status === "proposed" && (
              <button
                className="text-button"
                onClick={() => recheck(p)}
                disabled={busy}
              >
                Check again
              </button>
            )}
          </div>
        </article>
      ))}
    </section>
  );
}
