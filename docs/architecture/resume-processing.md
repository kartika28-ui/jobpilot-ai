# Resume Processing Architecture

**Status:** DRAFT. Revised 2026-11-24 for the approved decisions recorded in CLAUDE.md §4 (including §4.5) and §18. CLAUDE.md is authoritative; where this document disagrees with it, CLAUDE.md wins.

| Item | Status |
|---|---|
| DOCX-only uploads; any layout | **Approved** (CLAUDE.md §2.2, §4.2) |
| Deterministic and AI-based analysis of **every** upload, with identifiers masked before any AI call | **Approved** (CLAUDE.md §4.5) |
| Template version 2 asset, typography, section order, placement of certifications, locations and links, verification policy, initial validation scope | **Approved** (CLAUDE.md §18) |
| Education-date placement | **Decided:** template unchanged; generator uses a tab at the defined 7.0 in stop (CLAUDE.md §18.2) |
| Visual validation and PDF export | **Future enhancement.** Still a requirement, but not part of the initial implementation |
| Implementation designs in this document | Proposals for review |

---

## 1. End-to-end flow

Every upload follows the same path, whatever its layout. The uploaded resume is an **input source only**.

```
DOCX upload (any layout)
   │  API: cheap checks
   ▼
File validation (deep DOCX checks)                                  documents/upload_validation.py
   ▼
Deterministic DOCX extraction → SourceDocument (numbered blocks)    documents/extraction/docx.py
   ▼
Layout detection ── approved template layout? ──┐
   │ yes                                        │ no
   ▼                                            ▼
Template-layout parser (deterministic)      Deterministic pre-structuring where possible
+ structural validation against template    (headings, lists, dates, contacts)
   │                                            │
   └──────────────┬─────────────────────────────┘
                  ▼
Identifier extraction (deterministic): name, emails, phones, URLs   ── kept server-side only
                  ▼
Masking → privacy-protected representation; fail-closed verification
                  ▼
resume_analyzer AI worker (masked text in): semantic extraction, interpretation, content analysis
                  ▼
Source validation of AI output (verbatim spans) + deterministic normalisation
                  ▼
Reconciliation: AI result vs deterministic result → agreements, conflicts, gaps, ambiguities
                  ▼
Identifier merge (controlled; placeholders → backend-held values)
                  ▼
Candidate Fact Base (merge; provenance; origin + verification status; needs_confirmation)
                  ▼
Candidate review: clarification list, confirm/edit/reject, add facts
                  ▼
Approve → immutable Fact Base snapshot vN (resume-eligible facts, categories preserved)
                  ▼
Content generation → DOCX from the APPROVED TEMPLATE (v2) → structural + content validation → resume version
```

This implements both workflows in CLAUDE.md §4.5:

| CLAUDE.md §4.5 step | Approved-template resumes | Non-template resumes |
|---|---|---|
| Validate file | §2 | §2 |
| Deterministic extraction | §4, then §5.1 template-layout parser | §4, then §5.2 pre-structuring |
| Validate structure against template | §5.1 (template conformance report) | Not applicable |
| Privacy-protected representation; mask name, email, phone, URLs | §6 | §6 (identical) |
| AI semantic extraction, interpretation, analysis | §7 `resume_analyzer` | §7 `resume_analyzer` |
| Compare AI and deterministic results | §8 reconciliation (full field-level comparison) | §8 (against whatever pre-structuring found) |
| Missing, conflicting or ambiguous information | §8, §9 | §8, §9 |
| Fact Base build or update with provenance | §10 | §10 |

---

## 2. Upload and file validation (DOCX only)

`POST /v1/me/resume-documents` takes a multipart upload of one file.

| Response | Meaning |
|---|---|
| `202 {document_id, workflow_run_id}` | Accepted for processing |
| `400 FILE_INVALID` | `details.reason` holds a code from the table below |
| `413 FILE_TOO_LARGE` | Over the size limit |
| `415 UNSUPPORTED_FILE_TYPE` | Any non-DOCX file, including PDF, DOC and images. The message says "Please upload your resume as a .docx file" |
| `409 DUPLICATE_UPLOAD` | Same sha256 is still processing; the existing run is returned |

Processing order: write the database row, then store the file, then dispatch the workflow. A failure at any point gets a compensating "failed" write. This follows Recruitment Service `src/api/v1/documents/routes.py`.

