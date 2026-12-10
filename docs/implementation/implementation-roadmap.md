# Implementation Roadmap

Status: DRAFT, awaiting review.

**Revised 2026-11-24** to reflect the approved resume decisions in CLAUDE.md §4 and §18:
- Uploads are **DOCX only**, in any layout (A8).
- Every upload gets deterministic extraction **and** masked AI analysis, followed by reconciliation (A10, CLAUDE.md §4.5).
- The final resume is always generated from `assets/templates/jobpilot-resume-template.docx` (**v2**, A9).
- The verification policy in §18.3 applies.
- Validation is structural only in the initial implementation; visual validation and PDF export are future enhancements.

Consequences for this roadmap:
- Every upload needs an AI worker (`resume_analyzer`), so the **minimal** AI worker framework (A-01 to A-05) moves into Phase 1 as Phase 1B.
- New tasks: R-19 (eligibility), R-20 (identifier masking), R-21 (reconciliation) and H-06 (future visual validation).
- R-17 (PDF extraction) was **removed**, because uploads are DOCX only.
- R-01 no longer creates a template.
- Platform decisions D1–D11 were approved on 2026-11-24 (CLAUDE.md §19). D12 (Gmail) is still open.

**Revised 2026-12-10** after reviewing the CareerPilot AI plan (CLAUDE.md §19 items 3–5, 13–14):
- **Auth (F-06, D3):** scaled down to allowlisted sign-in (Google OAuth or email/password), a single session JWT, and basic login rate limiting. Email verification, password recovery, refresh-token rotation and session revocation are dropped from the initial scope.
- **Storage (F-07, D5):** MongoDB GridFS/BSON behind `StorageBackend`, not a cloud object-storage provider. No GCS backend is built.
- **Celery broker (F-08, F-10, A-07, D6):** Celery itself is unchanged, but the broker (Redis or a lighter option) is no longer assumed up front — it is chosen and stood up only when F-08 is actually implemented. Rate limiting (F-10) and the cost/token budget (A-07) default to MongoDB-based counters until a broker exists.
- **Frontend:** decided as Streamlit (a separate repository); still outside this roadmap's scope, which stays backend-and-workers-only.
- **D13 (hosting/data region)** is a new open decision; it blocks deployment, not any task below.

**How to use this document.** Each task is sized to be handed to Claude Code as a single unit of work. A task is done only when:
- its acceptance criteria pass;
- its tests exist and have been run;
- lint, format and type checks pass (`ruff`, `mypy`);
- the diff has been reviewed.

**Table layout.** Tables are grouped by phase, so the **Phase** field is the section heading. Complexity: **L** = under 1 day, **M** = 1–3 days, **H** = more than 3 days or high uncertainty.

**Gates.** A phase cannot start until the decisions it depends on are approved (see [technical-decisions.md](technical-decisions.md) §3).

---

## 0. Phase overview and dependency graph

```
Decisions approved (CLAUDE.md §19)
        │
        ▼
Phase 0  Foundation
        │
        ▼
Phase 1A Resume Foundation — deterministic (template asset, upload, extraction, template-layout parser,
        │                   Fact Base, review, approval, renderer, structural validation)
        │  Decisions B (D6,D7,D8) needed before 1B
        ▼
Phase 1B Minimal AI worker framework (A-01..A-05) + resume_analyzer (R-18) + reconciliation (R-21)
        │      ──► MILESTONE 1: DOCX upload (any layout) → deterministic + masked AI analysis → Fact Base → review → approve → DOCX from approved template
        ▼
Phase 2  AI framework completion (model selection, budgets/rate limits) + engine hardening
        │
        ▼
Phase 3  ATS Analysis + JD analysis (manual jobs) ──► MILESTONE 2: ATS report for a pasted JD
        │
        ├────────────► Phase 4 Job Discovery (needs D9) ─┐
        ▼                                                ▼
Phase 5  Matching (works on manual + discovered jobs) ──► MILESTONE 3: ranked, explained matches
        ▼
Phase 6  Tailoring ──► MILESTONE 4: fact-validated tailored DOCX per job
        ▼
Phase 7  Applications (Track C → B → A, needs D10) ──► MILESTONE 5: approved application packets
        ▼
Phase 8  Tracking (manual first; Gmail needs D12)
Cross-cutting H-tasks (export, purge, retention, observability) run in parallel from Phase 2.
H-06 (visual validation + PDF export) is a future enhancement; scheduled only after approval of rendering infrastructure.
```

Why this order:
- **Phase 1A** builds the whole deterministic loop, from upload through to a generated and validated DOCX. Every later workflow reads from this loop, and it can be tested without model cost.
  - Phase 1A on its own is **not releasable to candidates**, because CLAUDE.md §4.5 requires AI analysis of every upload. It is a tested internal milestone.
  - Candidates can also enter facts directly.
- **Phase 1B** adds only the AI framework pieces that the first AI consumer, `resume_analyzer`, needs. Nothing is built speculatively.
- **Phase 2** completes the framework (model selection, budgets, shared rate limits) before the workers in Phase 3 and later multiply LLM usage.

---

