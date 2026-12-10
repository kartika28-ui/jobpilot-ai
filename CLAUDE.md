# CLAUDE.md

# AI-Powered Job Discovery, Resume Optimization & Application Automation Platform

## Contents

1. Project Overview
2. Core Product Objectives
3. Fundamental Architecture
4. Resume Processing Architecture (4.5: deterministic and AI-based validation of uploads; DOCX uploads only)
5. ATS Optimization Architecture
6. Job Discovery Architecture
7. Job Matching Architecture
8. Resume Tailoring Architecture
9. Application Automation Architecture
10. Application Tracking and Gmail Integration
11. Security and Privacy Requirements
12. AI Model Configuration
13. Workflow Reliability and Observability
14. Development Principles
15. Initial Implementation Roadmap
16. Important Architectural Reference
17. Instructions for Claude
18. Canonical Resume Template and Regeneration Rules (approved template asset, typography, writing rules, factual validation, DOCX regeneration)
19. Approved Platform Decisions (users, database, authentication, storage, orchestration, AI providers, guardrails, job sources, application automation, retention, scope)

Planning documents (drafts awaiting approval) live in `docs/architecture/` and `docs/implementation/`. Where a draft document disagrees with this file, this file is authoritative.

## 1. Project Overview

We are building an AI-powered job discovery, resume optimization, job matching and application automation platform.

The primary goal is to help candidates manage their job search through an intelligent system that can:

1. Understand and maintain a structured representation of a candidate's professional profile.

2. Parse and validate resumes.

3. Maintain a reliable Candidate Fact Base containing verified candidate information.

4. Analyze resumes against general ATS compatibility guidelines.

5. Discover relevant job opportunities from multiple sources.

6. Evaluate job descriptions against candidate profiles.

7. Calculate candidate-job compatibility.

8. Generate tailored resumes for individual job opportunities.

9. Automate or assist with job applications.

10. Track applications and monitor subsequent communication.

The platform should reduce repetitive manual work while maintaining candidate control, factual accuracy, privacy and transparency.

This is not simply a resume builder or a job scraping tool. It is an integrated job-search automation system with specialized AI workers and deterministic backend services coordinated through a central workflow.

---

## 2. Core Product Objectives

The platform should achieve the following:

### 2.1 Candidate Profile Management

- Allow candidates to provide their resume and professional information.

- Maintain structured candidate information.

- Store skills, experience, education, projects, certifications and other relevant information.

- Maintain candidate preferences such as job roles, locations, employment types and salary expectations.

- Maintain a structured answer bank for recurring application questions.

- Support profile updates and information verification.

### 2.2 Resume Processing

- Accept resume uploads in **DOCX format only** (see Section 4.2). Uploads are not required to follow the approved DOCX template; uploaded resumes are input sources for the Candidate Fact Base.

- Extract structured candidate information.

- Validate extracted information.

- Maintain a structured Candidate Fact Base.

- Preserve candidate information provenance.

- Support resume versions.

- Generate updated resumes using the approved DOCX template.

- Preserve formatting, fonts, paragraph styles, headings and bullet structures.

### 2.3 ATS Resume Optimization

- Analyze resumes against general ATS compatibility guidelines.

- Evaluate resume structure, headings, formatting and keyword usage.

- Compare resume content with a target job description.

- Identify missing relevant information and improvement opportunities.

- Generate actionable recommendations.

- Avoid keyword stuffing.

- Never fabricate candidate qualifications or experience.

Important distinction:

ATS resume analysis and ATS application automation are separate components.

ATS resume analysis focuses on document structure, readability and job-description alignment.

ATS application automation focuses on interacting with external applicant tracking systems and completing application forms.

### 2.4 Job Discovery

- Discover job opportunities from multiple supported sources.

- Support a modular source-adapter architecture.

- Normalize job information into a common schema.

- Identify and remove duplicate listings.

- Store source information and job URLs.

- Track job availability and discovery history.

### 2.5 Job Matching

- Evaluate candidate eligibility using deterministic rules.

- Evaluate job descriptions against candidate information.

- Calculate a match score.

- Identify matching skills and missing requirements.

- Explain why a candidate is or is not suitable.

- Rank relevant opportunities.

### 2.6 Resume Tailoring

- Generate a job-specific resume using the candidate's verified Fact Base.

- Prioritize relevant experience and skills.

- Improve wording and presentation without changing factual meaning.

- Use relevant keywords naturally.

- Maintain the approved DOCX structure.

- Validate all generated content against the Fact Base.

- Generate a match report explaining the changes.

### 2.7 Application Automation

The platform should support three application modes.

**Track A: Automated Application**

- Integrate with supported ATS platforms or permitted application interfaces.

- Map candidate information to application fields.

- Use verified candidate information and approved answers.

- Submit applications only when the integration and user authorization permit it.

**Track B: Assisted Application**

- Open the relevant application workflow.

- Populate supported form fields.

- Allow the candidate to review the information.

- Require the candidate to perform the final submission.

**Track C: Manual Application Preparation**

- Prepare the tailored resume.

- Prepare application answers.

- Provide the application URL.

- Generate a structured application preparation packet.

- Allow the candidate to complete the application manually.

Application automation must respect applicable platform terms, access restrictions and user authorization. Do not assume every ATS supports automated submission.

### 2.8 Application Tracking

- Maintain application history.

- Track application status.

- Store applied date, company, position and source.

- Track subsequent status changes.

- Integrate with Gmail when authorized.

- Identify relevant application-related emails.

- Associate responses with existing applications.

- Support future interview and follow-up tracking.

---

## 3. Fundamental Architecture

The platform should use a modular architecture with a central orchestrator coordinating specialized workers.

The system should not consist of one large AI agent responsible for everything.

Each reasoning-intensive task should have a dedicated worker with:

- A clearly defined responsibility.

- A defined input schema.

- A defined output schema.

- An individual system prompt.

- A configurable AI model.

- Validation rules.

- Error handling.

- Logging and execution tracking.

A central orchestrator should control the overall workflow.

### 3.1 Central Orchestrator

Responsibilities:

- Initiate workflows.

- Determine execution order.

- Manage worker dependencies.

- Pass validated information between components.

- Maintain workflow state.

- Handle retries and timeouts.

- Handle failures and recovery.

- Prevent unnecessary repeated execution.

- Track worker outputs.

- Ensure that downstream workers receive validated data.

Workers must not independently modify unrelated application state or bypass the orchestrator's workflow controls.

### 3.2 Proposed Specialized Workers

The following are proposed logical responsibilities. Their final separation into agents, services or modules must be decided during implementation planning.

**Candidate and Resume Domain**

1. Resume Parser Worker

2. Resume Validation Worker

3. Candidate Fact Base Management

4. Resume Generation Worker

**ATS Optimization Domain**

5. ATS Analysis Worker

6. ATS Rule Evaluation Worker

**Job Discovery Domain**

7. Job Discovery Coordinator

8. Source Adapter Services

9. Job Normalization Service

10. Job Deduplication Service

**Job Evaluation Domain**

11. Job Description Analysis Worker

12. Candidate Eligibility Service

13. Job Matching Worker

14. Match Explanation Worker

**Resume Tailoring Domain**

15. Resume Tailoring Worker

16. Factual Consistency Validation Worker

17. Resume Quality Evaluation Worker

**Application Domain**

18. ATS Application Worker

19. Application Form Mapping Service

