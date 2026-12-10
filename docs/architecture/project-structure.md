# Proposed Project Structure

**Status:** DRAFT, awaiting review. This is the target layout. Folders are created only when the task that first needs them begins; nothing is scaffolded ahead of time.

The layout is layer-first, consistent with Recruitment Service and with the existing `project-hum/.claude/skills` (decision R1).

---

## 1. Directory tree

```text
project-hum/
├── CLAUDE.md
├── README.md
├── pyproject.toml                  # uv, Python 3.13, ruff, mypy, pytest config
├── uv.lock
├── .env.example                    # every setting documented; no real values
├── Dockerfile                      # single app image (api / workers / beat by command)
├── docker-compose.yml              # api, workers, beat
├── docker-compose.infra.yml        # mongo (replica set), mongo-test — separate project; redis is added here only when a Celery broker is actually needed (D6)
├── assets/
│   └── templates/
│       └── jobpilot-resume-template.docx   # APPROVED canonical template v2 (CLAUDE.md §18.1) — read-only, checksum-verified, never regenerated
├── docs/
│   ├── architecture/               # this blueprint
│   ├── implementation/
│   └── decisions/                  # ADRs once approved (adr-0001-database.md …)
├── src/
│   ├── main.py                     # create_app(): middleware, handlers, routers, lifespan
│   ├── core/
│   │   ├── config/                 # settings.py (get_settings), sections: app, mongo, storage (GridFS), auth, llm, celery, security; a redis section is added only once a Celery broker needs it (D6)
│   │   ├── container.py            # typed AppContainer: builds repositories → services; lifespan wiring
│   │   ├── logging.py              # structlog config + PII redaction processor
│   │   ├── exceptions.py           # DomainError hierarchy + ErrorCode (no HTTP)
│   │   ├── security/               # auth_verifier.py, principal.py, crypto.py (MultiFernet), signing.py (HMAC), safe_http.py (SSRF-safe client)
│   │   ├── storage/                # protocol.py (StorageBackend), local.py, gridfs.py (D5)
│   │   ├── llm/                    # factory.py (ChatModelFactory), usage.py, pricing.py, rate_limit.py
│   │   └── time.py                 # utc_now(), PartialDate
│   ├── database/
│   │   ├── mongo.py                # client lifecycle, get_database()
│   │   ├── indexes.py              # ensure_indexes() over registered repositories (safe_create_index)
│   │   └── migrations/             # runner.py + m0001_*.py … (ledger: schema_migrations)
│   ├── schemas/                    # domain models shared across layers (Pydantic)
│   │   ├── common.py               # ObjectIdStr, Page[T], Cursor, Money, PartialDate
│   │   ├── fact_base.py            # Fact, Provenance, VerificationStatus, FactKind …
│   │   ├── resume.py               # ParsedResume, ResumeContent, ValidationIssue, ResumeVersion
│   │   ├── job.py                  # NormalizedJob, Job, JobPosting, JDAnalysis
│   │   ├── matching.py             # EligibilityResult, MatchAssessment, Score
│   │   ├── application.py          # Application, ApplicationStatus, Answer
│   │   ├── workflow.py             # WorkflowRun, StepRun, ErrorCategory
│   │   └── workers/                # per-worker Input/Output models (jd_analysis.py, tailoring.py …)
│   ├── repositories/
│   │   ├── base.py                 # BaseRepository[T], OwnedRepository[T] (mandatory candidate_id)
│   │   ├── search.py               # escaped prefix-search filter
│   │   └── <entity>.py             # candidates.py, fact_bases.py, resume_documents.py, jobs.py, …
│   ├── documents/                  # deterministic document code (no I/O beyond bytes)
│   │   ├── upload_validation.py    # DOCX + PDF checks
│   │   ├── extraction/             # docx.py → SourceDocument (DOCX-only uploads)
│   │   ├── template_spec.py        # layout signature + checksum of the approved template (read from assets/, never written)
│   │   ├── template_parser.py      # direct-formatting parser: round-trip validation + template-layout uploads
│   │   ├── normalization.py        # dates, contacts, URLs, skills
│   │   ├── renderer.py             # populates the approved template
│   │   ├── structural_validator.py # fonts, sizes, margins, order, bullets, date tabs
│   │   └── round_trip.py
│   ├── services/
│   │   ├── candidates/             # profile, preferences, consents
│   │   ├── resume/                 # upload acceptance, validation_rules.py, versions
│   │   ├── fact_base/              # service.py, builder.py (merge), snapshots.py
│   │   ├── ats/                    # rule_engine.py, keyword_coverage.py, service.py
│   │   ├── jobs/                   # normalization.py, deduplication.py, service.py
│   │   ├── matching/               # eligibility.py, scoring.py, explanation.py, service.py
│   │   ├── tailoring/              # content_selection.py, fact_validator.py, service.py
│   │   ├── applications/           # state_machine.py, approval.py, form_mapping.py, packets.py, service.py
│   │   ├── tracking/               # email_association.py, service.py
│   │   ├── workflows/              # WorkflowService (start/get/retry) — façade over orchestration
│   │   ├── audit/
│   │   └── account/                # export.py, purge.py
│   ├── orchestration/
│   │   ├── engine.py               # WorkflowEngine.advance(), supersede guard, step persistence
│   │   ├── definitions.py          # WorkflowDefinition, Step, RetryPolicy, Wait
│   │   ├── errors.py               # error category → user message
│   │   └── workflows/              # resume_ingestion.py, base_resume_render.py, ats_analysis.py,
│   │                               # job_discovery.py, job_matching.py, resume_tailoring.py,
│   │                               # application_preparation.py, application_submission.py, email_sync.py
│   ├── ai_workers/
│   │   ├── base.py  runner.py  registry.py  errors.py  untrusted.py
│   │   └── jd_analyzer.py  ats_content_reviewer.py  job_matcher.py  resume_tailor.py
│   │       factual_consistency_checker.py  answer_preparer.py  email_classifier.py
│   ├── prompts/
│   │   └── <worker_name>/v1/system.md, user.md
│   ├── integrations/
│   │   ├── job_sources/            # base.py (JobSourceAdapter protocol), registry.py, <source>.py
│   │   ├── ats/                    # base.py (ATSAdapter protocol), detection.py, <vendor>.py
│   │   └── gmail/                  # oauth.py, client.py, prefilter.py
│   ├── configs/                    # non-secret registries (YAML)
│   │   ├── workers.yaml  providers.yaml  model_pricing.yaml
│   │   ├── ats_rules.yaml  matching.yaml  eligibility.yaml
│   │   └── skills_aliases.yaml
│   ├── api/
│   │   ├── router.py               # mounts v1
│   │   ├── exception_handlers.py   # DomainError → envelope; validation; fallback 500
│   │   ├── middleware/             # request_context.py (request id, correlation id), rate_limit.py
│   │   ├── shared/                 # auth.py (CurrentCandidate, AdminPrincipal, Public), pagination.py, responses.py
│   │   └── v1/
│   │       ├── router.py
│   │       └── <domain>/routes.py, schemas.py, dependencies.py
│   │           # me (profile, preferences), resume_documents, fact_base, resume_versions, ats_reports,
│   │           # jobs, matches, applications, answers, integrations, workflow_runs, account, admin
│   └── tasks/                      # Celery entry points (thin)
│       ├── celery_app.py           # config, queues, per-child init, time limits
│       ├── workflow_tasks.py       # advance_workflow(run_id)
│       ├── maintenance_tasks.py    # stale-run sweep, retention, availability checks
│       └── schedules.py            # beat schedule
└── tests/
    ├── conftest.py                 # settings override via get_settings.cache_clear(); no import-order hacks
    ├── support/                    # fake_llm.py (FakeChatModel), docx_builder.py, factories.py, fake_storage.py
    ├── unit/                       # mirrors src/
    ├── integration/                # real Mongo (and the Celery broker, once one exists — marker: integration)
    ├── contract/                   # job-source & ATS adapters against recorded fixtures
    └── evals/                      # golden sets per AI worker (marker: eval; not in default run)
```