## Phase 0 — Foundation

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| F-00 | Process | Adapt `.claude/skills/*` to the approved structure and paths | Keep the guidance skills accurate for this repo | Structure approved | Updated skill files | No references to apprentices, LiveKit or foreign paths; examples use project-hum modules | Manual review | L |
| F-01 | Scaffold | Create the `pyproject.toml` (uv, Python 3.13), ruff, mypy (strict on `src`), pytest + pytest-asyncio + pytest-cov config, `src/main.py` with `GET /health`, Dockerfile, `.env.example` | Runnable, lint-clean skeleton | D2, D5 decided | Skeleton repository | `uv run pytest`, `ruff check`, `ruff format --check` and `mypy src` all pass; `/health` returns 200 | `test_health.py` | L |
| F-02 | core/config, logging | `get_settings()` (pydantic-settings, lazy, `lru_cache`), structlog configuration with a PII redaction processor, request-context middleware (request ID and correlation ID) | Central configuration; safe, structured logs | F-01 | `core/config/`, `core/logging.py`, `api/middleware/request_context.py` | No `os.getenv` outside `core/config`; redacted keys never appear in log output; `X-Request-ID` is echoed back | Unit: settings override, redaction processor, middleware header and contextvar clearing | M |
| F-03 | Errors | `DomainError` hierarchy + `ErrorCode`; `api/exception_handlers.py` producing the envelope; handlers for validation errors (422) and unexpected errors (500) | One consistent error contract | F-02 | `core/exceptions.py`, handlers, `ErrorResponse` schema in OpenAPI | Every error matches `{success:false, error:{code,message,details}, request_id}`; a 500 response contains no exception text; unknown routes return `RESOURCE_NOT_FOUND` | Unit: each handler; a route raising `NotFound`; a route raising `RuntimeError` | M |
| F-04 | database | MongoDB client lifecycle; `ensure_indexes()` registry with `safe_create_index`; ordered migration runner with a `schema_migrations` ledger; `docker-compose.infra.yml` (Mongo replica set, mongo-test — the Celery broker is added later, in F-08, once D6 needs one) | Persistence infrastructure | F-02, D2 | `database/` package, infra compose file | Indexes are created idempotently; running migrations twice is a no-op; dry-run mode writes nothing | Integration (real Mongo): index idempotency, migration ledger, concurrent runner lock | M |
| F-05 | repositories | `BaseRepository[T]` (typed models, ObjectId handling, cursor pagination) and `OwnedRepository[T]` (mandatory `candidate_id`); generic `Page[T]`; signed opaque cursor | Safe, typed data access | F-03, F-04 | `repositories/base.py`, `schemas/common.py`, `api/shared/pagination.py` | Owned methods cannot be called without `candidate_id`; an invalid ObjectId gives "not found"; `limit` is capped; a tampered cursor is rejected | Unit + integration: pagination ordering and ties, owner isolation, a structural test that every `OwnedRepository` public method takes `candidate_id` | M |
| F-06 | security/auth | Allowlisted auth per CLAUDE.md §19.3 (revised 2026-12-10): Google OAuth 2.0 sign-in restricted to an email allowlist, or email/password with pwdlib/Argon2 hashing, either way issuing one `PyJWT`-signed session token (no refresh-token rotation, no self-serve email verification or password recovery yet); identity stored in MongoDB (`users`, `sessions`), no tenants. `AuthVerifier`; `CurrentCandidate`, `AdminPrincipal` and `Public` dependencies; candidate upsert on first login; a route-gating coverage test; login rate limiting | Authentication and the basis for candidate isolation | F-05, D3 | `core/security/*`, `api/shared/auth.py`, `candidates` repository | Every route has exactly one gate (build fails otherwise); expired, wrong-audience and wrong-algorithm tokens return 401; first login creates exactly one candidate under concurrency; a non-allowlisted email is rejected | Unit: verifier cases with locally signed test JWTs; route coverage test; integration: concurrent upsert | M |
| F-07 | storage | `StorageBackend` protocol; `LocalStorage`; GridFS backend (D5, revised 2026-12-10 — replaces the earlier GCS plan); signed or streamed downloads via an ownership-checked API endpoint | File persistence | F-02, D5 | `core/storage/*` | Keys are generated by the server; path traversal is impossible in `LocalStorage`; the GridFS backend passes the same contract test suite | Contract tests run against both backends (GridFS behind the integration marker) | M |
| F-08 | tasks | Celery app: queues, `acks_late`, prefetch 1, visibility timeout, per-child initialisation with a persistent event loop, `soft_time_limit`/`time_limit` per queue, max-memory-per-child, test harness. The broker (Redis or a lighter option, D6) is chosen as part of this task, not assumed beforehand | Reliable background execution | F-04 | `tasks/celery_app.py` | A sample task runs end-to-end against the chosen broker; the time limit raises `SoftTimeLimitExceeded`; settings are documented in `.env.example` | Unit: config values; integration: a task round trip | M |
| F-09 | audit | `AuditService.record()` + `audit_logs` repository | Audit trail for sensitive actions | F-05 | `services/audit/` | Writes are append-only, contain no PII values, and carry the request ID | Unit + integration | L |
| F-10 | api/middleware | Rate limiter (per principal and per IP), backed by a MongoDB counter by default, or the Celery broker if F-08 already stood one up (D6); registered and configurable per route group | Abuse protection | F-06, F-08 | `api/middleware/rate_limit.py` | A limit exceeded returns 429 with `RATE_LIMITED` and `Retry-After`; the limiter is active in the app (a test proves it is registered) | Unit + integration | M |

