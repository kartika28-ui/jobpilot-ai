# System Architecture

Status: DRAFT — awaiting review. Open decisions are marked **[Dn]** and are defined in [technical-decisions.md](../implementation/technical-decisions.md).

Companion documents:
- [agent-architecture.md](agent-architecture.md) — AI workers and orchestration
- [resume-processing.md](resume-processing.md) — DOCX upload (any layout) → deterministic + masked AI analysis → Fact Base → DOCX from the approved template
- [database-design.md](database-design.md) — collections, indexes and versioning
- [security-design.md](security-design.md)
- [project-structure.md](project-structure.md)

---

## 1. Requirements baseline

### 1.1 Business objective

The platform helps a **candidate** run their job search. It:
- keeps a verified, structured record of who the candidate is (the Fact Base);
- finds and ranks relevant jobs;
- produces job-specific resumes that never misstate facts;
- prepares or assists applications;
- tracks outcomes.

The candidate stays in control. Every irreversible or outward-facing action needs their authorisation.

### 1.2 Functional modules

| # | Module | Core capability | Main source in CLAUDE.md |
|---|---|---|---|
| M1 | Candidate Profile | Profile, preferences, answer bank | §2.1 |
| M2 | Resume Processing | **DOCX-only** upload (any layout), validation, deterministic extraction **and** masked AI analysis of every upload with reconciliation, generation from the approved template (`assets/templates/jobpilot-resume-template.docx`, v2), versions | §2.2, §4, §4.5, §18 |
| M3 | Candidate Fact Base | Authoritative facts with provenance and verification | §4.3 |
| M4 | ATS Resume Analysis | General compatibility rules and job-specific alignment | §2.3, §5 |
| M5 | Job Discovery | Source adapters, normalisation, deduplication, availability | §2.4, §6 |
| M6 | Job Matching | Deterministic eligibility, then AI matching with an explainable score | §2.5, §7 |
| M7 | Resume Tailoring | Fact-grounded tailored content, validation, DOCX output, match report | §2.6, §8 |
| M8 | Application Engine | Tracks A, B and C; form mapping; answers; approvals | §2.7, §9 |
| M9 | Application Tracking | State machine, history, Gmail classification | §2.8, §10 |
| X1 | Orchestration | Persistent, idempotent, resumable workflows | §3.1, §13 |
| X2 | AI Worker Framework | Model registry, prompts, I/O schemas, validation, cost | §3, §12 |
| X3 | Security and Privacy | Authentication, authorization, isolation, PII, injection, retention, audit | §11 |

### 1.3 End-to-end data flow

```
 Candidate ──upload resume──► Resume Processing ──facts──► Fact Base (working) ──review/confirm──► Approved Fact Base snapshot vN
                                                                                                        │
 Job Sources ──adapters──► Normalise ──► Dedupe ──► Jobs ──► JD Analysis (once per job)                 │
                                                              │                                         │
                                                              ▼                                         ▼
                                            Eligibility rules (deterministic) ──pass──► Job Matching worker ──► Match (score + evidence)
                                                                                                        │
                                                                    candidate shortlists ◄──────────────┘
                                                                              │
                                                                              ▼
                                         Resume Tailoring (content) → Fact validation → DOCX render → round-trip check → ATS re-check
                                                                              │
                                                                   Tailored resume version (awaiting approval)
                                                                              │
                                                                              ▼
                                         Application: answers + packet (C) / assisted fill (B) / adapter submit (A)
                                                                              │ approval
                                                                              ▼
                                         Application record ◄── status updates ◄── Email classification (Gmail, opt-in)
```

### 1.4 Classification of requirements