20. Application Answer Preparation Worker

21. Application Approval Workflow

**Tracking Domain**

22. Application Tracking Service

23. Email Monitoring and Classification Worker

These are logical responsibilities, not a requirement to create 23 separate LLM agents.

Use deterministic services for tasks that do not require language reasoning.

For example:

- DOCX extraction and generation.

- Schema validation.

- File validation.

- Job deduplication.

- Eligibility checks.

- Database operations.

- Application state transitions.

- Retry management.

Use AI workers where language understanding, semantic comparison, classification or generation is required.

---

## 4. Resume Processing Architecture

Resume processing is a foundational component.

The system uses one fixed, approved DOCX template (Section 18) to standardise the structure of every **generated** resume and to make regeneration predictable. Candidates do not have to upload their resume in that template. Uploaded resumes are input sources; they must be DOCX files, in any layout. The final resume is always generated from the approved template.

### 4.1 DOCX Template

The template should:

- Use consistent fonts and styles.

- Use standard section headings.

- Use simple paragraph structures and bullet points.

- Avoid unnecessary graphics and complex layouts.

- Avoid tables and multi-column layouts for essential resume content.

- Keep essential contact information in the document body rather than headers or footers.

- Support predictable document generation.

The fixed template is intended to improve the consistency of generated resumes and the reliability of re-extracting them during validation. It does not guarantee compatibility with every ATS.

The approved template file (`assets/templates/jobpilot-resume-template.docx`, version 2), its section order and its exact typography are defined in **Section 18** (18.1–18.2). That file is a canonical asset. Do not recreate it.

### 4.2 Resume Upload and Extraction

Expected flow:

1. Candidate uploads a resume as a **DOCX file**. DOCX is the only accepted upload format (approved 2026-11-24); other formats, including PDF, are rejected with a clear message. The DOCX may use any layout; the approved template layout is not required.

2. Backend validates the file type, size and structure.

3. The DOCX extraction service reads the document deterministically.

4. Extracted content is converted into structured information through both deterministic processing and AI-assisted analysis, as defined in Section 4.5. Every extracted value must reference its source location in the uploaded document.

5. Parsing logic identifies candidate details and professional information.

6. Validation checks identify missing, ambiguous or inconsistent information.

7. Candidate Fact Base is created or updated.

8. Candidate can review and confirm extracted information.

The exact parsing strategy should be finalized after reviewing the existing Recruitment Service implementation.

The required end-to-end order is:

extraction → Candidate Fact Base → content generation → DOCX generation from the approved template → validation

An uploaded resume is never edited and returned as the output.

### 4.3 Candidate Fact Base

The Fact Base is the authoritative structured representation of candidate information.

It should contain relevant information such as:

- Personal and contact details.

- Professional summary.

- Skills.

- Work experience.

- Job titles.

- Employment dates.

- Responsibilities.

- Achievements.

- Projects.

- Education.

- Certifications.

- Professional links.

- Candidate preferences.

- Additional verified information.

- Professional title (the headline shown under the candidate name in the approved template; see Section 18.1).

The schema must support optional fields. Do not force candidates to provide information that is not applicable.

Each fact should ideally preserve:

- Value.

- Source.

- Source document or candidate confirmation.

- Verification status.

- Relevant timestamps.

- Version information.

The Fact Base must distinguish between:

- Information extracted from the resume.

- Information provided directly by the candidate (entered in the product rather than extracted).

- Information explicitly confirmed by the candidate.

- Information inferred by an AI worker.

- Information that is missing or unverified.

AI-inferred information must never silently become verified candidate information.

The rules for using each category in a resume are defined in Section 18.3.

### 4.4 Resume Generation

Resume generation must follow this process:

1. Retrieve the approved Fact Base.

2. Retrieve the selected DOCX template.

3. Receive the target job description when tailoring is required.

4. Generate or improve relevant resume content.

5. Validate every factual claim against approved candidate information.

6. Populate the DOCX template programmatically.

7. Preserve document styles and formatting.

8. Re-extract the generated document.

9. Validate the resulting content.

10. Save the generated resume as a separate version.

Do not let an LLM generate arbitrary DOCX files from scratch.

The LLM should generate structured content. A deterministic document-generation service should populate the template.

DOCX should be the working master format. PDF or other export formats may be generated depending on the destination ATS requirements.

Section 18 contains the detailed requirements for this process:
- 18.12: the DOCX regeneration requirements.
- 18.13: the quality gates.
- 18.14: the regeneration workflow.
- 18.15: the required worker outputs.

### 4.5 Resume Processing: Deterministic and AI-Based Validation

*(Approved 2026-11-24.)*

All uploaded resumes must undergo both structural validation and AI-assisted content analysis.

Following the approved DOCX template does not eliminate the need for AI-based content analysis or validation.

#### Approved-template resumes

1. Identify the approved template layout.
2. Extract document content using deterministic DOCX processing.
3. Validate document structure and formatting against the approved template.
4. Prepare a privacy-protected representation for AI processing.
5. Send the redacted content to the AI model for semantic extraction, interpretation and content analysis.
6. Compare AI extraction results with deterministic extraction results.
7. Identify missing, conflicting or ambiguous information.
8. Build or update the Candidate Fact Base while preserving provenance and verification status.

#### Non-template resumes

1. Validate the uploaded file.
2. Extract available content using suitable deterministic extraction methods where possible.
3. Mask candidate name, email, phone numbers and URLs before external AI processing.
4. Send the redacted content to an AI model for structured extraction and interpretation.
5. Validate extracted information and identify ambiguities.
6. Build or update the Candidate Fact Base while preserving provenance and verification status.

#### Privacy requirements

Before any resume content is sent to an external AI provider, the specified personal identifiers must be masked, regardless of the uploaded document's layout.

The backend must retain and process those identifiers separately and merge them with extracted information through controlled validation.

The AI provider's contractual data-handling terms must cover both approved-template and non-template resume processing.

> **Implementation note** *(added during integration)*
>
> - **Masking must fail closed.** If the masked representation still contains a detectable email, phone number or URL, or a known name token, nothing is sent to the AI provider. Known name tokens come from the candidate's account profile and from deterministic extraction.
> - **No identifier values from the AI.** Identifier values (name, email, phone, URLs) are never taken from AI output. They come only from deterministic extraction or from candidate input.
> - **Merge by placeholder.** AI output may refer to identifiers only by their placeholders, and the backend merges the real values back in.

#### Final resume generation

All final resumes must be generated using the approved DOCX template, irrespective of the original uploaded format or layout.

The generated document must undergo deterministic structural validation and content validation before being made available to the candidate.

---

## 5. ATS Optimization Architecture

ATS optimization should be based on configurable rules rather than a single generic prompt.

The system should consider:

- Standard section headings.

- Contact information placement.

- Resume structure.

- Readable formatting.

- Relevant keywords.

- Job-specific terminology.

- Skills alignment.

- Experience relevance.

- Clear and concise bullet points.

- Formatting elements that may interfere with parsing.

The system should distinguish between:

**General ATS compatibility checks**

- Document readability.

- Structure.

- Section identification.

- Formatting.

- Contact information extraction.

**Job-specific optimization checks**

- Required skills.

- Relevant keywords.

- Experience alignment.

- Role-specific terminology.

- Missing relevant candidate information.

ATS guidance should be configurable because different platforms may parse and accept documents differently.

