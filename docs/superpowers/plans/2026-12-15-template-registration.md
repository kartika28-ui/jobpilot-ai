# R-01 Template Registration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the approved DOCX template (`assets/templates/jobpilot-resume-template.docx`, v2) the verified, single source of formatting truth: a frozen structural signature plus checksum that any future load re-checks, so the template can never silently drift or be replaced with something that merely looks similar.

**Architecture:** `src/documents/template_spec.py` extracts a content-independent, formatting-only signature from a loaded `python-docx` `Document` (styles, sizes, alignment, spacing, indentation, tab stops, bullet numbering, and each run's *effective* font/size — resolved through the run → style → document-defaults fallback chain, since most runs in this file carry no explicit font). That extraction function runs once against the real template to produce a frozen `EXPECTED_LAYOUT` constant, committed as source. `load_verified_template()` then checks the live file's SHA-256 and re-extracted signature against those two frozen values on every call, so a corrupted, edited, or substituted file fails loudly instead of silently parsing as if nothing changed.

**Tech Stack:** `python-docx` (already added as a dependency), stdlib `hashlib` for the checksum. No other new dependency.

**Spec:** `CLAUDE.md` §18.1–18.2 (the approved template, its typography table, and the operating rules — "never regenerate it, re-save it, or recreate it from a description"), `docs/implementation/implementation-roadmap.md` (task R-01), `docs/architecture/resume-processing.md` §3.2 (the layout-map reference), `docs/architecture/project-structure.md` (`src/documents/`, `assets/templates/` read-only).

The template's actual structure was inspected directly (not assumed from the written spec, per CLAUDE.md §18.16) using `python-docx` against the committed file. Every concrete value in this plan — paragraph count, sizes, spacing, tab stop position, bullet font — was read from the real file and matches `CLAUDE.md` §18.2's table exactly; no correction to that table is needed.

## Global Constraints

- The template file is a canonical asset: no code path may write to `assets/templates/jobpilot-resume-template.docx`, ever (CLAUDE.md §18.1).
- The template's SHA-256 is `c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb` — verified against the committed file during planning.
- `TEMPLATE_PATH` and `TEMPLATE_SHA256` are settings (roadmap R-01), not hardcoded constants used directly by business logic — but the *expected structural signature* is a frozen value in source, not a setting, since it must change only when a human deliberately approves a new template version (CLAUDE.md §18.1 item 7).
- `tests/support/docx_builder.py` builds synthetic test documents only — it must never read, copy, or derive from the real template file.
- Strict TDD: a failing test is written and run before any implementation line (superpowers:test-driven-development).

## Review Focus

- No code path — including this task's own tests — may write to `assets/templates/jobpilot-resume-template.docx`; a session-scoped guard across the *whole* suite is what the roadmap's acceptance criteria actually asks for, not just this task's own tests.
- A single-byte mutation to the template file must be caught by the checksum check and must fail loudly, not silently load a subtly different document.
- A formatting-only mutation (e.g. one run's bold flag flipped, with the rest of the document byte-identical in structure) must be caught by the structural signature check specifically — proving the signature check does real work of its own, not just a second way to notice the checksum already failed.
- Most runs in the real file carry no explicit font or size (`run.font.name is None`), inheriting Arial/11pt from the document's `docDefaults` — a signature that reads `run.font.name` directly without resolving the effective value would wrongly see "no font" on the majority of the document.
- `docx_builder.py`'s synthetic documents must not be mistaken for the template itself anywhere downstream — nothing it builds should resolve to, or be confused with, `TEMPLATE_PATH`.

---

## Task 1: The layout-signature extractor and effective-font resolution

**Files:**
- Create: `src/documents/__init__.py`
- Create: `src/documents/template_spec.py`
- Test: `tests/unit/documents/__init__.py` (empty, package marker)
- Test: `tests/unit/documents/test_template_spec.py`

**Interfaces:**
- Produces: `src/documents/template_spec.py` —
  - `RunSignature` (pydantic `BaseModel`, frozen): `is_tab: bool`, `bold: bool | None` (explicit only), `italic: bool | None` (explicit only), `effective_size_pt: float`, `effective_font: str`.
  - `ParagraphSignature` (frozen): `style_name: str`, `alignment: str | None` (the `WD_ALIGN_PARAGRAPH` member name, e.g. `"CENTER"`, or `None`), `space_before_pt: float | None` (explicit only — `None` means inherited from style), `space_after_pt: float | None` (explicit only), `left_indent_in: float | None`, `hanging_indent_in: float | None`, `tab_stops_in: tuple[float, ...]` (right-aligned stops only, since that's the only kind this template uses), `num_id: int | None`, `runs: tuple[RunSignature, ...]`.
  - `TemplateLayoutSignature` (frozen): `paragraph_count: int`, `page_width_in: float`, `page_height_in: float`, `margin_in: float` (all four margins are equal in this template), `default_font: str`, `default_size_pt: float`, `paragraphs: tuple[ParagraphSignature, ...]`.
  - `effective_font(run: "docx.text.run.Run", paragraph: "docx.text.paragraph.Paragraph") -> str` and `effective_size_pt(run, paragraph) -> float`: resolve `run.font.X`, falling back to `paragraph.style.font.X`, falling back to the document's `docDefaults` (walk `paragraph.part.document.styles.element` for `w:docDefaults/w:rPrDefault/w:rPr`) when both are `None`.
  - `extract_layout_signature(document: "docx.Document") -> TemplateLayoutSignature`: builds one `ParagraphSignature` per paragraph in `document.paragraphs`, in order.

- [ ] **Step 1: Write the failing effective-font test**

```python
# tests/unit/documents/test_template_spec.py
import docx
from src.documents.template_spec import effective_font, effective_size_pt

TEMPLATE_PATH = "assets/templates/jobpilot-resume-template.docx"

def test_effective_font_resolves_through_doc_defaults_when_run_has_none() -> None:
    document = docx.Document(TEMPLATE_PATH)
    # Paragraph 4 is the SUMMARY body text; its one run carries no explicit
    # font or size in the file (verified by direct inspection) — Arial at
    # 11pt comes from the document's docDefaults, not the run or the style.
    paragraph = document.paragraphs[4]
    run = paragraph.runs[0]
    assert run.font.name is None  # pins the premise: nothing explicit here
    assert effective_font(run, paragraph) == "Arial"
    assert effective_size_pt(run, paragraph) == 11.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.documents'`

- [ ] **Step 3: Implement `src/documents/__init__.py` (empty), `effective_font` and `effective_size_pt` in `src/documents/template_spec.py`**

Read `document.styles.element` once per call via `paragraph.part.document.styles.element.find(qn("w:docDefaults"))` to reach `w:rPrDefault/w:rPr/w:rFonts` (`@w:ascii`) and `w:sz` (`@w:val`, in half-points — divide by 2 for points). Prefer, in order: `run.font.name`/`run.font.size`, then `paragraph.style.font.name`/`.size`, then the resolved doc default.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing extraction test, pinning the key facts found during inspection**

```python
from src.documents.template_spec import extract_layout_signature

def test_extraction_matches_the_real_templates_known_structure() -> None:
    document = docx.Document(TEMPLATE_PATH)
    signature = extract_layout_signature(document)

    assert signature.paragraph_count == 31
    assert signature.page_width_in == 8.5
    assert signature.page_height_in == 11.0
    assert signature.margin_in == 0.75
    assert signature.default_font == "Arial"
    assert signature.default_size_pt == 11.0

    name_paragraph = signature.paragraphs[0]
    assert name_paragraph.alignment == "CENTER"
    assert name_paragraph.runs[0].effective_size_pt == 22.0
    assert name_paragraph.runs[0].bold is True

    summary_heading = signature.paragraphs[3]
    assert summary_heading.space_before_pt == 11.0
    assert summary_heading.space_after_pt == 5.0

    role_line = signature.paragraphs[6]
    assert role_line.tab_stops_in == (7.0,)
    assert [r.is_tab for r in role_line.runs] == [False, False, True, False]

    first_bullet = signature.paragraphs[7]
    assert first_bullet.left_indent_in == 0.25
    assert first_bullet.num_id is not None
    assert first_bullet.runs[0].effective_size_pt == 10.5
```

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: FAIL — `ModuleNotFoundError` or `AttributeError: extract_layout_signature` (not implemented yet)

- [ ] **Step 7: Implement `RunSignature`, `ParagraphSignature`, `TemplateLayoutSignature`, and `extract_layout_signature`**

Walk `document.paragraphs`; for each, read `paragraph_format.alignment` (`.name` if not `None`), `space_before`/`space_after` (convert EMU → pt by dividing by 12700, keep `None` as `None` — don't default to 0), `left_indent`/`right_indent`→ in (EMU / 914400), `tab_stops` (list the `.position` of each stop, in inches, where `alignment` is `WD_TAB_ALIGNMENT.RIGHT` — this template only uses right tab stops for the one meaningful stop, plus a `CLEAR` stop at 0.5in that carries no content meaning and can be ignored), and `w:numPr/w:numId` read via the paragraph's raw `pPr` XML (same approach as the manual inspection: `paragraph._p.pPr.find(qn("w:numPr"))`). Per run, read `bold`/`italic` directly (`None` if unset) and compute `is_tab = run.text == "\t"`.

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: PASS (both tests)

- [ ] **Step 9: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green, no new warnings.

- [ ] **Step 10: Commit**

```bash
git add src/documents/ tests/unit/documents/
git commit -m "feat: add the template layout-signature extractor (R-01)"
```

---

## Task 2: `TemplateSettings`, the frozen `EXPECTED_LAYOUT`, and the verified loader

**Files:**
- Modify: `src/core/config/settings.py` — add `TemplateSettings`; add `template` field to `Settings`/`get_settings()`.
- Modify: `src/core/config/__init__.py` — export `TemplateSettings`.
- Modify: `.env.example` and `.env` — document the new settings.
- Modify: `src/documents/template_spec.py` — add `EXPECTED_LAYOUT`, `load_verified_template`, `TemplateIntegrityError`.
- Modify: `tests/conftest.py` — add the session-scoped, repo-wide read-only guard.
- Test: `tests/unit/documents/test_template_spec.py` (continued)

**Interfaces:**
- Consumes: `extract_layout_signature`, `TemplateLayoutSignature` (Task 1).
- Produces: `TemplateSettings` (`_Section`, env prefix `TEMPLATE_`) with `path: str = "assets/templates/jobpilot-resume-template.docx"`, `sha256: str = "c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb"`. `Settings.template: TemplateSettings`.
- Produces: `src/documents/template_spec.py` — `TemplateIntegrityError(Exception)`; `EXPECTED_LAYOUT: TemplateLayoutSignature` (frozen, captured from Task 1's extractor run against the real file — see Step 3); `load_verified_template(path: str | None = None, expected_sha256: str | None = None) -> "docx.Document"` (defaults to `get_settings().template`'s values when not given, so tests can point it at a mutated copy without touching real settings).

- [ ] **Step 1: Write the failing settings test**

```python
# tests/unit/core/test_template_settings.py
import pytest
from src.core.config import TemplateSettings, get_settings

@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()

def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("TEMPLATE_PATH", "TEMPLATE_SHA256"):
        monkeypatch.delenv(key, raising=False)
    settings = TemplateSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.path == "assets/templates/jobpilot-resume-template.docx"
    assert settings.sha256 == "c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb"

def test_get_settings_exposes_template_section() -> None:
    assert isinstance(get_settings().template, TemplateSettings)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/core/test_template_settings.py -v`
Expected: FAIL — `ImportError: cannot import name 'TemplateSettings'`

- [ ] **Step 3: Implement `TemplateSettings`, wire into `Settings`/`get_settings()`, export it; document both values in `.env.example` and `.env` with a comment that `TEMPLATE_SHA256` must only change alongside a product-owner-approved new template version (CLAUDE.md §18.1 item 7)**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/core/test_template_settings.py -v`
Expected: PASS

- [ ] **Step 5: Freeze `EXPECTED_LAYOUT`**

Run a short throwaway script (not committed) that imports `extract_layout_signature`, loads the real template, calls it, and prints the result. Paste that output into `template_spec.py` as the literal `EXPECTED_LAYOUT = TemplateLayoutSignature(...)` constant — a frozen recording of the real file's structure, not something recomputed from the file at import time (recomputing it from the same file makes every later comparison tautological; freezing it is what lets a mutated copy actually disagree with it).

- [ ] **Step 6: Write the failing checksum-mismatch test (Review Focus #2)**

```python
import hashlib
import shutil

from src.documents.template_spec import TemplateIntegrityError, load_verified_template

def test_a_single_byte_mutation_fails_the_checksum_check(tmp_path) -> None:
    mutated = tmp_path / "mutated.docx"
    shutil.copy(TEMPLATE_PATH, mutated)
    with open(mutated, "r+b") as f:
        f.seek(0)
        byte = f.read(1)
        f.seek(0)
        f.write(bytes([byte[0] ^ 0xFF]))  # flip one byte

    real_sha256 = hashlib.sha256(open(TEMPLATE_PATH, "rb").read()).hexdigest()
    with pytest.raises(TemplateIntegrityError):
        load_verified_template(path=str(mutated), expected_sha256=real_sha256)
```

- [ ] **Step 7: Run test to verify it fails**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: FAIL — `ModuleNotFoundError`/`ImportError` for `TemplateIntegrityError`/`load_verified_template` (not implemented yet)

- [ ] **Step 8: Implement `TemplateIntegrityError` and `load_verified_template`**

Compute the file's SHA-256 (stdlib `hashlib`, read in binary); if it doesn't match `expected_sha256` (or `get_settings().template.sha256` when not given), raise `TemplateIntegrityError` with a message naming the expected and actual checksums, **before** attempting to parse the file with `python-docx` at all. Only if the checksum matches, load with `docx.Document(path)`, call `extract_layout_signature`, and compare to `EXPECTED_LAYOUT`; raise `TemplateIntegrityError` on any mismatch too. Return the loaded `Document` on success.

- [ ] **Step 9: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: PASS

- [ ] **Step 10: Write the failing signature-mismatch test (Review Focus #3 — a formatting change, not a byte change, caught independently of the checksum path)**

```python
def test_a_formatting_only_change_fails_the_signature_check_independently_of_checksum() -> None:
    document = docx.Document(TEMPLATE_PATH)
    document.paragraphs[0].runs[0].bold = False  # was True — flip it in memory only

    from src.documents.template_spec import EXPECTED_LAYOUT, extract_layout_signature
    mutated_signature = extract_layout_signature(document)

    assert mutated_signature != EXPECTED_LAYOUT
```

- [ ] **Step 11: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_template_spec.py -v`
Expected: PASS without any further implementation change — Step 7's `extract_layout_signature` and Step 5's frozen `EXPECTED_LAYOUT` already make this an equality check between two `TemplateLayoutSignature` instances (pydantic models compare by value), so a changed `bold` flag necessarily produces an unequal signature. If this fails, the bug is in equality/hashing of the frozen models, not the test.

- [ ] **Step 12: Write the failing repo-wide read-only guard (Review Focus #1)**

```python
# tests/conftest.py — add this fixture
import hashlib

TEMPLATE_PATH = "assets/templates/jobpilot-resume-template.docx"
TEMPLATE_SHA256 = "c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb"

def _template_checksum() -> str:
    with open(TEMPLATE_PATH, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()

@pytest.fixture(scope="session", autouse=True)
def _template_file_is_never_modified() -> Iterator[None]:
    assert _template_checksum() == TEMPLATE_SHA256
    yield
    assert _template_checksum() == TEMPLATE_SHA256
```

- [ ] **Step 13: Run the full suite to verify this fixture itself passes (it should — nothing in the suite writes to the template yet)**

Run: `uv run pytest tests/ -q`
Expected: PASS (this step proves the guard works at all, since Task 1's own tests already load the real file read-only; there is no "red" step here — the guard has nothing to catch yet, and that is the correct state, not a gap. Confirm this by temporarily adding `open(TEMPLATE_PATH, "wb").write(b"x")` inside Task 1's `test_effective_font_resolves_through_doc_defaults_when_run_has_none`, confirming the suite now fails the teardown assertion, then remove that line and restore the committed template file from git (`git checkout -- assets/templates/`) before continuing.)

- [ ] **Step 14: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 15: Commit**

```bash
git add src/core/config/settings.py src/core/config/__init__.py src/documents/template_spec.py .env.example tests/conftest.py tests/unit/core/test_template_settings.py tests/unit/documents/test_template_spec.py
git commit -m "feat: add TemplateSettings, the frozen layout signature and the verified loader (R-01)"
```

---

## Task 3: `docx_builder.py` test-fixture factory and the layout documentation

**Files:**
- Create: `tests/support/docx_builder.py`
- Create: `docs/architecture/template-v1-layout.md`
- Test: `tests/unit/documents/test_docx_builder.py`

**Interfaces:**
- Consumes: nothing from Tasks 1–2 (this is a pure `python-docx` factory, deliberately independent of `template_spec.py` — see Global Constraints).
- Produces: `tests/support/docx_builder.py` — `build_template_layout_lookalike() -> "docx.Document"` (an in-memory document reproducing the approved template's section order, styles, sizes and tab stops from CLAUDE.md §18.1–18.2, with different sample content); `build_free_form_resume() -> "docx.Document"` (a plausible, differently-structured resume — a single-column document with its own heading style, no tab-stop-aligned dates, used later by R-05/R-07 to test free-form detection); `build_broken_variant(base: "docx.Document", **overrides: Any) -> "docx.Document"` (returns a modified copy of `base` with one or more properties deliberately changed — e.g. `font_name="Calibri"` or `margin_in=1.0` — for negative-path fixtures later tasks will need).

- [ ] **Step 1: Write the failing test proving the builder never touches the real template (Review Focus #5)**

```python
# tests/unit/documents/test_docx_builder.py
from pathlib import Path
from tests.support.docx_builder import build_free_form_resume, build_template_layout_lookalike

TEMPLATE_PATH = Path("assets/templates/jobpilot-resume-template.docx")

def test_builders_produce_in_memory_documents_unrelated_to_the_real_template_path() -> None:
    before = TEMPLATE_PATH.stat().st_mtime_ns
    lookalike = build_template_layout_lookalike()
    free_form = build_free_form_resume()
    after = TEMPLATE_PATH.stat().st_mtime_ns

    assert before == after  # the real file was never touched
    assert lookalike.paragraphs[0].text != "RAHUL SHOY"  # different sample content, not a copy
    assert free_form.paragraphs[0].text != "RAHUL SHOY"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/documents/test_docx_builder.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tests.support.docx_builder'`

- [ ] **Step 3: Implement `build_template_layout_lookalike` and `build_free_form_resume`**

Build each with `docx.Document()` (a blank in-memory document, never opening `TEMPLATE_PATH`), adding paragraphs and runs with `python-docx`'s own API (`add_paragraph`, `add_run`, `.bold`, `.font.size = Pt(...)`, `paragraph_format.tab_stops.add_tab_stop(Inches(7.0), WD_TAB_ALIGNMENT.RIGHT)`, etc.) to reproduce the structural facts fixed in Task 1/2's tests (name/title/contact/headings/sections in the approved order and sizes for the lookalike; a deliberately different structure — e.g. a single "PROFILE" heading, no section headings in the approved set, left-aligned dates with no tab stop — for the free-form one). Use placeholder sample content distinct from the real template's ("Jane Doe", "Software Engineer", etc.) so the two are never visually confusable with the canonical asset either.

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_docx_builder.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing test for `build_broken_variant`**

```python
def test_broken_variant_overrides_one_property_without_mutating_the_base() -> None:
    from tests.support.docx_builder import build_broken_variant
    base = build_template_layout_lookalike()
    base_first_run_bold = base.paragraphs[0].runs[0].bold

    broken = build_broken_variant(base, name_bold=False)

    assert broken.paragraphs[0].runs[0].bold is False
    assert base.paragraphs[0].runs[0].bold == base_first_run_bold  # base untouched
```

- [ ] **Step 6: Run test to verify it fails**

Run: `uv run pytest tests/unit/documents/test_docx_builder.py -v`
Expected: FAIL — `ImportError: cannot import name 'build_broken_variant'`

- [ ] **Step 7: Implement `build_broken_variant`**

Serialize `base` to an in-memory `io.BytesIO` and reload it (`docx.Document(io.BytesIO(buffer))`) to get an independent deep copy — `python-docx` documents don't expose a built-in deep-copy — then apply the named overrides to the copy and return it. `name_bold` is the only override this task's test requires; document in a comment that more overrides are added by whichever later task first needs them (R-07's detection-threshold tests, most likely), not invented speculatively here.

- [ ] **Step 8: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_docx_builder.py -v`
Expected: PASS

- [ ] **Step 9: Write `docs/architecture/template-v1-layout.md`**

A human-readable record of the same facts Task 1/2 encoded as data: the section order table (already in CLAUDE.md §18.1, link to it rather than repeating it), the paragraph-by-paragraph structural map (style, alignment, run split, tab stops) for the eight distinct paragraph *shapes* the template actually contains (name/title/contact line, section heading, body paragraph, role line with tab-aligned dates, bullet, skills line, education line, project title) — not all 31 paragraphs individually, since several repeat the same shape. State the file path, version and SHA-256 at the top, and note that this document is generated from direct inspection of the committed file (the same inspection this plan's Spec section describes) and must be regenerated, not hand-edited, if the template is ever revised.

- [ ] **Step 10: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 11: Commit**

```bash
git add tests/support/docx_builder.py tests/unit/documents/test_docx_builder.py docs/architecture/template-v1-layout.md
git commit -m "feat: add the docx test-fixture builder and the template layout doc (R-01)"
```
