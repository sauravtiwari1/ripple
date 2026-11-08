import { Fragment, useEffect, useRef, useState } from "react";
import SpeechRecognition, {
  useSpeechRecognition,
} from "react-speech-recognition";
import {
  ArrowRight,
  Ban,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleHelp,
  CircleX,
  Clock3,
  ListChecks,
  Loader2,
  Mic,
  TriangleAlert,
} from "lucide-react";
import type { CalendarHeadsUp, Package, PackageItem } from "./types";

const day = (d?: string | null) =>
  d
    ? new Intl.DateTimeFormat("en-US", {
        month: "short",
        day: "numeric",
      })
        .format(new Date(d + "T12:00:00"))
        .replace(" ", "\u00a0")
    : null;
const usd = (v?: string | null) =>
  v == null
    ? ""
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(Number(v));

const statusIcon: Record<Package["status"], typeof CircleX> = {
  NOT_FEASIBLE_AS_PLANNED: CircleX,
  CHANGES_NEEDED: Ban,
  AT_RISK: CircleAlert,
  OPEN_QUESTIONS: CircleHelp,
  ON_TRACK: CircleCheck,
  INCOMPLETE: CircleDashed,
};

// Joins the non-empty parts of an item's detail line with a middle dot.
function Meta({ parts }: { parts: React.ReactNode[] }) {
  const shown = parts.filter(Boolean);
  return (
    <small>
      {shown.map((part, i) => (
        <Fragment key={i}>
          {i > 0 && " · "}
          {part}
        </Fragment>
      ))}
    </small>
  );
}

function Voice({
  text,
  onText,
  disabled,
}: {
  text: string;
  onText: (value: string) => void;
  disabled: boolean;
}) {
  const {
    transcript,
    listening,
    resetTranscript,
    browserSupportsSpeechRecognition,
  } = useSpeechRecognition();
  const base = useRef("");
  useEffect(() => {
    if (listening) onText((base.current + " " + transcript).trim());
  }, [transcript, listening, onText]);
  if (!browserSupportsSpeechRecognition) return null;
  return (
    <button
      type="button"
      className={`button ghost mic ${listening ? "on" : ""}`}
      disabled={disabled}
      aria-pressed={listening}
      onClick={() => {
        if (listening) return void SpeechRecognition.stopListening();
        base.current = text;
        resetTranscript();
        void SpeechRecognition.startListening({
          continuous: true,
          language: "en-US",
        });
      }}
    >
      {listening ? (
        <span className="rec-dot" aria-hidden="true" />
      ) : (
        <Mic size={15} aria-hidden="true" />
      )}
      {listening ? "Stop" : "Speak"}
    </button>
  );
}