Do not claim that a resume is guaranteed to pass an ATS or be selected by an employer.

Section 18 adds two requirements for ATS work:
- Resume-level quality gates: Section 18.13.
- Job-description keyword mapping: Section 18.7.

---

## 6. Job Discovery Architecture

Job discovery should use a modular source-adapter architecture.

Each adapter should be responsible for retrieving jobs from a supported source.

A common job schema should be used regardless of the original source.

Potential job attributes:

- Job ID.

- Job title.

- Company.

- Description.

- Skills.

- Experience requirements.

- Education requirements.

- Location.

- Employment type.

- Salary information.

- Job URL.

- Source.

- Posted date.

- Discovery timestamp.

- Application URL.

- Availability status.

The system should normalize source-specific fields before storing jobs.

It should also support:

- Duplicate detection.

- Source tracking.

- Expired job detection.

- Repeated discovery protection.

- Rate limiting.

- Retry handling.

- Source-specific error handling.

Use supported APIs and permitted access methods. Do not assume unrestricted scraping is acceptable.

---

## 7. Job Matching Architecture

Job matching should use two stages.

### Stage 1: Deterministic Eligibility

Evaluate clear eligibility conditions such as:

- Experience requirements.

- Location preferences.

- Employment type.

- Required qualifications.

- Candidate-defined exclusions.

These checks should be implemented as backend rules wherever possible.

### Stage 2: AI-Based Matching

Evaluate semantic alignment between the candidate and job description.

Consider:

- Skills alignment.

- Relevant experience.

- Project relevance.

- Domain experience.

- Role responsibilities.

- Required versus preferred qualifications.

The output should contain:

- Match score.

- Matching skills.

- Missing requirements.

- Relevant experience.

- Potential concerns.

- Explanation of the score.

The score should be explainable and should not be treated as a guarantee of hiring success.

---

## 8. Resume Tailoring Architecture

Each job opportunity may require a different resume version.

The tailoring workflow should:

1. Retrieve the candidate Fact Base.

2. Retrieve the target job description.

3. Analyze the role requirements.

4. Identify relevant candidate experience and skills.

5. Determine which content should be prioritized.

6. Generate tailored resume content.

7. Validate generated claims against the Fact Base.

8. Populate the approved DOCX template.

9. Generate a match report.

10. Save the new resume version with its associated job ID.

Strict factual rules:

- Never invent skills.

- Never invent employment history.

- Never modify employment dates without verified correction.

- Never fabricate metrics or achievements.

- Never invent certifications or qualifications.

- Never present inferred information as confirmed.

- Never change the candidate's actual job title to a misleading title.

- Never use keyword stuffing.

The system may improve wording and presentation, but it must preserve factual meaning.

The detailed writing rules are in Section 18:
- 18.3: Fact Base sourcing.
- 18.4: summary.
- 18.5: experience bullets.
- 18.6: metrics.
- 18.7: job-description alignment.
- 18.8–18.11: skills, projects, education and contact information, and length.

They apply to every tailored resume.

---

## 9. Application Automation Architecture

The application engine should be modular.

Each supported ATS integration should be implemented independently through an adapter or integration module.

The application workflow should support:

- Application URL resolution.

- Form field identification.

- Candidate information mapping.

- Resume attachment.

- Answer-bank retrieval.

- Missing information detection.

- Candidate approval.

- Submission where supported and authorized.

- Submission confirmation.

- Application status persistence.

The system must not:

- Submit applications without required user authorization.

- Invent answers to application questions.

- Misrepresent candidate information.

- Bypass authentication or platform restrictions.

- Repeatedly submit duplicate applications.

Maintain a complete application execution history.

---

## 10. Application Tracking and Gmail Integration

Application tracking should maintain a persistent record of each application.

Possible statuses:

- Discovered.

- Eligible.

- Shortlisted.

- Resume Prepared.

- Awaiting Approval.

- Applied.

- Application Confirmed.

- Assessment Received.

- Interview Scheduled.

- Rejected.

- Offer Received.

- Withdrawn.

The exact state machine should be finalized during implementation planning.

Gmail integration, when authorized, should:

- Identify application-related emails.

- Classify relevant messages.

- Associate messages with the correct company and job.

- Extract useful status updates.

- Update application records through validated workflows.

Do not automatically treat every email mentioning a company as an application update.

---

## 11. Security and Privacy Requirements

Candidate information is sensitive and must be protected throughout the system.

Security must be enforced through backend architecture, not only through AI prompts.

Required considerations:

- Authentication and authorization.

- Candidate-level data isolation.

- Least-privilege access.

- Secure file upload.

- File type and content validation.

- Malware scanning where supported.

- Encryption in transit and at rest.

- Secure secrets management.

- PII-safe application logs.

- Controlled AI provider access.

- Provider data retention and training policies.

- Prompt injection protection.

- Data retention and deletion policies.

- Audit logs.

- Access monitoring.

Uploaded resumes, job descriptions and external content must be treated as untrusted data.

Instructions embedded in these documents must never override system prompts, developer instructions or application security rules.

Never expose one candidate's data to another candidate or unauthorized worker.

---

## 12. AI Model Configuration

Models must be configurable independently for different workers.

Do not hardcode model identifiers in worker implementation logic.

Use a centralized model configuration or registry.

Each worker should be able to define:

- Provider.

- Model identifier.

- Temperature or other supported generation parameters.

- Token limits.

- Timeout.

- Retry configuration.

- Structured output requirements.

The exact model selection should be based on the available model shortlist and task-specific evaluation.

Not every worker requires an LLM.

Where practical, model configuration should be changeable without modifying the worker's business logic.

---

## 13. Workflow Reliability and Observability

The platform must be designed for reliable long-running workflows.

Consider:

- Persistent workflow state.

- Idempotent execution.

- Retry policies.

- Timeouts.

- Failure recovery.

- Worker execution history.

- Structured logs.

- Cost tracking.

- Token usage tracking.

- Queue monitoring.

- Error categorization.

- Dead-letter or failed-task handling.

A failed worker should not cause the entire workflow to restart unnecessarily.

The system should be able to resume from a valid persisted state.

---

## 14. Development Principles

Follow these principles throughout development.

1. Build modular components.

2. Keep business logic separate from AI prompts.

3. Use deterministic code for deterministic tasks.

4. Use structured input and output schemas.

5. Validate all AI-generated outputs.

6. Keep worker responsibilities focused.

7. Avoid unnecessary agents and abstractions.

8. Avoid duplicating existing functionality.

9. Maintain clear separation between API, services, workers and data access.

10. Make integrations extensible.

11. Write unit and integration tests.

12. Preserve factual accuracy.

13. Keep candidate data secure.

14. Use configuration instead of hardcoded credentials and model identifiers.

15. Document significant architectural decisions.

Do not introduce additional infrastructure or technologies without explaining why they are required.

---

## 15. Initial Implementation Roadmap

The expected development sequence is:

### Phase 1: Resume Foundation

- DOCX template.

- Resume upload.

- DOCX extraction.

- Structured candidate schema.

- Fact Base.

- Candidate information validation.

- Resume versioning.

### Phase 2: AI Worker Framework

- Worker base architecture.

- Model registry.

- Prompt management.

- Input/output validation.

- Central orchestrator.

- Workflow state management.

- Error handling.

### Phase 3: ATS Optimization and Resume Generation

- ATS rule engine.

- Resume analysis worker.

