import { useState } from "react";
import { Check, Copy, ExternalLink } from "lucide-react";
import type { EventView } from "./types";

// Eagle Hub (CampusGroups) is where the event request goes. RIPPLE never submits it;
// it only lines up the answers in the same order as Eagle Hub's event form.
const EAGLE_HUB = "https://usm.campusgroups.com/";

const day = (d?: string | null) =>
  d
    ? new Intl.DateTimeFormat("en-US", {
        weekday: "short",
        month: "short",
        day: "numeric",
        year: "numeric",
      })
        .format(new Date(d + "T12:00:00"))
        .replace(" ", " ")
    : null;

// "18:30" -> "6:30 PM"
const clock = (t: string) => {
  const [h, m] = t.split(":").map(Number);
  return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "AM" : "PM"}`;
};

type Row = {
  section: string;
  field: string;
  value: string;
  note?: string | null;
  copy?: boolean;
};

const venueNames: Record<string, string> = {
  outdoor_space: "Outdoor lawn",
  union_complex: "Union Complex",
  residence_hall: "Residence hall",
  academic_building: "Academic building",
  campus_building: "Campus building",
};

function rows(e: EventView): Row[] {
  const f = e.facts;
  const feasibility = e.analysis.feasibility;
  const find = (id: string) => e.analysis.requirements.find((r) => r.id === id);
  const register = find("register");
  const police = find("police");
  const foodRule = find("food");
  const food =
    f.activities.includes("food") || f.food_amount != null || !!f.food_source;
  const vendor = f.vendor.name;
  const foodText =
    f.food_source === "donated"
      ? `Donated by ${vendor ?? "a local business"}`
      : f.food_source === "homemade"
        ? "Made by our members"
        : f.food_source === "eagle_dining" ||
            (!f.food_source && /eagle dining|aramark/i.test(vendor ?? ""))
          ? "Catered by Eagle Dining"
          : vendor
            ? `From ${vendor}`
            : "Catered by Eagle Dining";
  const booking = register?.action
    .replace("Submit the Eagle Hub event form.", "")
    .trim();
  return [
    { section: "What", field: "Event Name", value: e.name, copy: true },
    {
      section: "When",
      field: "Start Date",
      value: f.event_date
        ? `${day(f.event_date)}${f.start_time ? ` at ${clock(f.start_time)}` : ""}`
        : "Not set yet",
      copy: !!f.event_date,
      note:
        feasibility.submit_by && f.event_date
          ? `Submit by ${day(feasibility.submit_by)}. It must be approved by ${day(feasibility.form_approved_by)}.`
          : null,
    },
    {
      section: "Where",
      field: "Type",
      value: f.location === "off_campus" ? "Off-Campus" : "On-Campus",
    },
    {
      section: "Where",
      field: "Location Name",
      // Eagle Hub wants the actual place; a category alone isn't worth copying.
      value:
        f.venue_name ??
        (f.venue
          ? `${venueNames[f.venue]} (type the exact spot)`
          : "Not chosen yet"),
      copy: !!f.venue_name,
      note: booking
        ? `The form is the request, not the booking. ${booking}`
        : null,
    },
    {
      section: "More",
      field: "Food Provided",
      value: food ? foodText : "No food",
      copy: food,
      note:
        foodRule?.verdict === "NOT_WITH_FUNDS"
          ? "University money can't pay for this as planned. Fix it above before you submit."
          : foodRule?.verdict === "NOT_ALLOWED"
            ? "Not allowed here as planned. Fix it above before you submit."
            : null,
    },
    {
      section: "Access",
      field: "Who is allowed to register?",
      value: f.members_only
        ? "Group members only"
        : f.outside_guests
          ? "Everyone"
          : "Eagle Hub users only",
      note:
        f.funding_source === "sga"
          ? "SGA-funded events must be open to all students."
          : null,
    },
    // Free events leave Eagle Hub's price at $0, so the row only appears when money changes hands.
    ...(f.money_collected
      ? [
          {
            section: "Registration",
            field: "Price",
            value: "Paid (tickets or sales)",
            note:
              police?.verdict === "ACTION"
                ? "Pay for the UPD officer first; the form can't be approved without it."
                : null,
          },
        ]
      : []),
  ];
}

function CopyButton({ value, label }: { value: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="button small ghost"
      aria-label={`Copy ${label}`}
      onClick={() =>
        void navigator.clipboard?.writeText(value).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        })
      }
    >
      {done ? (
        <Check size={13} aria-hidden="true" />
      ) : (
        <Copy size={13} aria-hidden="true" />
      )}
      <span aria-live="polite">{done ? "Copied" : "Copy"}</span>
    </button>
  );
}

export default function EagleHubPanel({ event }: { event: EventView }) {
  return (
    <section className="panel eaglehub" aria-labelledby="eaglehub-title">
      <div className="panel-heading">
        <div>
          <h2 id="eaglehub-title">Ready for Eagle Hub</h2>
          <p>
            RIPPLE doesn&apos;t submit anything. These answers follow Eagle
            Hub&apos;s event form, in order.
          </p>
        </div>
        <a
          className="button secondary small"
          href={EAGLE_HUB}
          target="_blank"
          rel="noreferrer"
        >
          Open Eagle Hub
          <ExternalLink size={13} aria-hidden="true" />
        </a>
      </div>
      <dl className="eaglehub-list">
        {rows(event).map((r) => (
          <div className="eaglehub-row" key={r.field}>
            <dt>{r.section}</dt>
            <dd>
              <span className="eaglehub-field">
                <span>{r.field}</span>
                <b>{r.value}</b>
                {r.note && <small>{r.note}</small>}
              </span>
              {r.copy && <CopyButton value={r.value} label={r.field} />}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