| Check | Stage | Rule | Error code |
|---|---|---|---|
| Size | API | Greater than 0 bytes and ≤ `RESUME_MAX_BYTES` (proposed 5 MB), enforced while streaming | `FILE_TOO_LARGE` / `FILE_EMPTY` |
| Magic bytes | API | Must start with `PK\x03\x04`. The extension is advisory only. `%PDF`, OLE (`.doc` or encrypted DOCX) and every other signature are rejected | `UNSUPPORTED_FILE_TYPE` / `FILE_ENCRYPTED` |
| ZIP integrity and limits | API | ≤ 1,000 entries, ≤ 50 MB uncompressed, per-entry compression ratio ≤ 100, no absolute or `..` names | `FILE_CORRUPT` / `FILE_SUSPICIOUS` |
| OOXML type | API | The main part must be `wordprocessingml.document.main+xml`. Reject `.docm` and template files | `UNSUPPORTED_FILE_TYPE` |
| Active content | Worker | No `vbaProject.bin`, OLE objects or ActiveX | `FILE_CONTAINS_ACTIVE_CONTENT` |
| External relationships | Worker | Only hyperlinks may use `TargetMode="External"` | `FILE_EXTERNAL_REFERENCE` |
| XML safety | Worker | Entity resolution disabled; covered by an XXE regression test | `FILE_CORRUPT` |
| No text | Worker | No extractable text, e.g. the resume is a pasted image | `FILE_NO_TEXT` |
| Malware scan | Worker (optional) | ClamAV, if enabled (D8) | `FILE_REJECTED` |

**Storage key:** `candidates/{candidate_id}/resume-documents/{document_id}.docx`. Only the server generates it. The original filename is kept as sanitised display metadata.

**Library:** `python-docx` only. It is added by the task that first needs it (R-02 or R-05). `pypdf` is **not** needed.

---

## 3. The approved template (version 2)

### 3.1 Asset

| Property | Value |
|---|---|
| Path | `assets/templates/jobpilot-resume-template.docx` |
| Version | 2. It replaced v1 on 2026-11-24 and adds employer and school locations |
| SHA-256 | `c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb` |
| Page | US Letter, portrait, margins 0.75 in (1080 twips), single column, header and footer distance 0 |
| Styles in use | `Normal` with direct run formatting. `ListParagraph` with native numbering for bullets. There are no custom paragraph styles. Unused editor styles (for example `Heading`, set in Liberation Sans) must never be applied |
| Effective font | Arial. It comes from `docDefaults` and the `Normal` style; most runs have no explicit font |
| Absent | Tables, text boxes, images, headers and footers with content, hyperlinks |

The file must never be modified, regenerated or recreated from this description. Loaders verify the checksum and the layout signature, and fail on any mismatch. Any future revision is a new version.

### 3.2 Paragraph layout map (v2, observed by direct inspection on 2026-11-24)

| # | Role | Sample text | Runs and formatting | Paragraph properties |
|---|---|---|---|---|
| 0 | Candidate name | `RAHUL SHOY` | 22 pt bold | centred; 2 pt after |
| 1 | Professional title | `UI/UX Designer` | 12 pt regular | centred; 2 pt after |
| 2 | Contact line | `portfolio.site.com \| +91 … \| rahul@…` | 10.5 pt regular | centred; 6 pt after |
| 3, 5, 17, 21, 24 | Section heading | `SUMMARY`, `EXPERIENCE`, `SKILLS`, `EDUCATION`, `PROJECTS` | 12 pt bold | 11 pt before, 5 pt after |
| 4 | Summary | sample summary | 11 pt regular | 3 pt after |
| 6, 12 | Role line | **`UI/UX Designer`** + `  \|  Bronze Studio – Mumbai, MH` + ⇥ + `January 20XX – Present` | 11 pt; title bold; employer, location and date regular; a real **tab character** before the date | right tab at 10080 twips (7.0 in); 6 pt before, 2 pt after |
| 7–11, 13–16 | Experience bullet | sample bullets | 10.5 pt regular | `ListParagraph`; bullet list (abstract numbering 1, Symbol-font glyph, left 360 / hanging 260 twips); 2 pt after. The first bullet uses `numId 3` and the rest use `numId 1`, both mapped to the same abstract list |
| 18–20 | Skill line | **`Design Tools: `** + `Figma, …` | 11 pt; label bold, items regular | 2 pt after |
| 22, 23 | Education line | `Masters Degree in Design - Harvard University, London`  ·····spaces·····  `20XX – 20XX` | 11 pt regular, several runs | right tab at 10080 defined; 3 pt after. **The date is pushed right with spaces, not a tab** (open issue, §3.4) |
| 25, 28 | Project title | **`E-commerce Mobile App`** | 11 pt bold | 3 pt before, 2 pt after |
| 26–27, 29–30 | Project bullet | sample bullets | 10.5 pt regular | same list as the experience bullets |