- JD keyword analysis.

- Resume content improvement.

- DOCX generation.

- Generated document validation.

### Phase 4: Job Discovery

- Source adapters.

- Job normalization.

- Deduplication.

- Job persistence.

- Discovery scheduling.

### Phase 5: Job Matching

- Eligibility rules.

- Job description analysis.

- Candidate-job matching.

- Scoring.

- Match explanations.

### Phase 6: Resume Tailoring

- Job-specific content selection.

- Tailoring worker.

- Factual consistency validation.

- DOCX generation.

- Match report.

### Phase 7: Application Engine

- ATS integrations.

- Application form mapping.

- Answer bank.

- Approval workflows.

- Assisted and automated applications.

### Phase 8: Tracking and Automation

- Application state machine.

- Gmail integration.

- Email classification.

- Application updates.

- Workflow scheduling and recovery.

This roadmap is a starting point. Dependencies and implementation order must be validated through technical planning.

---

## 16. Important Architectural Reference

An existing internal project called Recruitment Service is available locally on the developer's Desktop.

It is an AI-powered multi-agent recruitment platform.

It should be studied as a technical reference for:

- Project directory organization.

- Multi-agent architecture.

- Worker and agent separation.

- Orchestration.

- Prompt management.

- Model configuration.

- Resume parsing.

- Structured data extraction.

- Validation.

- Backend service organization.

- Error handling.

- Testing.

Do not blindly copy its architecture.

The new platform has a different business objective:

- Recruitment Service evaluates candidates for employers.

- This platform helps candidates discover and apply for jobs.

Reuse proven engineering patterns where appropriate, but design the new workflows and data models around the candidate's job-search journey.

---

## 17. Instructions for Claude

Before implementing anything:

1. Read this entire document.

2. Inspect the existing repository.

3. Understand the existing architecture and dependencies.

4. Identify confirmed decisions and unresolved questions.

5. Do not assume technologies or models that have not been selected.

6. Do not begin large-scale implementation without an approved plan.

7. Explain architectural recommendations with their trade-offs.

8. Keep the system practical and maintainable.

9. Prefer small, independently testable implementation milestones.

10. Maintain this document when significant architectural decisions are approved.

11. For any work on resume content, resume templates or DOCX generation, follow Section 18 and inspect the approved template file before changing code.

The implementation blueprint is complete (`docs/architecture/`, `docs/implementation/`), and the platform decisions are approved (Section 19). Implementation proceeds task by task in the order of `docs/implementation/implementation-roadmap.md`, starting with Phase 0. Each task must pass its acceptance criteria and tests before the next one begins.

All proposed architecture must support the long-term goal of a reliable, modular and secure AI-powered job discovery and application automation platform.

---

## 18. Canonical Resume Template and Regeneration Rules

This section defines the mandatory resume-writing and DOCX-regeneration standard for the platform. It supplements Sections 4, 5 and 8. If a general instruction elsewhere conflicts with the concrete template rules below, follow the approved template and the factual-accuracy rules in this section.

### 18.1 Approved Template Is the Source of Truth

The approved resume template is the DOCX reference supplied with the project (the Rahul Shoy UI/UX Designer sample). Treat it as the canonical visual and structural reference.

**Approved template asset**

| Property | Value |
|---|---|
| File | `assets/templates/jobpilot-resume-template.docx` |
| Template version | **2** (approved 2026-11-24; replaces version 1) |
| SHA-256 | `c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb` |
| Page | US Letter (8.5 × 11 in), portrait, single column |
| Styles | Body paragraphs use `Normal` with direct run formatting. Bullets use `ListParagraph` with native Word bullet numbering. The template defines **no custom paragraph styles**. Code must identify elements by position, heading text and direct formatting, not by style name. The file also contains unused styles added by the editor that last saved it (for example `Heading`, which uses Liberation Sans). These must never be applied to generated content. |
| Not present in the file | Tables, text boxes, images, headers, footers, hyperlinks |

- This file is a canonical asset. Never regenerate it, re-save it from code, or recreate it from a written description.
- **Version history.**
  - Version 1 (SHA-256 `dc3d28a2…9a25`) was moved from the repository root on 2026-11-24.
  - On 2026-11-24 the product owner replaced it with version 2, which adds employer and school locations.
  - Version 2 was renamed from `jobpilot-resume-template (1).docx` to the canonical file name. Its SHA-256 was identical before and after the rename.
  - Version 1's bytes are no longer in the repository. No resume was ever generated from it.
- Any future move must preserve the exact bytes, verified with the checksum, and must update this table in the same change.
- The application must verify the checksum when it loads the template. A mismatch is a startup error, never a silent fallback.

Before implementing or changing resume generation:

1. Locate and inspect the actual reference DOCX in the repository or the explicitly configured template-assets location.
2. Do not recreate the document design from a screenshot or extracted plain text if the original DOCX is available.
3. Inspect its paragraph styles, run-level formatting, margins, tab stops, bullet definitions, spacing, alignment and section order.
4. Preserve the template's visual hierarchy and page layout when replacing sample content with candidate-specific content.
5. Keep the original reference template immutable. Generate a new output document for every resume version.
6. If the template file is missing, do not silently invent a replacement. Report that it is missing and ask for the approved template or an explicit approval to rebuild it.
7. If the template is intentionally updated, treat the new approved file as a new template version and record which version generated each resume.

The template's section order is:

1. Candidate name
2. Professional title
3. Contact details and portfolio/professional links
4. SUMMARY
5. EXPERIENCE
6. SKILLS
7. EDUCATION
8. PROJECTS

Keep these headings and this order unless the product owner explicitly approves a template revision. Omit a section only when there is genuinely no verified information for it; do not create empty headings or invent content to fill space.

**Approved decisions (2026-11-24):**

- **No CERTIFICATIONS section.** Do not introduce a separate CERTIFICATIONS section. Relevant certifications go under **EDUCATION**, in a clearly labelled "Certifications" sub-section. That sub-section reuses the template's existing paragraph formatting and adds no new layout elements. Omit it entirely when there are no relevant certifications.
- **No new sections or layout elements.** Location, links and certifications are placed within the existing structure, as described in Section 18.10.

### 18.2 Exact Reference Typography and Layout

**The approved DOCX file is the formatting source of truth.** The table below was verified against `assets/templates/jobpilot-resume-template.docx` (version 2) on 2026-11-24. If the table and the file ever disagree, the file wins, and the table must be corrected in the same change.

These are the baseline values to reproduce, not universal ATS rules:

| Element | Reference formatting |
|---|---|
| Font family | Arial throughout. It is inherited from the `Normal` style and document defaults, and most runs carry no explicit font; validation must check the *effective* font |
| Candidate name | 22 pt, bold, centred |
| Professional title | 12 pt, regular, centred |
| Contact details | 10.5 pt, regular, centred; items separated by ` \| ` |
| Section headings | 12 pt, bold, upper case |
| Company/job-title line | 11 pt; job title bold; then `  \|  Employer – Location` (regular; employer and location separated by ` – `, an en dash); dates right-aligned using a tab character and a right tab stop at 7.0 in (10080 twips) |
| Summary paragraph | 11 pt, regular |
| Experience and project bullets | 10.5 pt; native Word bullet list (`ListParagraph` + numbering; bullet glyph from the Symbol font, indent 0.25 in left with a hanging indent) |
| Skills lines | 11 pt; the category label (e.g. "Design Tools:") is bold, the items are regular |
| Project titles | 11 pt, bold |
| Education text | 11 pt regular; **one line per entry**: `Qualification - Institution, Location` (a hyphen before the institution, a comma before the location), with the dates at the right margin. The paragraph defines the same 7.0 in right tab stop. See the open issue below |
| Page margins | 0.75 inch on all sides |
| Section heading spacing | Approximately 11 pt before and 5 pt after |
| Bullet paragraph spacing | Approximately 2 pt after in the reference |
| Main body layout | Single column |
| Page size | Preserve the reference DOCX page size (US Letter in template version 2) |

