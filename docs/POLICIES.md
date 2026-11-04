# Policy sources and the evidence ladder

RIPPLE never guesses a policy outcome. Each requirement is backed by one of four evidence levels:

| Level | Meaning | Can it settle a question? |
|---|---|---|
| 1 · Published policy | A public USM document, cited with its version and link | Yes, within its stated scope |
| 2 · Office answer | An office's written reply, recorded by an officer and **verified by someone else** (the advisor) | Yes, only for its venue and date scope, and only until its re-check date (the next July 1) |
| 3 · Organization outcome | What happened to this organization before | No. Shown as context only |
| 4 · Officer recollection | Something someone remembers | No. It prompts a question |

When no level-1 or verified level-2 evidence exists, the verdict is **Ask first**, and RIPPLE drafts the question to the right office.

## Published sources used (retrieved November 2026)

Passages in the app are short excerpts that point to the source; read the source for the full rule. These pages change, so re-check them before relying on them.

| Source | Version | Used for |
|---|---|---|
| [LSI · Booking Spaces for Events](https://usm.campusgroups.com/lsi/booking-spaces-for-events/) | Page undated | Eagle Hub registration; 2-week (smaller) / 4-week (larger) lead time; form approved 7 days before; Eagle Dining expected, outside food needs a first right of refusal; snack policy can't feed attendees; Physical Plant and Housing notified; UPD officer may be required, at a cost; organization registered each spring |
| [LSI · FAQs](https://usm.campusgroups.com/lsi/faqs/) | Page undated | LSI doesn't manage org bank accounts; SGA funds organizations |
| [P-Card Manual](https://www.usm.edu/procurement-contract-services/_documents/pcard_manual_06072024.pdf) | 06/07/2024 | §10.5 students can't hold P-Cards; §12.1 food needs prior written approval; §12.2 printing needs University Communications approval; §12.3 apparel rules; §12.4 gift cards only for IRB-approved research; §12.5 contract signature authority |
| [Food Purchase Form](https://www.usm.edu/procurement-contract-services/_documents/foodpurchaseformupdated9072025.pdf) | Updated 09/2025 | Aramark contract and first right of refusal over $200; two signatures; gratuity over 20% needs justification; no sales tax |
| [Contract Services](https://www.usm.edu/procurement-contract-services/contract-services-0.php) | Retrieved Nov 2026 | Only delegated officials sign; event and rental agreements are contracts; initial review up to 5 business days; fully executed before purchase |
| [Purchasing 101](https://www.usm.edu/procurement-contract-services/_documents/purchasing101handout.pdf) | 03/2026 | Individual performers need Tax Compliance review and a signed PSA |
| Outdoor event setup guidance | **Link to be confirmed** | "Tents, stages, flooring, inflatables or other items requiring stakes require the approval and guidance of Event Services and Physical Plant." Supplied by an RHA officer; the app labels it *link pending* until the source URL is added. |

The older P-Card manual (06/2024) lists a $150 food threshold. The Food Purchase Form (09/2025) is the newer document and lists $200, so RIPPLE uses $200 and notes the older copy.

## What is synthetic

- The officer recollection about inflatables reflects a real RHA experience, recorded as level 4 (unverified).
- The Event Services reply used in the walkthrough is **fictional** and is labeled that way in the app. It is not a USM decision.
- Vendors, quotes, receipts, people and amounts are fictional.

## Official PDF templates

Place reviewed Food or Apparel PDF templates in `backend/templates/official/` with `food` or `apparel` in their filenames. The compiler fills only an explicit allowlist (`EventName`, `EventDate`, `Attendance`, `VendorName`, `FoodAmount`). Signatures, approvals and certifications are never filled. Without a template, the packet includes custom worksheets labeled as not official USM forms.
