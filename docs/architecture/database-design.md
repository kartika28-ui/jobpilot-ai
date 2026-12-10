# Database Design

Status: DRAFT, awaiting review. The design assumes **MongoDB**, which is the recommended option for decision **D2**. §8 lists what would change if PostgreSQL is chosen instead.

---

## 1. Database decision (summary of D2)

Evaluated using the `database-architecture` workflow.

| Factor | What this platform needs | Fit |
|---|---|---|
| Data shape | Fact Base (nested sections, bounded items), structured resume content, jobs with heterogeneous source payloads, worker inputs and outputs | Document-shaped |
| Relationships | Almost all are one-to-many under `candidate_id`. The only many-to-many link is candidate × job, held in `job_matches` and `applications`. | Simple |
| Transactions | Approving the Fact Base (snapshot insert + working-document update). Applying for a job (unique per candidate and job). Status transitions. | Covered by single-document atomic updates and unique indexes. Optional multi-document transactions on a replica set. |
| Query patterns | Load a candidate's aggregate. List a candidate's matches, applications and versions with sort and cursor. Search jobs by filters and text. Look up postings by source and external ID. | Indexed, bounded queries |
| Schema evolution | Job source fields and worker outputs will change often | Flexible schema, validated through Pydantic |
| Reporting | Per-candidate dashboards only. No cross-candidate BI is planned. | Aggregation pipelines are sufficient |
| Team and reuse | Team already runs MongoDB in production, has integration-test patterns, migration-ledger patterns and a fake collection. The project-hum skills assume MongoDB. | Strong |

**Recommendation:** MongoDB (replica set), also used for file storage via GridFS/BSON (D5, revised 2026-12-10). A Celery broker (Redis or a lighter option) is supporting infrastructure, added only when Phase 1B actually needs one (D6).

**Choose PostgreSQL instead if** cross-candidate analytics, foreign-key-heavy B2B organisation models (decision D1 option c), or `pgvector` become near-term requirements.

---

## 2. Conventions

- **Ownership.** Every candidate-owned document has `candidate_id: ObjectId`, and it is the first field in every compound index.
- **Timestamps.** `created_at` and `updated_at` are timezone-aware UTC. `updated_at` is set by the repository on every write.
- **IDs.** `_id` is an `ObjectId`. Facts and other cross-referenced sub-items use UUID strings (`fact_id`), so they keep their identity across snapshots.
- **Optimistic concurrency.** Mutable aggregates that users edit carry a `revision: int`. Each update filters on `{_id, revision: expected}` and applies `$inc: {revision: 1}`.
- **Soft delete.** Used only where history matters (applications: `withdrawn` is a status, not a delete). Account deletion is a hard purge (§7).
- **Validation.** Pydantic models are the schema. Repositories validate on write and return models, not dictionaries; this fixes the untyped `Dict[str, Any]` returns of the reference project. MongoDB `$jsonSchema` validators are optional and are not used at first.
- **Index management.** Each repository declares `indexes()`. A startup or deploy step creates them idempotently with a `safe_create_index` helper, following the pattern of the reference `src/repositories/index_utils.py`.
- **Migrations.** An ordered runner with a single `schema_migrations` ledger collection. Each migration is idempotent, supports dry-run, and is recorded with a marker document. This adapts the marker and advisory-lock idea from `src/repositories/migrations/`, but uses one ledger instead of a flag per migration.
- **Bounded queries.** No repository method returns an unbounded cursor. List methods require `limit ≤ MAX_PAGE_SIZE`.

---

## 3. Collections

### 3.1 Candidate domain

#### `candidates`

One document per user. Holds profile and preferences.

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | candidate_id |
| `auth_subject` | str | IdP subject (D3); **unique** |
| `email_login` | str | lower-case; unique if using in-house authentication |
| `display_name` | str | |
| `status` | enum | `active`, `deletion_requested`, `deleted` |
| `preferences` | object | Embedded, versioned with `preferences.version` |
| `preferences.target_roles[]` | str | |
| `preferences.locations[]` | object | `{city, country, radius_km}` |
| `preferences.work_modes[]` | enum | |
| `preferences.employment_types[]` | enum | |
| `preferences.min_salary` | object | `{amount, currency, period}` |
| `preferences.excluded_companies[]` | str | |
| `preferences.excluded_keywords[]` | str | |
| `preferences.seniority[]` | enum | |
| `preferences.visa_requirement` | enum | |
| `settings` | object | Notification and automation consent flags, e.g. `allow_auto_apply: false` |
| `consents[]` | object | `{type, version, granted_at, revoked_at}` covering AI processing and Gmail |
| `created_at`, `updated_at` | datetime | |