> **Education date placement (decided 2026-11-24).** The product owner confirmed that template version 2 is correct as it is and must not be changed. Education lines show `Qualification - Institution, Location`, then a visual gap, then the dates at the right margin.
>
> - **In the template file**, the gap is made of spaces.
> - **In generated resumes**, the generator reproduces the same visual result with a single tab character aligned to the 7.0 in right tab stop that the education paragraph already defines. It does not copy the run of spaces, because a space-padded gap only lines up for the sample text's length. The template file itself is unchanged.
> - **Validation** checks that education dates sit at that tab stop, the same way experience dates are checked.

Important formatting rules:

- Match the supplied template first. Do not arbitrarily enlarge the name, alter body sizes, change margins or redesign spacing on each generation.
- Do not apply 3–4 pt bullet spacing, or any other value that differs from the approved template file, unless the approved template itself is revised to that value.
- Use Arial consistently. Avoid mixing fonts.
- Preserve bold emphasis, paragraph alignment, tab stops and the date placement used by the template.
- Keep candidate name, title and contact information in the document body, not in headers or footers.
- Use native Word paragraphs and bullet numbering. Do not simulate bullets with decorative symbols or images.
- Do not use tables, columns, text boxes, charts, skill bars, icons, photos or decorative graphics for essential resume content.
- Do not use headers or footers for essential candidate information.
- Do not shrink text below the template's body size to force content onto one page.
- Preserve a clean, readable result if the resume naturally requires a second page. Do not remove meaningful information merely to force one page.
- Avoid orphaned headings, isolated bullets, awkward page breaks, clipped text and overlapping content.
- Ensure dates, company names and role titles remain readable and in the correct reading order.

If a deliberate template redesign is approved, update this specification and the actual DOCX template together. Do not let code and documentation drift.

### 18.3 Resume Content Must Come From the Candidate Fact Base

The Candidate Fact Base is the only authoritative source for candidate-specific facts.

Before writing a resume, retrieve the latest approved candidate facts and their provenance. Use only facts that the verification policy below permits.

For each candidate claim, preserve the distinction between:

- Candidate-provided fact: entered directly by the candidate in the product.
- Confirmed fact: explicitly supplied or confirmed by the candidate.
- Source-extracted fact: extracted from a resume or document but not yet confirmed.
- Inferred suggestion: proposed by an AI worker and not confirmed.
- Missing information: not available.

**Verification policy (approved 2026-11-24)**

| Category | May appear in a generated resume? | Conditions |
|---|---|---|
| Candidate-provided | Yes | Used normally. |
| Candidate-confirmed | Yes | Used normally. |
| Source-extracted from a candidate-uploaded resume | Yes, with source provenance | The candidate is the author of their own resume, so these facts may be reused. Each one must keep its provenance: source document and location. It must never be labelled or described as *independently verified*, whether in the product, in API responses or in reports. Where an extracted value is materially ambiguous, the candidate must confirm it before it is included. Examples of ambiguity: an unparseable or conflicting date, an unclear title, a conflict with another source, or extraction confidence below the threshold. |
| AI-inferred | No | Never presented as an established fact. It may appear only as a suggestion or a clarification question until the candidate confirms it, at which point it becomes a confirmed fact. |
| Missing | No | Ask the candidate, or omit. Never fill gaps. |

Only candidate-provided, confirmed or (per the table) source-extracted facts may be presented as achievements, qualifications, dates, metrics or responsibilities. Never fabricate metrics, percentages, achievements, dates, qualifications or skills. Inferred suggestions and missing information must never be written as facts. The Candidate Fact Base must preserve all of these distinctions; they must not be collapsed when facts are reused.

If important information is missing or contradictory:

1. Create a concise clarification list.
2. Ask the candidate to confirm or correct the information.
3. Keep unresolved fields out of the final resume or mark them internally as unresolved.
4. Do not guess dates, job titles, company names, degree names, locations, tools, project scope or achievements.

Never use sample content from the reference template as candidate information. The name, contact details, companies, dates, university and project descriptions in the sample are placeholders/examples unless separately confirmed for the actual candidate.

### 18.4 Professional Summary Writing Rules

Write a concise, role-specific summary of approximately 2–3 sentences. The summary should quickly communicate:

- The candidate's actual professional identity and target role.
- Verified years or level of experience, when known.
- Relevant domains, products or environments.
- The strongest role-relevant skills and tools.
- One meaningful, verified differentiator or achievement, where available.

Writing rules:

- Start with the candidate's actual professional role or specialisation.
- Use direct, specific language.
- Prefer concrete capabilities over generic self-description.
- Avoid first-person pronouns.
- Avoid empty phrases such as "hardworking", "passionate", "dynamic", "go-getter", "results-driven" and "highly motivated".
- Do not repeat the entire skills list in sentence form.
- Do not claim expertise, leadership, seniority or years of experience unless supported by the Fact Base.
- Do not make the summary a long career objective.
- Tailor the emphasis to the target job description when generating a job-specific version, without changing the candidate's actual professional identity.

A useful framing pattern is:

> "[Actual role/experience level] with experience in [verified domain or work type]. Skilled in [two to four relevant capabilities/tools], with demonstrated contribution to [verified outcome, product area or responsibility]."

This is a writing pattern, not fixed text. Generate natural wording from the candidate's actual facts.

### 18.5 Experience Bullet Writing Rules

The EXPERIENCE section must use concise, meaningful bullets. Each bullet should normally communicate one contribution or outcome in one sentence.

Preferred framing:

> Action verb + specific work/contribution + method, scope or context + verified result/impact (when available).

Examples of useful action verbs, only where accurate:

- Designed
- Built
- Developed
- Implemented
- Improved
- Streamlined
- Analysed
- Evaluated
- Led
- Coordinated
- Collaborated
- Delivered
- Automated
- Optimised
- Reduced
- Increased
- Maintained
- Supported

Rules:

1. Start each bullet with a strong, accurate action verb.
2. Describe what the candidate personally did, not what the whole team did unless the candidate's role is clear.
3. State the product, workflow, feature, audience, platform, process or deliverable where known.
4. Include relevant tools, methods, technologies or design/research practices naturally.
5. Explain the outcome or business/user impact when evidence exists.
6. Keep each bullet short and focused. Prefer one sentence and avoid long paragraphs.
7. Remove repeated bullets that communicate the same contribution.
8. Avoid vague claims such as "worked on various tasks", "responsible for", "helped in many projects" or "improved user experience" without explaining what changed.
9. Do not turn routine responsibilities into fabricated achievements.
10. Do not use first-person wording.
11. Use past tense for previous roles and consistent present tense for current responsibilities, unless describing a completed achievement.
12. Keep the job title, employer and employment dates accurate. Never upgrade or rename a role to match a target job title.