## Phase 1A — Resume Foundation (deterministic)

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| R-01 | documents | **Register and inspect the approved template. Do not create one.** Load `assets/templates/jobpilot-resume-template.docx` (**v2**, SHA-256 `c2414c7f…f9fcb`) read-only. Record its exact paragraph and run structure (the layout map in resume-processing.md §3.2): the run split for `Employer – Location`, the education-line runs, the tab positions, and the `numId` usage. Encode it in `template_spec.py` as a machine-checked signature together with the SHA-256. Add `TEMPLATE_PATH` and `TEMPLATE_SHA256` settings. Write `tests/support/docx_builder.py`, which builds **test input documents only** (template-layout lookalikes, broken variants, free-form resumes) and never a template | Make the canonical asset the verified, single source of formatting truth | D4 (approved), F-02 | `template_spec.py`, settings, fixture builder, `docs/architecture/template-v1-layout.md` (generated from the inspection) | A loader test confirms the checksum and signature match the file. Changing one byte or one formatting property makes the load fail. The template file's bytes are unchanged after the full test suite (checksum asserted in a session-scoped fixture). No code path writes to `assets/templates/` | Unit: signature verification, checksum mismatch, read-only guard | M |
| R-02 | documents | `upload_validation.py`, **DOCX only**: size, magic bytes (every non-DOCX signature rejected, including PDF and `.doc`), ZIP limits, OOXML type, macros/OLE/ActiveX, external relationships, encryption, XXE; filename sanitising | Reject unsafe, invalid or non-DOCX uploads early | F-03 | Module + error codes | Each case maps to its documented code and user message; a valid DOCX passes; PDF gets `UNSUPPORTED_FILE_TYPE` with a "please upload a .docx" message | Unit: one test per rejection case using generated fixtures (zip bomb, `.docm`, external template relationship, XXE, encrypted DOCX, PDF, legacy `.doc`, PNG renamed to .docx) | M |
| R-03 | orchestration | Minimal workflow engine: `workflow_runs` model and repository, `WorkflowDefinition`/`Step`/`RetryPolicy`, `WorkflowService.start()` (idempotency key, owner-before-dispatch), `advance_workflow` task with supersede guard, `GET /v1/me/workflow-runs/{id}`, `POST .../{id}/retry` (resumes from the failed step) | Persistent, resumable execution | F-05, F-08 | `orchestration/engine.py`, `definitions.py`, `services/workflows/`, `tasks/workflow_tasks.py`, API | Duplicate start returns the same run; a redelivered stale message exits without running; retry skips succeeded steps; step failure records category and user message | Unit: engine state transitions with fake steps; integration: two-step workflow end to end (eager Celery, real Mongo); supersede test | H |
| R-04 | resume | `POST /v1/me/resume-documents` (DOCX only), `GET` list and detail; service: row → store → start `resume_ingestion`, with a compensating failure write; sha256 duplicate detection | Resume upload entry point (uploaded files are input sources only) | R-02, R-03, F-06, F-07 | API + `services/resume/` + `resume_documents` repository | Returns 202 with ids; another candidate's document returns 404; storage failure leaves the row FAILED with a user message; rate-limited | Integration (ASGI) route tests: success, PDF rejected, each validation error, ownership, storage failure | M |
| R-05 | documents | DOCX extraction → `SourceDocument` (blocks with index, text, list flag, bold ratio, size, alignment, tab split, hyperlinks; header and footer text; warnings) | Format-independent input for structuring | R-01 | `documents/extraction/docx.py`, `schemas/resume.py` types | Fixtures produce the expected blocks; text boxes and tables are read and flagged; hyperlink URLs are resolved | Unit, fixture-driven | M |
| R-06 | documents | Normalisation: `parse_date_range` → `PartialDate`; contact parsing (email, E.164 phone with a configurable region, URL kind by host, kept verbatim); skill splitting | Deterministic field parsing | F-01 | `documents/normalization.py` | Table-driven cases cover all documented formats. Unparseable input returns the raw value plus `needs_confirmation`, and never raises. URLs are never altered | Unit: ≥ 40 table cases | L |
| R-07 | documents | `template_parser.py`: detects the approved template layout by **direct formatting and heading text** (no style names) and maps it to `ParsedResume` with block locators. Splits `Employer – Location` and `Qualification - Institution, Location`; handles the Certifications sub-section under EDUCATION; produces the template conformance report (CLAUDE.md §4.5, step 3) | The deterministic half of every template-layout upload, and round-trip validation of generated resumes | R-01, R-05, R-06 | Module | Parses the approved template's own sample text into the expected structure. Template-layout fixtures parse exactly. Free-form fixtures fall below the detection threshold and are routed to pre-structuring. Nothing is silently dropped (any unmapped text is listed) | Unit: golden fixtures (≥ 15), detection threshold tests, property test that every block is either mapped or listed | H |
| R-08 | resume | `validation_rules.py` (resume-processing.md §6), including the `material` flag | Detect inconsistent, missing or ambiguous data | R-07 | Module | Each rule has a code, severity, locator and materiality; rules are pure functions | Unit: positive and negative case per rule | M |
| R-09 | fact_base | Fact schemas (origin, verification status, `needs_confirmation`, provenance with `source_text`); `fact_bases` repository (revision guard) and `fact_base_snapshots` repository (immutable) | Authoritative data model that keeps every fact category distinct | F-05 | `schemas/fact_base.py`, repositories, indexes | A revision conflict raises `Conflict`; snapshots cannot be updated; size cap enforced | Unit + integration: concurrent update conflict; unique `(candidate_id, version)` | M |
| R-19 | fact_base | `eligibility.py`: `is_resume_eligible()` and the candidate-facing label mapping (resume-processing.md §7.2) | Single source of truth for the approved verification policy (CLAUDE.md §18.3) | R-09 | Module + label enum used by API schemas | Every row of the policy table is implemented. No API schema can label `RESUME_EXTRACTION` as verified | Unit: table-driven for the full policy matrix; schema test for the "verified" label | L |
| R-10 | fact_base | `builder.py`: `ParsedResume` → facts (first upload) and merge on re-upload (proposals; never overwrite confirmed or candidate-provided values; `CONFLICTING_SOURCES` is material) | Create and maintain the Fact Base from uploaded sources | R-07, R-08, R-09 | Module | Every merge case in resume-processing.md §7.3 behaves as specified | Unit: one test per merge case; regression test that a re-upload never changes a confirmed or candidate-provided value | H |
| R-11 | orchestration | `resume_ingestion` workflow: validate_file → extract → template parser + conformance **or** pre-structuring → mask identifiers (R-20) → `resume_analyzer` (stub step until R-18) → reconcile (stub until R-21) → identifier merge → validation rules → merge into Fact Base. Persist `resume_parses` | End-to-end ingestion | R-03, R-04, R-05, R-07, R-08, R-10, R-20 | `orchestration/workflows/resume_ingestion.py` | Phase 1A: deterministic steps complete and the AI steps are explicit stubs that mark the parse `ai_analysis: pending`. The upload is not exposed to candidates until R-18 and R-21 replace the stubs. Re-running is idempotent and resumes at the first unfinished step | Integration: full workflow on fixtures (eager Celery, real Mongo, local storage) | M |
| R-12 | fact_base | Review API: Fact Base with labels, clarification list and checklist; edit, confirm, reject, add (`CANDIDATE_INPUT`); accept or dismiss proposals; `expected_revision`; audit events | Candidate control; material ambiguities resolved before use | R-09, R-10, R-19, F-09 | `api/v1/fact_base/` + `services/fact_base/service.py` | Only these endpoints can set `CONFIRMED`; stale revision returns 409; another candidate's fact returns 404; the clarification list contains every `needs_confirmation` fact | Integration route tests; unit test that no non-API path sets `CONFIRMED` | M |
| R-13 | fact_base | Approve: `POST /v1/me/fact-base/snapshots` (required checklist incl. professional title; no error issues) → snapshot of **resume-eligible** facts with categories kept; response lists excluded facts | Immutable approved versions | R-12, R-19 | API + `snapshots.py` | Snapshot excludes inferred and unresolved facts; versions are monotonic under concurrency; 409 when the checklist is incomplete | Unit + integration (concurrency) | M |
| R-14 | documents | `renderer.py`: load the template (checksum + signature); clone prototype paragraphs by layout map; per-run text replacement; contact line (candidate location, links); `Employer – Location` role lines; `Qualification - Institution, Location` education lines; Certifications sub-section from existing prototypes; one `numId` per bullet block; hyperlinks keeping run formatting; remove sample paragraphs; deterministic core properties. Education dates use a tab character at the defined right tab stop (CLAUDE.md §18.2); space padding is never generated | Generate every resume from the approved template | R-01, R-09 | Module | Each generated paragraph's formatting equals its prototype's; `sectPr` unchanged; no sample text remains; the same input gives the same document content; the template file is untouched | Unit: structural comparison per paragraph, determinism test, hyperlink formatting test, certifications placement test | H |
| R-15 | resume | `structural_validator.py` (every initial check in resume-processing.md §9), round-trip validation via R-07, heuristic layout warnings, `visual_validation: not_performed` in every report; `base_resume_render` workflow after snapshot; `resume_versions` repository and API (list, detail, download) recording template version and sha256 | Generated resume with verified structure and content | R-07, R-13, R-14 | Modules + workflow + API | Round trip passes for all fixtures; an injected formatting deviation and an injected content mismatch each fail with specific codes; reports always state that visual validation was not performed; download only after an ownership check | Unit (validator, heuristics) + integration (workflow + routes) | H |
| R-16 | candidates | Profile and preferences API (`/v1/me`, `/v1/me/preferences`), consents | Candidate profile management (CLAUDE.md §2.1) | F-06 | API + service | Preferences validated; `preferences.version` increments | Integration route tests | L |
| ~~R-17~~ | — | **Removed.** PDF extraction is not needed because uploads are DOCX only (A8) | — | — | — | — | — | — |
| R-20 | resume | `identifier_masking.py`: collect identifiers (profile name + deterministic name detection with token variants, emails, phones, URLs incl. hyperlink targets); stable placeholders; fail-closed verification scan; `WAITING` when no name can be identified; encrypted placeholder map | Privacy-protected representation for **every** AI call on resume content (CLAUDE.md §4.5) | R-05, R-06, F-02 | Module | No email, phone, URL or name token survives masking. If verification fails, nothing is sent. The placeholder map is never logged | Unit: name variants (initials, hyphenated, multi-part, names that are common words), emails in text and hyperlinks, international phones, URLs without a scheme; verification failure path | M |

