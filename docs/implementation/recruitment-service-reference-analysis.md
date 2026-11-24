# Recruitment Service — Reference Analysis

Status: DRAFT for review. Revised 2026-11-24 for the approved decisions in CLAUDE.md §18: uploads are DOCX only, in any layout. Every upload gets deterministic extraction plus masked AI analysis. Output always comes from the approved template. This was a read-only analysis of `~/Desktop/recruitment-service` at HEAD `ecbd013`. No file in that repository was modified or copied.

All paths below are relative to `~/Desktop/recruitment-service/`. Every cited file, class and function was confirmed to exist in the source. Behavioural claims come from reading the code; tests were **not** executed.

---

## 1. What the Recruitment Service actually is

The project's `README.md` describes a MySQL / SQLAlchemy / Alembic legal-document analyser. **That is out of date.** The code in `src/` is:

| Concern | Actual implementation |
|---|---|
| API | FastAPI. `src/main.py` is a thin entry point; wiring happens in `src/core/lifecycle.py::AppContext`. |
| Database | MongoDB through the pymongo async client, with **one database per tenant** (`src/core/tenancy/*`). |
| AI orchestration | LangGraph graphs (`src/graphs/`) with a MongoDB checkpointer (`langgraph-checkpoint-mongodb`). |
| Agents | LangChain `create_agent` and `deepagents.create_deep_agent`, built by `src/agents/factory.py::AgentFactory`. |
| Model config | `src/configs/agents.yaml` + `src/configs/providers.yaml`, loaded by `src/configs/__init__.py::AgentConfigManager`. |
| Background work | Celery + Redis (`src/worker/`), with separate document, assessment and ai_cost workers. |
| Document extraction | pypdf (layout mode) and python-docx, converted to markdown (`src/data_processors/extractors/`). |
| Guardrails | Presidio PII masking + ProtectAI DeBERTa prompt-injection classifier (`src/core/guardrails/`). |
| Auth | External `recruitment-auth` server; token introspection on every request (`src/services/auth/auth_client.py`). |
| Logging | structlog (`src/utils/logger.py`) + `ObservabilityMiddleware` (request id, trace id). |

Its business purpose — employers screening candidates — is the opposite side of the market from this platform. Its *engineering patterns* are what we reuse.

---

## 2. Comparative architecture analysis

Classification key:
- **Reuse directly** — re-implement the same pattern with only renaming.
- **Reuse with modifications** — the pattern is sound but has defects or coupling that must be fixed.
- **Build new** — nothing suitable exists.
- **Not applicable** — specific to recruitment or to multi-tenancy.