When no measurable outcome is available, write a strong factual contribution rather than inventing a metric. A clear description of scope and contribution is better than a fabricated percentage.

### 18.6 Metrics, Percentages and Quantified Achievements

Use numbers and percentages when they are available, meaningful and supported by evidence. Quantification can make a resume more specific, but it is not mandatory for every bullet.

Acceptable metrics may include verified:

- Percentage increase or decrease.
- Time saved or processing time reduced.
- Number of users, customers, candidates, screens, workflows or projects.
- Revenue, cost or conversion impact.
- Error-rate or defect reduction.
- Performance, reliability or productivity improvement.
- Delivery volume, frequency or scale.

Rules for percentages:

- Never invent a percentage or numerical result.
- Never add an arbitrary "10–30%" improvement to make a bullet sound impressive.
- Do not convert a qualitative statement into a numerical claim without source data.
- Preserve the exact metric and unit supplied by the candidate.
- Include the baseline, timeframe or measurement context when needed to make the percentage understandable.
- Distinguish percentage change from percentage-point change.
- Do not imply that the candidate personally caused an outcome when the evidence only establishes team-level impact.
- If the candidate remembers an approximate result, ask for confirmation and label it as approximate only if the candidate approves.
- If no metric exists, omit the number and describe the scope, action and outcome qualitatively.

Good framing when evidence exists:

- "Reduced [process/time/error] by [verified percentage] by [specific action]."
- "Improved [verified metric] from [baseline] to [result] over [time period]."
- "Delivered [verified number] [screens/features/projects] for [product or user group]."
- "Automated [verified workflow], reducing [measured manual effort or turnaround time]."

Do not force every bullet into a percentage-based format. Credibility is more important than numerical density.

### 18.7 Job Description and Role Description Alignment

When tailoring a resume to a target job description:

1. Parse the job description into required skills, preferred skills, responsibilities, tools, domain terms, qualifications and experience expectations.
2. Identify which requirements are supported by the Candidate Fact Base.
3. Prioritise the candidate's most relevant verified experience and projects.
4. Use the employer's terminology where it accurately describes the candidate's existing experience.
5. Include relevant exact keywords naturally in the summary, skills and experience bullets.
6. Keep each experience bullet short, direct and specific.
7. Do not copy entire job-description sentences into the resume.
8. Do not add a required skill simply because it appears in the job description.
9. Do not imply experience with a tool, framework, industry or responsibility that the candidate does not have.
10. Do not hide material gaps or misrepresent preferred qualifications as completed qualifications.

The target job description is a relevance guide, not a source of candidate facts.

Maintain a keyword mapping internally with:

- Job-description term.
- Requirement type (required/preferred/responsibility).
- Candidate evidence.
- Resume section where the term is supported.
- Status (supported, partially supported, unsupported).

Use unsupported keywords only in an internal gap report, never as claimed candidate skills.

### 18.8 Skills Section Rules

Keep the SKILLS section compact, scannable and relevant.

- Use clear skill categories that fit the candidate's actual profession.
- Use standard industry terminology and commonly recognised tool names.
- Include exact job-description terminology only when supported by candidate evidence.
- Avoid proficiency bars, star ratings, visual scales and self-assigned percentages.
- Avoid generic soft skills unless they are relevant and evidenced.
- Remove duplicate skills and outdated or irrelevant items.
- Do not list a technology merely because it appeared in a project description if the candidate did not use it.
- Do not label a skill "expert", "advanced" or "proficient" without candidate-confirmed evidence.
- Keep spelling and product names accurate.

Possible categories can include Design Tools, Technical Skills, Core Skills, Research and Testing, Frameworks or Platforms. Select only categories appropriate to the candidate's profile; do not force irrelevant categories into every resume.

### 18.9 Projects Section Rules

Use projects to demonstrate relevant practical work, particularly when professional experience alone does not show the required skills.

For each project, include only the most useful details:

- Project name.
- Candidate's actual role or contribution, where known.
- Problem, product or user need.
- Work performed and relevant methods/tools.
- Verified outcome or deliverable.
- Project URL or case-study link, if supplied.

Use one or two concise bullets per project where possible. Avoid turning the project into a long case study inside the resume.

Do not invent project users, research sample sizes, features, technologies, client names, business results or retention/conversion improvements.

Prioritise projects relevant to the target role. Do not remove a relevant project simply to make the resume shorter; first remove repetition and low-value wording.

### 18.10 Skills, Education, Dates and Contact Information

- Preserve the candidate's name and contact information exactly as confirmed.
- Use a professional email address and working phone number supplied by the candidate.
- Preserve portfolio, LinkedIn, GitHub or other professional URLs exactly as provided; never construct or guess URLs.
- Use consistent, readable date formats across all roles and education entries.
- Use "Present" only for a role confirmed as current.
- Do not infer employment duration from incomplete dates.
- Use the official degree, institution and qualification names supplied by the candidate.
- Include location only when available and useful.
- Include certifications only when the candidate has actually earned them; preserve issuer and date where known.
- Do not create empty labels or placeholder text in a final candidate-facing resume.

**Placement within the approved template (decisions approved 2026-11-24)**

- **Candidate location.** May be added as one item in the existing contact-details line, when the candidate has provided it and it is relevant.
- **Target job location.** Never written into the resume.
- **Professional links.** LinkedIn, GitHub and portfolio URLs provided by the candidate go in the existing contact-details line, in the order and with the text the candidate provided. They may be real hyperlinks, but must keep the contact line's run formatting.
- **Project links.** When the candidate has provided a valid URL for a project, the project name may be a hyperlink. It keeps the project-title formatting. Do not add a separate URL line.
- **Certifications.** Placed under EDUCATION, in a sub-section labelled "Certifications", using the template's existing paragraph formatting (see Section 18.1).
- **Employer location.** Rendered on the company/job-title line as `Employer – Location` when the candidate's facts contain it. When there is no location, render the employer alone, with no trailing dash.
- **School / institution location.** Rendered on the education line as `Institution, Location` when the candidate's facts contain it. When there is no location, render the institution alone, with no trailing comma.
- These two locations are the candidate's own history. They are unrelated to the target job's location, which is never rendered.
- **No new structure.** Do not add sections, columns, tables, icons or any other layout element to accommodate these items.

### 18.11 Length and Content Prioritisation

The resume should be as concise as possible without removing relevant evidence.

- Aim for one page when the candidate's verified experience and projects can be represented clearly.
- Use two pages when necessary for meaningful, relevant experience.
- Do not force a one-page limit by shrinking fonts, removing useful detail or using cramped spacing.
- Prioritise recent and role-relevant experience.
- Reduce older or less relevant roles to fewer bullets where appropriate.
- Remove repeated responsibilities, generic statements and unrelated details.
- Keep bullets focused on one contribution each.
- Do not add a separate objective, references section or extra heading unless the candidate's context or approved template requires it.

### 18.12 Deterministic DOCX Regeneration Requirements

The LLM must produce structured resume content, not an arbitrary formatted document.

Use a deterministic DOCX generation service to populate the approved template.

Recommended logical content structure:

