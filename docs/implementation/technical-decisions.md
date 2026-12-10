# Technical Decisions, Risks and Open Questions

Status: **DRAFT — awaiting review.** Apart from the approved decisions in §0, nothing in this document is approved until the owner signs off on the items in §3.

Related documents:
- [system-architecture.md](../architecture/system-architecture.md)
- [recruitment-service-reference-analysis.md](recruitment-service-reference-analysis.md)
- [implementation-roadmap.md](implementation-roadmap.md)

This document separates three kinds of statements so nothing is silently assumed:

| Kind | Meaning |
|---|---|
| **Established** | Stated in `CLAUDE.md`. Not up for debate in this plan. |
| **Recommended** | Proposed by this blueprint with reasoning. Becomes binding only when approved. |
| **Open** | Needs an owner decision before the dependent phase can start. |
| **Approved** | Decided by the product owner. Recorded in CLAUDE.md, which is authoritative. |
| **Future enhancement** | An approved long-term requirement that is deliberately excluded from the initial implementation. It is not dropped. |

---

## 0. Approved decisions

These were approved by the product owner on 2026-11-24 and recorded in CLAUDE.md §4 and §18.

| # | Decision | CLAUDE.md |
|---|---|---|
| A1 | **Typography.** The approved DOCX file is the formatting source of truth and stays unchanged. Candidate name: 22 pt Arial bold. Professional title: 12 pt Arial regular. The earlier instruction against 22 pt was removed. | §18.2 |
| A2 | **Certifications.** No separate CERTIFICATIONS section. Certifications go under EDUCATION in a labelled "Certifications" sub-section that reuses existing formatting, and the sub-section is omitted when there are none. | §18.1, §18.10 |
| A3 | **Location and links.** The candidate's own location may appear in the existing contact line. The target job's location is never rendered. LinkedIn, GitHub and portfolio URLs go in the contact line. Project names may be hyperlinks. No new sections or layout elements. | §18.10 |
| A4 | **Fact verification.** Candidate-provided and candidate-confirmed facts are used normally. Facts extracted from candidate-uploaded resumes may be reused with source provenance, are never described as independently verified, and material ambiguities must be confirmed first. Inferred facts are never presented as established. The Fact Base keeps all categories distinct. | §4.3, §18.3 |
| A5 | **Uploads.** Any supported format is accepted; the template is not required. Uploads are input sources only. The final resume is always generated from the approved template, through the extraction → Fact Base → content → DOCX → validation workflow. | §2.2, §4, §4.2 |
| A6 | **Validation scope.** The initial implementation does structural DOCX validation: fonts, sizes, margins, section order, bullets, date alignment, text extraction, content completeness and heuristic layout warnings. **No** headless LibreOffice or PDF rendering infrastructure initially. Visual validation and PDF export are a **future enhancement** that is not dropped (roadmap H-06). | §18.13, §18.14 |
| A7 | **Template location.** `assets/templates/jobpilot-resume-template.docx`. The template is never recreated from a description; every move is checksum-verified. | §18.1 |
| A8 | **DOCX-only uploads.** Uploads are accepted in DOCX format only, in any layout. PDF and all other formats are rejected. This narrows A5. | §2.2, §4.2 |
| A9 | **Template version 2.** The product owner replaced the template to add employer location (`Employer – Location` on the role line) and school location (`Institution, Location` on the education line). Version 2 has SHA-256 `c2414c7f…f9fcb`. It was renamed from `jobpilot-resume-template (1).docx` to the canonical name with the checksum verified. Version 1 (`dc3d28a2…9a25`) was never used to generate a resume. | §18.1, §18.2, §18.10 |
| A10 | **Deterministic and AI analysis of every upload.** Template-layout uploads also go through AI analysis. Name, email, phone and URLs are masked before any external AI call. AI results are compared with deterministic results. Identifiers are kept server-side and merged under control. | §4.5 |

**Consequences for this blueprint:**

1. `resume_analyzer` is a core AI worker that runs on **every** upload (A10). Roadmap Phase 1B moves the minimal AI framework into Phase 1.
2. The template-layout parser works from direct formatting and heading text, because the template has no custom styles.
3. Snapshots contain resume-eligible facts, not just confirmed ones.
4. D4 is resolved.

---

## 1. Established decisions (from CLAUDE.md)