---

## 2. Folder responsibilities

| Folder | Responsibility | Typical files | Depends on | Depended on by |
|---|---|---|---|---|
| `src/core/config` | Typed settings from the environment, built lazily | `settings.py` | — | everything |
| `src/core/container.py` | Builds the object graph once per process (API and each worker). Replaces string-keyed `app.state` dictionaries. | `AppContainer` | config, database, repositories, services | `main.py`, `tasks/celery_app.py`, API dependencies |
| `src/core/exceptions.py` | Domain errors with stable codes, no HTTP | `DomainError`, `NotFound`, `Conflict`, `ValidationFailed`, `ErrorCode` | — | services, repositories, API handlers |
| `src/core/security` | Auth verification, crypto, signing, SSRF-safe HTTP | see tree | config | API, integrations |
| `src/core/storage` | Object storage behind a protocol | `protocol.py`, `local.py` | config | services (resume, applications, account) |
| `src/core/llm` | The only place chat models are built; usage and pricing; provider rate limiting | `factory.py` | config, configs YAML | `ai_workers/runner.py` |
| `src/database` | MongoDB client lifecycle, index creation, migrations | `mongo.py`, `indexes.py`, `migrations/` | config | repositories, container |
| `src/schemas` | Domain and worker data models shared across layers. API request/response models are **not** here; they live with the routes. | see tree | — | all layers |
| `src/repositories` | Persistence only. Owner-scoped. Return typed models. | `base.py`, `<entity>.py` | database, schemas, `core/exceptions` | services, orchestration steps |
| `src/documents` | Deterministic upload validation, DOCX extraction, template-layout parsing, pre-structuring, normalisation, rendering from the approved template, structural validation, round trip | see tree | schemas, python-docx (added in its first task) | services, orchestration steps |
| `assets/templates/` | Approved, versioned binary templates. **Read-only**: no code writes here; a new template is a new versioned file approved by the product owner | `jobpilot-resume-template.docx` (v2) | — | `documents/template_spec.py`, `documents/renderer.py` (via `TEMPLATE_PATH` setting) |
| `src/services` | Business rules and state transitions; starts workflows; never imports FastAPI | `<domain>/service.py` + pure helper modules | repositories, documents, storage, `workflows` façade | API, orchestration steps |
| `src/orchestration` | Workflow definitions, step runner, retries, resume, sweep | `engine.py`, `workflows/*` | services, ai_workers, repositories | `tasks/`, `services/workflows` |
| `src/ai_workers` | LLM workers (pure input → output), runner, registry | see tree | `core/llm`, prompts, configs, `schemas/workers` | orchestration steps only |
| `src/prompts` | Versioned prompt text | `system.md`, `user.md` | — | `ai_workers` |
| `src/integrations` | External systems behind protocols; return data, never write the database | adapters | `core/security/safe_http`, config | services, orchestration steps |
| `src/configs` | Non-secret YAML registries, validated at startup | see tree | — | `core/llm`, services (ATS, matching), registry |
| `src/api` | HTTP edge: routes, schemas, auth dependencies, error mapping, middleware | see tree | services, `core` | `main.py` |
| `src/tasks` | Celery app and thin task functions | see tree | container, orchestration | Celery workers and beat |
| `tests/support` | Shared test doubles and builders | `fake_llm.py`, `docx_builder.py` | src | all tests |