| Area | Recruitment Service implementation | New platform requirement | Reuse strategy | Reason |
|---|---|---|---|---|
| Project directory structure | Layer-first: `src/api/v1/<domain>/{routes,schemas,dependencies}.py`, `src/services/<domain>/`, `src/repositories/domain/`, `src/graphs/`, `src/agents/`, `src/worker/`, `src/core/{config,llm,guardrails,storage,...}`. | Same layering plus AI workers, orchestration, deterministic DOCX services and external integrations. | **Reuse with modifications** | The team knows this layout and the project-hum skills assume it. We add `ai_workers/`, `orchestration/`, `documents/` and `integrations/`. We rename `worker/` to `tasks/` so Celery tasks and AI workers are not confused. We drop the empty `api/filters`, `api/validators` and `schemas/common` folders. |
| Agent architecture | Module-level agent singletons built at import time (`src/agents/recruitment/agents.py`). `AgentFactory.create()` / `create_deep()` add rate limiter, call-limit middleware and the `TimedAgent` wall-clock wrapper. Output is a Pydantic `response_format` via `ToolStrategy` / `ProviderStrategy`. No typed input schema. | Each worker has typed input and output schemas, its own prompt, configurable model, validation, error handling and execution tracking. Most workers need no tools. | **Reuse with modifications** | Keep: `TimedAgent`, the per-provider structured-output strategy (`_resolve_response_format`), and Pydantic outputs with `confidence`. Change: build workers lazily (import-time singletons force the contextvar workaround and make tests patch module paths); add typed **input** models; treat a call-limit stop as an error, because `extract_structured_output` otherwise returns the raw state dict. |
| Orchestration | Three LangGraph graphs (processing, pipeline, recruitment team) routed with `Command(goto=...)`. Fan-out uses `Send` in `static_dispatch`, with no LLM supervisor. `@node_handler` turns failures into `Command(goto=failure_node)`. The checkpointer is used, but resume is never invoked: `get_resume_checkpoint_id` has no callers. Workflow state is stored on the `documents` row. | A central orchestrator with persistent workflow state, idempotent steps, resume from the failed step, worker execution history, and human-approval pauses that can last days. | **Reuse with modifications** (patterns) / **Build new** (engine) | Keep: deterministic routing; owner-before-dispatch task IDs; supersede guard (`src/worker/tasks.py::_is_superseded`); stale-run sweep that checks live task IDs (`src/worker/poller_tasks.py::_should_reclaim`); user-facing failure reasons. Build new: a generic `workflow_runs` record with step state and a step runner (decision D6), because the reference project has no generic run or step record and its resume is not implemented. |
| Prompt management | Prompts are inline in `agents.yaml` next to runtime config. Each graph node builds `user_prompt.format(...)` itself. `version` and `is_enabled` are never read. `prompt_version` is plumbed into cost logs, but no caller ever sets it. | Each worker has its own system prompt, versioned and traceable on every run. | **Reuse with modifications** | Keep YAML-driven selection. Move prompt text into versioned files (`src/prompts/<worker>/v<N>/`). Render prompts in exactly one place (the worker's `build_messages`). Record `prompt_version` on every worker run. Wrap untrusted content in delimited data blocks (the reference project inserts it raw). |
| Model configuration | `AgentConfig.config: Dict[str, Any]` (untyped). Invalid entries are only logged. Per-provider rate limit and output strategy are in `providers.yaml`. `LLMFactory` is the single place that builds models. One `timeout` value means both "per HTTP request" and "whole agent run". There are hard-coded defaults (`gemma3:4b`, Ollama URL) and `os.getenv` calls inside the factory. | Central registry; provider, model, temperature, token limits, timeout and retry configurable per worker without code changes. | **Reuse with modifications** | Keep the `LLMFactory` single choke point and the attached usage callback. Change: a typed `WorkerModelConfig` that fails fast at startup; separate `request_timeout_s` and `run_timeout_s`; explicit `max_attempts`; optional `fallback`; no default model id in code; secrets only from settings. |
| Resume upload | `POST /v1/documents/upload` (`src/api/v1/documents/routes.py`): batch of up to 20 files, per-file partial success, extension and size checks. The row is created first, then the file is stored, then the task is enqueued; storage or enqueue failure is compensated with `mark_upload_failed`. Magic bytes are checked only in the worker. The user filename is embedded in the storage key. No zip-bomb or macro checks. | Single-candidate **DOCX-only** upload (any layout) with type, size and structure validation; secure file handling. | **Reuse with modifications** | Keep: the row → store → enqueue ordering with a compensating failure write; returning 202. Change: magic-byte and OOXML validation at the API edge; zip-bomb, macro and external-relationship checks; storage keys generated by the server; owner = the authenticated candidate. |
| Resume parsing | **No structured resume extraction exists.** `extract_document()` turns DOCX or PDF into markdown. A single LLM agent, `contact_extractor`, extracts five identity fields (`CandidateContactInfo` in `src/schemas/agents/candidate.py`). Skills, experience and education are never stored; assessment agents re-read the masked markdown each time. | Extraction from DOCX uploads in any layout into typed sections with provenance per fact. Deterministic extraction **and** masked AI analysis for every upload, then reconciliation. | **Reuse with modifications** (DOCX traversal techniques, LLM structured-output pattern) / **Build new** (masking, reconciliation, provenance) | The DOCX traversal techniques in `src/data_processors/extractors/docx.py` are relevant. The PDF extractor is not applicable, because uploads are DOCX only. Markdown flattening discards paragraph identity, formatting and hyperlink URLs, so our extractor outputs formatted blocks instead. `contact_extractor` shows the structured-output pattern but validates no source spans, which we must add. The closest match is `src/services/recruitment/jd_parser_service.py::JDParserService`: a deterministic python-docx parser for a fixed JD template, with section-token mapping, list detection through `numPr`, layout validation (rejects tables) and `InvalidTemplateError(reason)`. We reuse that approach for resumes. |
| Structured extraction | LangChain `response_format` with a Pydantic model. Retries cover `ValidationError` and JSON errors (`src/graphs/utils/node_wrapper.py::invoke_with_retry`). The required `confidence` is discarded by `to_dict(..., fields=[...])` in `src/graphs/processing/candidate_nodes.py`. | Structured outputs for every AI worker, validated, with confidence kept. | **Reuse with modifications** | The retry-on-schema-failure idea is valuable. Use a single retry layer, classify errors by exception type (not by matching type-name strings), keep confidence, and validate output against business rules after schema validation. |
| Validation | DeBERTa injection check plus a zero-width character regex before the LLM sees the text. Extracted values are not validated (no format checks); missing fields are accepted silently. | Rule-based validation of extracted data (dates, overlaps, required sections, formats), with each issue reported per field for candidate review. | **Build new** (rules) / **Reuse with modifications** (guardrail ordering) | Keep the ordering: scan untrusted text before any LLM reads it. Resume validation rules do not exist and are deterministic. |
| Data models | Repositories return `Dict[str, Any]`. The `candidates` document embeds an `applications[]` array. Identity is updated in place with no history. There is no provenance, verification status or versioning. | Fact Base with per-fact provenance and verification status, immutable approved snapshots, resume versions, jobs, matches, applications, workflow and worker runs. | **Build new** | Nothing maps across. The one rule worth generalising is "LLM-extracted data never overwrites what a human entered" (`src/repositories/domain/candidate.py::update_identity(overwrite=False)`), which becomes an explicit `verification_status`. |
| Database access | `TenantScopedRepository` (`src/repositories/base.py`) offers only a `db` property; each repository hand-writes serialisation and ObjectId parsing. `safe_create_index` (`src/repositories/index_utils.py`). Migrations are idempotent functions with a marker document. No transactions; atomicity comes from conditional single-document updates. `prefix_search_filter` (`src/repositories/search.py`) builds escaped, anchored, index-friendly regexes. | Typed repositories, mandatory candidate ownership, bounded paginated queries, indexes tied to real queries, migrations. | **Reuse with modifications** | Keep: `safe_create_index`, the migration ledger and advisory-lock idea, conditional atomic updates, `prefix_search_filter`. Change: a typed base repository returning Pydantic models; mandatory `candidate_id` scoping; cursor pagination for large collections; one ordered migration runner. Tenancy machinery is **not applicable**. |
| Background execution | Celery with Redis. Settings: `task_acks_late`, `worker_prefetch_multiplier=1`, a declared `broker_visibility_timeout`, `worker_proc_alive_timeout=300`, `worker_max_memory_per_child`. `src/worker/pool.py::BoundedRestartTaskPool`. Each child process keeps a persistent event loop. Queues per role. Owner-before-dispatch IDs with supersede guards. A Beat poller reclaims stale work and moves exhausted retries to a DEAD state. **No `time_limit`.** Assessments can also run synchronously inside the API request. | Long-running, recoverable, idempotent workflows; one execution path. | **Reuse directly** (Celery hardening, idempotency guards) / **modifications** (add time limits, single execution path, bounded sweep queries) | Production-hardened, and the reasoning is documented in the reference project's `CLAUDE.md` ("Celery Worker Lifecycle", "Document Status When A Worker Dies"). |
| Error handling | `src/api/exceptions.py`: `ErrorCode` StrEnum + `APIError` with about 60 subclasses. `src/api/exception_handlers.py::register_exception_handlers` with four handlers producing `{"success": false, "error": {...}, "request_id"}`. Defects: about 67 raw `HTTPException` uses, services importing API exceptions, every 404 mapped to `DOC_3001`. Pipeline failures use user-facing messages (`src/graphs/processing/failure_reasons.py::describe_processing_failure`, `DocumentProcessorTransformException(message, user_message)`). | A consistent error contract with stable codes and no leaked internals. | **Reuse with modifications** | Keep the envelope, the handlers and the split between user message and log message. Domain exceptions go in `core/`, the HTTP mapping goes in `api/`, there is a generic `RESOURCE_NOT_FOUND`, and services never raise `HTTPException`. |
| Testing | 288 test files mirroring `src/`. `tests/unit/support/fake_mongo.py` is an in-memory fake that executes `$set`, `$push`, `$inc` and similar. Integration tests run against a real throwaway MongoDB (`-m integration`, skipped when MongoDB is down). Route tests use `httpx.ASGITransport` with `dependency_overrides`. `tests/unit/api/test_route_permission_coverage.py` fails the build if a route has no authorization. Synthetic DOCX and PDF fixture builders (`tests/unit/data_processors/docx_builder.py`, `pdf_builder.py`). The LLM is mocked by patching module paths; there is no eval set. | Unit tests, integration tests, regression tests, and evaluation of AI worker quality. | **Reuse with modifications** | Keep: real-MongoDB integration tests, the route-coverage test, the DOCX fixture builder approach, and ASGI route tests. Add: a `FakeChatModel` instead of module-path patching, and a golden evaluation set per AI worker (Recruitment Service has none). |
| Cost tracking | Usage callback (`src/core/llm/usage_callback.py`) → contextvar attribution (`src/core/llm/usage_context.py::llm_usage_context`) → Celery `ai_cost` queue → idempotent upsert keyed by `request_uuid` → async pricing with backfill. | Token and cost tracking per worker and per workflow. | **Reuse with modifications** | The strongest subsystem in the repo. Simplify for the first release: totals accumulate per worker run, written once with the run, priced from a config table. Use generic attribution keys (`candidate_id`, `workflow_run_id`, `worker_name`, `prompt_version`). |
| Guardrails | Presidio with India-specific recognisers. The PII entity map stores the original values in plain text. The rehydrator (`src/core/guardrails/pii_rehydrator.py`) is never called. DeBERTa classifies only the first 512 tokens. | Prompt-injection protection and PII-safe processing, including third-party content (JDs, emails). | **Reuse with modifications**; scope is decision D8 | See [security-design.md](../architecture/security-design.md) §6. |
| Security / tenancy | Database-per-tenant isolation, a fail-closed `require_tenant_database()`, Fernet `CredentialCipher` (cannot rotate keys), `hmac_signer.py`, `purge_tenant` (ordered, safe to re-run). The rate limiter exists but is **not registered** in `main.py`. CORS defaults to `*` with credentials. | Candidate-level isolation, encryption, deletion, rate limits. | Tenancy: **Not applicable**. Fail-closed principle, `purge_tenant` ordering, HMAC: **Reuse**. Cipher: **with modifications** (MultiFernet). Rate limiter: **Build new** (Redis-backed and actually registered). | B2C ownership replaces tenancy. |
| Configuration | A mix of `BaseSettings`, `BaseModel` with `os.getenv`, and raw `os.getenv` in 13 places. Settings are instantiated at import time. | Centralised configuration. | **Build new** (simple) | See decision R6. |
| Logging | `configure_logging()` with JSON or console renderer; `ObservabilityMiddleware` binds `request_id` and `trace_id` and masks sensitive query parameters. | Structured, PII-safe logs with request and correlation IDs. | **Reuse with modifications** | Add a key-based redaction processor; logging configuration should read from settings. |
| Recruitment domain (scoring weights, team workers, cooling period, referrals, VAP calls, HRM open links) | — | — | **Not applicable** | Employer-side business logic. |

---

## 3. Deep dive A — Multi-agent architecture

### 3.1 How agents are built

```
src/configs/agents.yaml  ──AgentConfigManager──►  AgentConfig(name, version, config: Dict, prompt, user_prompt)
src/configs/providers.yaml ─ProviderConfigManager─► ProviderConfig(rate_limit, output_strategy)
                              │
                              ▼
src/agents/factory.py::AgentFactory.create(config, response_model, tools)
   ├─ LLMFactory.create_llm(config)            # src/core/llm/factory.py — attaches UsageTrackingCallbackHandler
   ├─ per-provider InMemoryRateLimiter        # class-level cache, per process
   ├─ _resolve_response_format(...)            # ToolStrategy / ProviderStrategy / auto
   ├─ create_agent(..., middleware=[ModelCallLimitMiddleware, ToolCallLimitMiddleware])
   └─ TimedAgent(agent, timeout)               # asyncio.wait_for wrapper
```

- Graph nodes call `invoke_with_retry(agent, [HumanMessage(user_prompt.format(...))])`, then `extract_structured_output(raw)` (`src/graphs/utils/response.py`).
- Deep agents (`create_deep`) remove the planning, filesystem and execute tools through `_register_no_planning_profile`. Only the declared research subagents remain.

### 3.2 What to take

1. **A single model-construction point** that always attaches usage tracking.
2. **A provider-aware structured-output strategy.** Provider support for native JSON schema varies.
3. **A wall-clock wrapper** for the whole run, separate from per-request HTTP timeouts.
4. **LLM judgement + deterministic scoring + LLM explanation** (`aggregator.py` → `scoring.py` → `synthesize.py`). The verdict never comes from the explaining LLM.
5. **Static fan-out with `Send`** rather than an LLM supervisor. The comments in the code record that an LLM team lead was removed.

### 3.3 What not to take

- Agents built as singletons at import time.
- Untyped `Dict[str, Any]` config.
- Prompts embedded in YAML next to runtime config.
- Retry multiplication across `TimedAgent`, `invoke_with_retry`, `node_handler` and Celery.
- Retryable errors classified by matching type-name substrings.
- Dead code: `src/schemas/agents/contract.py`, `routing.py`, `AggregatedReport`, the `base_analyst` config.
- `web_scraper.py`: no SSRF protection, a spoofed User-Agent, robots.txt ignored.

---

## 4. Deep dive B — Resume parsing

### 4.1 Actual flow in the reference project

```
POST /v1/documents/upload  (extension + size checks)
  → DocumentRepository.ingest_document (status QUEUED)
  → GCS upload  key = {tenant}/{user_id}/raw/{doc_id}/{filename}
  → process_document.apply_async(task_id=pre-minted)            queue: document_processing
Celery → processing graph (src/graphs/processing/graph.py)
  process_document          extract_document(): magic bytes → pypdf layout / python-docx → markdown
  detect_prompt_injection   DeBERTa + zero-width regex → VALIDATION_FAILED if suspicious
  extract_and_check_candidate   LLM contact_extractor → CandidateContactInfo(name,email,phone,location,notice)
                                → CandidateService dedup (email > phone; unique (user_id,email))
  scan_and_mask_pii         Presidio placeholders
  upload_to_s3              masked markdown stored
  update_document_state     PROCESSED / IDENTITY_MISMATCH
  any failure → handle_processing_failure  FAILED + user_message
```

### 4.2 Comparison with our requirements

| Our requirement | Reference behaviour | Decision |
|---|---|---|
| DOCX uploads in any layout; deterministic and masked AI analysis of each; output from the approved template | Accepts any PDF or DOCX; sends **unmasked** markdown to `contact_extractor`; produces no resume output. | Port the DOCX traversal techniques into a block-level extractor. Build a template-layout parser that uses direct formatting (borrowing `JDParserService` techniques), identifier masking, a source-anchored `resume_analyzer` worker and reconciliation. |
| Typed sections (experience, education, certifications, ...) | Not extracted. Only 5 contact fields. | Build new (`resume_analyzer` + reconciliation + normalisation). |
| Provenance per fact | None. Only `applications[].document_id`. | Build new: block locator, verbatim source span, document ID and extractor version. |
| Verification status | None. | Build new. |
| Candidate review and confirmation | None. | Build new. |
| Versioning | In-place `$set`. | Build new: working document plus immutable snapshots. |
| Template-preserving regeneration | `report_docx.py` builds from a blank `Document()`. `jd_template.docx` is only downloaded, never filled. A style-preserving editor existed but was deleted (commit `7c6423f`). | Build new renderer (prototype paragraph cloning). |
| Re-extract and validate the generated file | None. | Build new: structural validator plus round trip through the template-layout parser. Visual validation and PDF export are a future enhancement (CLAUDE.md §18.13). |
| Corrupt or unsupported files | Good, user-readable errors (`DocumentProcessorTransformException.user_message`). | Reuse the pattern. |
| Magic-byte detection | In the worker (`extract_document`). | Move to the API edge as well. |
| Parsing accuracy tests | Synthetic DOCX and PDF builders, about 30 PDF extractor cases, and about 1,200 lines of JD parser tests. No resume corpus and no LLM evals. | Reuse the DOCX builder approach. Build template-layout fixtures and an eval set of varied DOCX resumes. The PDF builder is not applicable. |

### 4.3 What gets reused, modified or built

- **Reuse:**
  - Magic-byte format detection.
  - DOCX traversal of the body, text boxes and header/footer bands.
  - The split between user message and log message on errors.
  - The row → store → enqueue ordering with a compensating failure write.
  - Celery retry split into transient errors (retry) and permanent errors (fail).
- **Modify:**
  - The upload endpoint: single candidate, DOCX only, stronger validation.
  - The `contact_extractor` structured-output pattern becomes `resume_analyzer`, adding identifier masking before the call, source-span validation, and reconciliation with deterministic extraction.
  - The storage key scheme.
  - Guardrail placement.
- **Build new:**
  - Block-level extractors that keep indices, direct formatting, numbering and hyperlink URLs.
  - The template-layout parser, which uses direct formatting because the approved template has no custom styles.
  - Source-span validation and fact-origin classification.
  - Resume validation rules.
  - Fact Base.
  - Review API.
  - Snapshots.
  - Renderer.
  - Round-trip validator.

---

## 5. Deep dive C — Project structure and layering

### 5.1 How the reference project separates concerns

| Layer | Location | Observed practice |
|---|---|---|
| API routes | `src/api/v1/<domain>/routes.py` | Mostly thin. Some routes access `app.state.repositories` directly, which is a deviation. |
| Request/response schemas | `src/api/v1/<domain>/schemas.py` | Per-resource list schemas with differing keys; no generic `Page[T]`. |
| Dependency injection | `src/api/v1/<domain>/dependencies.py` + `src/core/lifecycle.py::AppContext` | `Annotated[Service, Depends(getter)]`. The services are held in a string-keyed `app.state.domain[...]` dictionary. |
| Services | `src/services/<domain>/` | Business logic, but they import API exceptions (layer inversion). |
| Agents | `src/agents/<team>/agents.py` | Singletons built at import time. |
| Prompts | Inline in `src/configs/agents.yaml` | — |
| Models / schemas | `src/schemas/agents/*` (agent I/O); API schemas live next to the routes. | Agent schemas are tied to recruitment. |
| Repositories | `src/repositories/domain/*.py` | Return plain dictionaries. The biggest files: `candidate.py` 1,899 lines, `document.py` 1,074 lines. |
| Background workers | `src/worker/` | Well hardened. |
| Utilities | `src/utils/` (logger, helpers, identity_match) | Small and focused. |
| Configuration | `src/core/config/*` | Three styles mixed. |
| Tests | `tests/unit/` mirrors `src/`; `tests/integration/` runs against real MongoDB. | Good. |

### 5.2 Consequences for project-hum

The structure we propose is in [project-structure.md](../architecture/project-structure.md). It differs from the reference project in five ways:

1. **Typed DI container.** No string-keyed `app.state` dictionaries.
2. **Domain exceptions live in `core/`.** The `api/` layer maps them to HTTP.
3. **Separate packages for AI workers and orchestration.**
   - `ai_workers/` holds the LLM workers.
   - `orchestration/` holds the workflow engine and workflow definitions.
   - `tasks/` holds the Celery entry points.
4. **`documents/` replaces `data_processors/`.** It holds deterministic DOCX validation, reading, parsing and rendering.
5. **`integrations/`** holds job sources, ATS adapters and Gmail, each behind an interface.

---

## 6. Items from the reference project's CLAUDE.md worth carrying forward

These are documented hard-won lessons, not code:

- **Celery worker lifecycle.**
  - Initialise connections in `worker_process_init`, never in `worker_init`.
  - Keep a persistent event loop per child process.
  - Raise `worker_proc_alive_timeout`, so slow child initialisation does not cause a fork/kill loop.
  - Use `worker_max_memory_per_child` so a child is recycled cleanly instead of killed mid-task.
- **"Document Status When A Worker Dies".**
  - The result backend is not a liveness signal.
  - The broker's visibility timeout is the only thing that recovers an unacknowledged message.
  - Claim the database row before dispatching the task.
  - Only the worker may set a status that means "a worker has this".
- **Magic bytes decide the format.** The file extension is user input.
- **Command-based routing and reducers.** LangGraph silently drops `Command.update` keys that are not in the state schema. This matters only if LangGraph is adopted (decision D6).