```text
- candidate_name
- professional_title
- contact_details
  - email, phone
  - location (optional; candidate's own location only)
  - links[] (optional; LinkedIn / GitHub / portfolio, exactly as provided)
- summary
- experience[]
  - job_title
  - employer
  - location (optional; rendered as `Employer – Location` on the job-title line)
  - start_date
  - end_date
  - bullets[]
- skills[]
  - category
  - items[]
- education[]
  - qualification
  - institution
  - location (optional; rendered as `Institution, Location` on the education line)
  - start_date (optional)
  - end_date
- certifications[] (optional; rendered under EDUCATION as a "Certifications" sub-section)
  - name
  - issuer (optional)
  - date (optional)
- projects[]
  - name
  - bullets[]
  - url (optional; rendered as a hyperlink on the project name)
```

This is a logical structure; final schema names and types must be defined in the implementation specification and validated using the project's schema library.

Generation requirements:

1. Load the approved DOCX template.
2. Replace sample text in the correct paragraphs and runs.
3. Preserve paragraph styles, run formatting, numbering, margins, tab stops and section properties.
4. Add or remove repeated experience/project paragraphs using cloned template paragraphs with the same formatting and numbering definitions.
5. Never replace the entire document with plain text.
6. Never use a table or text box to simplify implementation.
7. Preserve hyperlinks as real hyperlinks when the template supports them. Template v2 contains no hyperlinks. The generator adds hyperlinks only for contact links and project names (Section 18.10), and must keep the surrounding run formatting.
8. Escape or safely handle special characters.
9. Ensure long text wraps naturally without clipping.
10. Save each output as a new version; never overwrite the original template.
11. Record candidate ID, resume version, template version, target job ID (if any), generation timestamp and source Fact Base version.
12. Keep the DOCX as the editable master. Generate PDF from the final DOCX when requested or required. *(PDF generation is a future enhancement; see Section 18.13.)*

The document-generation service should be deterministic: identical structured input and template version should produce materially identical document content and layout.

### 18.13 Resume Validation and Quality Gates

Every generated resume must pass automated and, where needed, visual checks before being marked ready.

**Factual validation**

- Every company, title, date, qualification, skill, project and metric maps to approved candidate evidence.
- No unsupported claims or fabricated numbers exist.
- No sample-template content remains.
- No unresolved placeholders remain in a final document.

**Content validation**

- Standard section headings are present and in the approved order.
- Summary is concise and role-relevant.
- Bullets are clear, action-led and non-repetitive.
- Keywords are relevant and naturally used.
- No keyword stuffing or copied job-description paragraphs exist.
- Spelling, grammar and punctuation are consistent.

**Document validation**

- Font family and sizes match the approved template.
- Margins, paragraph spacing, alignment, indentation and bullet formatting are preserved.
- Essential contact details are in the document body.
- No essential information is placed in images, shapes, headers or footers.
- Text extraction returns the correct reading order.
- No content is clipped, overlapping or missing.
- Page count and page breaks are acceptable.
- DOCX opens successfully.
- PDF export, when generated, visually matches the DOCX.

**Validation scope by phase (approved 2026-11-24)**

| Check | Initial implementation (required) | Future enhancement (still a requirement, not yet scheduled) |
|---|---|---|
| Fonts and sizes per element; margins; paragraph spacing, alignment and indentation | Structural DOCX validation against the approved template's values | — |
| Section headings and order; Certifications sub-section placement | Structural validation | — |
| Bullets use native numbering; no simulated bullets | Structural validation | — |
| Date alignment (right tab stop at 7.0 in, dates in the tab position) | Structural validation | — |
| No tables, text boxes, images, headers or footers carrying content | Structural validation | — |
| Text extraction and reading order | Re-extract the generated DOCX and compare it with the structured content | — |
| Content completeness; no sample-template content; no placeholders | Automated comparison with the structured content | — |
| Layout issues: overlong title/employer lines colliding with right-aligned dates, headings at the end of content, estimated page count | Heuristic detection where possible, reported as warnings | Exact detection by rendering |
| Clipping, overlap, actual page breaks, page count | Not verified, so reported as a limitation | Rendered visual inspection |
| PDF export and visual match with DOCX | Not provided | PDF rendering and visual comparison |

- **No rendering infrastructure initially.** The first implementation must not add headless LibreOffice or any other PDF or rendering infrastructure.
- **Visual validation is deferred, not dropped.** Visual validation and PDF export remain requirements of this document, scheduled as a future enhancement. They must not be silently removed.
- **Report the limitation.** Until visual validation exists, every validation report must state that visual layout was not verified.

A resume must not be labelled "ATS guaranteed" or assigned a guaranteed pass score. Report concrete checks performed and any remaining limitations.

### 18.14 Resume Regeneration Workflow

Whenever a candidate asks to create, update, regenerate or tailor a resume, follow this workflow:

1. Identify the candidate and retrieve the latest approved Candidate Fact Base.
2. Retrieve the current approved template version.
3. Determine whether this is a general resume refresh or a job-specific tailored resume.
4. If job-specific, retrieve and analyse the target job description.
5. Compare the required information with the Fact Base.
6. Ask concise clarification questions for missing or contradictory high-impact facts.
7. Draft structured content using the writing rules in this section.
8. Run factual consistency and keyword relevance checks.
9. Populate the approved DOCX template programmatically.
10. Re-extract and validate the generated DOCX.
11. Render and inspect the document visually. *(Future enhancement. Until then, run the structural and heuristic layout checks in Section 18.13 and report that visual layout was not verified.)*
12. Generate a PDF if requested. *(Future enhancement. PDF export is not available in the initial implementation.)*
13. Save a new immutable resume version with its provenance.
14. Provide a concise change summary and identify any remaining information gaps.

Do not regenerate from the last generated resume alone when the latest Fact Base is available. The Fact Base remains authoritative; previous resume versions are outputs and historical records, not the source of truth.

### 18.15 Required Output From Resume Workers

The resume-writing workflow should return structured outputs containing:

- generated resume content by section;
- evidence/source references for candidate claims;
- unsupported or unresolved claims (these must not enter the document);
- job-description keywords used and their supporting evidence;
- missing information requiring candidate confirmation;
- factual validation result;
- document validation result;
- template version;
- resume version identifier;
- target job identifier, when applicable;
- concise change summary.

Keep internal evidence and validation metadata outside the candidate-facing resume unless the product explicitly requires otherwise.

### 18.16 Operating Instruction for Claude

When working on resume generation or resume-template changes:

- Read this section before changing prompts, schemas or document-generation code.
- Inspect the actual approved DOCX template rather than relying only on this written specification.
- Keep the DOCX template and this section synchronised.
- Keep content generation separate from document rendering.
- Keep factual validation separate from stylistic rewriting.
- Prefer deterministic formatting code over asking an LLM to control fonts and layout.
- Add tests for section ordering, text extraction, formatting preservation, repeated bullets, long content, missing optional sections and multi-page output.
- Do not change the approved template or writing rules without documenting the reason and updating the relevant tests.

---

## 19. Approved Platform Decisions

*(Approved by the product owner on 2026-11-24. These override any conflicting recommendation in the draft planning documents. Items 3, 4 and 5 were revised on 2026-12-10 after reviewing the CareerPilot AI plan; the revision is noted inline in each item.)*

1. **Users.** A personal tool for 2–4 users for now. Candidate-level data isolation is still mandatory, because the system holds several people's resumes.

2. **Database.** MongoDB for application data: Fact Base, resumes, jobs, matches, applications, workflow and worker runs, and audit.