- **Why preferences are embedded:** they are small and bounded, always read together with the candidate, and used as a whole by the eligibility check.
- **Indexes:** `{auth_subject: 1}` unique.

#### `fact_bases`

The working Fact Base. Exactly one per candidate.

| Field | Type | Notes |
|---|---|---|
| `candidate_id` | ObjectId | **unique** |
| `revision` | int | Optimistic concurrency |
| `status` | enum | `empty`, `draft`, `awaiting_review`, `approved_current` (no changes since the last snapshot), `modified` |
| `facts` | object | Grouped by kind: `{identity: [...] (name, professional title), contacts: [...] (email, phone, location, links), summary: [...], skills: [...], roles: [...], projects: [...], education: [...], certifications: [...], links: [...], additional: [...]}`. Fact model is in [resume-processing.md §10.1](resume-processing.md#101-fact-model). Role bullets are nested inside roles. |
| `latest_snapshot_version` | int / null | |
| `source_document_ids[]` | ObjectId | Bounded (last N) |
| `created_at`, `updated_at` | datetime | |

- **Why one embedded document:** the Fact Base is read and reviewed as a whole. Its size is bounded: a large resume has fewer than ~300 facts, each a few hundred bytes, so it stays well under 1 MB against MongoDB's 16 MB limit. Merges and edits are atomic as single-document updates.
- **Guardrail:** the repository rejects writes that push the fact count over the configured cap (e.g. 2,000).

#### `fact_base_snapshots`

Immutable. Written once, never updated.

| Field | Notes |
|---|---|
| `candidate_id`, `version` | **unique** `(candidate_id, version)` |
| `facts` | **Resume-eligible** facts only, per CLAUDE.md §18.3: candidate-provided, confirmed, and unambiguous source-extracted facts. Each keeps its origin, verification status and provenance. Inferred and unresolved facts are excluded |
| `excluded_fact_ids` | Facts left out at approval time (inferred, ambiguous, rejected), for transparency |
| `created_from_revision` | |
| `approved_at` | |
| `content_hash` | |

- **Indexes:**
  - `(candidate_id, version)` unique.
  - `(candidate_id, approved_at desc)`.

#### `resume_documents`

Uploaded and generated files (metadata only; the bytes are in object storage). Uploaded files are **input sources only** (CLAUDE.md §4.2) and are never edited to produce output.

| Field | Notes |
|---|---|
| `candidate_id` | |
| `kind` | `uploaded` or `generated` |
| `format` | `docx` or `pdf` (decided by magic bytes) |
| `storage_key` | Generated by the server |
| `sha256` | |
| `size_bytes` | |
| `display_filename` | Sanitised |
| `layout` | Uploads only: `template_layout` or `free_form`, which records the deterministic path (template parser or pre-structuring). Every upload also goes through `resume_analyzer` (CLAUDE.md §4.5) |
| `template_version`, `template_sha256` | Generated files only: the approved template that produced the file |
| `status` | `received`, `processing`, `parsed`, `failed`, `rejected` |
| `failure` | `{code, user_message}` |
| `workflow_run_id` | |
| `created_at` | |

- **Indexes:**
  - `(candidate_id, created_at desc)`.
  - `(candidate_id, sha256)` for duplicate-upload detection.

#### `resume_parses`

Parser output, one per document and parser version. Kept so that a re-run is idempotent and so the review screen can show where each fact came from.

| Field | Notes |
|---|---|
| `candidate_id`, `document_id`, `parser_version` | **unique** `(document_id, parser_version)` |
| `structure_summary` | |
| `parsed_resume` | |
| `deterministic_result` | `ParsedResume` from the template parser (full) or pre-structuring (partial), plus the template conformance report |
| `ai_result` | Validated `resume_analyzer` output + `worker_run_id` |
| `reconciliation` | `ReconciliationReport`: agreements, conflicts, AI-only and deterministic-only items |
| `identifier_map` | Placeholder → identifier map used for masking. **Encrypted at rest** and never logged |
| `source_document` | `SourceDocument` blocks (the locator target for provenance) |
| `dropped_spans[]` | Structurer spans that failed source validation |
| `validation_report` | |
| `created_at` | |

#### `resume_versions`

| Field | Notes |
|---|---|
| `candidate_id` | |
| `version_no` | Monotonic per candidate; **unique** `(candidate_id, version_no)` |
| `kind` | `base` or `tailored`. Uploaded files are **not** resume versions; they live in `resume_documents` |
| `template_version`, `template_sha256` | The approved template used (CLAUDE.md §18.12 item 11) |
| `generated_at` | |
| `fact_base_snapshot_version` | |
| `job_id` | Tailored versions only |
| `match_id` | Tailored versions only |
| `content` | Structured `ResumeContent`. Every element references its `fact_id`. |
| `document_id` | The rendered DOCX |
| `validation_report` | Structural checks, round trip, content completeness, heuristic layout warnings, `visual_validation: not_performed` until the H-06 future enhancement |
| `unresolved_claims[]` | Claims kept out of the document (CLAUDE.md §18.15) |
| `change_summary` | |
| `ats_report_id` | |
| `match_report` | Tailored: added or removed items, keywords and the reason for each |
| `status` | `rendering`, `ready`, `awaiting_approval`, `approved`, `rejected`, `failed`, `archived` |
| `approved_at` | |
| `workflow_run_id` | |
| `created_at`, `updated_at` | |

- **Indexes:**
  - `(candidate_id, version_no)` unique.
  - `(candidate_id, job_id, created_at desc)`.
  - `(candidate_id, kind, status)`.

#### `ats_reports`

| Field | Notes |
|---|---|
| `candidate_id` | |
| `resume_version_id` | |
| `job_id` | Optional |
| `ruleset_version` | |
| `rule_findings[]` | |
| `keyword_coverage` | |
| `content_review` | AI output plus `worker_run_id` |
| `created_at` | |

- **Indexes:** `(candidate_id, resume_version_id)`.

#### `application_answers`

The answer bank.

| Field | Notes |
|---|---|
| `candidate_id` | |
| `question_key` | Canonical, e.g. `work_authorization.us`, `notice_period`, `salary_expectation`, `custom:<hash>` |
| `question_texts[]` | Observed variants; bounded |
| `answer` | Typed: text, enum, number, date |
| `category` | `general`, `legal`, `compensation`, `demographic`, `availability`, `custom` |
| `is_sensitive` | |
| `verification_status` | `confirmed` only when the candidate entered or approved it |
| `updated_at` | |

- **Indexes:** `(candidate_id, question_key)` unique.

### 3.2 Job domain (global, not candidate-owned)

#### `job_sources`

| Field | Notes |
|---|---|
| `code` | **unique** |
| `adapter` | |
| `enabled` | |
| `config` | Non-secret settings; credentials come from settings |
| `rate_limit` | |
| `terms_reference` | Link to the approval record (D9) |
| `health` | `{last_success_at, last_error_at, consecutive_failures}` |

#### `job_postings`

One per source posting, as seen at that source.

| Field | Notes |
|---|---|
| `source_code`, `external_id` | **unique** `(source_code, external_id)` |
| `canonical_job_id` | |
| `raw` | Source payload, trimmed of unneeded fields |
| `normalized` | `NormalizedJob` |
| `content_hash` | |
| `first_seen_at`, `last_seen_at` | |
| `source_status` | `open` or `closed` |

- **Indexes:**
  - `(source_code, external_id)` unique.
  - `(canonical_job_id)`.
  - `(last_seen_at)` for expiry sweeps.

#### `jobs`

The canonical, de-duplicated job.

| Field | Notes |
|---|---|
| `title`, `title_normalized` | |
| `company` | `{name, name_normalized, domain}` |
| `description_text` | Sanitised plain text |
| `description_hash` | |
| `locations[]` | `{city, region, country, geo?}` |
| `work_mode`, `employment_type`, `seniority` | |
| `salary` | `{min, max, currency, period}` / null |
| `posted_at` | |
| `application_url`, `ats_vendor` | Detected |
| `availability` | `open`, `closed`, `unknown` |
| `last_checked_at` | |
| `dedup_key` | Exact-match key |
| `simhash` | Near-duplicate detection |
| `posting_count` | |
| `analysis` | `{status, description_hash, analyzer_version, analyzed_at, result: JDAnalysis, worker_run_id}` |
| `created_at`, `updated_at` | |

- **Indexes:**
  - `(dedup_key)` unique.
  - `(availability, posted_at desc)`.
  - `(company.name_normalized)`.
  - `(title_normalized)`.
  - A text index on `title` + `description_text`, or prefix search on the normalised shadow fields using the pattern of `src/repositories/search.py::prefix_search_filter`. The final choice is made in task J-07 against real queries.
- **Why `analysis` is embedded:** it is candidate-independent, read with the job, and one per job (decision R9).
- **Why postings and jobs are separate:** one canonical job can be listed by several sources. Dedup merges the postings, and each source's freshness is tracked independently.

### 3.3 Matching and applications

#### `job_matches`

| Field | Notes |
|---|---|
| `candidate_id`, `job_id` | **unique** `(candidate_id, job_id)` |
| `fact_base_snapshot_version` | |
| `job_analysis_version` | |
| `preferences_version` | |
| `eligibility` | `{passed, failed_rules[{code, detail}], evaluated_at}` |
| `assessment` | `MatchAssessment` + `worker_run_id` + `status` |
| `score` | `{value 0–100, scoring_version, breakdown}` / null |
| `explanation` | `{summary, matching_skills[], missing_requirements[], concerns[]}` |
| `candidate_status` | `new`, `shortlisted`, `dismissed`, `applied` |
| `computed_at`, `updated_at` | |

- **Indexes:**
  - `(candidate_id, job_id)` unique.
  - `(candidate_id, candidate_status, score.value desc)` for the ranked list.
  - `(candidate_id, computed_at desc)`.
- **Staleness:** a match is stale when its snapshot, analysis or preferences version differs from the current one. The matching workflow re-computes only stale or missing matches.

#### `applications`

| Field | Notes |
|---|---|
| `candidate_id`, `job_id` | **Unique partial index** on `(candidate_id, job_id)` where `status ∉ {withdrawn, failed_to_submit}`. This makes duplicate applications impossible. |
| `match_id` | |
| `resume_version_id` | |
| `track` | `A`, `B` or `C` |
| `status` | State machine, §5 |
| `status_history[]` | `{from, to, at, actor (candidate/system/email), reason, evidence_ref}`. Bounded; the full trail is in `audit_logs`. |
| `answers[]` | `{question_id, question_text, answer, source (bank/drafted/candidate), answer_bank_id?}` |
| `approval` | `{requested_at, approved_at, approval_hash}`. The hash covers resume version, answers and target URL, so any change invalidates the approval. |
| `submission` | `{adapter, submitted_at, external_reference, confirmation_evidence}` |
| `packet_document_id` | |
| `applied_at` | |
| `company_snapshot` | `{name, domains[]}` for email association |
| `created_at`, `updated_at` | |

- **Indexes:**
  - The partial unique index above.
  - `(candidate_id, status, updated_at desc)`.
  - `(candidate_id, applied_at desc)`.
  - `(candidate_id, company_snapshot.domains)` for email association.

#### `email_messages`

Phase 8, opt-in.

| Field | Notes |
|---|---|
| `candidate_id`, `provider_message_id` | **unique** `(candidate_id, provider_message_id)` |
| `thread_id` | |
| `from_domain` | |
| `subject_hash` | Subject text stored only if D11 allows |
| `received_at` | |
| `prefilter_result` | |
| `classification` | `{category, confidence, worker_run_id}` |
| `matched_application_id` | |
| `proposed_status` | |
| `applied` | bool |
| `candidate_decision` | |

- **Bodies are not stored.** They are fetched, classified and then discarded (D11).
- **Indexes:**
  - `(candidate_id, provider_message_id)` unique.
  - `(candidate_id, received_at desc)`.
  - `(matched_application_id)`.

#### `integration_connections`

| Field | Notes |
|---|---|
| `candidate_id`, `provider` | **unique** `(candidate_id, provider)` |
| `encrypted_tokens` | MultiFernet ciphertext |
| `scopes[]` | |
| `status` | |
| `sync_cursor` | Gmail `historyId` |
| `connected_at`, `revoked_at` | |

### 3.4 Execution and audit

#### `workflow_runs`

Shape defined in [agent-architecture.md §5.1](agent-architecture.md#51-recommended-mechanism-d6-option-a).

- **Indexes:**
  - `(idempotency_key)` unique.
  - `(candidate_id, created_at desc)`.
  - `(status, updated_at)` for the stale-run sweep (bounded query).
  - `(subject.kind, subject.id)`.

#### `worker_runs`

| Field | Notes |
|---|---|
| `worker_name` | |
| `workflow_run_id`, `step_name`, `candidate_id` | Candidate is null for job-level workers such as `jd_analyzer` |
| `provider`, `model`, `prompt_version` | |
| `input_hash` | |
| `payload_id` | Reference to `worker_run_payloads` (input and output; expires per D11) |
| `output_summary` | Small typed summary needed after the payload expires |
| `validation_issues[]` | |
| `status` | |
| `error` | `{category, code}` |
| `attempts` | |
| `usage` | `{input_tokens, output_tokens, cached_tokens}` |
| `cost` | `{amount, currency, pricing_version}` |
| `duration_ms` | |
| `created_at` | |

- **Indexes:**
  - `(workflow_run_id)`.
  - `(candidate_id, created_at desc)`.
  - `(worker_name, created_at desc)`.
- **Retention note:** TTL indexes delete whole documents. To keep metadata while dropping payloads, the `input` and `output` payloads are stored in a separate `worker_run_payloads` collection (`{worker_run_id, input, output, expires_at}`) with a TTL index on `expires_at`. `worker_runs` keeps only the metadata and an `output_summary` that downstream records need.
- This replaces the reference project's separate `ai_request_log` → Celery → pricing pipeline with one write per worker run. The fuller event pipeline can be adopted later if per-call granularity is needed.

#### `audit_logs`

Append-only.

| Field | Notes |
|---|---|
| `actor` | `{type: candidate/system/admin, id}` |
| `candidate_id` | |
| `action` | e.g. `fact.confirmed`, `snapshot.created`, `application.approved`, `application.submitted`, `account.deletion_requested`, `admin.data_accessed` |
| `entity` | `{kind, id}` |
| `metadata` | No PII values |
| `request_id` | |
| `at` | |

- **Indexes:**
  - `(candidate_id, at desc)`.
  - `(action, at desc)`.
  - TTL on `at` according to D11.

#### `schema_migrations`

| Field | Notes |
|---|---|
| `_id` | Migration id |
| `applied_at` | |
| `checksum` | |
| `duration_ms` | |

---

## 4. Relationships

```
candidates 1─1 fact_bases
candidates 1─N fact_base_snapshots
candidates 1─N resume_documents 1─N resume_parses
candidates 1─N resume_versions ─N─1 fact_base_snapshots (by version)
                               ─N─1 jobs (tailored only)
candidates 1─N application_answers
candidates N─M jobs  via job_matches (unique pair)
candidates N─M jobs  via applications (unique live pair) ─N─1 resume_versions
jobs 1─N job_postings N─1 job_sources
applications 1─N email_messages (matched)
workflow_runs 1─N worker_runs
```

- **Referential integrity** is enforced in services, not by foreign keys:
  - Every create path resolves its references through owner-scoped repositories. A candidate can never reference another candidate's resume version.
  - Deletes are not cascaded. Instead, account purge (§7) removes everything owned by the candidate in a fixed order.

---

## 5. Application state machine (persisted in `applications.status`)

```
PREPARING ─► AWAITING_APPROVAL ─► APPROVED ─► SUBMITTING ─► APPLIED ─► APPLICATION_CONFIRMED
    │               │                 │            │            │
    │               └─► CANCELLED     │            └─► FAILED_TO_SUBMIT (retryable → APPROVED)
    │                                 └─► (Track B/C) MARKED_APPLIED_BY_CANDIDATE ─► APPLIED
APPLIED / APPLICATION_CONFIRMED ─► ASSESSMENT_RECEIVED ─► INTERVIEW_SCHEDULED ─► OFFER_RECEIVED
                                └──────────────► REJECTED (from any post-APPLIED state)
any pre-terminal ─► WITHDRAWN (candidate)
```

- **Matching statuses live separately.** "Discovered", "Eligible" and "Shortlisted" from CLAUDE.md §10 are **match** statuses (`job_matches.candidate_status`), not application statuses, so the two lifecycles stay separate.
- **"Resume Prepared"** is represented by `resume_versions.status` for the linked tailored version.
- **Transitions are atomic.** Each is a single conditional update: `update_one({_id, candidate_id, status: from}, {$set: {status: to}, $push: {status_history: ...}})`. If 0 documents matched, the transition raises `INVALID_STATE_TRANSITION` / `CONFLICT`.
- **Allowed transitions** are a static table in `services/applications/state_machine.py`, covered by table-driven tests.
- This is final once approved. CLAUDE.md §10 says "the exact state machine should be finalized during implementation planning".

---

## 6. Pagination and query bounds

| Query | Strategy |
|---|---|
| Jobs list / search | Cursor on `(posted_at desc, _id desc)`. Filters must hit an index. `limit ≤ 50`. |
| Matches ranked | Cursor on `(score.value desc, _id desc)` within `(candidate_id, candidate_status)` |
| Applications, resume versions, workflow runs, email messages | Cursor on `(created_at desc, _id desc)` / `(updated_at desc, _id desc)` |
| Facts | No pagination (bounded aggregate) |
| Stale-run sweep, retention jobs | Batched with `limit`. Loop until empty, with a cap per tick. |

The response shape is a generic `Page[T] = {items, next_cursor, has_more}`. The cursor is an opaque, signed base64 encoding of the sort tuple. This fixes the reference project's per-resource list schemas, which use differing keys.

---

## 7. Versioning, retention and deletion

- **Versioned entities:**
  - Fact Base: the working `revision` plus immutable snapshots.
  - Resume versions: monotonic `version_no`.
  - Preferences: `preferences.version`.
  - Job analysis: `analyzer_version` + `description_hash`.
  - Scores: `scoring_version`.
  - ATS rules: `ruleset_version`.
  - Prompts: `prompt_version` on `worker_runs`.
- **Retention:** per decision D11, enforced by TTL indexes where possible and Beat jobs otherwise.
- **Account deletion** (`services/account/purge.py`):
  - Ordered steps, safe to re-run, returning a report. The pattern is adapted from the reference project's `src/core/tenancy/purge.py::purge_tenant`.
  - Order:
    1. Revoke integrations.
    2. Delete object storage keys under `candidates/{id}/`.
    3. Delete candidate-owned collections in dependency order.
    4. Delete `worker_runs` and their payloads.
    5. Keep `audit_logs` entries with the candidate reference pseudonymised.
    6. Mark the candidate `deleted`, then remove the record.

---

## 8. If PostgreSQL is chosen instead (D2 alternative)

| Area | Change |
|---|---|
| Tables | Normalised tables for candidates, resume versions, jobs, postings, matches, applications, workflow runs and worker runs. `jsonb` columns for `facts`, `parsed_resume`, `analysis`, `assessment`, `content` and `raw`. |
| Integrity | Foreign keys replace service-level reference checks. Partial unique index on applications (Postgres supports it natively). |
| Migrations | Alembic replaces the custom migration ledger. |
| Persistence layer | SQLAlchemy 2.x async with asyncpg, in a repository layer of the same shape. |
| Tests | testcontainers Postgres replaces the MongoDB integration database. No fake-collection equivalent; use real-database tests instead. |
| Unchanged | Workflow and worker design, the Fact Base model, and APIs. Only the repository layer changes. |
