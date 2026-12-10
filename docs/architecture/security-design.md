# Security and Privacy Design

**Status:** DRAFT, awaiting review. Depends on decisions **D1** (users), **D3** (auth), **D7** (AI provider terms), **D8** (guardrails), **D11** (retention) and **D12** (Gmail).

**Principle:** security is enforced by the backend architecture (CLAUDE.md §11), not by prompts. Every control below is in code, configuration or infrastructure. Prompt wording is only a final layer of defence in depth.

---

## 1. Assets and threats

| Asset | Sensitivity | Main threats |
|---|---|---|
| Resumes, Fact Base, answer bank | High (PII; may include work authorisation, salary, demographics) | Cross-candidate access, leakage through logs or LLM providers, theft from storage |
| OAuth tokens (Gmail) | Critical | Theft leads to mailbox access |
| Application submissions | High (outward-facing and irreversible) | Unauthorised or duplicate submission, misrepresentation |
| Job and email content | Untrusted input | Prompt injection, malicious links, SSRF via URLs |
| AI provider credentials, signing keys | Critical | Secret leakage |

---

## 2. Authentication (D3)

**Interface.** The API depends on `AuthVerifier.verify(token) -> Principal{subject, email, auth_time, scopes}`. Routes never touch the token itself.

**Decided implementation (CLAUDE.md §19.3, revised 2026-12-10): simplified, allowlisted authentication.** Scaled down for a 1–4 person private tool; the fuller flow below (account self-service, refresh rotation, revocation) is deliberately deferred, not dropped — add it only if real usage shows a need.
- **Sign-in:** either (a) Google OAuth 2.0 / OIDC restricted to an allowlist of approved candidate email addresses, or (b) email/password with Argon2id hashing via `pwdlib`. Both can be supported behind the same `AuthVerifier` interface.
- **Session token:** a single application JWT, signed and verified with `PyJWT` using team-held keys, issued after either sign-in path succeeds. Algorithm allow-list; check `iss`, `aud`, `exp` and `nbf`; a `kid` header so keys can be rotated. Google is only an identity-verification method for (a), never the session authority.
- **Not in the initial implementation:** refresh-token rotation, session revocation, self-serve email verification, and self-serve password recovery. Password-recovery for the pilot's 1–4 known users can be handled manually (re-issue a password) until a self-serve flow is worth building.
- **Kept:** basic rate limiting on the login endpoint, because it's cheap and the allowlist is small enough that credential stuffing is a real nuisance risk.
- **Roles and permissions:** seeded through migrations.
- **Identity store:** MongoDB (`users`, `sessions`), with no tenants (CLAUDE.md §19.3).

**Candidate provisioning.** On the first authenticated request, upsert `candidates` by `auth_subject` (unique index). This is race-safe through a single atomic upsert.

**Step-up re-authentication** is required for:
- account deletion
- connecting Gmail
- enabling Track A auto-submission

The check is `auth_time` within N minutes.

---

## 3. Authorization and candidate-level isolation

**Roles.** There are only two: `candidate` (default) and `admin` (operations). Recruitment Service's RBAC permission catalogue is tenant-oriented and is not needed.

**Route gating.** Every route depends on exactly one of `CurrentCandidate`, `AdminPrincipal` or an explicit `Public` marker. A structural test walks the router and fails the build when a route has none. This adapts `tests/unit/api/test_route_permission_coverage.py` from the reference project.

**Object-level isolation.** This is the core control.
- All candidate data lives under `/v1/me/...`. The `candidate_id` always comes from the authenticated principal and **never** from the path or body.
- `OwnedRepository` methods take `candidate_id` as a required positional argument and always include it in the filter. Callers cannot build an unscoped query.
- A unit test inspects `OwnedRepository` subclasses and fails if a public method lacks the `candidate_id` parameter.
- Looking up another candidate's resource returns **404**, never 403, so the response does not confirm the ID exists. This follows the reference project's documented rule.

**Global resources.** `jobs` are readable by any authenticated candidate. Writes come only from discovery workflows or admin.

**Workers.**
- The orchestration step builds each worker's input from owner-scoped repositories for the run's `candidate_id`. Workers cannot load data themselves.
- `worker_runs` and `workflow_runs` carry `candidate_id`.
- Job-level workers (`jd_analyzer`) receive no candidate data.

**Admin access.** Admin endpoints that read candidate data are separate routers, write an `admin.data_accessed` audit event, and are disabled unless configured.

