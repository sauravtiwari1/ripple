import {
  Check,
  GitCompareArrows,
  Loader2,
  Play,
  RotateCcw,
  WifiOff,
} from "lucide-react";

export function Mark({ size = 22 }: { size?: number }) {
  return (
    <svg
      className="mark"
      width={size}
      height={size}
      viewBox="0 0 48 48"
      aria-hidden="true"
    >
      <g
        fill="none"
        stroke="currentColor"
        strokeWidth="4.2"
        strokeLinecap="round"
      >
        <path d="M6 15c6 6 12-6 18 0s12-6 18 0" />
        <path d="M6 24c6 6 12-6 18 0s12-6 18 0" strokeOpacity=".75" />
        <path d="M6 33c6 6 12-6 18 0s12-6 18 0" strokeOpacity=".5" />
      </g>
    </svg>
  );
}

export function WorkspaceSkeleton() {
  return (
    <div className="boot-shell" aria-busy="true" role="status">
      <div className="boot-bar dark-theme">
        <span className="brand">
          <Mark />
          <b>RIPPLE</b>
        </span>
      </div>
      <div className="boot-content">
        <div className="skeleton skeleton-title" />
        <div className="skeleton skeleton-line" />
        <div className="skeleton skeleton-box" />
        <div className="skeleton skeleton-box tall" />
        <p>
          <Loader2 className="spin" size={15} aria-hidden="true" />
          Opening your workspace…
        </p>
      </div>
    </div>
  );
}

const beats = [
  "Describe",
  "Fix the date",
  "Add the quote",
  "Track it",
  "Ask once",
  "Verify",
  "Hand over",
];
const labels = [
  "Describe the event",
  "Move to the first workable date",
  "Add the caterer's quote",
  "Confirm the plan and track it",
  "Ask Physical Plant once",
  "Advisor verifies",
  "Hand over to next year",
];

export function DemoGuide({
  stage,
  busy,
  onAction,
  onReset,
}: {
  stage: number;
  busy: boolean;
  onAction: () => void;
  onReset: () => void;
}) {
  return (
    <section className="demo-guide dark-theme" aria-label="Demo">
      <ol className="guide-steps">
        {beats.map((beat, index) => (
          <li
            key={beat}
            className={index < stage ? "done" : index === stage ? "now" : ""}
            aria-current={index === stage ? "step" : undefined}
          >
            <span className="guide-dot">
              {index < stage ? (
                <Check size={11} strokeWidth={3} aria-hidden="true" />
              ) : (
                index + 1
              )}
            </span>
            <span className="guide-label">{beat}</span>
          </li>
        ))}
      </ol>
      <div className="guide-action">
        {stage < labels.length && (
          <button className="button primary" disabled={busy} onClick={onAction}>
            {busy ? (
              <Loader2 size={14} className="spin" aria-hidden="true" />
            ) : (
              <Play size={12} fill="currentColor" aria-hidden="true" />
            )}
            {labels[stage]}
          </button>
        )}
        <button
          className="button ghost guide-reset"
          disabled={busy}
          onClick={onReset}
        >
          <RotateCcw size={13} aria-hidden="true" />
          <span className="guide-reset-label">Restart</span>
        </button>
      </div>
    </section>
  );
}

export function ConnectionBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="connection-banner" role="alert">
      <WifiOff size={16} aria-hidden="true" />
      <span>
        <b>Offline.</b> Showing your last results.
      </span>
      <button className="button small" onClick={onRetry}>
        Reconnect
      </button>
    </div>
  );
}

export function HandoverStrip({
  lessons,
  onCompare,
}: {
  lessons: string[];
  onCompare: () => void;
}) {
  return (
    <section className="handover-strip" aria-label="Handover">
      <span className="handover-check" aria-hidden="true">
        <Check size={16} strokeWidth={2.5} />
      </span>
      <div>
        <strong>New officer. Same knowledge. Fresh approvals.</strong>
        {lessons[0] && <p>{lessons[0]}</p>}
      </div>
      <button className="button small" onClick={onCompare}>
        <GitCompareArrows size={14} aria-hidden="true" />
        Compare with last year
      </button>
    </section>
  );
}
