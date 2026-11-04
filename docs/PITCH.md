# A 150-second hackathon pitch

## Before the stage

Install dependencies and run the production build while internet is available. No package installation or build should happen during the presentation.

```sh
cd ripple/frontend
npm ci
npm run build
```

With ports 3000 and 8000 free, run from the project directory:

```sh
./scripts/pitch.sh
```

Open http://127.0.0.1:3000 in a 1440px laptop window. Click **Restart demo**. This explicitly signs in as Maya and restores the fictional golden event. It also works after the presentation ends as the incoming officer. The script sets local-only extraction mode; hosted LLM requests are disabled. No external fonts, CDNs, model keys, or university services are required.

## 0–25 seconds: the problem

"Last year, as a student leader, I learned that having a budget doesn't mean you can actually spend it. We had ideas, funding and excited people. Then came the rules: which vendors were allowed, who could sign, whether an activity was allowed at all, which forms, and how early. Sometimes even our advisors didn't have every answer. And when leaders graduate, that knowledge disappears."

## 25–40 seconds: the product

"Students describe what they're planning. RIPPLE identifies the policies, people, approvals and deadlines involved, then helps them coordinate the work. When a rule is unclear, RIPPLE helps them get an authoritative answer and preserves it for the next leader. We don't replace Eagle Hub or approve anything. We make the process around those systems understandable, actionable and reusable."

## 40–100 seconds: the 60-second live demo

The five walkthrough buttons call the real authenticated backend. See [DEMO.md](./DEMO.md) for what appears on screen.

| Time | Button | Line |
|---|---|---|
| 0–12s | **Load the vendor quote** | "Budget, vendor, idea, and RIPPLE says: not feasible as planned. LSI needs four weeks for a larger event." |
| 12–25s | **Move to the earliest workable date** | "Six offices, each card with its USM source. $390 of this plan can't be paid with university funds." |
| 25–38s | **Record Event Services' answer** | "There's no published rule for our bounce house, just a note that a past board was told no. So we ask once." |
| 38–49s | **Advisor verifies the answer** | "A second person verifies it. Now it's a scoped answer with a real deadline, re-checked every July 1." |
| 49–60s | **Replay as next year's officer** | "Alex inherits the knowledge, not the approvals. And RIPPLE flags that last year's answer needs a re-check." |

## 100–130 seconds: why it is credible

“Policy verdicts and money calculations run in deterministic code. The LLM, if configured, only extracts structured facts; it has no authority tools. The backend checks active organization membership and role permissions. Documents are private, and vendor claims stay untrusted. Our policy fixtures are visibly unverified; the app never claims university approval.”

## 130–150 seconds: the close

“We’re making the next step clear today and the next handover safer next year. The prototype is local and persistent. Institutional deployment would require verified policy sources, approved SSO, and a privacy/security review. RIPPLE: every event leaves a blueprint.”

## Offline fallback and recovery

**No internet:** continue the live demo. The local-only pitch launcher and seeded PDF parser need no external network after installation. The browser tests explicitly block external network requests while exercising all five beats.

**Backend temporarily unavailable:** the workspace preserves its last in-memory results with a read-only connection banner. It pauses mutations and does not report fake successes. Restart the local services with the pitch launcher, then click Reconnect. Reconnection verifies the current server identity and reloads authorized data. A full browser reload requires the local backend; private results are not written into an offline browser cache.

**Presentation machine fails:** use the printed fictional quote and the five-beat explanation above as a clearly labeled fallback. Do not describe static values or screenshots as live telemetry. The downloadable sample PDFs remain on disk in `sample_data/`.