| # | Decision | CLAUDE.md § |
|---|---|---|
| E1 | Backend is Python + FastAPI (global standards); tests with pytest. | Global CLAUDE.md |
| E2 | Modular architecture: one central orchestrator + specialised workers; **not** one large agent. | §3 |
| E3 | The 23 listed workers are *logical responsibilities*, not 23 LLM agents. Deterministic work uses normal code. | §3.2 |
| E4 | Resumes are **generated** from one fixed, approved DOCX template (v2). Uploads are DOCX only, in any layout (A8). DOCX is the working master format; PDF export is a future enhancement (A6). | §4, §4.4, §18 |
| E5 | The LLM generates **structured content**; a deterministic service populates the DOCX template. LLMs never produce DOCX files. | §4.4 |
| E6 | The **Candidate Fact Base** is the authoritative representation. Each fact keeps value, source, verification status, timestamps, version. | §4.3 |
| E7 | The Fact Base distinguishes extracted / candidate-confirmed / AI-inferred / missing-unverified. AI-inferred never silently becomes verified. | §4.3 |
| E8 | ATS *resume analysis* and ATS *application automation* are separate components. | §2.3 |
| E9 | ATS optimisation is driven by configurable rules, not one generic prompt. No "guaranteed to pass ATS" claims. | §5 |
| E10 | Job discovery uses source adapters, a common job schema, normalisation, dedup; only permitted access methods. | §6 |
| E11 | Matching is two-stage: deterministic eligibility, then AI semantic matching; score must be explainable. | §7 |
| E12 | Strict factual rules for tailoring (no invented skills, dates, titles, metrics, certifications; no keyword stuffing). | §8 |
| E13 | Three application tracks (A automated / B assisted / C manual packet); no submission without authorisation. | §2.7, §9 |
| E14 | Model identifiers are configurable per worker via a central registry; never hard-coded in worker logic. | §12 |
| E15 | Workflows are persistent, idempotent, resumable; a failed worker must not restart the whole workflow. | §13 |
| E16 | Uploaded resumes, JDs, emails and other external content are untrusted; embedded instructions never override system rules. | §11 |
| E17 | Phase order starts with the Resume Foundation. | §15 |

---

## 2. Recommended decisions (with reasoning)

Each recommendation is written as a short ADR. "Depends on" points at the open decision that must be approved first.

### R1 — Layer-first project structure, mirroring the reference project
- **Recommendation:** `api/ → services/ → repositories/` layering with separate `ai_workers/`, `orchestration/`, `documents/` (deterministic DOCX) and `integrations/` packages. Full tree in [project-structure.md](../architecture/project-structure.md).
- **Why:** The team already works in this layout (Recruitment Service `src/api/v1/<domain>/`, `src/services/<domain>/`, `src/repositories/domain/`), and the three skills already in `project-hum/.claude/skills/` assume it.
- **Trade-off:** A domain-first ("modules") layout would co-locate each domain's code. We do not choose it, because it would create a second convention next to the one the team uses daily.

### R2 — Deterministic extraction plus source-anchored, masked AI analysis for every upload (revised for A5, A8, A10)
- **Recommendation:**
  - Uploads in the approved template layout are parsed deterministically. The parser reads direct formatting and heading text; the template has no custom styles.
  - The same parser validates every generated resume through a round trip.
  - Every upload, in the template layout or not, also goes to the `resume_analyzer` worker on masked text (A10). It may only *point at* verbatim source spans. Code checks each span and normalises the value. Anything that isn't verbatim is classified `AI_INFERENCE`. A reconciliation step compares the AI result with the deterministic result, and every disagreement is material.
- **Why:**
  - Extracted facts stay literally traceable to the candidate's own document, which A4 requires.
  - The deterministic path costs nothing to run, and it is needed for round-trip validation anyway.
  - Recruitment Service's `JDParserService` (`src/services/recruitment/jd_parser_service.py`) shows the deterministic approach working on a fixed DOCX layout that also relies on bold text and heading shape rather than styles.

### R3 — The LLM never writes identity facts into a resume
- **Recommendation:** These fields are copied from confirmed facts by code: name, contact details, job titles, employers, dates, degrees, institutions and certifications. The LLM may only produce the summary text, bullet wording, ordering and selection, and every bullet must cite fact IDs.
- **Why:** This removes the most damaging class of hallucination (wrong title, date or employer) by construction, not by prompt.

