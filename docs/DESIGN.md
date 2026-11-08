# Design and frontend audit

## Direction

RIPPLE is black, white and gold, styled after usm.edu so it feels at home for Southern Miss student leaders. Gold is `#FFD046`, the value in usm.edu's own stylesheet. (Southern Miss Athletics lists `#FFCC00`; the main university site is the closer match for a campus tool.)

- **Black frames the page.** The header, the event band (title, plan facts and tabs), the demo bar and toasts are black.
- **White is where the work happens.** The assistant, the answer, panels and dialogs are white with hairline borders.
- **Gold marks what you can act on.** Primary buttons, the current tab, selected activities, "Do next", the current demo step, and published policy (evidence level 1).

### Borrowed from usm.edu

These are patterns only. RIPPLE uses its own wave mark and name, never the Southern Miss logo, seal or wordmark, and it does not present itself as an official university page.

| On usm.edu | In RIPPLE |
|---|---|
| A gold logo block beside the black navigation bar | A gold block holds RIPPLE's mark beside the black header |
| The current nav item in gold | The current tab label is gold, with a gold bar on the black/white edge |
| Square corners | Corners of 2–6px everywhere; only avatars, status dots, demo step markers and radio buttons are round |
| Uppercase bold gold buttons ("JOIN US ON EAGLE HUB!") | Primary buttons are uppercase, bold and letter-spaced |
| Slab-serif headings (Adelle) on department pages | Headings use [Bitter](https://fonts.google.com/specimen/Bitter), an open slab serif; body text stays Geist |
| The gold left bar on the "Contact Us" block | Callouts ("Do this", "Still need", handover, read-only notice) are white with a gold left bar |
| The gold stripe on top of notices | Dialogs carry a gold top stripe |
| Solid gold blocks for key links | Selected activities are solid gold with black text |

Adelle and Proxima Nova are licensed Adobe fonts, so RIPPLE ships open alternatives locally (Bitter and Geist) and needs no network font request. USM's teal body links are not used, to keep the palette to black, white and gold.

Bright gold is unreadable as text on white (1.5:1). So on white, gold appears as fills, bars and underlines with black text. Links are black with a gold underline. The few gold words, such as "Re-check last year's answer", use a deep gold ink (`#805D00`, 6:1 on white). Black on gold is 14.4:1.

Each status color has one meaning everywhere:

| Color | Meaning |
|---|---|
| Gold | Your move: "Do next", money that needs approval, published policy |
| Red | Not allowed with university money, or late |
| Blue | Ask first, or an office answer (level 2) |
| Green | Answered, approval recorded, vendor instructions ignored |

A text label accompanies every status, so meaning never depends on color alone.

Tints and borders come from [Radix Colors](https://www.radix-ui.com/colors): light scales for the page, and dark gray and amber for the black sections. Each black section re-declares the same design tokens against the dark scales, so one component looks right in either place.

Radix's step-11 text colors are tuned for its own (APCA) contrast model, and on their own tints some fall below WCAG 2's 4.5:1. RIPPLE therefore uses its own inks:

| Ink | Color | On white | On its tint |
|---|---|---|---|
| Red | `#B4232A` | 6.5:1 | 5.7:1 |
| Blue | `#0B5CAD` | 6.7:1 | 6.0:1 |
| Green | `#1A6B47` | 6.5:1 | 5.8:1 |
| Gold | `#805D00` | 6.0:1 | 5.6:1 |
| Secondary gray | `#666666` | 5.7:1 | |

The focus ring is black on white areas and gold on black areas. Text on black is pure white.

Body type is [Geist](https://vercel.com/font) and headings use Bitter, both bundled locally through Fontsource, so there is no network font request. Money and dates use tabular numerals so columns line up. Dates use a non-breaking space, so "Nov 3" never splits across lines.

## References

- **Vercel's [Web Interface Guidelines](https://github.com/vercel-labs/web-interface-guidelines).** The audit checklist for focus, forms, motion, typography, dark mode and copy.
- **Linear's [UI redesign](https://linear.app/now/how-we-redesigned-the-linear-ui).** Dark-first surfaces, less color, and contrast tuned per surface.
- **Ramp's policy agent.** The closest product analog: it reads a company's written spending policy and applies it inside the existing workflow, not in a separate chat window. RIPPLE answers the same way, with a verdict, money, and three short lists instead of a chat transcript.

## Interaction model

- **One question.** The Assistant tab opens on "What are you planning?" The voice button and "Check my plan" sit inside the input box, as in current AI tools. A new event shows only that box until its plan is described, in words or on the Details tab. The demo starts this way: a new event with only the caterer's quote attached, which the first message describes and names.
- **Like any assistant.** A sent message moves into the answer as a quoted "You" line, and the box clears for the next message. A follow-up changes only what it mentions: "About 150 people" keeps the date, venue and activities. Activities add up ("We'll also have a DJ" keeps the food), and "no bounce house" takes one out. This also removes a trap where the box still said "Nov 15" after the plan moved to Dec 1.
- **The answer.** When the date can't work, the answer is only that: the verdict, any campus-calendar caution, and one gold "Move to" date that fixes both. Deadlines for an impossible date would only list steps that are already late. Once the date works, the answer adds three lists, with money on the rows it belongs to ("Switch the food to Eagle Dining · $317.20") rather than as a separate total: Do next, Can't do as planned, and Ask first. Every row opens its source. "Can't do as planned" holds two kinds of problem, each labeled: *Not allowed on campus* (a raffle, food in a classroom) and *Not with university money* (an outside caterer on SGA money). A banned activity changes the verdict to "Change the plan first". Steps that happen after the event, like SGA's receipts and report, come last in Do next.
- **Drafted questions.** "Draft the question" writes an email to the office that asks its question in the office's terms (for example, "Can we have a rented inflatable on the lawn for this event? If so, what do you need from us and from the vendor, and how far ahead should we ask?"), with the date, time, place and size. It isn't offered once the question has a verified answer.
- **Ready for Eagle Hub.** Once the plan has a workable date, a panel under the answer lines up what Eagle Hub's event form asks for, in its order (What, When, Where, More, Access). The price row appears only when the plan sells tickets or items, because free events leave it at $0. Copy buttons sit beside typed fields, and choices are named in Eagle Hub's own words ("Group members only", "Everyone"). Problems still open are flagged on the row they affect. RIPPLE submits nothing; the panel links to Eagle Hub.
- **Campus calendar heads-up.** When a similar one-off event is on at the same time, a gold-tinted note under the verdict names it, with its host, time and a link to its Eagle Hub page, and offers the nearest date that meets every deadline and has no similar events ("Use Dec 3"). It never changes the verdict, and it says so. A start time in the plan ("at 6 pm", or the Start time field) narrows it to that evening; without one, it compares the whole day. It stays hidden while the date has to move anyway.
- **Plan facts that change the rules.** The plan form asks for a head count (more than 100 people makes a special event) instead of "smaller or larger", where the food comes from, and who pays, including SGA funding. Chips cover what else changes the rules: members only, selling tickets or items, alcohol, and open to the community.
- **Tabs.** Proper ARIA tabs: arrow keys, Home and End move between them. The open tab is kept in the URL (`?tab=details`), so a reload or a shared link lands in the same place.
- **Demo controls.** The seven-step walkthrough is a solid black bar floating at the bottom of the screen, apart from the product UI: describe, fix the date, add the quote, track it, ask once, verify, hand over. The demo event starts blank: no plan, no quote. "Add the caterer's quote" opens Details and attaches the sample quote; dropping the PDF in by hand counts too. Its prices then show up in What it takes, the costs, the graph and the tasks. On Details, What it takes, the graph and the tasks appear once the plan is described. Its button never moves during a pitch. "Describe" puts the carnival on Dec 2 at 6 pm. From the Nov 9 demo that's 23 days, under LSI's 4-week minimum, and on the real campus calendar it's the evening of "Lighting the Way for the Holidays". So the answer shows both problems and one button, "Move to Dec 7": the first date that meets the deadline and has no similar events. "Fix the date" presses that same move. "Track it" confirms the plan and jumps to the task list. "Ask once" and "Verify" open the inflatable's dialog, so the rule, last year's note and the office's reply are on screen; close the dialog before the next step. "Hand over" signs in as next year's treasurer and opens Knowledge on last year's read-only event; "Plan next year's event" is left as a live click. Notices inside a dialog float just above its buttons. The bar's step lives in the page and the results live on the server, so after a reload the bar continues from the saved data, and an answer is never saved twice. The person switcher lives in the header, where an account menu would be.
- **Tracking.** When a plan can go ahead, the answer offers "Start tracking". It confirms the plan, and the button becomes "Tracking · 2 of 13 done". Tasks use the answer's own words ("Submit the Eagle Hub event form", not a rule name) and plain states: To do, Waiting, Done. Waiting means another task comes first, usually confirming the plan, and the task list says so. When an office answers a question, the question is done and "Follow Physical Plant's answer" becomes the next task, with its date. Changing the plan in the assistant un-confirms it, because old progress shouldn't carry over to a different plan.
- **Naming.** A new event takes its name from the description ("Mugs and Movies inside the RHA center…" becomes "Mugs and Movies") while it is still called "New event". The pencil beside the title renames it at any time.
- **Costs.** A price box appears only for what's planned: food, and giveaway shirts. Gift cards are a checkbox in the plan with no price box, because university money can't buy them; a box appears only if a quote already lists them. Each item says when university money can't pay for it. Gratuity and sales tax accept 0. While something is missing, the total shows what's priced so far and the line under it says exactly what to add.
- **Delete event.** "Delete event" appears only on an event with no records: no uploaded documents, recorded answers, recorded approvals or next-year plan. That covers an event created by mistake. Deleting asks for confirmation and leaves an audit line. Events with records stay, because future officers depend on them.
- **The black band.** The header shares the page grid: RIPPLE's mark lines up with the event title, and the gold block runs to the left edge as on usm.edu. The event's actions sit together on the right, and a faint gold ripple watermark gives the black some depth.
- **Feedback.** A two-pixel gold progress line shows while a request runs. The answer dims while it is recomputed. Toasts appear above the demo bar.

## Audit changes

| Issue found | Change |
|---|---|
| 4,226 lines of accumulated CSS, much of it for removed features | Rewritten as a token-based stylesheet: Radix scales, five radii, two motion speeds |
| Details tab clipped the plan form and the requirement list inside fixed-height panes | Plan beside "What it takes", graph below, tasks full width; nothing scrolls inside a pane |
| Re-checking the plan with stale text could move the date back | The message moves into the answer; follow-ups merge |
| Graph nodes were `div`s with click handlers | Each node is a real `<button>` |
| Disabled gold buttons looked muddy | Disabled primary buttons turn neutral gray |
| Raw ISO dates ("Due 2026-11-03", "re-check by 2027-07-01") | All dates use `Intl.DateTimeFormat` |
| Decorative icons were exposed to screen readers | Every decorative icon is `aria-hidden` |
| The answer title was not a heading, so column headings skipped a level | The verdict is an `h2`; column titles are `h3` |
| The logo link (22px) and the "Where these came from" toggle (20px) were under 24px | Both are at least 28px tall |
| Several controls had no hover state | Hover feedback on every control except the already-selected graph view |
| Moving to white: bright gold text measured 1.5:1 | Gold became fills, bars and underlines; the few gold words use a 6:1 ink |
| Moving to white: Radix step-11 inks fell below 4.5:1 on their own tints | Custom red, blue, green and gold inks, each at least 5.5:1 on its tint |
| The see-through header looked gray over the white page | The header is solid black and joins the event band without a seam |
| The see-through demo bar dropped its gray labels to 4.19:1 over white | The demo bar is solid black (5.9:1) |
| Dialog text faded in, so contrast checks caught it part-transparent | Dialogs enter with movement only; the backdrop still fades |
| The wider gold brand block pushed the person switcher 6px past a 390px screen | The switcher keeps its size and the organization name truncates instead |

## Verification scope

Playwright and axe check WCAG 2 A/AA and 2.1 AA on these screens:

- the assistant, details, knowledge and history views
- every dialog
- 390px, 768px and 1024px widths

The suite also covers keyboard focus trapping and restoration, graph dragging, the seven-step demo offline (including a reload partway through), and backend-outage recovery.

A separate UI audit script, `frontend/scripts/ui-audit.mjs`, checks every visible control on every tab for the items below. Run it only against a disposable stack, because it resets the demo data:

- a hit target of at least 24px, at 1440px and 390px
- a hover change
- a visible keyboard focus ring that isn't hidden under the header or demo bar

It also checks for sideways overflow, that Geist and tabular numerals load, and that reduced-motion is honored.

Automated checks are not a complete accessibility certification or a replacement for testing with assistive-technology users.

The graph keeps the React Flow attribution. No private event data is written to localStorage or a service worker; the selected event ID is the only persisted browser preference.