## Phase 1B — Minimal AI worker framework and resume structuring (needs D6, D7, D8)

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| A-01 | configs, ai_workers | `WorkerModelConfig` (strict), `workers.yaml`/`providers.yaml` loaders, startup validation (worker ↔ config ↔ prompt ↔ credentials) | Central model registry | F-02, D7 | `ai_workers/registry.py`, configs | The app refuses to start on a missing entry, unknown key or missing prompt; no model ID in Python code (grep test) | Unit | M |
| A-02 | core/llm | `ChatModelFactory` (provider dispatch for **Ollama (default until OpenAI keys arrive) and OpenAI**, switchable per worker purely by config, SDK retries = 0, timeouts), structured-output strategy per provider, `UsageAccumulator`, `pricing.py` | The single place models are built | A-01 | `core/llm/*` | Usage captured for each provider shape; missing price leaves cost null (not 0) | Unit with fake provider responses | M |
| A-03 | prompts | Prompt loader (`prompts/<worker>/v<N>/`), `string.Template` rendering, `wrap_untrusted()` with nonce and tag escaping | Versioned prompts; safe framing of untrusted input | A-01 | Loader + `untrusted.py` | Missing variables raise; closing tags inside content are escaped; the version is recorded | Unit incl. injection-escape cases | L |
| A-04 | ai_workers | `AIWorker` base, `WorkerRunner` (invoke with timeout → typed error classification → one schema re-ask → `validate_output` → persist `worker_runs` + payloads). The budget check is a no-op hook until A-07 | Uniform, observable AI execution | A-02, A-03, F-05 | `base.py`, `runner.py`, `errors.py`, repositories | Every error category behaves as specified; a run row is written on success and failure; retries only for retryable categories | Unit with `FakeChatModel`: one test per category | H |
| A-05 | tests/support | `FakeChatModel` and the eval harness (`tests/evals/<worker>/`, `pytest -m eval`) | Test AI workers without network; measure quality | A-04 | `tests/support/fake_llm.py`, eval runner | The default test run never touches the network; eval prints a per-case table | Self-tests | M |
| R-18 | ai_workers | `resume_analyzer` worker for **every** upload: masked numbered blocks in (+ layout hint and deterministic section boundaries for template layouts); structured extraction with `source_block_indices` + verbatim `source_text`, interpretive items, content-analysis findings and questions out; code-side substring validation, origin classification, identifier values ignored, confidence → `needs_confirmation`; replaces the R-11 stub | Semantic extraction, interpretation and content analysis without fabrication or identifier exposure | A-04, A-05, R-11, R-20 | Worker + prompt v1 + eval set (≥ 20 varied DOCX resumes, both template and free-form layouts) | Every stored extracted value is a substring of its cited source; failing spans are dropped and logged; interpretive values are `AI_INFERENCE`; **no name, email, phone or URL appears in the captured provider request** | Unit (`FakeChatModel`: valid, fabricated span, low confidence) + integration + eval | H |
| R-21 | resume | `reconciliation.py`: field-level comparison of the AI and deterministic results (agree / conflict / AI-only / deterministic-only / interpretive / missing) with layout-specific rules (resume-processing.md §8); `ReconciliationReport`; sets `needs_confirmation`; replaces the R-11 stub | Compare AI extraction with deterministic extraction (CLAUDE.md §4.5) | R-07, R-18 | Module | Each situation in the §8 table behaves as specified; every conflict is material and both values reach the review API | Unit: table-driven per situation and layout | M |