### R4 — LLM emits judgements; code computes scores
- **Recommendation:** The matching worker returns per-requirement categorical assessments (`met` / `partial` / `not_met` / `unknown`), each with evidence fact IDs. A deterministic function turns these into the 0–100 score.
- **Why:** Scores become explainable, reproducible and tunable without re-prompting. This mirrors Recruitment Service's `compute_candidate_scorecard` (`src/graphs/teams/shared/scoring.py`), which maps LLM categorical outputs to weighted numeric scores.

### R5 — One retry layer for LLM calls, one for steps, plus Celery time limits
- **Recommendation:**
  - `WorkerRunner` owns LLM-call retries, classified by exception *type*.
  - The workflow engine owns step retries.
  - Celery tasks get `soft_time_limit` / `time_limit`.
- **Why:** Recruitment Service nests `invoke_with_retry` inside `@node_handler` inside Celery `autoretry_for` (`src/graphs/utils/node_wrapper.py`, `src/worker/tasks.py`). A single node can then issue about 15 LLM calls, and no task has a time limit. That is a cost and latency risk we should not copy.

### R6 — Configuration via lazily constructed pydantic-settings
- **Recommendation:** All settings are `BaseSettings` with `env_prefix`, exposed through `get_settings()` (`lru_cache`). No `os.getenv` outside `core/config/`.
- **Why:** Recruitment Service mixes `BaseSettings`, `BaseModel`+`os.getenv` and raw `os.getenv`, and builds settings at import time. Its tests therefore must set environment variables before importing `src` (`tests/conftest.py`).

### R7 — Domain exceptions in `core`, mapped to HTTP at the edge
- **Recommendation:**
  - Services raise `DomainError` subclasses with a stable `ErrorCode`.
  - `api/exception_handlers.py` maps them to the envelope `{"success": false, "error": {code, message, details}, "request_id"}`.
  - Services never import FastAPI.
- **Why:** Recruitment Service's envelope is good (`src/api/exceptions.py::APIError`). But about 20 services import API-layer exceptions or raise `HTTPException`, and every unknown 404 is reported as `DOC_3001`.

### R8 — Typed repositories with mandatory owner scoping
- **Recommendation:** Every candidate-owned collection is accessed through an `OwnedRepository` whose methods *require* a `candidate_id` argument and always add it to the filter. Cross-owner access returns "not found".
- **Why:** For a B2C product, object-level ownership is the primary isolation boundary. Recruitment Service isolates by database per tenant, which does not apply here. Its `owner_scope` (`src/api/shared/ownership.py`) is optional and only narrows results; here it must be compulsory.

### R9 — JD analysis is per job, not per candidate
- **Recommendation:** `jd_analyzer` runs once per (job, description hash, analyzer version) and is cached on the job. Matching for N candidates reuses it.
- **Why:** This cuts LLM cost roughly by the number of candidates that see the same job.

### R10 — Reuse only patterns, never files
- **Recommendation:** Per the task rules, no file is copied from Recruitment Service. Patterns are re-implemented with the corrections listed in the reference analysis.

### R11 — Tooling
- **Recommendation:**
  - `uv` for package management.
  - Python **3.13**, matching the reference project's `requires-python = ">=3.13"`.
  - `ruff` for lint and format; `mypy` in strict mode on `src/`.
  - `pytest` + `pytest-asyncio` (auto mode) + `pytest-cov`.
- **Why:** The global standards list these tools. The reference project has only pylint and no ruff or mypy config; that is a gap, not a convention to copy.

---

## 3. Open decisions requiring approval

Grouped by the phase they block. **Group A must be decided before any code is written.**

### Group A — blocks Phase 0 / Phase 1

#### D1. Who are the users? (product scope)

> **RESOLVED 2026-11-24:** personal tool for 2–4 users for now. Candidate-level isolation is still built in (CLAUDE.md §19).
- **Options:**
  - (a) A personal tool for one candidate.
  - (b) A multi-user B2C product where each candidate owns their data.
  - (c) B2B2C, where career services or bootcamps manage cohorts.