Task R-01 encodes this map, including the exact run boundaries, in `documents/template_spec.py` as a machine-checked signature.

**Renderer behaviour for bullets:** each experience or project block uses one `numId` throughout. It never mixes `1` and `3` within a block. The validator accepts either id, as long as it maps to the template's bullet abstract list.

### 3.3 Placement rules (CLAUDE.md §18.1, §18.10)

| Item | Placement in template v2 | Absent value |
|---|---|---|
| Candidate location | An item in the contact line, separated by ` \| `, when the candidate provided it and it is relevant | Omitted |
| LinkedIn, GitHub, portfolio | Items in the contact line, exactly as provided. They may be hyperlinks that keep the contact run's formatting | Omitted |
| Employer location | Role line: `Title  \|  Employer – Location` | `Title  \|  Employer`, with no trailing dash |
| School or institution location | Education line: `Qualification - Institution, Location` | `Qualification - Institution`, with no trailing comma |
| Target job location | **Never rendered** | — |
| Certifications | Under EDUCATION, after the degree lines. A label paragraph `Certifications` cloned from the **project-title** prototype (11 pt bold), then one line per certification cloned from the **education-line** prototype: `Name - Issuer` with the date on the right | Whole sub-section omitted |
| Project URL | Hyperlink on the project-title run, keeping its formatting | Plain title |

### 3.4 Education date placement (decided 2026-11-24)

Template v2 is approved unchanged.

- **In the template file:** the gap between `Institution, Location` and the dates is made of spaces.
- **In generated resumes:** the renderer produces the same visual result with **one tab character** aligned to the 7.0 in right tab stop that the education paragraph already defines. It never copies space padding, because space padding only lines up for one particular text length.
- **Validation:** education dates are checked exactly like experience dates.
---

## 4. Deterministic DOCX extraction: `SourceDocument`

```python
class SourceBlock(BaseModel):
    index: int                      # provenance locator
    text: str
    is_list_item: bool              # list style or w:numPr
    bold_ratio: float | None
    font_size_pt: float | None      # effective size (direct → style → defaults)
    alignment: str | None
    tab_split: list[str] | None     # text split at tab characters
    hyperlinks: list[Hyperlink]     # text + resolved URL
    origin: Literal["body", "table", "text_box"]

class SourceDocument(BaseModel):
    document_id: str
    blocks: list[SourceBlock]
    header_footer_text: list[str]
    warnings: list[str]             # text boxes / tables / tracked changes / content controls detected
```

The extractor reads the body in document order, including tables and text boxes (`w:txbxContent`), plus the header and footer bands.

It ports techniques from Recruitment Service `src/data_processors/extractors/docx.py`: body-order traversal, the text-box XPath, and header/footer reading. Unlike that extractor, it emits formatted blocks rather than markdown.

---

## 5. Deterministic structuring

### 5.1 Approved-template layout: `documents/template_parser.py`

**Detection.** The parser decides whether a document uses the approved layout from its **direct formatting and heading text**, using the signature in `template_spec.py`:
- a large, centred first block
- centred title and contact blocks
- bold upper-case headings in the approved order
- role lines containing `  |  ` and a tab-split date
- native bullets
- bold `Label:` skill lines
- `Qualification - Institution, Location` education lines

**Parsing.** A state machine maps blocks to `ParsedResume`, and every value carries a block locator. The parser splits:
- `Employer – Location` on the last en dash
- `Institution, Location` on the last comma
- education dates from a tab split, or from trailing whitespace padding (the v2 sample uses padding)

**Structural validation against the template** (CLAUDE.md §4.5, approved-template step 3). This produces a **conformance report**: heading order, missing or extra sections, run formatting that deviates from the template, and content in tables or text boxes. Conformance issues never block ingestion. They are shown to the candidate and recorded.

**The parser has two uses:**
1. Every upload in the template layout, as the deterministic half of the comparison in §8.
2. **Round-trip validation** of every generated resume (§12).

