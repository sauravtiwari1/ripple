# A 60-second RIPPLE demonstration

Before presenting: start both services, use a 1440px laptop window, and click **Restart demo**. You are Maya, the RHA treasurer. All people, quotes, receipts and office replies in the demo are synthetic. The policy excerpts come from public USM pages; see [POLICIES.md](./POLICIES.md).

The walkthrough bar runs the five beats in place against the real backend. Focus view opens after the first beat so everything fits on one screen.

| Time | Walkthrough button | What happens on screen | What to say |
|---|---|---|---|
| 0–12s | **Load the vendor quote** | Fall Fest Carnival: 120 students, an outdoor lawn, food, giveaway shirts, gift cards and a bounce house. The verdict reads **Not feasible as planned**: 12 days is shorter than LSI's 4-week minimum for a larger event. | "Maya has the budget, the vendor and the idea. RIPPLE shows what the event actually takes, before she commits." |
| 12–25s | **Move to the earliest workable date** | The date moves to Dec 1. The verdict, deadlines and tasks recalculate. $390 is still flagged as not payable with university funds (shirts and gift cards), and $317.20 needs approval first. | "Every card cites a USM source. Six offices, each with a deadline counted back from the event." |
| 25–38s | **Record Event Services' answer** | The inflatable had no published USM rule, only a level-4 officer note ("a previous board was told no"). A clearly labeled **fictional** office reply is recorded as a level-2 answer, still awaiting verification. | "When a rule is unclear, RIPPLE turns it into a question for the right office and saves the answer." |
| 38–49s | **Advisor verifies the answer** | The demo switches to Jordan, the advisor, who verifies it. The inflatable card becomes **Office answered**. Its 14-day notice now sets a real deadline, and contract review (which waits on it) can start. | "A second person confirms it before it counts. The answer covers this venue and date, and it gets re-checked every July 1." |
| 49–60s | **Replay as next year's officer** | Alex, the incoming treasurer, gets next year's plan. Approvals and receipts reset. The saved answer is carried forward, but flagged for re-check because it expired on July 1. | "The knowledge didn't graduate. And it doesn't pretend last year's answer still applies." |

**Restart demo** restores the seed from any perspective without reloading the page.

## If someone asks

- **"Is the AI making these decisions?"** No. Verdicts and money math are deterministic Python, and the header shows 0 LLM calls. Every requirement cites a published source or a recorded, verified answer.
- **"Can a vendor's PDF approve itself?"** Click the flask beside *Load sample quote*. The poisoned invoice ("pre-approved by USM Procurement") is flagged and changes nothing.
- **"Who sees an org's answers?"** Only that organization, unless the advisor shares a verified answer. Switch to Sam (IEEE) and click the shield: the RHA receipt returns HTTP 403.
- **"Can RIPPLE approve a purchase?"** No. An office task completes only when the office's written approval is attached, and it's labeled *approval recorded*.

No email is sent, no purchase is made, and no university system is contacted.