- **Recommendation:** **(b)**, with candidate-level isolation built in from day one even if the first deployment has a handful of users. Retrofitting isolation into a single-user design means touching every query.
- **Impacts:** authentication (D3), Gmail verification (D12), cost controls, admin roles. Option (c) would reintroduce tenancy machinery similar to Recruitment Service's `src/core/tenancy/`.

#### D2. Primary database

> **RESOLVED 2026-11-24:** MongoDB for all application data.
Evaluated with the `database-architecture` method. Full detail is in [database-design.md](../architecture/database-design.md) §1.

**Database recommendation**

- **Primary database:** **MongoDB** (recommended, pending approval).
- **Why:**
  - The dominant reads load whole, self-contained aggregates: a candidate's Fact Base (nested sections with bounded item counts), a resume version's structured content, a job with its embedded JD analysis, and a worker run's input and output. These are document-shaped.
  - Job postings arrive from heterogeneous sources with source-specific payloads, which fits a flexible but validated document.
  - The integrity rules we need can be enforced in MongoDB:
    - Uniqueness: one application per (candidate, job), one posting per (source, external id). These use unique compound or partial indexes.
    - Atomic state transitions: conditional single-document `update_one`, the pattern Recruitment Service already uses in `push_application_if_jd_free`.
    - Approving the Fact Base writes one immutable snapshot document plus one guarded update; a multi-document transaction (replica set) is optional.
  - Relationships exist but are almost all candidate-scoped one-to-many with bounded, indexed queries. The only many-to-many link is candidate × job, held in `job_matches`.
  - There is substantial reusable, tested infrastructure for MongoDB in the team: a real-Mongo integration-test pattern, `safe_create_index`, the migration ledger pattern, and the `FakeCollection` test double (`tests/unit/support/fake_mongo.py`). The existing `project-hum/.claude/skills/*` also assume MongoDB.
- **Alternative:** **PostgreSQL + JSONB** is a fully valid choice.
- **Why the alternative is not preferred now:**
  - Its strengths are relational reporting, foreign keys and multi-row transactions. They matter less here than the document-shaped aggregates.
  - It would add a second persistence stack for the team, with migrations, ORM and test infrastructure that they don't currently run.
- **Choose PostgreSQL instead if:**
  - cross-candidate analytics or BI reporting is a near-term requirement, or
  - D1 becomes (c) with complex organisation/role relationships, or
  - you expect to want `pgvector` semantic search on the same database.
- **Supporting infrastructure:** *(Revised 2026-12-10.)* Celery stays the step executor (D6), but its broker technology is not committed to Redis in advance — it is chosen when the first Celery-backed workflow is implemented (Phase 1B), using the simplest option available at that point. Rate-limit and cost-budget counters default to MongoDB-based counters unless Redis is already in place for the broker. Whichever broker is chosen never holds the source of truth.

#### D3. Authentication