### 5.2 Non-template layout: deterministic pre-structuring

This step uses whatever can be found reliably:
- headings: short, bold or upper-case blocks matching section-name aliases
- list items
- date ranges, found with `parse_date_range`
- contacts, found by regex

The result is a partial `ParsedResume`, explicitly marked `partial = true`. It is the deterministic side of the reconciliation in §8 and never the only source.

### 5.3 Normalisation (`documents/normalization.py`)

| Field | Rule |
|---|---|
| Dates | `parse_date_range` → `PartialDate`. Unparseable input keeps its raw text and sets `needs_confirmation` |
| Emails and phones | Validated. Phones are converted to E.164 when a region is configured. The reference project's India-only rule is not used |
| URLs | Kept exactly as written. The kind is decided by host. URLs are never constructed |
| Skills | Split, then de-duplicated case-insensitively; the original casing is kept |
| Locations | Kept as written. No geocoding |

---

## 6. Identifier protection (privacy-protected representation)

`services/resume/identifier_masking.py` is required for **every** AI call on resume content (CLAUDE.md §4.5).

1. **Collect identifiers.** All of these are held server-side only:
   - **Name.** The candidate's account profile name, plus the name found deterministically (template block 0, or the first prominent block in a non-template layout). Variants are included: the full name, and the individual first and last name tokens of 3 or more letters, matched as whole words, case-insensitively.
   - **Emails, phone numbers and URLs.** Found by regex over all blocks and hyperlink targets.
2. **Replace each occurrence** with a stable placeholder: `[NAME]`, `[EMAIL_1]`, `[PHONE_1]`, `[URL_1]` and so on. The placeholder map is stored with the parse record (`resume_parses`). It is encrypted at rest under the same policy as other PII and is never logged.
3. **Fail closed.** After masking, the verification pass rescans the text for emails, phones, URLs and every name token.
   - Any hit means nothing is sent, and the step fails with `MASKING_VERIFICATION_FAILED`, which is retryable after a fix.
   - If no name can be identified at all (no profile name and no confident detection), the workflow pauses with status `WAITING`. The candidate is then asked to confirm their name before AI processing can continue.
4. **Over-masking is preferred to under-masking.** A name token that is also an ordinary word (for example a surname that is also a skill) gets masked. That is acceptable, because identifier facts never come from the AI (step 5).
5. **Controlled merge.** Identifier facts are created **only** from deterministic extraction or candidate input. If AI output mentions a placeholder, for example a link labelled as GitHub as `[URL_2]`, the backend resolves the placeholder from its own map. It never accepts a raw identifier value from the model.

---

## 7. `resume_analyzer` AI worker (every upload)

This replaces the earlier `resume_structurer` design. It runs for **both** layouts, as CLAUDE.md §4.5 requires.

| Aspect | Design |
|---|---|
| Input | Masked, numbered blocks (untrusted-content wrapped), plus a `layout` hint (`approved_template` / `free_form`). For template layouts it also receives the **deterministic section boundaries**, so it does not re-segment what is already known |
| Output | (1) **Structured extraction**: sections → entries → fields. Each field has `source_block_indices` and a verbatim `source_text`; dates are returned as raw text. (2) **Interpretation**, e.g. skill categories, role seniority, achievement vs responsibility. Each item is flagged `interpretive = true`. (3) **Content analysis**: missing information, vague bullets, inconsistencies and questions for the candidate. (4) `confidence` per field |
| Prompt requirements | Copy spans, never rephrase or complete. Placeholders are opaque, so never guess what they stand for. Interpretation must be clearly separated from extraction. Includes the untrusted-content clause |
| Model | Mid-size structured-extraction model, temperature 0, configured in `workers.yaml` (D7) |
| Validation (code) | Every `source_text` must be a substring of its cited blocks, otherwise the field is dropped and logged. Interpretive items become `AI_INFERENCE`. Identifier fields are ignored (§6.5). Low confidence sets `needs_confirmation` |
| Failure | The ingestion step fails with a user message. Deterministic results are kept, so a retry resumes from the AI step |

---

## 8. Reconciliation: AI result vs deterministic result

`services/resume/reconciliation.py` performs the comparison step of CLAUDE.md §4.5, field by field, keyed by section, entry and field.