3. **Authentication and authorisation.** *(Revised 2026-12-10 — simplified for a 1–4 person private tool; replaces the fuller in-house identity stack approved 2026-11-24.)* Simple, allowlisted authentication. No vendor-managed user pool or external identity provider manages identity, and no enterprise identity platform is built.
   - Approved approach: either (a) Google OAuth 2.0 sign-in restricted to an allowlist of approved candidate email addresses, or (b) email/password with Argon2 hashing via `pwdlib`. Pick whichever is faster to implement first; both can coexist.
   - The application always issues its own session token (a `PyJWT`-signed JWT) after sign-in; Google is only used to verify identity, never as the session authority.
   - **Not required for the initial implementation:** self-serve email verification, password-recovery flows, refresh-token rotation, or session-revocation infrastructure. Add these only if real usage demonstrates a need — do not build them speculatively.
   - Basic rate limiting on the login endpoint is still required, since it is cheap and prevents credential-stuffing against the allowlist.
   - Roles and permissions are seeded and maintained through migrations, and authorisation decisions are made by the application. Roles stay minimal (`candidate`, `admin`).
   - **Identity store: MongoDB, no tenants.** Users, credentials, sessions and the email allowlist all live in MongoDB, in the same database as the application data. There is no tenant model and no MySQL.

4. **Object storage.** *(Revised 2026-12-10 — replaces the Google Cloud Storage decision approved 2026-11-24.)* MongoDB GridFS / BSON, behind a `FileStorageService` abstraction, for both production and development/test. Store file metadata (owner, file type, original filename, version, created date) alongside the file content. Keeping the abstraction in place means the backing store can be swapped for an S3-compatible provider later, without rewriting the services that call it, if file volume grows enough to justify it.

5. **Orchestration.** A custom workflow step runner whose state is persisted in MongoDB and executed by Celery. Completed steps are skipped on retry. LangGraph is not the orchestrator. *(Clarified 2026-12-10: Celery stays as the step executor. The Celery broker technology — Redis or a lighter alternative — is not fixed in advance; decide it when the first Celery-backed workflow is actually implemented (Phase 1B), and use the simplest option that unblocks that work. Likewise, rate-limit and cost-budget counters default to MongoDB-based counters unless Redis is already in place for the broker; only add Redis as committed infrastructure when an actual operational need — real concurrency, real queueing — makes it necessary, not speculatively.)*

6. **AI providers and models.**
   - OpenAI is the target provider, with data handling for India.
   - Model identifiers will be supplied later.
   - Until then, an open-source model served by **Ollama** is the configured default and fallback.
   - Provider and model must be pure configuration per worker (Section 12). Switching a worker to OpenAI must need only a configuration change.
   - The masking rules in Section 4.5 apply to every external provider. They also apply to Ollama, so that switching provider never changes what leaves the masking boundary.

7. **Guardrails.** Structural defences only, at first:
   - identifier masking (Section 4.5), which fails closed;
   - the workflow pauses when the candidate's name cannot be identified;
   - over-masking is accepted;
   - untrusted-content wrapping, schema-constrained outputs and fact validation;
   - lightweight heuristic checks for suspicious text.

   No ML classifiers in the initial implementation.

8. **Template.** Version 2 is approved as is. Education-date placement is described in Section 18.2.

9. **Job discovery.** The goal is to remove manual searching across job portals. Discovery runs automatically across independent source adapters.
   - **Markets:** India first, then international remote roles explicitly open to applicants in India, then other markets later.
   - **Sources:**
     - official public job-board interfaces (Greenhouse, Lever, Ashby);
     - official job-search APIs such as Adzuna, subject to availability and permission;
     - LinkedIn, Indeed and Naukri **only through authorised integrations or partnerships**;
     - company career pages where automated access is permitted;
     - candidate-pasted job descriptions and URLs as a fallback.
   - **Compliance:**
     - Never scrape a portal without confirming that the access and commercial use are permitted.
     - Never bypass authentication, CAPTCHAs, rate limits or access restrictions.
     - Keep an access policy and a configurable rate limit for each source.
     - A restricted source can be disabled without affecting the others.
   - **Automation:**
     - multi-source search, querying sources in parallel where appropriate;
     - normalisation and deduplication;
     - eligibility filtering;
     - AI matching and ranking;
     - search history, source tracking and scheduled refreshes.

10. **Application automation** is built progressively, in this order.
    - **Track C first, the application packet:**
      - tailored resume
      - **customised cover letter**
      - suggested answers
      - candidate details and supporting documents
      - job URL and instructions

      The candidate submits it themselves.
    - **Track B, a browser extension with the candidate present:**
      - form detection and field mapping are deterministic where possible, and AI helps with ambiguous fields and questions;
      - data is retrieved through authenticated backend APIs;
      - the candidate reviews everything and explicitly approves final submission.

      Server-side browser automation is **not** part of the initial implementation.
    - **Track A** only through officially supported APIs or authorised ATS integrations. Never assume a public application page offers an authorised submission API.
    - **Requirements for every track:**
      - candidate authorisation for every application action;
      - no fabricated information;
      - confirmation for sensitive declarations and material answers;
      - duplicate prevention;
      - full execution history and audit;
      - the resume version and answers are stored with each application.
    - **Application states** must distinguish prepared, form-filled, submitted, failed and candidate-confirmed. Never claim an application was submitted unless the submission is confirmed.

11. **Data retention and deletion.**

    | Data | Retention |
    |---|---|
    | Uploaded resumes | Until the candidate deletes them or the account is deleted |
    | Generated resumes and application documents | Until the candidate deletes them or the account is deleted |
    | AI inputs and outputs | Up to 90 days, then raw content is deleted and only necessary operational metadata is kept |
    | Email bodies and attachments | Never persisted |
    | Email processing metadata | Only the minimum needed for application tracking |
    | Audit logs | 1 year, excluding passwords, tokens, resume contents and email bodies |
    | Deleted accounts | Access disabled immediately; deletion from primary systems completed within 30 days |

    - Retention applies consistently across every storage system in use: MongoDB (application data, identity, and files via GridFS — item 4), Celery/broker results and rate-or-cost counters wherever they end up living (item 5), and temporary files. The original decision text named MySQL, MinIO and Google Cloud Storage; none of those are used, per items 3 and 4.
    - Expired AI inputs and outputs are cleaned up automatically.
    - Account deletion includes previous resume versions and derived documents.
    - A deletion workflow tracks completion across all storage systems.
    - Backup retention is defined separately: deleted-account data should expire from backups within 30 days where technically supported, and restored backups must reapply pending deletion requests.
    - Only legally required records are kept, with restricted access and documented exceptions.
    - No sensitive candidate information goes into application or audit logs unnecessarily.

12. **Gmail integration.** Still open. Needed only for Phase 8.

13. **Scope.** Backend first. This repository contains the backend and workers only. *(Clarified 2026-12-10: the frontend is decided as a Streamlit application, but it is still deferred — it lives outside this repository's implementation order, which proceeds through the backend phases in `docs/implementation/implementation-roadmap.md` first.)*

14. **Hosting and data region.** *(Resolved 2026-12-10.)* No cloud deployment for now. This runs entirely on the candidate's own machine, for 2–3 known users on the same local network: MongoDB running locally (not Atlas), the Streamlit app started locally (not Streamlit Community Cloud), and the FastAPI backend bound to localhost or the local network. The US-hosting question raised by the CareerPilot AI plan does not apply while nothing leaves the local machine. Revisit this decision if the tool is ever deployed off-machine.