### Dependency rules

These are enforced by review, and later by `import-linter` if it is adopted:

```
api → services → (repositories | documents | integrations | services/workflows)
orchestration → services, ai_workers, repositories, documents, integrations
ai_workers → core/llm, schemas, prompts, configs          (never repositories/services)
documents → schemas                                        (never repositories/services)
repositories → database, schemas, core/exceptions          (never services)
core → (nothing in src except schemas/common)
```

---

## 3. Differences from Recruitment Service, and why

| Recruitment Service | project-hum | Reason |
|---|---|---|
| `src/worker/` (Celery) | `src/tasks/` | "Worker" now means an AI worker. Avoids the ambiguity. |
| `src/agents/` + `src/graphs/` | `src/ai_workers/` + `src/orchestration/` | Workers are pure functions. Orchestration is our own engine (D6). |
| Prompts in `src/configs/agents.yaml` | `src/prompts/<worker>/v<N>/` | Versioned and diffable, separate from runtime config. |
| `src/data_processors/extractors/` | `src/documents/` | The scope covers upload validation, DOCX extraction, template-layout parsing, rendering from the approved template and structural validation. |
| `src/assets/jd_template.docx` (served as a download) | `assets/templates/jobpilot-resume-template.docx` at the repository root | The template is a canonical, versioned asset rather than source code. It sits outside `src/` and is loaded read-only through `TEMPLATE_PATH`, with checksum verification. |
| `src/api/exceptions.py` (HTTP errors imported by services) | `src/core/exceptions.py` + `src/api/exception_handlers.py` | Keeps the domain layer free of HTTP. |
| `src/core/lifecycle.py::AppContext` + `app.state.domain["..."]` | `src/core/container.py::AppContainer` with typed attributes | Type safety; less string-keyed lookup. |
| `src/core/tenancy/*`, `TenantScopedRepository` | `OwnedRepository` | B2C ownership replaces database-per-tenant (D1). |
| `src/repositories/domain/` | `src/repositories/` (flat) | One level less nesting; the base files sit next to the entity files. **If you prefer to match the existing project-hum skills exactly, keep `repositories/domain/`.** This is a cosmetic choice; see task F-00. |
| Empty `api/filters`, `api/validators`, `schemas/common` | Not created | Folders are created when they are needed. |

---

## 4. Note on the existing `.claude/skills`

The three skills in `project-hum/.claude/skills/` (`api-development-standards`, `reuse-before-build`, `mandatory-feature-testing`) are useful. However, they reference paths and domains from a different codebase, for example:
- `src/api/v1/<domain>/`
- `ProfileRepository`
- "apprentices"
- `tests/livekit_agent/`
- `tests/api/test_interviewer_routes.py`

Task **F-00** in the roadmap updates their paths and examples to this structure once it is approved. This plan does not change them.