| Situation | Approved-template upload | Non-template upload |
|---|---|---|
| Both agree (after normalisation) | `RESUME_EXTRACTION`, with provenance from both extractors; the deterministic locator is primary | Same |
| Both found it, the values differ | `CONFLICTING_EXTRACTION`, **material**: both values are shown and the candidate chooses | Same |
| Deterministic only | Kept as `RESUME_EXTRACTION` (deterministic is authoritative for template layouts); a low-severity note says the AI missed it | Kept; not material |
| AI only, verbatim span validated | `RESUME_EXTRACTION` + `needs_confirmation` (the deterministic parser should have found it in a template layout) | `RESUME_EXTRACTION` (expected, because pre-structuring is partial) |
| AI interpretive item | `AI_INFERENCE` suggestion | Same |
| Neither found a required item | Added to the clarification checklist | Same |

**Output:** a `ReconciliationReport` stored on `resume_parses`, shown in review and used to set `needs_confirmation`.

---

## 9. Resume validation rules (`services/resume/validation_rules.py`)

These are deterministic rules, run on the reconciled result. Each produces `ValidationIssue{code, severity, field_path, locator, message, material}`.

| Code | Rule | Severity | Material |
|---|---|---|---|
| `CONTACT_EMAIL_MISSING` / `_INVALID` | At least one valid email | error / warning | yes |
| `CONTACT_PHONE_INVALID` | Phone doesn't parse | warning | yes |
| `ROLE_DATES_UNPARSEABLE` | A date span can't be parsed | warning | yes |
| `ROLE_DATES_ORDER` | Start date is after the end date | error | yes |
| `ROLE_DATES_FUTURE` | Start date is in the future | warning | yes |
| `ROLE_MULTIPLE_CURRENT` | More than one current role | info | no |
| `ROLE_OVERLAP` | Roles overlap by more than N months | info | no |
| `EMPLOYMENT_GAP` | Gap longer than N months | info (candidate only; never scored) | no |
| `SECTION_EMPTY` | A heading has no content | warning | no |
| `DUPLICATE_ENTRY` | Same title, organisation and dates appear twice | warning | yes |
| `CONFLICTING_EXTRACTION` | AI and deterministic results disagree (§8) | warning | yes |
| `CONFLICTING_SOURCES` | Different values across uploads (§10.3) | warning | yes |
| `LOW_EXTRACTION_CONFIDENCE` | AI confidence is below the threshold | warning | yes |
| `PROFESSIONAL_TITLE_MISSING` | No headline found; the template requires one | warning | — (the candidate supplies it) |
| `TEMPLATE_CONFORMANCE` | Template-layout upload deviates from the template (§5.1) | info | no |

---

## 10. Candidate Fact Base

### 10.1 Fact model

```python
class FactOrigin(StrEnum):
    CANDIDATE_INPUT      # entered directly by the candidate in the product
    RESUME_EXTRACTION    # verbatim-supported by an uploaded resume (deterministic and/or validated AI span)
    AI_INFERENCE         # interpretation by an AI worker
    SYSTEM               # computed by code from other facts (e.g. total years); normalising keeps RESUME_EXTRACTION

class VerificationStatus(StrEnum):
    UNCONFIRMED, CONFIRMED, REJECTED

class Provenance(BaseModel):
    origin: FactOrigin
    source_document_id: str | None
    locator: Locator | None          # block indices in the SourceDocument
    source_text: str | None          # verbatim span (masked text never stored as the value)
    extractors: list[str]            # e.g. ["template_parser@2", "resume_analyzer@v1:<model>"]
    agreement: Literal["both", "deterministic_only", "ai_only"] | None
    confidence: float | None
    worker_run_id: str | None

class Fact[T](BaseModel):
    fact_id: str
    kind: FactKind      # name, professional_title, email, phone, location, link, summary, skill,
                        # role (title, employer, employer_location, dates), role_bullet,
                        # education (qualification, institution, institution_location, dates),
                        # certification, project, project_bullet, ...
    value: T
    provenance: Provenance
    verification_status: VerificationStatus
    needs_confirmation: bool
    confirmation_reasons: list[str]
    issues: list[ValidationIssue]
    history: list[FactHistoryEntry]
```

### 10.2 Resume eligibility

`services/fact_base/eligibility.py::is_resume_eligible()` is the single source of truth for CLAUDE.md §18.3.