**Milestone 1 exit check.** All of the following pass:
1. A template-layout DOCX and a free-form DOCX each complete this path:
   - upload
   - deterministic extraction
   - masking
   - AI analysis
   - reconciliation
   - Fact Base, with provenance and categories
   - clarification and review
   - approve
   - generated DOCX **from the approved template v2**

   A PDF upload is rejected. The captured provider requests contain no masked identifier.
2. Every generated DOCX passes structural and round-trip validation.
3. Every validation report states that visual validation was not performed.
4. The template file checksum is unchanged.

## Phase 2 — AI framework completion and engine hardening

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| A-06 | ai_workers | Model evaluation and selection for `resume_analyzer`, `jd_analyzer` and `ats_content_reviewer` (≥ 20 eval cases each); record choices in `workers.yaml` and technical-decisions | Evidence-based model selection | A-05, R-18, T-02 draft prompt, D7 | Eval sets, results note, config values | Each choice justified by quality, cost and latency numbers | Eval run | M |
| A-07 | core/llm | Provider token bucket (shared across processes) and per-candidate daily token budget (fills the A-04 hook), backed by MongoDB by default or the Celery broker if one exists by then (D6) | Cost and rate control | A-04, F-10 | `core/llm/rate_limit.py`, budget service | Budget exceeded → `BUDGET_EXCEEDED`, step WAITING; limiter shared between two processes in a test | Unit + integration | M |
| A-08 | orchestration | Engine hardening: step backoff retries, `Wait` support, stale-run sweep (`inspect().active()` once per tick, bounded batches), Beat schedule | Recovery from crashes and transient failures | R-03, F-08 | Engine updates, `tasks/maintenance_tasks.py` | A run killed mid-step is detected and re-dispatched within the threshold; a failed broadcast does not trigger a reclaim | Unit (fake inspect results) + integration | M |

