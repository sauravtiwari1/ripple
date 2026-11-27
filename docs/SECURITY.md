# Security and privacy model

This is a development prototype with synthetic identities and records. It requires institutional privacy/security review before genuine financial or student records are used.

| Zone | Data | Backend access |
|---|---|---|
| 1 | Public policy fixture metadata | Every authenticated identity |
| 2 | Organization events, quotes, templates, tasks | Active membership in the owning organization |
| 3 | Restricted evidence and historical receipt | Current treasurer/advisor of that organization; incoming treasurer for their new 2027 planning instance only |

An incoming RHA treasurer may read the RHA historical playbook and edit their new replay. They receive 403 for the prior-year restricted receipt. IEEE receives 403 for RHA events and documents. Downloads, metadata reads, evidence assignment, packet contents, fact edits, and task transitions use backend checks. User-controlled role/organization headers have no authority.

The development identity endpoint only accepts the explicitly seeded demo identifiers. Sessions use 256-bit opaque random tokens, SHA-256 token hashes in SQLite, HttpOnly cookies, SameSite=Strict, and an eight-hour expiry. Membership is reread on every request, so revocation takes effect without waiting for cookie expiry. Cookies use Secure outside development. Request origins are checked on mutations, and cross-origin browser access is restricted to configured frontend origins. This is not production authentication or a substitute for university SSO.

File storage is outside frontend public assets. Uploads have an 8 MB cap, PDF magic-byte validation, an actual PDF parse, a 40-page limit, generated storage filenames, normalized display names, and authenticated serving. Quotes are zone 2; evidence defaults to zone 3. Recognized card-like numbers, SSNs, and labeled credentials cause rejection **before the raw upload is persisted**. The same screening routine redacts text before optional hosted extraction. Pattern-based detection cannot recognize every sensitive field; no genuine records should be used. Production needs malware scanning, resource isolation, more complete DLP, appropriate encryption/storage controls, and rate limiting.

PDF text is untrusted data. Embedded instructions are surfaced, not executed. Vendor claims never become an approval, policy definition, role, task completion, or tool permission. The model adapter has no tools. An office task can only be marked "approval recorded" with that office's written approval attached; RIPPLE records approvals and never grants them. Recorded knowledge is private to the organization by default.

Audit entries contain action metadata, resource IDs, actors, and timestamps; application logs do not include API keys or raw PDF text. User-entered provenance is stored in the private organization record. Uploading secrets is prohibited. Avoid secrets in manually edited facts too.

`RETENTION_DAYS` defaults to 365. Review expired private uploads with:

```sh
cd backend
.venv/bin/python -m app.services.security.retention
```

After review, explicitly apply deletion with:

```sh
.venv/bin/python -m app.services.security.retention --apply
```

The maintenance command deletes expired files only inside the configured private upload directory, removes document/evidence references, and records an audit event. It never deletes fixture PDFs. Schedule it through an institution-approved operations process if deployed. It is not a background job in this demo.

Reset Demo is development-only and requires the synthetic RHA treasurer. It restores the synthetic database and invalidates existing sessions. It is intentionally unsuitable for a multi-user production system. Existing unreferenced private uploads are not automatically purged by reset.

No production identity integration, FERPA certification, end-to-end encryption, independent security audit, or institutional compliance guarantee is asserted.

## Follow-up hardening

See [the adversarial review](./SECURITY-REVIEW.md) for reproduced failures and regression coverage. PDF intake now checks decoded non-page metadata, annotations, form widgets and URI values, rejects embedded attachments and active actions, screens filenames and editable free text, and bounds the incoming request before multipart parsing. Validation errors omit raw submitted input. Historical event projections no longer expose restricted filenames or suspicious snippets.

Perspective changes revoke the prior browser session and clear previous scoped frontend query data. Development-issued sessions are rejected outside development; production authentication is explicitly unavailable until a proper identity integration is configured. Withdrawing fact confirmation now invalidates internal review even when financial values do not change.