> **RESOLVED 2026-11-24, REVISED 2026-12-10:** simplified, allowlisted authentication for a 1–4 person private tool (CLAUDE.md §19.3). Either Google OAuth 2.0 sign-in restricted to an allowlist of approved emails, or email/password with Argon2 (`pwdlib`) hashing — the application always issues its own `PyJWT`-signed session token either way. Email verification, password recovery, refresh-token rotation and session-revocation infrastructure are explicitly **not required** for the initial implementation; only basic login rate limiting is kept. Identity store: **MongoDB, no tenants**, with simple roles.
>
> This replaces the fuller in-house identity stack (email verification, password recovery, refresh-token rotation, session revocation) approved 2026-11-24, after the product owner reviewed the CareerPilot AI plan and judged that stack to be more than a 1–4 person tool needs right now. It can be added back later if real usage demonstrates a need — see [security-design.md §2](../architecture/security-design.md#2-authentication-d3).
- **Options:**
  - (a) Managed OIDC identity provider (e.g. Auth0, Cognito, Firebase Auth, Keycloak). The backend verifies JWTs locally against JWKS.
  - (b) In-house email/password plus OAuth login, using argon2 hashes and a single session JWT (no refresh-token rotation yet).
  - (c) Extend the existing `recruitment-auth` server.
- **Why not (a):** adds an external dependency and account for 1–4 known users; not worth it at this scale.
- **Why not (c):** `recruitment-auth` is tenant-centric. `AuthUser` carries `tenant_id`, `tenant_role` and `permissions`, and introspection is called over HTTP on every request (`src/services/auth/auth_client.py`). Neither fits a candidate self-sign-up product.
- **Chosen:** **(b)**, simplified as described above, behind an `AuthVerifier` interface so stronger flows (refresh rotation, email verification) can be added later without changing callers.

#### D4. DOCX resume template — **RESOLVED (2026-11-24)**
Resolved by the approved decisions A1–A3 and A5–A10 in §0. The approved template is `assets/templates/jobpilot-resume-template.docx` (v2). Uploads are DOCX only.

#### D5. Object storage

> **RESOLVED 2026-11-24, REVISED 2026-12-10:** MongoDB GridFS / BSON, behind the same `StorageBackend`/`FileStorageService` abstraction (CLAUDE.md §19.4), for both production and dev/test. Replaces the Google Cloud Storage decision, after the product owner judged a second storage provider unnecessary for a 1–4 person tool when MongoDB is already the system of record.
- **Options:** GCS (Recruitment Service already has a backend: `src/core/storage/backends/gcs.py` behind `backends/protocol.py`), S3, GridFS, or another provider.
- **Chosen:** **GridFS/BSON**, behind the `StorageBackend` protocol, so a swap to a cloud provider later (if file volume grows) does not touch service code. Smaller files may be stored as plain BSON documents where that's simpler; GridFS is used once a file is large enough to need chunking/streaming.

### Group B — blocks Phase 1B (minimal AI worker framework and `resume_analyzer`) and later AI phases

#### D6. Orchestration mechanism

> **RESOLVED 2026-11-24, CLARIFIED 2026-12-10:** option (a), our own MongoDB-persisted step runner executed by Celery. Celery itself is unchanged; what's now explicitly deferred is the broker choice (see D2's "Supporting infrastructure" note above) — Redis is not committed to in advance, and is added only when an actual Celery-backed workflow needs it (Phase 1B), not speculatively.
- **Option (a), recommended:** A small **DB-persisted step runner on Celery**:
  - a `workflow_runs` document with step records;
  - one Celery task that advances a run;
  - completed steps are skipped on retry.
- **Option (b):** LangGraph `StateGraph` with a MongoDB checkpointer, as in Recruitment Service.
- **Why (a):**
  - Our workflows are deterministic pipelines with human-approval gaps measured in days.
  - Business state must live in domain collections anyway.
  - Recruitment Service's checkpoint resume is not actually used: `get_resume_checkpoint_id` in `src/services/agent/utils.py` has no callers, and every run starts fresh on a reused thread id.
  - Step status in our own collection is easier to query, test, retry and expose in the UI.
- **Where LangGraph still fits:** a bounded *intra-step* loop (tailor → validate → revise) can use it later if the loop grows beyond plain code.
- **Trade-off:** we write about 300–500 lines of engine code instead of using a framework. In exchange the engine is explicit and fully owned.

#### D7. LLM providers, models and client library

> **RESOLVED 2026-11-24:** OpenAI is the target provider, with India data handling. The model list will follow once API keys are purchased. Until then an Ollama open-source model is the configured default and fallback. Provider and model are pure configuration (`workers.yaml`), so switching to OpenAI needs no code change.
- **Needed from you:**
  - the provider shortlist;
  - whether you have zero-data-retention or no-training contract terms;
  - any region requirements.
- **Recommendation:**
  - Keep **LangChain chat models** as the provider abstraction. The team knows it, and Recruitment Service's `LLMFactory` (`src/core/llm/factory.py`) and per-provider structured-output strategy (`src/agents/factory.py::_resolve_response_format`) are proven.
  - Do **not** adopt `deepagents` until a worker genuinely needs tool-using sub-agents. None of the Phase 1–6 workers do.
- **Model ids:** never written into code. They live in `src/configs/workers.yaml`, chosen per worker after a small evaluation (task A-06).

#### D8. Guardrail depth and PII exposure to LLMs

> **RESOLVED 2026-11-24:** option (a), structural defences, with no ML classifiers initially. Masking behaviour confirmed (fail closed; pause if the name is unknown; over-masking accepted).
- **Option (a), recommended:** Structural defences first:
  - Untrusted content is wrapped in delimited data blocks.
  - Workers have no tools and cannot cause side effects.
  - Outputs are schema-constrained.
  - Generated claims are validated against facts.
  - Lightweight heuristics flag zero-width characters and instruction-like patterns.
  - **Contact PII is never sent to LLMs**, because contact fields are filled deterministically. Resume text sent to `resume_analyzer` is always masked first. The masked identifiers are name, emails, phone numbers and URLs, and masking fails closed (A10, security-design §5).