function Items({
  title,
  icon,
  tone,
  items,
  render,
  onOpen,
}: {
  title: string;
  icon: React.ReactNode;
  tone: string;
  items: PackageItem[];
  render: (item: PackageItem) => React.ReactNode;
  onOpen: (id: string) => void;
}) {
  if (!items.length) return null;
  return (
    <section className={`pack-col ${tone}`}>
      <h3>
        {icon}
        {title}
        <span className="count">{items.length}</span>
      </h3>
      <ul>
        {items.map((item) => (
          <li key={item.id}>
            <button className="pack-item" onClick={() => onOpen(item.id)}>
              <span>
                <b>{item.text}</b>
                {render(item)}
              </span>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

// A similar campus event at the same time. Never a "no": the verdict doesn't change.
function HeadsUp({
  tip,
  moving,
  busy,
  onUse,
}: {
  tip: CalendarHeadsUp;
  // The date has to move anyway; the answer's own "Move to" button already offers it.
  moving: boolean;
  busy: boolean;
  onUse: (date: string) => void;
}) {
  const [first] = tip.clashes;
  const when = tip.when ?? "the same day";
  return (
    <div className="heads-up" role="note" aria-label="Campus calendar heads-up">
      <TriangleAlert size={18} aria-hidden="true" />
      <div>
        <p>
          <b>Heads-up:</b>{" "}
          {tip.clashes.length === 1
            ? `a similar event, “${first.title}”, is happening ${when}.`
            : `${tip.clashes.length} similar events are happening ${when}.`}{" "}
          You may share the same audience.
        </p>
        <ul>
          {tip.clashes.map((c) => (
            <li key={c.title + c.start}>
              {c.url ? (
                <a href={c.url} target="_blank" rel="noreferrer">
                  {c.title}
                </a>
              ) : (
                c.title
              )}
              <small>
                {" · "}
                {c.host} · {c.time}
                {c.campus_wide ? " · campus-wide" : ""}
              </small>
            </li>
          ))}
        </ul>
        {tip.suggested_date && (
          <p className="heads-up-alt">
            <span>
              <b>{day(tip.suggested_date)}</b> {moving ? "" : "also "}meets
              every deadline and has no similar events.
            </span>
            {!moving && (
              <button
                className="button small"
                disabled={busy}
                onClick={() => onUse(tip.suggested_date!)}
              >
                Use {day(tip.suggested_date)}
              </button>
            )}
          </p>
        )}
        <small className="heads-up-source">
          From Eagle Hub&apos;s public calendar.
        </small>
      </div>
    </div>
  );
}

export default function Assistant({
  pkg,
  said,
  busy,
  readOnly,
  text,
  onText,
  onAsk,
  onMove,
  onOpen,
  tracking,
  onTrack,
  onShowTasks,
  headsUp,
  described,
}: {
  pkg: Package;
  said: string | null;
  busy: boolean;
  readOnly: boolean;
  text: string;
  onText: (value: string) => void;
  onAsk: () => Promise<unknown>;
  onMove: (date: string) => void;
  onOpen: (id: string) => void;
  tracking: { confirmed: boolean; done: number; total: number };
  onTrack: () => void;
  onShowTasks: () => void;
  headsUp?: CalendarHeadsUp | null;
  // Nothing is answered until the plan has been described.
  described: boolean;
}) {
  const [asked, setAsked] = useState(false);
  const Icon = statusIcon[pkg.status];
  // When the date can't work, the answer is that and one date to move to. Deadlines and
  // lists for an impossible date would only show steps that are already late.
  const blocked = pkg.status === "NOT_FEASIBLE_AS_PLANNED";
  // A plan that can happen as described can be confirmed and tracked from here.
  const trackable =
    !pkg.earliest_date &&
    ["OPEN_QUESTIONS", "ON_TRACK", "AT_RISK"].includes(pkg.status);
  // One date to move to: the first that meets the deadline and, when the campus calendar
  // is loaded, has no similar events.
  const moveTo = pkg.earliest_date
    ? (headsUp?.suggested_date ?? pkg.earliest_date)
    : null;
  // Money shows on the rows it belongs to ("Switch the food to Eagle Dining · $317.20"),
  // not as a separate total.
  return (
    <div className="assistant">
      <form
        className="ask"
        onSubmit={(ev) => {
          ev.preventDefault();
          if (!text.trim() || busy || readOnly) return;
          void SpeechRecognition.stopListening();
          setAsked(true);
          void onAsk().finally(() => setAsked(false));
        }}
      >
        <label htmlFor="ask-text">What are you planning?</label>
        <div className="composer">
          <textarea
            id="ask-text"
            name="plan"
            rows={3}
            autoComplete="off"
            value={text}
            disabled={readOnly}
            placeholder={
              said
                ? "Add a detail or change something…"
                : "Fall carnival on the lawn Dec 2 at 6 pm, about 120 students, food from Pine & Plate, free shirts, a bounce house, SGA funds…"
            }
            onChange={(ev) => onText(ev.target.value)}
            onKeyDown={(ev) => {
              if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey))
                ev.currentTarget.form?.requestSubmit();
            }}
          />
          <div className="composer-bar">
            <Voice text={text} onText={onText} disabled={busy || readOnly} />
            <button
              type="submit"
              className="button primary"
              disabled={busy || readOnly || !text.trim()}
            >
              {busy && asked ? (
                <Loader2 size={15} className="spin" aria-hidden="true" />
              ) : (
                <ArrowRight size={15} aria-hidden="true" />
              )}
              {busy && asked ? "Checking…" : "Check my plan"}
            </button>
          </div>
        </div>
      </form>
      {described && (
        <section
          className={`package ${pkg.status.toLowerCase()}`}
          aria-label="Your plan"
          aria-busy={busy}
        >
          {said && (
            <p className="you-said">
              <span>You</span>
              <q>{said}</q>
            </p>
          )}
          <div className="pack-head">
            <span className="pack-icon" aria-hidden="true">
              <Icon size={20} />
            </span>
            <div aria-live="polite">
              <h2 data-testid="feasibility-status">{pkg.title}</h2>
              <p>{pkg.headline}</p>
            </div>
            {moveTo && (
              <button
                className="button primary"
                disabled={busy || readOnly}
                onClick={() => onMove(moveTo)}
              >
                Move to {day(moveTo)}
                <ArrowRight size={15} aria-hidden="true" />
              </button>
            )}
            {trackable &&
              (tracking.confirmed ? (
                <button className="button track-link" onClick={onShowTasks}>
                  <ListChecks size={15} aria-hidden="true" />
                  Tracking · {tracking.done} of {tracking.total} done
                  <ArrowRight size={15} aria-hidden="true" />
                </button>
              ) : (
                <button
                  className="button primary"
                  disabled={busy || readOnly}
                  onClick={onTrack}
                >
                  <ListChecks size={15} aria-hidden="true" />
                  Start tracking
                </button>
              ))}
          </div>
          {headsUp && headsUp.clashes.length > 0 && (
            <HeadsUp
              tip={headsUp}
              moving={!!moveTo}
              busy={busy || readOnly}
              onUse={(d) => onMove(d)}
            />
          )}
          {pkg.missing.length > 0 && (
            <p className="pack-missing">
              <b>Still need:</b>{" "}
              {pkg.missing.map((m) => m.question).join(" · ")}
            </p>
          )}
          {!blocked && (
            <div className="pack-grid">
              <Items
                title="Do next"
                icon={<Clock3 size={15} aria-hidden="true" />}
                tone="action"
                items={pkg.do_next}
                onOpen={onOpen}
                render={(i) => (
                  <Meta
                    parts={[
                      i.office,
                      i.due ? (
                        i.late ? (
                          <span className="late">Late · {day(i.due)}</span>
                        ) : (
                          `By ${day(i.due)}`
                        )
                      ) : null,
                    ]}
                  />
                )}
              />
              <Items
                title="Can't do as planned"
                icon={<Ban size={15} aria-hidden="true" />}
                tone="fail"
                items={pkg.not_allowed}
                onOpen={onOpen}
                render={(i) => (
                  <Meta
                    parts={[
                      i.kind === "campus"
                        ? "Not allowed on campus"
                        : "Not with university money",
                      usd(i.amount),
                    ]}
                  />
                )}
              />
              <Items
                title="Ask first"
                icon={<CircleHelp size={15} aria-hidden="true" />}
                tone="unknown"
                items={pkg.ask_first}
                onOpen={onOpen}
                render={(i) => (
                  <Meta
                    parts={[
                      i.office,
                      i.recheck ? (
                        <span className="recheck">
                          Re-check last year&apos;s answer
                        </span>
                      ) : null,
                    ]}
                  />
                )}
              />
            </div>
          )}
        </section>
      )}
    </div>
  );
}