## Phase 3 — ATS Optimization and Resume Generation

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| T-01 | jobs | Minimal `jobs` schema and repository; `POST /v1/me/jobs/manual` (candidate pastes title, company and JD text); sanitising to plain text | Job input for ATS work, before discovery exists | F-05 | Repository, API | Text is length-capped and stripped of HTML; job is recorded with `source = manual` and `created_by` candidate (visible only to that candidate) | Integration route tests | L |
| T-02 | ai_workers | `jd_analyzer` worker: schemas, prompt v1, `validate_output` (evidence quotes must be substrings, year bounds, skill alias normalisation), caching on the job | Structured job requirements | A-04, T-01, `skills_aliases.yaml` | Worker + prompt + eval set | Eval pass rate ≥ the agreed threshold; cache hit when hash and version are unchanged; a fabricated quote is dropped | Unit (`FakeChatModel` + validation) + eval | M |
| T-03 | ats | Rule engine (`ats_rules.yaml`: headings, contact in body, bullet length, section presence, date consistency, unsupported elements, file properties), versioned ruleset | General ATS compatibility checks (E9) | R-05, R-07 | `services/ats/rule_engine.py` | Each rule is configurable (enabled, threshold, severity, rationale); findings cite locators; no "pass ATS" wording anywhere | Unit: one test per rule | M |
| T-04 | ats | Keyword coverage: JD skills and keywords vs. resume-eligible facts (alias-aware). Produces the internal keyword mapping of CLAUDE.md §18.7 (term, requirement type, evidence, section, supported/partial/unsupported) | Job-specific alignment (deterministic) | T-02, R-13 | `keyword_coverage.py` | Deterministic, explainable output; flags over-repetition; unsupported keywords appear only in the gap report | Unit, table-driven | M |
| T-05 | ai_workers | `ats_content_reviewer` worker plus post-validation through the fact validator (stub here, full version in TL-03) | Language-level suggestions without fabrication | A-04, T-03, T-04 | Worker + prompt + eval set | A suggestion that introduces an unsupported skill or number becomes `requires_candidate_input`; eval threshold met | Unit + eval | M |
| T-06 | ats | `ats_analysis` workflow + `ats_reports` + API (`POST /v1/me/resume-versions/{id}/ats-reports`, `GET`) | End-to-end ATS analysis | T-03 to T-05, A-08 | Workflow + API | Report always contains the deterministic findings even if the AI step fails | Integration with `FakeChatModel` | M |
| ~~T-07~~ | — | **Superseded by R-18** (Phase 1B). Non-template uploads are now an approved core requirement, not an optional extension | — | — | — | — | — | — |

**Milestone 2:** A candidate pastes a job description and receives an ATS report containing:
- general findings
- keyword coverage
- content suggestions

## Phase 4 — Job Discovery (needs D9)

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| J-01 | jobs | `job_sources`, `job_postings` and canonical `jobs` (dedup key, simhash); indexes | Source-agnostic job storage | T-01 | Repositories, migrations | `(source_code, external_id)` and `dedup_key` are unique; indexes exist for planned queries | Integration | M |
| J-02 | integrations | `JobSourceAdapter` protocol, adapter registry, `safe_http` client (SSRF-safe), per-source rate limit and circuit breaker | Extensible, safe source access | F-10, J-01 | `integrations/job_sources/base.py`, `core/security/safe_http.py` | Private, loopback and link-local destinations are blocked, including after redirects; the breaker opens after N failures | Unit: SSRF cases, breaker behaviour | M |
| J-03 | integrations | First approved adapter(s) | Real job data | J-02, D9 | `<source>.py` + recorded fixtures | Contract tests pass on recorded fixtures; respects documented rate limits | Contract tests | M per source |
| J-04 | jobs | Normalisation service (titles, companies, locations, employment type, salary, work mode) | Common schema | J-01 | `normalization.py` | Table-driven normalisation; unknown values become `unknown`, not guesses | Unit | M |
| J-05 | jobs | Dedup service (exact key + near-duplicate by simhash with a threshold; merge postings into a canonical job) | Remove duplicates | J-04 | `deduplication.py` | Same job seen from two sources yields one canonical job with two postings; distinct jobs at the same company are not merged | Unit with curated pairs | M |
| J-06 | orchestration | `job_discovery` workflow (per source, failures isolated), Beat schedule, batched `jd_analyzer` for new jobs | Scheduled discovery | J-03 to J-05, T-02, A-08 | Workflow + schedule | One failing source does not fail the others; repeated runs do not duplicate jobs; source health updated | Integration with fake adapters | M |
| J-07 | jobs | Availability and expiry: `last_seen_at` sweep, source status, optional recheck | Hide closed jobs | J-06 | Maintenance task | Jobs not seen for N days are marked closed; the sweep is batched | Unit + integration | L |
| J-08 | api | Jobs API: search and filters (title prefix, location, work mode, employment type, posted since), cursor pagination | Browse discovered jobs | J-01, F-05 | `api/v1/jobs/` | Every filter combination uses an index (verified with `explain()` in an integration test); `limit` capped | Integration | M |