- **Option (b):** Also run ML classifiers: Recruitment Service's DeBERTa injection detector and Presidio PII scanner.
- **Why (a) first:** (b) adds torch, transformers, spaCy and Presidio to a worker image. Recruitment Service needs a dedicated worker image for exactly this reason (`pyproject.toml` `worker` dependency group). It also only classifies the first 512 tokens, per `injection_detector.py`. Revisit after measuring real abuse.
- **Malware scanning:** decide whether to add a ClamAV sidecar for uploads. Recommended for the public launch, optional for the pilot.

### Group C — blocks later phases (can be decided while Phases 0–3 proceed)

#### D9. Initial job sources (Phase 4)

> **RESOLVED 2026-11-24:** see CLAUDE.md §19, item 9. India first, plus international remote roles open to India. Sources: Greenhouse, Lever and Ashby public boards, the Adzuna API, LinkedIn, Indeed and Naukri **only through authorised integrations**, company career pages where automated access is permitted, and pasted JDs and URLs as a fallback. No unpermitted scraping.
- **Candidate sources to evaluate:**
  - Public job-board APIs that ATS vendors expose for published postings (Greenhouse job board, Lever postings, Ashby job board).
  - Aggregator APIs with commercial terms (Adzuna and others).
  - Manual job entry by the candidate (pasted JD or URL).
- **Recommendation:** Start with **manual job entry** (no legal risk, needed for ATS analysis in Phase 3 anyway) plus **one or two documented public APIs**.
- **Needed from you:** the target markets (country), and legal review of each source's terms. **No HTML scraping of job boards without explicit approval.**

#### D10. Application automation scope (Phase 7)

> **RESOLVED 2026-11-24:** Track C first (packet including a **cover letter**), then Track B as a browser extension, then Track A only through official or authorised APIs. Server-side browser automation is out of scope. See CLAUDE.md §19, item 10.
- **Facts to weigh:** ATS vendors generally expose application submission through employer-held API keys, not candidate credentials. Fully automated submission (Track A) is therefore likely infeasible for most jobs without a partnership.
- **Recommendation:**
  - Ship **Track C** (prepared application packet) first.
  - Then **Track B** (assisted fill). Its technology is a decision in itself: a browser extension where the candidate is present, or server-side Playwright. The extension is recommended because it keeps the candidate in control and avoids credential handling.
  - **Track A** only per ATS, where a permitted interface exists.

#### D11. Data retention periods

> **RESOLVED 2026-11-24, REVISED 2026-12-10:** see CLAUDE.md §19, item 11. It applies to MongoDB (including GridFS-stored files, per D5), the Celery broker's results store wherever that ends up living (D6), and temporary files (there is no MySQL, MinIO or GCS).
Proposed defaults, for your approval:

| Data | Proposed retention |
|---|---|
| Raw uploaded resumes | Life of the account; deletable by the candidate |
| Worker run inputs and outputs | 90 days, then keep metadata only |
| Email message metadata | Life of the linked application |
| Email bodies | Not stored |
| Audit log | 1 year |
| Deleted accounts | Hard-purged within 30 days |

#### D12. Gmail integration launch (Phase 8)

> **STILL OPEN.** Not needed until Phase 8.
- `gmail.readonly` is a Google **restricted scope**. A public production app needs OAuth verification and an annual third-party security assessment.
- **Decide:** whether to accept that cost, or use a narrower approach (the candidate forwards emails to a platform inbox, or tracks manually) for the first release.

#### D13. Frontend hosting and data region (added 2026-12-10)