| Origin | Status | needs_confirmation | Eligible | Label |
|---|---|---|---|---|
| CANDIDATE_INPUT | not REJECTED | — | **Yes** | "Provided by you" |
| any | CONFIRMED | — | **Yes** | "Confirmed by you" |
| RESUME_EXTRACTION | UNCONFIRMED | false | **Yes, with provenance** | "From your uploaded resume" (never "verified") |
| RESUME_EXTRACTION | UNCONFIRMED | true | No, until confirmed | "Needs your confirmation" |
| AI_INFERENCE | UNCONFIRMED | — | **No** | "Suggestion" |
| any | REJECTED | — | No | "Rejected" |

**Invariants** (each one unit-tested):
1. Only candidate API actions set `CONFIRMED`.
2. `RESUME_EXTRACTION` is never labelled as verified.
3. Inferred facts never enter resume content unless the candidate confirms them.
4. A re-upload never changes a `CONFIRMED` or `CANDIDATE_INPUT` value.
5. Fact categories are preserved downstream.
6. **Identifier facts (name, email, phone, links) never originate from AI output.**

### 10.3 Merge on re-upload

1. Match each new fact to an existing one by kind and deterministic key. Roles match on title, employer and start date; skills on normalised name; bullets on the role match plus text similarity.
2. Same value: add the new provenance.
3. Different value where the existing fact is `CONFIRMED` or `CANDIDATE_INPUT`: keep the existing value and attach a proposal (`CONFLICTING_SOURCES`).
4. Different value where the existing fact is unconfirmed: replace it, record history, and flag `CONFLICTING_SOURCES` as material.
5. New item: add it.
6. A fact missing from the new upload is flagged "not in latest resume". It is never auto-deleted.

The whole merge is one guarded update with an optimistic revision check.

### 10.4 Review API

Endpoints:
- `GET /v1/me/fact-base`: facts, labels, issues, clarification list, checklist, the reconciliation summary, and the template conformance report where applicable
- `PATCH /v1/me/fact-base/facts/{fact_id}` (requires `expected_revision`)
- `POST /v1/me/fact-base/facts/{fact_id}/confirm` and `.../reject`
- `POST /v1/me/fact-base/facts` (creates a `CANDIDATE_INPUT` fact)
- `POST /v1/me/fact-base/proposals/{fact_id}/accept` and `.../dismiss`
- `POST /v1/me/fact-base/snapshots`
- `GET /v1/me/fact-base/snapshots[/{version}]`

### 10.5 Approval and snapshots

A snapshot is gated on these required items:
- name
- email or phone
- professional title
- at least one experience, education or project entry
- no error-severity issues on any eligible fact

The snapshot contains only resume-eligible facts, with their categories. Excluded facts are listed in the response. Snapshots are immutable, and everything downstream references a snapshot version.

---

## 11. Content generation and DOCX rendering

### 11.1 Content model

`ResumeContent` follows CLAUDE.md §18.12:

| Field | Contents |
|---|---|
| `candidate_name` | |
| `professional_title` | |
| `contact_details` | email, phone, location?, links[] |
| `summary` | |
| `experience[]` | job_title, employer, location?, dates, bullets |
| `skills[]` | |
| `education[]` | qualification, institution, location?, dates |
| `certifications[]` | |
| `projects[]` | name, bullets, url? |

Every element carries its `fact_ids`.

- Identity and structural fields are always copied from facts (decision R3).
- Only summary and bullet wording, selection and order may come from validated worker output (Phase 6).

### 11.2 Renderer (`documents/renderer.py`)

1. **Load and verify.** Load the template from `TEMPLATE_PATH` and verify its SHA-256 and layout signature.
2. **Locate prototypes** using the layout map (§3.2), never by style name.
3. **Build in the approved order:**
   1. Name, then title, then the contact line.
   2. SUMMARY.
   3. EXPERIENCE: role lines with `Employer – Location`, then bullets.
   4. SKILLS.
   5. EDUCATION: `Qualification - Institution, Location` lines, then the optional Certifications sub-section.
   6. PROJECTS.

   Sections with no eligible content are omitted. Each element is a deep copy of its prototype with the text set **per run role**, which keeps `pPr` and `rPr`.
4. **Date placement.**
   - Role lines use a tab character before the date.
   - Education lines also use a tab character at the defined right tab stop (§3.4). Space padding is never generated.
