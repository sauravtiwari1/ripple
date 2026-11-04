import { useEffect, useRef, useState } from "react";
import SpeechRecognition, {
  useSpeechRecognition,
} from "react-speech-recognition";
import {
  ArrowRight,
  Ban,
  CircleHelp,
  Clock3,
  Loader2,
  Mic,
  Square,
} from "lucide-react";
import type { Package, PackageItem } from "./types";

const day = (d?: string | null) =>
  d
    ? new Date(d + "T12:00:00").toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      })
    : null;
const usd = (v?: string | null) =>
  v == null
    ? ""
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
      }).format(Number(v));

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
      className={`button quiet mic ${listening ? "on" : ""}`}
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
      {listening ? <Square size={14} /> : <Mic size={15} />}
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
      </h3>
      {items.map((item) => (
        <button
          key={item.id}
          className="pack-item"
          onClick={() => onOpen(item.id)}
        >
          <b>{item.text}</b>
          <small>{render(item)}</small>
        </button>
      ))}
    </section>
  );
}

export default function Assistant({
  pkg,
  busy,
  readOnly,
  text,
  onText,
  onAsk,
  onMove,
  onOpen,
}: {
  pkg: Package;
  busy: boolean;
  readOnly: boolean;
  text: string;
  onText: (value: string) => void;
  onAsk: () => void;
  onMove: (date: string) => void;
  onOpen: (id: string) => void;
}) {
  const [asked, setAsked] = useState(false);
  return (
    <div className="assistant">
      <form
        className="ask"
        onSubmit={(ev) => {
          ev.preventDefault();
          if (!text.trim() || busy || readOnly) return;
          void SpeechRecognition.stopListening();
          setAsked(true);
          onAsk();
        }}
      >
        <label htmlFor="ask-text">What are you planning?</label>
        <textarea
          id="ask-text"
          rows={3}
          value={text}
          disabled={readOnly}
          placeholder="Fall carnival on the lawn Nov 15, about 120 students. Food from Pine & Plate, free shirts, a bounce house. SGA funds."
          onChange={(ev) => onText(ev.target.value)}
          onKeyDown={(ev) => {
            if (ev.key === "Enter" && (ev.metaKey || ev.ctrlKey))
              ev.currentTarget.form?.requestSubmit();
          }}
        />
        <div className="ask-actions">
          <Voice text={text} onText={onText} disabled={busy || readOnly} />
          <button
            type="submit"
            className="button primary"
            disabled={busy || readOnly || !text.trim()}
          >
            {busy && asked ? (
              <Loader2 size={14} className="spin" />
            ) : (
              <ArrowRight size={15} />
            )}
            Check my plan
          </button>
        </div>
      </form>
      <div className={`package ${pkg.status.toLowerCase()}`}>
        <div className="pack-head">
          <div>
            <strong data-testid="feasibility-status">{pkg.title}</strong>
            <p>{pkg.headline}</p>
          </div>
          {pkg.earliest_date && (
            <button
              className="button primary"
              disabled={busy || readOnly}
              onClick={() => onMove(pkg.earliest_date!)}
            >
              Move to {day(pkg.earliest_date)}
            </button>
          )}
        </div>
        {pkg.missing.length > 0 && (
          <p className="pack-missing">
            Still need: {pkg.missing.map((m) => m.question).join(" · ")}
          </p>
        )}
        <div className="pack-money">
          {Number(pkg.money.not_with_funds) > 0 && (
            <span className="fail">
              {usd(pkg.money.not_with_funds)} not allowed
            </span>
          )}
          {Number(pkg.money.needs_approval) > 0 && (
            <span className="action">
              {usd(pkg.money.needs_approval)} needs approval
            </span>
          )}
          {Number(pkg.money.avoidable) > 0 && (
            <span>{usd(pkg.money.avoidable)} avoidable</span>
          )}
        </div>
        <div className="pack-grid">
          <Items
            title="Do next"
            icon={<Clock3 size={15} />}
            tone="action"
            items={pkg.do_next}
            onOpen={onOpen}
            render={(i) =>
              [
                i.office,
                i.due ? `${i.late ? "Late · " : "By "}${day(i.due)}` : null,
              ]
                .filter(Boolean)
                .join(" · ")
            }
          />
          <Items
            title="Not with university money"
            icon={<Ban size={15} />}
            tone="fail"
            items={pkg.not_allowed}
            onOpen={onOpen}
            render={(i) => usd(i.amount)}
          />
          <Items
            title="Ask first"
            icon={<CircleHelp size={15} />}
            tone="unknown"
            items={pkg.ask_first}
            onOpen={onOpen}
            render={(i) =>
              [i.office, i.recheck ? "Re-check last year's answer" : null]
                .filter(Boolean)
                .join(" · ")
            }
          />
        </div>
      </div>
    </div>
  );
}
