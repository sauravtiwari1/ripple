# RIPPLE adversarial security review

Scope: local application routes, session handling, memberships, PDF intake, fact editing, event projections, task transitions, packet exports, and frontend identity caches. Only fictional data and synthetic identities were used. This is a focused engineering review, not an independent security certification.

## Reproduced defects and fixes

The first run of `app/tests/test_security_audit.py` reproduced **13 failing regression cases**. These are test cases, including parameterized variants, not 13 independent CVEs.

| Finding | Reproduction | Fix |
|---|---|---|
| Non-page PDF channels bypassed screening | A PDF could carry a labeled credential in metadata, an annotation, an AcroForm widget, or an embedded attachment while page text looked harmless | Inspect decoded metadata, XML metadata, annotations, widget names/values, and link URIs before persistence; reject embedded files and active JavaScript/launch/form-submission actions |
| Sensitive edits entered provenance | Set vendor name to a labeled password, then simulate | Validate free-text vendor/line-item/event-name fields; reject recognized secrets before fact persistence or provenance creation |
| Filename side channel | Upload a harmless PDF with a credential-bearing filename | Screen the original filename before storing normalized display metadata |
| Validation responses echoed submitted secrets | Submit a secret as a malformed monetary value | Return field locations, generic messages, and error types; omit raw input and exception context |
| Restricted metadata leaked through event projections | Incoming officer could read a restricted filename and suspicious source snippets through the otherwise permitted historical event | Replace restricted names with a generic label and omit restricted snippets; metadata/download endpoints still return 403 |
| Fact-confirmation withdrawal retained internal review | Advisor completed internal review, then treasurer withdrew fact confirmation without changing amounts | Invalidate the review cycle when confirmation is withdrawn, even if values are unchanged; advisor task becomes BLOCKED |
| Development session crossed an environment boundary | A development-issued cookie remained usable after switching to production mode | Reject development sessions outside development. Production fails closed until a real identity integration exists |
| Old browser session survived perspective changes | Replay the previous cookie after switching from RHA treasurer to IEEE officer | Revoke the previous browser session before issuing the explicitly requested new demo session; clear scoped frontend query data |
| Request size was checked after multipart parsing | An oversized request reached request parsing rather than the application limit | Enforce a bounded request stream before parsing: 8 MB plus multipart overhead for documents, 64 KB for other mutations |

Valid standard PDF creation/modification timestamps are distinguished from card-like digit sequences; the real sample quotes continue to pass the scanner. No real card or bank data was used.

## Attacks that remained blocked

- Forged role/organization headers: permissions derive from the session and active database membership.
- Cross-organization RHA event, receipt, metadata, task, playbook, and packet access as an IEEE officer: 403.
- Restricted prior-year receipt access as the incoming RHA treasurer: 403. The historical playbook remains readable.
- Recording an office approval without the office's written approval attached: 409. Evidence from another event or organization: 403. Question tasks can't be ticked off; they close only through a verified office answer. Internal advisor acknowledgment is explicitly separate.
- Knowledge entries: only the organization's advisor can verify or share, never their own entry; recollections can't be verified; secrets in answers are rejected; another organization's evidence files are never exposed.
- A poisoned invoice with vendor approval claims and embedded override instructions: financial facts and deterministic findings remain unchanged; no role, policy definition, tool permission, or official approval is granted.
- Extra authority fields in edited quote facts: rejected by Pydantic.
- Completing preparation with evidence from another event: 403.
- Revoked membership: access denied on the next authenticated request.

Tests cover both continued legitimate operation and denial paths. Authentication was not disabled, bypassed, or replaced for testing.

## Frontend handling

Identity transitions first obtain a real new server session, load only that identity's organization/event data, then atomically replace the workspace. A privacy curtain masks the prior workspace during the transition. The old scoped query cache is removed; the app does not persist private event snapshots in localStorage or a service worker. LocalStorage contains only a selected event ID.

Native modal dialogs provide browser-enforced background inertness, focus containment, Escape dismissal, and focus restoration. A disconnected backend pauses writes and labels the last in-memory result read-only. Reconnection verifies the current identity and reloads authorized data. It never fabricates a successful extraction, authorization, or recalculation.

## Remaining production requirements

The development identity chooser is intentionally not production authentication. Production currently rejects these sessions and needs institution-approved SSO and identity provisioning. This change does not claim production deployment readiness.

Pattern matching cannot identify every secret, scanned image, or obfuscated payload. The PDF parser still needs process/resource isolation, malware scanning, and broader DLP for genuine records. Add rate limiting, reviewed migrations, institutional storage/encryption controls, stronger concurrency controls, and operational monitoring before real deployment. Existing authorized downloads cannot be retroactively revoked. No genuine financial or student documents should be used in this demo.