> **RESOLVED 2026-12-10:** local-only. No cloud deployment (CLAUDE.md §19.14). MongoDB runs locally (not Atlas), Streamlit runs locally (not Streamlit Community Cloud) for 2–3 known users on the same machine or local network, and the FastAPI backend binds to localhost or the local network only. The US-hosting-vs-India-data-handling tension the CareerPilot AI plan raised does not apply while nothing leaves the local machine.
- **Consequence:** no TLS/HSTS requirement for the pilot (§8 of [security-design.md](../architecture/security-design.md) assumed "production" TLS everywhere; for local-only use, that's relevant again only if this is ever exposed beyond localhost). No signed-URL or CDN concerns for file downloads (moot anyway after D5's move to GridFS). Deployment tasks in the roadmap's later phases (containerised deploy, CI/CD) are **not required** to reach a usable local tool — `docker-compose.yml` + `docker-compose.infra.yml` run on the candidate's own machine.
- **Not yet decided:** whether the Streamlit frontend code lives in this repository or a separate one. CLAUDE.md §19.13 keeps this repository backend-and-workers-only; a Streamlit app that only calls the local API can live anywhere, including a `frontend/` folder outside `src/` in this same repo for convenience.
- **Revisit if:** the tool is ever used by people outside the local network, or moved off the owner's machine.

---

## 4. Risk register