5. **Bullets.** Use one `numId` per bullet block.
6. **Hyperlinks.** Contact links and project titles become hyperlinks with the original run formatting.
7. **Clean up.** Remove all sample paragraphs. Keep `sectPr`.
8. **Text safety.** Strip XML-invalid characters.
9. **Core properties** are set deterministically: identifier, version `2`, title, and `subject` = resume version id.
10. **Save** to a new file. Never write to `assets/templates/`.

---

## 12. Validation of generated resumes (initial implementation)

This implements CLAUDE.md §4.5 ("Final resume generation") and the scope table in §18.13.

| Check | Implementation |
|---|---|
| Effective font, size and bold per run; margins; spacing; alignment; indentation | `documents/structural_validator.py` compares each paragraph with its prototype from `template_spec.py`. Font is resolved effectively (direct, then style, then defaults). Only `Normal` and `ListParagraph` may be used |
| Section order; Certifications only under EDUCATION | Structural validator |
| Native bullets mapped to the template's bullet abstract list; no glyph characters typed into the text | Structural validator, plus a regex check |
| Date alignment | Role and education lines: a tab character plus the 10080 right tab stop, with the date after the tab |
| No tables, text boxes, images, or content in headers or footers | Structural validator |
| Text extraction and reading order | Round trip: generated DOCX → extraction → `template_parser`, then compare with `ResumeContent` |
| Content completeness; no sample text; no placeholders | Comparison against `ResumeContent`. A deny-list of sample strings (`RAHUL SHOY`, `Bronze Studio`, `Redrock's Agency`, `Harvard University`, `ABC University`, `20XX`, …). No `[…]`, `{{…}}` or masking placeholders (`[NAME]`, `[EMAIL_n]`) |
| Factual mapping | Every element's `fact_ids` exist in the snapshot and are eligible |
| Layout heuristics (warnings) | Width estimate of each role and education line against the 7.0 in tab position (Arial width tables). A heading must not be the last element. Page estimate warns above 2 pages |
| Not verified initially | Clipping, overlap, actual page breaks and PDF fidelity. Reports contain `visual_validation: "not_performed"` |

A version becomes `ready` only when there are no structural, round-trip or content errors.

---

## 13. Resume version record

Each version records:
- `candidate_id`, `version_no`, `kind`
- `template_version` (2) and `template_sha256`
- `fact_base_snapshot_version`
- `job_id`
- `generated_at`
- `document_id`
- the validation report
- the change summary
- unresolved claims, which are kept out of the document

Uploaded DOCX files are `resume_documents` (input sources), not resume versions.

---

## 14. Future enhancements (approved requirements, not in the initial implementation)

| Enhancement | Roadmap |
|---|---|
| Rendered visual validation (clipping, overlap, page breaks, page count) | H-06 |
| PDF export from the final DOCX, plus visual comparison | H-06 |

---

## 15. What is adapted from Recruitment Service

| Piece | Reference | Treatment |
|---|---|---|
| Row → store → enqueue with a compensating failure write | `src/api/v1/documents/routes.py`, `DocumentRepository.mark_upload_failed` | Re-implement |
| Magic-byte detection | `src/data_processors/extractors/__init__.py::extract_document` | Re-implement at the API edge, DOCX only |
| DOCX traversal of the body, text boxes, header and footer bands | `src/data_processors/extractors/docx.py` | Port, emitting formatted blocks |
| PDF extraction techniques | `src/data_processors/extractors/pdf.py` | **Not applicable** (DOCX-only uploads) |
| User-facing message vs log message | `DocumentProcessorTransformException`, `describe_processing_failure` | Re-implement |
| LLM structured extraction with schema retry | `contact_extractor`, `invoke_with_retry` | Pattern reused for `resume_analyzer`. **Added:** masking before the call, source-span validation, reconciliation. The reference sends unmasked resume text to its contact extractor |
| PII masking with placeholders | `src/core/guardrails/pii_scanner.py` (Presidio, numbered placeholders) | The placeholder idea is reused, but deterministic and identifier-specific. **Not reused:** the reference stores original values in plain text next to the masked text |
| Fixed-layout parsing using bold text and heading shape | `src/services/recruitment/jd_parser_service.py` | Same approach for `template_parser` |
| Synthetic DOCX fixture builder | `tests/unit/data_processors/docx_builder.py` | Same approach |
| "Extracted never overwrites manual" | `CandidateRepository.update_identity(overwrite=False)` | Generalised |
| Template filling | none | Build new |