## Phase 5 — Job Matching

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| M-01 | matching | Eligibility rule engine (location, work mode, employment type, experience range vs. computed years, exclusions, required certifications, visa), configured in `eligibility.yaml` | Deterministic stage 1 (E11) | R-13, R-16, T-02 | `eligibility.py` | Each failing rule produces a code and detail; unknown JD values never fail a rule (they pass with a note) | Unit: table-driven per rule | M |
| M-02 | ai_workers | `job_matcher` worker (assessment per requirement with evidence), no contact PII in input | Semantic stage 2 | A-04, T-02 | Worker + prompt + eval set | Every requirement assessed; `met` without evidence is downgraded; eval threshold met | Unit + eval | H |
| M-03 | matching | `scoring.py` (weights from `matching.yaml`, versioned) + `explanation.py` (matching skills, missing requirements, concerns, summary) | Explainable score (R4) | M-02 | Modules | Score is reproducible from stored assessments; breakdown sums correctly | Unit, including property tests | M |
| M-04 | orchestration | `job_matching` workflow: staleness detection, eligibility first, budgeted batches, upsert of `job_matches` | Keep matches fresh at bounded cost | M-01 to M-03, A-07 | Workflow + triggers (new snapshot, new jobs, preference change) | Only stale or missing matches recomputed; budget respected; idempotent upsert | Integration with `FakeChatModel` | M |
| M-05 | api | Matches API: ranked list (cursor), detail with explanation, shortlist and dismiss | Candidate reviews matches | M-04 | `api/v1/matches/` | Sorted by score; ownership enforced; status changes recorded | Integration | M |

**Milestone 3:** ranked matches with an explanation for each, over both manual and discovered jobs.

## Phase 6 — Resume Tailoring

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| TL-01 | tailoring | Content selection: deterministic relevance ranking of roles, bullets and skills against the JD analysis and match evidence, under page and bullet constraints | Reduce LLM scope; predictable selection | M-03 | `content_selection.py` | Same input always gives the same selection; constraints respected | Unit | M |
| TL-02 | ai_workers | `resume_tailor` worker (summary, bullet rewording, ordering, citations); never outputs identity fields | Job-specific wording | A-04, TL-01 | Worker + prompt + eval set | Every output element cites resume-eligible fact IDs (CLAUDE.md §18.3); no inferred or unresolved fact is used; schema has no fields for identity data; writing rules in §18.4–§18.9 are reflected in the prompt and eval cases | Unit + eval | H |
| TL-03 | tailoring | Deterministic fact validator (numbers, skills, protected tokens, length ratio, keyword density) | Block hallucinations by construction | R-09, skill aliases | `fact_validator.py` | Catches every seeded fabrication in the test corpus (≥ 30 cases); zero false positives on verbatim text | Unit (adversarial corpus) | M |
| TL-04 | ai_workers | `factual_consistency_checker` worker | Semantic entailment check | A-04 | Worker + prompt + eval set | Detects scope inflation ("contributed" → "led") in eval cases | Unit + eval | M |
| TL-05 | documents | Renderer support for tailored content + match report generator | Produce the tailored DOCX and an explanation of changes | R-14, TL-02 | Renderer extension, `match_report` | Uses the approved template only; identity fields come only from the snapshot; the target job's location is never rendered; structural and round-trip validation pass | Unit | M |
| TL-06 | orchestration | `resume_tailoring` workflow: select → tailor → validate → check → revise (≤ 2) → fall back to verbatim → render → round trip → ATS re-check → save version (`awaiting_approval`) | End-to-end tailoring | TL-01 to TL-05, T-06 | Workflow | No unvalidated reworded text is ever saved; fallback path exercised in tests; version linked to job and snapshot | Integration with scripted `FakeChatModel` (pass, fail-then-pass, always-fail) | H |
| TL-07 | api | Tailored version review: diff vs. base, approve or reject, download | Candidate control | TL-06 | `api/v1/resume_versions/` extensions | Only approved versions can be attached to applications | Integration | M |

**Milestone 4:** for a selected job, the system produces a tailored DOCX that passes fact validation and has been approved by the candidate.

## Phase 7 — Application Engine (needs D10)

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| AP-01 | answers | Answer bank API with canonical question keys, sensitive categories and encryption for sensitive values | Reusable verified answers | F-05, crypto | `api/v1/answers/`, repository | Sensitive answers are encrypted at rest; unique `(candidate_id, question_key)` | Integration + crypto round trip | M |
| AP-02 | applications | Application model, state machine (table-driven), partial unique index, status history | Single source of application truth | F-05, M-05 | `state_machine.py`, repository | Illegal transitions are rejected atomically; duplicate live applications are impossible under concurrency | Unit (transition table) + integration (concurrency) | M |
| AP-03 | applications | ATS detection from application URL; form schema mapping for known fields | Map candidate data to forms | AP-02, J-02 | `detection.py`, `form_mapping.py` | Known vendors detected from URL patterns; unknown questions passed to AP-04 | Unit | M |
| AP-04 | ai_workers | `answer_preparer` worker (bank first, sensitive categories routed to code, `needs_candidate_input`) | Draft answers without inventing | A-04, AP-01 | Worker + prompt + eval | Never drafts sensitive categories; option answers are always one of the given options | Unit + eval | M |
| AP-05 | orchestration | `application_preparation` workflow + Track C packet (tailored resume, **cover letter** via a new `cover_letter_writer` AI worker grounded in resume-eligible facts, answers, URL, instructions, checklist) | Manual application preparation | AP-02 to AP-04, TL-07 | Workflow + packet document | Packet references the approved resume version; missing information is listed explicitly | Integration | M |
| AP-06 | applications | Approval flow with approval hash (resume version + answers + URL); invalidated on any change | Authorisation gate (E13) | AP-05 | `approval.py` + API | Any change after approval resets status to `AWAITING_APPROVAL` | Unit + integration | M |
| AP-07 | integrations | Track B assisted fill (technology per D10) | Assisted applications | AP-06, D10 | Per D10 | Candidate always performs the final submit | Per D10 | H |
| AP-08 | integrations | Track A adapter for one permitted ATS (only if a permitted interface exists) | Automated submission where allowed | AP-06, D10 | `integrations/ats/<vendor>.py` | Approval hash verified immediately before submit; duplicate submission is impossible; full execution history recorded | Contract tests + sandbox test | H |

