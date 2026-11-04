import {
  AlertTriangle,
  Check,
  FlaskConical,
  Loader2,
  Play,
  RotateCcw,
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
const beats = ["Describe", "Fix the date", "Ask once", "Verify", "Hand over"];
const labels = [
  "Describe the event",
  "Move to the first workable date",
  "Record the office's answer",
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
    <section className="demo-guide" aria-label="Demo">
      <ol className="guide-steps">
        {beats.map((beat, index) => (
          <li
            key={beat}
            className={index < stage ? "done" : index === stage ? "now" : ""}
            aria-current={index === stage ? "step" : undefined}
          >
            <span>{index < stage ? <Check size={11} /> : index + 1}</span>
            {beat}
          </li>
        ))}
      </ol>
      <div className="guide-action">
        {stage < labels.length && (
          <button className="button primary" disabled={busy} onClick={onAction}>
            {busy ? (
              <Loader2 size={14} className="spin" />
            ) : (
              <Play size={13} fill="currentColor" />
            )}
            {labels[stage]}
          </button>
        )}
        <button className="guide-reset" disabled={busy} onClick={onReset}>
          <RotateCcw size={12} />
          Restart
        </button>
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
  onCompare,
}: {
  lessons: string[];
  onCompare: () => void;
}) {
  return (
    <section className="handover-strip">
      <div className="handover-check">
        <Check size={18} />
      </div>
      <div>
        <strong>New officer. Same knowledge. Fresh approvals.</strong>
        {lessons[0] && <p>{lessons[0]}</p>}
      </div>
      <button className="button small" onClick={onCompare}>
        <FlaskConical size={14} />
        Compare with last year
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
