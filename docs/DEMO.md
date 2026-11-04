# A 60-second RIPPLE demonstration

Before presenting: start both services, use a 1440px laptop window, and click **Restart**. You are Maya, the RHA treasurer. All people, quotes, receipts and office replies in the demo are synthetic. The policy excerpts come from public USM pages; see [POLICIES.md](./POLICIES.md).

The demo bar runs five steps against the real backend. The app opens on the **Assistant** tab: one question, a mic, and the answer.

| Time | Demo button | What happens on screen | What to say |
|---|---|---|---|
| 0–12s | **Describe the event** | The carnival description fills the box ("…on the lawn Nov 15, about 120 students… food from Pine & Plate, free t-shirts, gift card prizes and a bounce house… SGA funds") and is checked. Answer: **Not possible on this date**: 12 days is shorter than LSI's 4-week minimum. | "Maya says what she's planning, in her own words or out loud. RIPPLE answers in seconds." |
| 12–25s | **Move to the first workable date** | The date moves to Dec 1. The package updates: *Do next* with dates, *Not with university money* ($390: shirts and gift cards), *Ask first* (the inflatable, police). | "Every line opens its USM source. Six offices, each with a deadline counted back from the event." |
| 25–38s | **Record the office's answer** | A clearly labeled **fictional** Event Services reply is saved for the inflatable, waiting for the advisor. | "When a rule isn't written down, RIPPLE turns it into one question for the right office and keeps the answer." |
| 38–49s | **Advisor verifies** | Jordan, the advisor, verifies it. The inflatable moves to *Do next*: "Follow Event Services' answer · By Nov 17." | "A second person confirms it. It covers this venue and date, and it's re-checked every July 1." |
| 49–60s | **Hand over to next year** | Alex, next year's treasurer, gets the plan: approvals reset, receipts locked, and the inflatable flagged "Re-check last year's answer." | "The knowledge didn't graduate, and it doesn't pretend last year's answer still applies." |

**Restart** returns the demo to the start from any person.

## If someone asks

- **"Is the AI making these decisions?"** No. The optional AI (OpenRouter) only reads the description and rewords the answer; it can't add a rule, date, or amount (anything new is rejected). Verdicts and money come from the rules engine, and every line cites a USM source or a verified answer. Without a key, a built-in parser does the reading.
- **"Does voice work?"** Click **Speak** (Chrome or Edge) and describe the event out loud.
- **"Can a vendor's PDF approve itself?"** On the Details tab, drop `sample_data/poisoned_quote.pdf` into the quote box. Its "pre-approved by USM Procurement" text is flagged and changes nothing.
- **"Who sees an org's answers?"** Only that organization, unless the advisor shares a verified answer. As Alex, open Knowledge and click last year's receipt: it's locked (HTTP 403). Sam (IEEE) can't see RHA's event at all.
- **"Can RIPPLE approve a purchase?"** No. An office task completes only when the office's written approval is attached, and it's labeled *approval recorded*.

No email is sent, no purchase is made, and no university system is contacted.