**Milestone 5:** approved application packets for the selected jobs (Track C), plus Track B or A where D10 permits.

## Phase 8 — Tracking and Automation

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| TR-01 | tracking | Manual status updates + timeline API | Tracking value without Gmail | AP-02 | API | Transitions validated; history visible | Integration | L |
| TR-02 | integrations | Gmail OAuth (minimal scope per D12), MultiFernet token storage, step-up re-authentication, revoke | Authorised mailbox access | F-06, D12 | `integrations/gmail/oauth.py`, `integration_connections` | Tokens encrypted; revoke deletes tokens and stops syncing | Unit + integration (mocked OAuth endpoints) | M |
| TR-03 | integrations | Incremental sync (`historyId`), deterministic prefilter, body discarded after classification | Efficient, private fetching | TR-02 | `client.py`, `prefilter.py`, `email_sync` workflow | No email body persisted; sync resumes from the cursor; prefilter precision measured on fixtures | Unit + integration | M |
| TR-04 | ai_workers | `email_classifier` worker | Classify and associate emails | A-04, TR-03 | Worker + prompt + eval | Matched application ID is always from the input; proposed transition is legal | Unit + eval | M |
| TR-05 | tracking | Applying classifications: automatic for low-impact categories above a confidence threshold, candidate confirmation for offers and rejections; API for pending proposals | Safe status updates (K11) | TR-04, AP-02 | Service + API | Offer and rejection never auto-applied; every change audited with an evidence reference | Unit + integration | M |
| TR-06 | tracking | Follow-up and interview reminders (basic) | Future interview tracking (CLAUDE.md §2.8) | TR-05 | Reminder records + schedule | Reminders generated from extracted dates | Unit | L |

## Cross-cutting hardening (in parallel from Phase 2)

| ID | Module | Task | Objective | Dependencies | Expected Output | Acceptance Criteria | Tests | Cx |
|---|---|---|---|---|---|---|---|---|
| H-01 | account | Data export (`GET /v1/me/export` → ZIP) | Data portability | R-15 | Service + API | Includes every candidate-owned collection and file; rate-limited; audited | Integration | M |
| H-02 | account | Ordered, re-runnable account purge with a report; 30-day grace period | Right to deletion | All owned collections exist | `purge.py` + Beat task | After purge, no document or storage key contains the `candidate_id`; a re-run is a no-op | Integration (purge, then verify) | M |
| H-03 | maintenance | Retention jobs (worker payload TTL, audit TTL, uploaded-file retention per D11) | Enforce retention | D11 | TTL indexes + tasks | Verified with time-shifted fixtures | Integration | L |
| H-04 | observability | Live progress events (Redis Streams + SSE), optional | Better UX for long workflows | A-08 | Event bus + endpoint | Replay after reconnect works; stream ends on a terminal event | Integration | M |
| H-05 | observability | Operations views: failed-runs (dead-letter) listing for admins, cost dashboard queries | Operational visibility | A-04 | Admin API | Bounded queries; admin-only; audited | Integration | M |
| H-06 | documents | **Future enhancement — not scheduled.** Rendered visual validation (clipping, overlap, page breaks, page count) and PDF export from the final DOCX with visual comparison (CLAUDE.md §18.13) | Complete the deferred validation requirement | R-15 + approval of rendering infrastructure (e.g. headless LibreOffice), which is explicitly excluded from the initial implementation | Rendering worker role, visual checks, PDF export | Reports switch from `visual_validation: not_performed` to actual results; PDF matches DOCX | Integration on golden documents | H |

---

## First five development tasks

These can start once the remaining Group A decisions (D1, D2, D3, D5) are approved. D4 is already approved. R-01 and R-02 are pure modules with no infrastructure, so they can run alongside F-03.

1. **F-01** — Repository scaffold and tooling. Python 3.13, uv, ruff, mypy, pytest, `/health`.
2. **F-02** — Settings, structured logging with PII redaction, request-context middleware.
3. **F-03** — Error contract: `DomainError` hierarchy, `ErrorCode`, envelope handlers.
4. **R-01** — Register and inspect the **approved** template (read-only): layout signature, checksum verification, and the test-input fixture builder. It does **not** create a template.
5. **R-02** — Upload validation (DOCX only), with one test per rejection case.

After these, the critical path is:

F-04 → F-05 → F-06 / F-07 / F-08 → R-03 (engine) → R-04 → R-05 → R-07 → R-20 → R-09 → R-19 → R-10 → R-11 → R-12 → R-13 → R-14 → R-15 → *(D6/D7/D8)* → A-01…A-05 → R-18 → R-21