| Category | Items |
|---|---|
| **Established** (CLAUDE.md) | E1–E17 in [technical-decisions.md §1](../implementation/technical-decisions.md#1-established-decisions-from-claudemd) |
| **Recommended** (this blueprint) | R1–R11 in [technical-decisions.md §2](../implementation/technical-decisions.md#2-recommended-decisions-with-reasoning) |
| **Approved** (2026-11-24) | Resume template, typography, placement, verification policy, upload policy, validation scope and template location: CLAUDE.md §4 and §18; summarised as A1–A7 in [technical-decisions.md §0](../implementation/technical-decisions.md#0-approved-decisions) |
| **Open** | D1–D3 and D5–D12 in [technical-decisions.md §3](../implementation/technical-decisions.md#3-open-decisions-requiring-approval). D4 is resolved by the approved decisions. |
| **Future enhancement** | Visual validation and PDF export (CLAUDE.md §18.13; roadmap H-06) |

---

## 2. System architecture (4.1)

### 2.1 Runtime components

```
                 ┌────────────────────────────── Clients ──────────────────────────────┐
                 │  Streamlit app (separate repo)  Browser extension (Track B, [D10])  │
                 └───────────────┬─────────────────────────────────┬───────────────────┘
                                 │ HTTPS + bearer JWT [D3]         │
                                 ▼                                 ▼
┌──────────────────────────────────────── API service (FastAPI) ────────────────────────────────────────┐
│  api/v1 routers → services → repositories                                                             │
│  • synchronous CRUD, review/approval actions, reads                                                   │
│  • starts workflows (writes workflow_run, dispatches Celery task) — never runs LLM calls in-request    │
└──────────────┬─────────────────────────────────────┬──────────────────────────────────────────────────┘
               │                                     │
               ▼                                     ▼
       ┌───────────────────────┐          ┌───────────────────────┐
       │  MongoDB [D2]         │◄─────────│  Celery broker [D6]    │
       │  system of record;    │          │  Redis or a lighter    │
       │  files via GridFS     │          │  option — not fixed    │
       │  [D5]; rate/cost      │          │  in advance, chosen    │
       │  counters (Mongo-     │          │  when Phase 1B needs   │
       │  based by default)    │          │  one                  │
       └──────▲────────────────┘          └───────────▲────────────┘
              │                                       │
              │                                       │
┌─────────────┴───────────────────── Celery workers (same codebase, role per queue) ───────────────────────┐
│  queue "documents"  : validation, extraction, template parsing, rendering (CPU, no LLM)               │
│  queue "ai"         : workflow steps that call AI workers (I/O-bound, rate-limited)                   │
│  queue "discovery"  : source adapters, normalisation, dedup                                           │
│  queue "integrations": Gmail sync, ATS adapters                                                       │
│  beat               : discovery schedule, stale-run sweep, retention jobs, availability checks        │
└────────────────────────────────────────────────────────┬──────────────────────────────────────────────┘
                                                         │
                                       ┌─────────────────┴──────────────────┐
                                       ▼                                    ▼
                              LLM providers [D7]              External: job source APIs [D9], ATS [D10], Gmail [D12]
```

### 2.2 Design principles applied

1. **The API never calls an LLM inside a request.**
   - Recruitment Service runs assessments synchronously in `POST /v1/assessments` as well as through Celery, which gives it two execution paths with different guarantees.
   - Here, every AI call goes through a workflow step.
2. **One execution path per workflow:** the API writes a `workflow_run`, then dispatches a Celery task, then the engine advances the steps.
3. **Deterministic first.**
   - Validation, parsing, eligibility, deduplication, rendering, state transitions and scoring are all plain code.
   - LLMs are used only for language judgement or generation (see [agent-architecture.md §2](agent-architecture.md)).
4. **Facts flow one way.**
   - Workers *read* approved snapshots and write *proposals*: inferred facts, suggestions, matches and drafts.
   - Only candidate actions confirm facts or approve outputs.
5. **Every candidate-owned record carries `candidate_id`.** Repositories enforce this boundary.
6. **Idempotency by construction.**
   - Natural unique keys: one application per (candidate, job), one posting per (source, external ID), one match per (candidate, job).
   - Workflow `idempotency_key`.
   - Owner-before-dispatch task IDs.

### 2.3 Key end-to-end workflows

| Workflow | Trigger | Steps (D = deterministic, AI = LLM worker) | Ends in |
|---|---|---|---|
| `resume_ingestion` | Candidate uploads a DOCX resume (any layout) | D validate file → D extract → D template-layout parser + template conformance check **or** D pre-structuring → D identifier masking (fail closed) → AI resume_analyzer (masked text) → D source-span validation + normalisation → D reconciliation (AI vs deterministic) → D identifier merge → D validation rules → D merge into Fact Base | Fact Base `AWAITING_REVIEW` with a clarification list |
| `fact_base_approval` | Candidate approves (synchronous API, no workflow) | D check the required checklist and that no error issues remain → D write snapshot vN of **resume-eligible** facts (CLAUDE.md §18.3) → D render base resume (enqueued) | Snapshot + base resume version |
| `base_resume_render` | Snapshot created | D render from the approved template → D structural DOCX validation → D re-extract + round-trip compare → D heuristic layout warnings → D general ATS rules (visual validation: future enhancement) | Resume version `READY` |
| `ats_analysis` | Candidate requests, optionally with a job | D general rules → AI jd_analyzer (if job not analysed) → D keyword coverage → AI ats_content_reviewer | ATS report |
| `job_discovery` | Beat schedule or manual | Per source: D fetch → D normalise → D dedupe → D upsert → AI jd_analyzer (new jobs, batched) | New or updated jobs |
| `job_matching` | New jobs, new snapshot, or preference change | D eligibility → AI job_matcher (eligible only, budgeted) → D score → D explanation | Matches |
| `resume_tailoring` | Candidate requests for a job | D select content → AI resume_tailor → D fact validator → AI factual_consistency_checker → (revise ≤ 2) → D render → D round-trip → D ATS re-check → D match report | Tailored version `AWAITING_APPROVAL` |
| `application_preparation` | Candidate starts an application | D resolve ATS / track → D map fields → AI answer_preparer (unknown questions) → D missing-info check → D packet | Application `AWAITING_APPROVAL` |
| `application_submission` | Candidate approves (Track A only) | D verify approval hash → D adapter submit → D confirm | `APPLIED` / `FAILED` |
| `email_sync` | Beat or Gmail push | D incremental fetch → D prefilter → AI email_classifier → D associate → D propose status | Status proposals / updates |

---

## 3. Backend architecture (4.2)

### 3.1 Layers and responsibilities

| Layer | Package | Responsibility | May depend on | Must not |
|---|---|---|---|---|
| **API** | `src/api/` | Routes, request/response schemas, auth dependencies, mapping domain errors to the HTTP envelope, pagination parameters | services, `core` | contain business rules, call repositories, call LLMs |
| **Service** | `src/services/<domain>/` | Business rules, state transitions, coordination, starting workflows | repositories, `documents`, orchestration API, `core` | import FastAPI, run LLM calls in a request path |
| **Orchestration** | `src/orchestration/` | Workflow definitions, step runner, run/step state, retries, resume, stale-run sweep | services, `ai_workers`, repositories | hold business rules beyond step ordering |
| **AI workers** | `src/ai_workers/` | One class per worker: input/output schemas, prompt binding, post-validation | `core/llm`, prompts, configs, schemas | touch repositories or change state; workers are pure functions of their input |
| **Deterministic document services** | `src/documents/` | Upload validation, DOCX extraction, template-layout parsing, pre-structuring, normalisation, rendering from the approved template, structural validation, round-trip comparison | `schemas`, python-docx | perform I/O beyond bytes in and bytes out |
| **Data access** | `src/repositories/` | MongoDB queries, indexes, migrations, owner scoping | `database`, `schemas` | contain business logic |
| **Integration** | `src/integrations/` | Job source adapters, ATS adapters, Gmail client, each behind a protocol | `core` (http, storage, crypto) | write to the database directly; adapters return data to services |
| **Configuration** | `src/core/config/`, `src/configs/*.yaml`, `src/prompts/` | Typed settings (environment), worker model registry, ATS rules, prompts | — | contain secrets in YAML |
| **Background entry points** | `src/tasks/` | Thin Celery tasks that call the orchestration engine or services | orchestration, services | contain business logic |

### 3.2 Request path example: confirming a fact

```
PATCH /v1/me/fact-base/facts/{fact_id}        api/v1/fact_base/routes.py
  → CurrentCandidate (auth dependency)         api/shared/auth.py
  → FactBaseService.update_fact(candidate_id, fact_id, change, expected_revision)
       • rule: only candidate actions may set verification_status=confirmed
       • rule: confirmed facts keep history entry {old_value, changed_at, actor}
  → FactBaseRepository.apply_fact_change(candidate_id, revision guard)   (single atomic update_one)
  → AuditService.record("fact.confirmed", ...)
  ← 200 FactResponse  |  409 FACT_BASE_REVISION_CONFLICT  |  404 RESOURCE_NOT_FOUND
```

### 3.3 Workflow path example: uploading a resume

```
POST /v1/me/resume-documents (multipart)                api/v1/resume_documents/routes.py
  → UploadValidator.validate(bytes, filename)          documents/upload_validation.py   (sync, cheap checks)
  → ResumeDocumentService.accept_upload(...)
       1. insert resume_documents row  status=RECEIVED
       2. storage.put(key=generated)                    core/storage
       3. WorkflowService.start("resume_ingestion", subject=document_id, idempotency_key=sha256+candidate)
             → insert workflow_runs (unique idempotency_key) → task_id minted & stored → apply_async(task_id)
       on storage/dispatch failure → mark row FAILED with user-facing reason (compensating write)
  ← 202 {document_id, workflow_run_id}

Celery advance_workflow(run_id)                         tasks/workflow_tasks.py
  → WorkflowEngine.advance(run_id)                      orchestration/engine.py
       supersede guard → next PENDING step → run step → persist step result → next step / WAITING / SUCCEEDED / FAILED

GET /v1/me/workflow-runs/{run_id}  → step-level progress for UI polling
```

### 3.4 Cross-cutting concerns

| Concern | Approach |
|---|---|
| Errors | `core/exceptions` domain hierarchy with a stable `ErrorCode`. The API maps it to `{"success": false, "error": {code, message, details}, "request_id"}`. A generic `RESOURCE_NOT_FOUND`. 500 responses never include exception text. |
| Logging | structlog JSON. Request ID and correlation ID middleware. `workflow_run_id` and `step` are bound inside tasks. A redaction processor removes PII keys. |
| Observability | `workflow_runs` and `worker_runs` give per-step timings, model, prompt version, tokens, cost and error category. Later: queue-depth metrics and a dead-letter view. |
| Pagination | Cursor (keyset) pagination for `jobs`, `job_matches`, `applications` and `email_messages`. Offset pagination is allowed for small per-candidate lists. A generic `Page[T]` response schema. |
| Configuration | `get_settings()` with pydantic-settings. YAML only for non-secret registries (worker models, ATS rules, eligibility defaults, model pricing). |
| Time | Timezone-aware UTC everywhere. Dates on facts use partial-date types (year, or year + month). |

### 3.5 Deployment shape (first release)

| Unit | Image | Notes |
|---|---|---|
| `api` | app image (light) | uvicorn; scaled horizontally |
| `worker-documents` | app image | python-docx only, CPU-bound, concurrency ≈ CPU count |
| `worker-ai` | app image | I/O-bound; concurrency limited by provider rate limits |
| `worker-discovery` / `worker-integrations` | app image | Can share one process at first |
| `beat` | app image | Exactly one instance |
| MongoDB replica set, (Celery broker — [D6, deferred]) | infrastructure compose file (separate project, as in Recruitment Service's `docker-compose.infra.yml`) | A replica set is needed if multi-document transactions are used. Redis is added to this compose file only once Phase 1B actually needs a Celery broker; it is not stood up speculatively. |

A single app image is enough while guardrails stay structural (decision D8). If ML guardrails are adopted, add a heavier image for one worker role only, as Recruitment Service does for its document worker.
