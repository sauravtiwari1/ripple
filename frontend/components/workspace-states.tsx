"use client";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  FileText,
  FlaskConical,
  Focus,
  Loader2,
  Play,
  RotateCcw,
  ShieldCheck,
  Waves,
  WifiOff,
} from "lucide-react";
export function WorkspaceSkeleton() {
  return (
    <div className="boot-shell" aria-busy="true" role="status">
      <div className="boot-brand">
        <Waves size={30} />
        <b>RIPPLE</b>
        <span>Every event leaves a blueprint.</span>
      </div>
      <div className="boot-content">
        <div className="skeleton skeleton-title" />
        <div className="boot-kpis">
          {[0, 1, 2, 3, 4].map((n) => (
            <div className="skeleton" key={n} />
          ))}
        </div>
        <div className="boot-panes">
          {[0, 1, 2].map((n) => (
            <div className="skeleton" key={n} />
          ))}
        </div>
        <p>
          <Loader2 className="spin" size={16} />
          Opening your authenticated workspace…
        </p>
      </div>
    </div>
  );
}
const beats = [
  {
    title: "Plan",
    time: "0–12s",
    text: "Describe the event. See what it takes.",
  },
  { title: "Reality", time: "12–25s", text: "Time is the first rule." },
  {
    title: "Ask once",
    time: "25–38s",
    text: "An unclear rule becomes a question.",
  },
  {
    title: "Verify",
    time: "38–49s",
    text: "A second person confirms the answer.",
  },
  {
    title: "Hand over",
    time: "49–60s",
    text: "Knowledge stays. Approvals reset.",
  },
];
export function DemoGuide({
  stage,
  busy,
  focus,
  onFocus,
  onStage,
  onAction,
  onReset,
}: {
  stage: number;
  busy: boolean;
  focus: boolean;
  onFocus: () => void;
  onStage: (step: number) => void;
  onAction: () => void;
  onReset: () => void;
}) {
  const labels = [
    "Load the vendor quote",
    "Move to the earliest workable date",
    "Record Event Services' answer",
    "Advisor verifies the answer",
    "Replay as next year's officer",
  ];
  return (
    <section className="demo-guide" aria-label="60-second demo guide">
      <div className="guide-intro">
        <span>
          <Play size={12} fill="currentColor" />
          LIVE WALKTHROUGH
        </span>
        <strong>Know what it takes.</strong>
        <small>60 seconds · cited USM sources · no AI key</small>
      </div>
      <div className="guide-steps">
        {beats.map((beat, index) => (
          <button
            key={beat.title}
            disabled={busy}
            aria-current={stage === index ? "step" : undefined}
            onClick={() => onStage(index)}
            title={`${beat.time}: ${beat.text}`}
          >
            <span>
              {index < stage ? (
                <Check size={12} />
              ) : (
                String(index + 1).padStart(2, "0")
              )}
            </span>
            <b>{beat.title}</b>
            <small>{beat.time}</small>
          </button>
        ))}
      </div>
      <div className="guide-action">
        <button className="button primary" disabled={busy} onClick={onAction}>
          {busy ? (
            <Loader2 size={14} className="spin" />
          ) : (
            <ArrowRight size={14} />
          )}{" "}
          {labels[stage]}
        </button>
        <small className="guide-identity-note">
          {stage === 2
            ? "Fictional office reply, clearly labeled"
            : stage === 3
              ? "Uses Jordan’s advisor session"
              : stage === 4
                ? "Uses Alex’s incoming-officer session"
                : "Deterministic · every rule cited"}
        </small>
        <div className="guide-utilities">
          <button
            className="guide-reset"
            aria-pressed={focus}
            onClick={onFocus}
          >
            <Focus size={11} />
            {focus ? "Exit focus" : "Focus view"}
          </button>
          <button
            className="guide-reset"
            disabled={busy}
            onClick={onReset}
            title="Switch to the seeded Maya identity and restore synthetic demo data"
          >
            <RotateCcw size={11} />
            Restart demo
          </button>
        </div>
      </div>
    </section>
  );
}
export function ConnectionBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="connection-banner" role="alert">
      <WifiOff size={18} />
      <span>
        <b>Connection paused. Your last results are read-only.</b>
        <small>
          RIPPLE runs without internet when the local services are available.
          Reconnect to verify permissions and resume.
        </small>
      </span>
      <button className="button small" onClick={onRetry}>
        Reconnect
      </button>
    </div>
  );
}
export function HandoverStrip({
  lessons,
  onMemory,
  onCompare,
}: {
  lessons: string[];
  onMemory: () => void;
  onCompare: () => void;
}) {
  return (
    <section className="handover-strip">
      <div className="handover-check">
        <Check size={18} />
      </div>
      <div>
        <span className="eyebrow">THE KNOWLEDGE DIDN’T GRADUATE</span>
        <strong>New officer. Same knowledge. Fresh approvals.</strong>
        <p>
          {lessons[0] ??
            "Confirm current facts before preparing a new request."}
        </p>
      </div>
      <span>
        <ShieldCheck size={14} />
        Old evidence protected
      </span>
      <button className="button small" onClick={onCompare}>
        <FlaskConical size={14} />
        Compare with last year
      </button>
      <button className="text-button" onClick={onMemory}>
        <FileText size={14} />
        View knowledge
      </button>
    </section>
  );
}
export function InlineError({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="inline-error" role="alert">
      <AlertTriangle size={17} />
      <span>{message}</span>
      <button className="text-button" onClick={onRetry}>
        Retry
      </button>
    </div>
  );
}