---

## 4. Input and file validation

| Input | Controls |
|---|---|
| All request bodies | Pydantic schemas with `extra="forbid"`, string length caps, enum validation, `Query(le=...)` caps on limits |
| Resume uploads (**DOCX only**) | The checks in [resume-processing.md §2](resume-processing.md#2-upload-and-file-validation-docx-only): magic bytes (all other formats rejected), ZIP bomb limits, OOXML content type, no macros/OLE/ActiveX, no external relationships, XXE-safe parsing, text present, optional ClamAV scan, server-generated storage keys, sanitised display filename |
| Free-text search | Escaped, anchored regex (`re.escape` + length cap), following `src/repositories/search.py::prefix_search_filter` |
| IDs | Validated ObjectId format at the edge. Invalid IDs return 404 instead of raising. |
| URLs (job URLs, application URLs, links in facts) | Stored as data. Server-side fetching is only done by adapters, through a **safe HTTP client**: allow-listed schemes (https), DNS resolution checked against private, loopback and link-local ranges after every redirect, a redirect cap, size and time limits. The reference project's `web_scraper.py` has none of these controls and must not be reused. |
| Webhooks (Gmail push, ATS callbacks) | Signature verification with freshness checks (`verify_webhook` + `is_fresh` pattern from `src/core/security/hmac_signer.py`), or provider-specific JWT verification |

---

## 5. PII handling

**Data minimisation toward LLMs.** This is the main control.
- Contact fields (name, email, phone, address, links) are **never** included in worker inputs. Workers receive fact projections without identity fields, because none of them need identity:
  - Matching and tailoring use roles, skills and bullets.
  - The renderer fills contact fields deterministically.
- **Resume text sent to AI (`resume_analyzer`) is always masked** (CLAUDE.md §4.5), for both the template layout and other layouts:
  - **Masked identifiers.** The candidate's name (from the account profile and from deterministic detection, including first and last name tokens), every email address, every phone number and every URL are replaced with placeholders before any external AI call.
  - **Fails closed.** A verification scan blocks the call if any identifier remains. If no name can be identified at all, the workflow pauses for the candidate to confirm their name.
  - **Placeholder map.** It is stored encrypted with the parse record and is never logged or sent.
  - **Identifier facts** come only from deterministic extraction or candidate input, never from AI output. Placeholders in AI output are resolved by the backend.
  - **Not masked.** Free-text addresses and employer, school or project names are not masked, because they are needed for extraction. The provider's data-processing terms (D7) must cover processing of both template and non-template resumes.
- The JD and email workers receive third-party content only.
- `answer_preparer` sees the answer bank. Sensitive categories (legal status, demographics, salary) are answered **from the bank by code** and are not sent to the LLM.
- A deterministic scrubber (email and phone regex) runs on every worker input as a backstop. It replaces matches with neutral tokens and records a counter metric. This is much lighter than Presidio and covers what remains after minimisation. Presidio stays an option under D8.

**Logs.**
- A structlog processor redacts values for a deny-list of keys: `email`, `phone`, `name`, `text`, `content`, `answer`, `token`, `authorization`, `description`, `body`.
- Prompts and completions are never logged.
- Request logging records the path and the names of sanitised query parameters, following `ObservabilityMiddleware`.
- `str(exc)` from parsing libraries is logged only at debug level, because it can contain document text.

**Error responses.** Only stable codes and fixed messages are returned. 500 responses never include exception text. This follows the reference project's generic `SVC_6003` handler.

**Exports.** `GET /v1/me/export` returns a ZIP of the candidate's data (data portability). It is rate-limited and audited.

---

## 6. Prompt-injection protection

Untrusted inputs are resumes, JDs, emails, ATS form questions and source payloads.

| Layer | Control |
|---|---|
| 1. Capability | Workers have **no tools** and no side effects. A successful injection can only change the worker's *structured output*. |
| 2. Output constraints | Structured output schemas. Enums for every decision field. Business validation in `validate_output`, e.g. cited IDs must exist and quotes must be substrings of the input. |
| 3. State control | Outputs are proposals. The state machine validates transitions. High-impact transitions (offer, rejection, fact confirmation, submission) need a candidate action. |
| 4. Fact grounding | The tailoring and answer workers cannot introduce new facts. The deterministic fact validator and the entailment check reject unsupported claims. |
| 5. Input framing | `wrap_untrusted(label, text)` puts content inside `<untrusted_{label}>` tags with a random per-call nonce, and escapes any closing tags inside the content. Every system prompt contains the fixed untrusted-content clause. |
| 6. Heuristics | A cheap scan flags zero-width or hidden characters (Recruitment Service checks for 3 or more), "ignore previous instructions"-style patterns and abnormal length. Flagged inputs are processed but the run is marked `input_flagged`. Flagged emails are never auto-applied. |
| 7. Optional ML classifier (D8) | A DeBERTa-style classifier on chunked input. Do not truncate to 512 tokens as `injection_detector.py` does. |

---

## 7. AI provider data handling (D7)

- Only providers with contractual **no-training** terms and minimal or zero retention are used. Record the terms in `technical-decisions.md` when approved.
- Provider and region are part of worker config, so sensitive workers can be pinned to compliant providers.
- Candidate consent for AI processing is recorded in `candidates.consents` before the first AI workflow. Workflows check it and stop with a clear error if consent is missing.
- Payloads are sent only over TLS. Prompts carry no secrets.

---

## 8. Encryption

| Layer | Control |
|---|---|
| In transit | TLS everywhere: the client to API, and every internal connection (MongoDB, the Celery broker once one exists, providers) in production. HSTS on the API. |
| At rest: database and files | MongoDB storage encryption (managed service default, or encrypted volumes) covers both application data and GridFS-stored files (CLAUDE.md §19.4), since files now live in the same database rather than a separate object-storage provider. Encrypted backups. Downloads go only through an ownership-checked API endpoint; GridFS has no public URL to sign. |
| Field-level | OAuth tokens and, optionally, answers marked `is_sensitive` are encrypted with **MultiFernet** (`core/security/crypto.py`). Key rotation is supported from day one. The reference project's `CredentialCipher` (`src/core/tenancy/crypto.py`) uses a single key and cannot rotate. |
| Secrets | Environment or secret manager only, loaded through settings. `.env` is git-ignored and `.env.example` documents the keys. A startup check fails if a required secret is missing. |

---

## 9. Retention, deletion and audit

**Retention.** Defaults are proposed in D11 and enforced with TTL indexes and Beat jobs (see [database-design.md §7](database-design.md#7-versioning-retention-and-deletion)).

**Deletion.** The account purge is ordered, safe to re-run and returns a report, following the `purge_tenant` pattern.
- It covers object storage, every owned collection, worker payloads, cache keys and revoking integrations.
- The candidate can trigger it, with step-up authentication.
- A 30-day grace period applies unless the candidate asks for immediate purge.

**Audit.** `audit_logs` is append-only from the application. It contains no PII values. Recorded events include:
- authentication events relevant to sensitive actions
- fact confirmations and edits
- snapshot approvals
- resume version approvals
- application approvals and submissions
- status changes from email
- Gmail connect and disconnect
- exports and deletions
- admin data access

---

## 10. Abuse and resource protection

**Rate limiting.** A fixed-window or token-bucket limiter, keyed by principal and by IP — backed by a MongoDB counter by default, or Redis if/when one is already in place for the Celery broker (D6) — applies to:
- authentication endpoints
- uploads (e.g. 10 per hour)
- workflow starts
- exports

It must actually be registered and covered by a test. The reference project's limiter exists but is not wired into `main.py`.

**Cost limits.** Daily token budgets per candidate, plus a global daily budget with alerting.

**Upload limits.** Size limits on uploads, and caps on decompressed size and entry count.

**CORS.** Explicit origin allow-list. Never use `*` together with credentials, which is the reference project's default.

**Automation safeguards (Track A/B).**
- Allow-listed adapters only.
- No CAPTCHA solving and no bypassing of authentication.
- Per-ATS submission rate limits.
- Approval hash verification immediately before submitting.
- The unique application index blocks duplicates.

---

## 11. Security testing in the roadmap

Each security control has a test in the task that introduces it:
- route-gating coverage
- owner-scoping coverage
- cross-candidate access (404)
- upload rejection cases (ZIP bomb, macro, external relationship, XXE, encrypted file, wrong magic bytes)
- log redaction
- untrusted-wrapper escaping
- state-transition denial
- approval-hash invalidation
- SSRF blocklist (private, loopback and IPv6-mapped ranges, redirect to private)
- MultiFernet rotation round trip

In addition, the `security` skill review is run before each phase closes.