| # | Risk | Area | Likelihood / Impact | Mitigation |
|---|---|---|---|---|
| K1 | Uploads (any DOCX layout) are segmented wrongly, or the AI analyzer fabricates or paraphrases values. | Resume parsing | High / High | Every AI value must cite a verbatim source span, and code drops any span that fails the substring check. Non-verbatim values become `AI_INFERENCE`, which is excluded from resumes. Disagreements between AI and deterministic extraction are material. Low confidence makes a value material, so the candidate must confirm it. Unmapped text is listed, never silently dropped. There is an eval set of varied real-world DOCX layouts (R-18). |
| K19 | Identifier masking misses a name variant, or masks ordinary words. | Privacy | Medium / High | Names come from two sources: the account profile and deterministic detection. Whole-word, case-insensitive token masking is used. A fail-closed verification scan runs before every call. Over-masking is accepted, because identifier facts never come from AI output. If no name is identified, the workflow pauses for the candidate to confirm it. Unit tests cover name variants, initials, hyphenated names and names that are common words. |
| K20 | Education dates in template v2 are aligned with spaces in the file. | Template | — | **Resolved (2026-11-24):** template unchanged; generator uses one tab at the defined 7.0 in stop; validated like experience dates. |
| K2 | Some DOCX content is hard to reach: text boxes, content controls, tracked changes, fields, or text only in images. | Extraction limits | Medium / Medium | The DOCX extractor reads text boxes and tables, and detects `w:sdt`, `w:ins`/`w:del` and `w:fldSimple`, adding a warning. A DOCX with no extractable text is rejected with a clear message. Recruitment Service's extractor already shows how to find `w:txbxContent` via XPath (`src/data_processors/extractors/docx.py`). |
| K3 | Regenerated DOCX loses formatting, for example numbering restarts, run formatting is lost, or a date wraps away from its right tab. Clipping and real page breaks cannot be verified without rendering. | DOCX generation | Medium / High | Prototype paragraphs are located by the verified layout map (the template has no styles). Each is cloned with only its run text replaced, keeping `pPr` and `rPr` intact. A structural validator compares every paragraph's run formatting, tabs and numbering with its prototype. Every generated document gets a round-trip re-extraction. Heuristic width and page estimates produce warnings. Reports state `visual_validation: not_performed` until H-06. |
| K4 | "ATS-friendly" is treated as a guarantee. | ATS | Medium / Medium | Rules are configurable and cite their rationale. UI and API wording says "compatibility guidance". Never return a pass/fail claim about a specific employer ATS. |
| K5 | LLM hallucinates skills, metrics or titles during tailoring. | AI | High / High | R3 (identity fields are copied by code). Every bullet must cite fact IDs. A deterministic validator checks numbers, skills and tense against the cited facts. An LLM entailment check runs second. On failure the system reverts to the original fact wording, never ships the unvalidated text. The candidate approves before use. |
| K6 | AI-inferred data reaches a resume, or extracted data is presented as verified. | Data consistency | Medium / High | `verification_status` can become `confirmed` only through a candidate action endpoint, never from a worker. A single `is_resume_eligible()` function implements A4. Snapshots include only eligible facts and keep their categories. A schema test forbids labelling `RESUME_EXTRACTION` facts as verified. A unit test asserts that no worker code path writes `confirmed`. |
| K7 | Concurrent edits to the Fact Base (two tabs, or a re-upload during review). | Data consistency | Medium / Medium | Optimistic concurrency on the working document (a `revision` integer checked in the update filter). Re-upload *merges*, never overwrites confirmed facts. This generalises Recruitment Service's "extracted never clobbers manual" rule (`CandidateRepository.update_identity(overwrite=False)`). |
| K8 | Model cost grows with candidates × jobs. | Cost | High / Medium | JD analysis cached per job (R9). Eligibility filters before any LLM call. A daily per-candidate token budget enforced with a MongoDB-based counter (or Redis, once/if it's introduced for the Celery broker — D6). Batch limits per run. Cost is recorded on every worker run. Smaller models for classification workers. |
| K9 | Job sources change format, rate-limit us or revoke access. | Job discovery | High / Medium | One adapter per source with contract tests on recorded fixtures. A per-source circuit breaker and backoff. Source health recorded per run. A failure of one source never fails the discovery workflow. |
| K10 | Application automation violates platform terms or submits duplicates. | Automation | Medium / High | Track C/B first (D10). Unique (candidate, job) application index. Submission requires an approval record that matches the exact resume version and answers. Adapters are allow-listed per ATS. No CAPTCHA or authentication bypass, ever. |
| K11 | Prompt injection via JDs, emails or resumes alters behaviour (e.g. an email that "marks application as offer"). | Security | Medium / High | Untrusted-content wrapping. No tools on workers. Outputs only *propose* state transitions, which the state machine validates. Low-confidence or high-impact transitions (offer, rejection) require candidate confirmation. |
| K12 | PII leakage through logs, LLM providers or error messages. | Security | Medium / High | structlog redaction processor with a deny-list of keys. No prompt or response bodies in logs. Contact fields excluded from LLM inputs. Provider data-processing terms (D7). Error envelope never includes exception text. |
| K13 | Worker crash mid-step leaves state stuck as RUNNING. | Workflow recovery | Medium / Medium | Owner-before-dispatch task IDs plus a supersede guard. A stale-run sweep using live task IDs from `inspect().active()`. Celery `acks_late` plus `visibility_timeout`. Recruitment Service solved each of these and documents why (`src/worker/tasks.py::_is_superseded`, `src/worker/poller_tasks.py::_should_reclaim`). |
| K14 | Duplicate jobs across sources inflate matches and cost. | Data quality | High / Low | Two-level dedup: an exact key (normalised company + title + location) and near-duplicate detection on description content hash and shingles. A canonical `jobs` record with many `job_postings`. |
| K15 | Gmail scope verification delays Phase 8. | Integration | High / Medium | Decide D12 early. Build manual status tracking first (TR-01) so tracking delivers value without Gmail. |
| K16 | Over-engineering the worker framework before real workers exist. | Architecture | Medium / Medium | Phase 2 builds only what Phase 3's first two workers need. Further features (fallback models, shared rate limiter, live progress events) are separate, later tasks. |
| K17 | The existing `.claude/skills` in project-hum reference another codebase (apprentices, LiveKit, `tests/api/` paths). | Process | High / Low | Adapt the skills to this project's paths after approval of the structure (task F-00). They are guidance files, so this is outside application code. |
| K18 | The approved template file is modified, replaced or recreated by accident. | Template integrity | Low / High | The SHA-256 and the layout signature are verified on load, and a mismatch is a startup error. No code writes to `assets/templates/`. A session-scoped test asserts the checksum is unchanged after the test suite runs. Any revision is a new versioned file approved by the product owner (CLAUDE.md §18.1). |

---

## 5. Assumptions made in this blueprint (please confirm or correct)

1. The frontend is a separate application (decided 2026-12-10 as Streamlit; CLAUDE.md §19.13) consuming this API. This repo is backend plus workers only, as in Recruitment Service.
2. English-language resumes and job descriptions for the first release.
3. A first-release scale of thousands of candidates and up to hundreds of thousands of job postings. Under this assumption a single MongoDB replica set is sufficient; whether a Redis instance is also needed depends on when the Celery broker decision (D6) actually requires one.
4. Candidates are adults who consent to processing of their data by the AI providers you choose.
5. No employer-side features. Employers are never users of this platform.
6. Uploads are DOCX only (A8, confirmed 2026-11-24; reconfirmed 2026-12-10 against the CareerPilot AI plan's proposal to also accept PDF).
