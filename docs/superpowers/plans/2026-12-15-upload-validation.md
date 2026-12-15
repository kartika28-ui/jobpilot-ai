# R-02 Upload Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reject every unsafe, invalid or non-DOCX resume upload deterministically and early, before any content reaches python-docx or an AI worker, classifying each rejection into one documented reason code with a candidate-facing message.

**Architecture:** `src/documents/upload_validation.py` exposes one function, `validate_upload(data: bytes, *, max_bytes: int | None = None) -> None`, that runs a fixed, ordered pipeline of structural checks against raw bytes — cheapest and safest first (size, magic bytes, ZIP structural integrity and bomb limits, a byte-level XXE guard) before anything touches a real XML or python-docx parser, then the OOXML-specific checks (content type, active content, external relationships, extractable text). Every failure raises `UploadValidationError`, a `DomainError` subclass (reusing the F-03 error contract) carrying an `UploadRejectionReason` in `details.reason`. Returns `None` on success — it does not return a parsed document; callers (R-04 later) reopen the validated bytes themselves.

**Tech Stack:** stdlib `zipfile` for ZIP structure, `lxml.etree` for safe-by-construction XML parsing (already a transitive dependency via python-docx), `olefile` (new) to distinguish a legacy `.doc` from an MS-OFFCRYPTO encrypted OOXML container — both present the same OLE/CFBF magic bytes and are otherwise indistinguishable without reading the stream directory.

**Spec:** `docs/architecture/resume-processing.md` §2 ("Upload and file validation (DOCX only)") is the authoritative check table (stage, rule, error code). `docs/implementation/implementation-roadmap.md` task R-02. `CLAUDE.md` §4.2 (DOCX only, any layout) and §11 (treat every upload as untrusted).

## Global Constraints

- Uploads are **DOCX only** (CLAUDE.md §4.2, §19.3) — every other extension or signature is rejected, including PDF and legacy `.doc`.
- Reuse the existing `DomainError`/`ErrorCode` contract (`src/core/exceptions.py`, F-03); do not invent a parallel error envelope.
- No external network access or entity resolution during any XML parse (resume-processing.md §2, "XML safety" row) — enforced structurally, not by a parser flag alone, since a flag can be misconfigured but a byte-level reject of `<!DOCTYPE`/`<!ENTITY` cannot.
- This module validates already-fully-read bytes; streaming/early-abort enforcement during the HTTP upload itself is R-04's concern, not this module's.
- Every rejection reason in resume-processing.md §2's table must produce a distinct, test-covered `UploadRejectionReason` value: `FILE_EMPTY`, `FILE_TOO_LARGE`, `UNSUPPORTED_FILE_TYPE`, `FILE_ENCRYPTED`, `FILE_CORRUPT`, `FILE_SUSPICIOUS`, `FILE_CONTAINS_ACTIVE_CONTENT`, `FILE_EXTERNAL_REFERENCE`, `FILE_NO_TEXT`.

## Review Focus

- A ZIP bomb (small file, enormous uncompressed size or extreme per-entry compression ratio) must be rejected by size/ratio limits before any entry is fully decompressed into memory — not just "eventually OOM", but actually bounded while reading.
- A legacy `.doc` and an MS-OFFCRYPTO-encrypted `.docx` both start with the same OLE/CFBF magic bytes; the pipeline must still tell them apart (`UNSUPPORTED_FILE_TYPE` vs `FILE_ENCRYPTED`), not collapse them into one generic rejection.
- A `.docx` whose `word/_rels/document.xml.rels` contains an `External` relationship to something other than a hyperlink (e.g. a remote template reference, a classic external-template-injection vector) must be rejected even though the file is otherwise perfectly well-formed OOXML.
- A renamed non-DOCX file (e.g. a PNG saved as `resume.docx`) must be rejected on magic bytes alone, before the filename/extension is consulted at all — the extension is advisory only per spec.
- A well-formed, safe DOCX with real structure but zero extractable text (e.g. a scanned resume saved as an empty document with only an embedded image) must still be rejected (`FILE_NO_TEXT`), not silently accepted as a valid upload with nothing in it.

---

## Task 1: Error types, settings, and the structural safety pipeline

**Files:**
- Create: `src/documents/upload_validation.py`
- Modify: `src/core/exceptions.py` — add `UploadRejectionReason`, `UploadValidationError`.
- Modify: `src/core/config/settings.py` — add `ResumeSettings`.
- Modify: `src/core/config/__init__.py` — export `ResumeSettings`.
- Modify: `.env.example` — document `RESUME_MAX_UPLOAD_BYTES`.
- Create: `tests/support/upload_fixtures.py` — builders for a valid DOCX and each malicious/invalid variant.
- Test: `tests/unit/documents/test_upload_validation.py`

**Interfaces:**
- Produces: `src/core/exceptions.py` — `UploadRejectionReason(StrEnum)` with the nine values listed in Global Constraints; `UploadValidationError(DomainError)`, constructed as `UploadValidationError(reason: UploadRejectionReason)`, which sets `status_code` (413 for `FILE_TOO_LARGE`, 415 for `UNSUPPORTED_FILE_TYPE`, 400 for every other reason), `code` (`ErrorCode.FILE_TOO_LARGE`/`ErrorCode.UNSUPPORTED_FILE_TYPE`/`ErrorCode.VALIDATION_FAILED` respectively — add the first two to `ErrorCode`), a reason-specific candidate-facing `message` (e.g. `UNSUPPORTED_FILE_TYPE` → "Please upload your resume as a .docx file."), and `details={"reason": reason.value}`.
- Produces: `ResumeSettings` (`_Section`, env prefix `RESUME_`) with `max_upload_bytes: PositiveInt = 5_242_880` (5 MiB).
- Produces: `src/documents/upload_validation.py` — `validate_upload(data: bytes, *, max_bytes: int | None = None) -> None`, raising `UploadValidationError` on any failure, returning `None` on success. `max_bytes` defaults to `get_settings().resume.max_upload_bytes` when not given.
- Produces: `tests/support/upload_fixtures.py` — `build_valid_docx_bytes() -> bytes` (a minimal real DOCX via `docx.Document()`, saved to an in-memory buffer, with at least one non-whitespace paragraph); `build_zip_bomb_bytes() -> bytes` (one entry whose compressed size is tiny and decompressed size exceeds the uncompressed-size limit, via `zipfile.ZIP_DEFLATED` on a large repetitive payload); `build_truncated_zip_bytes() -> bytes`; `build_pdf_bytes() -> bytes`; `build_legacy_doc_bytes() -> bytes` (a minimal OLE/CFBF file with no encryption streams, via `olefile`'s writer or a hand-built minimal CFBF header); `build_encrypted_docx_bytes() -> bytes` (an OLE/CFBF file containing `EncryptionInfo` and `EncryptedPackage` streams).

- [ ] **Step 1: Write the failing test for a valid DOCX passing validation**

```python
# tests/unit/documents/test_upload_validation.py
import pytest

from src.core.exceptions import UploadRejectionReason, UploadValidationError
from src.documents.upload_validation import validate_upload
from tests.support.upload_fixtures import build_valid_docx_bytes


def test_a_valid_docx_passes() -> None:
    validate_upload(build_valid_docx_bytes())  # must not raise
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: FAIL — `ModuleNotFoundError` for both `src.documents.upload_validation` and `tests.support.upload_fixtures`.

- [ ] **Step 3: Implement `build_valid_docx_bytes()` in `tests/support/upload_fixtures.py`, `UploadRejectionReason`/`UploadValidationError` in `src/core/exceptions.py`, `ResumeSettings` in `src/core/config/settings.py` (+ `__init__.py` export + `.env.example`), and a `validate_upload` that only checks `data` is non-empty and starts with `PK\x03\x04` so far**

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS

- [ ] **Step 5: Write the failing empty-file and too-large tests**

```python
def test_empty_file_is_rejected() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(b"")
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_EMPTY.value


def test_oversized_file_is_rejected() -> None:
    oversized = build_valid_docx_bytes() + b"\x00" * (5_242_880 + 1)
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(oversized, max_bytes=5_242_880)
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_TOO_LARGE.value
    assert exc_info.value.status_code == 413
```

- [ ] **Step 6: Run to verify red, then implement the size checks (empty before too-large) in `validate_upload`**

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v` (expect FAIL on both, for "no exception raised"), then implement, then re-run and confirm PASS.

- [ ] **Step 7: Write the failing magic-bytes tests (PDF, legacy .doc, PNG-renamed, encrypted DOCX)**

```python
def test_pdf_is_rejected_as_unsupported_file_type() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_pdf_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value
    assert exc_info.value.status_code == 415


def test_legacy_doc_is_rejected_as_unsupported_file_type() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_legacy_doc_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value


def test_encrypted_docx_is_rejected_with_a_distinct_reason() -> None:
    # Same OLE/CFBF magic bytes as a legacy .doc, but must not collapse into
    # the same reason (Review Focus #2).
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_encrypted_docx_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_ENCRYPTED.value


def test_png_renamed_to_docx_is_rejected_on_magic_bytes() -> None:
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(png_bytes)
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value
```

- [ ] **Step 8: Run to verify red, then implement magic-byte classification**

Non-`PK\x03\x04` dispatch: `%PDF` prefix → `UNSUPPORTED_FILE_TYPE`; OLE/CFBF signature (`D0 CF 11 E0 A1 B1 1A E1`) → open with `olefile.OleFileIO`, `listdir()`, and check for an `EncryptionInfo` stream → `FILE_ENCRYPTED` if present, else `UNSUPPORTED_FILE_TYPE` (legacy `.doc`); anything else → `UNSUPPORTED_FILE_TYPE`. Implement `build_pdf_bytes`, `build_legacy_doc_bytes`, `build_encrypted_docx_bytes` in the fixture module (a minimal valid CFBF file is enough — `olefile` only needs a well-formed header and directory to list streams; building one by hand via raw bytes, or via a small helper that writes a CFBF structure, is acceptable — the exact bytes are an implementation choice this step's author makes, not pinned by the plan).

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS (all 4 new cases, plus the earlier ones still passing).

- [ ] **Step 9: Write the failing ZIP-integrity and ZIP-bomb tests**

```python
def test_a_truncated_zip_is_rejected_as_corrupt() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_truncated_zip_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_CORRUPT.value


def test_a_zip_bomb_is_rejected_as_suspicious() -> None:
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_zip_bomb_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_SUSPICIOUS.value
```

- [ ] **Step 10: Run to verify red, then implement ZIP structural checks**

After the magic-bytes check passes (`PK\x03\x04` present), open with `zipfile.ZipFile`; catch `zipfile.BadZipFile` → `FILE_CORRUPT`. Then, without extracting any entry's full content into memory at once beyond what `ZipInfo` metadata already gives: reject if `len(zf.infolist()) > 1000`; reject any entry whose name is absolute or contains a `..` path segment; reject if the sum of `file_size` (uncompressed) across all entries exceeds 50 MiB; reject any single entry whose `file_size / max(compress_size, 1)` ratio exceeds 100 — each of these is `FILE_SUSPICIOUS`. `build_truncated_zip_bytes` can simply slice a valid DOCX's bytes short. `build_zip_bomb_bytes` writes one entry of highly compressible repeated bytes (e.g. `b"\x00" * N` for a large `N`) so its compressed size is small but `file_size` reports the real (large) decompressed size — `zipfile` reports `file_size`/`compress_size` from the local/central-directory metadata without needing to actually inflate the entry, so this check is safe to run before any decompression.

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS (all cases so far).

- [ ] **Step 11: Write the failing XXE-guard test**

```python
def test_xxe_payload_in_an_xml_part_is_rejected_as_corrupt() -> None:
    from tests.support.upload_fixtures import build_docx_with_xxe_payload

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docx_with_xxe_payload())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_CORRUPT.value
```

- [ ] **Step 12: Run to verify red, then implement the byte-level DOCTYPE/ENTITY guard**

Add `build_docx_with_xxe_payload()` to the fixture module: starts from `build_valid_docx_bytes()`, rewrites `word/document.xml` inside the ZIP to prepend a `<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>` declaration (content doesn't need to reference the entity for this test — presence alone must be rejected). In `validate_upload`, after the ZIP structural checks pass, iterate every `.xml`/`.rels` entry's raw bytes and reject (`FILE_CORRUPT`) if `b"<!DOCTYPE"` or `b"<!ENTITY"` appears anywhere — a legitimate OOXML part never contains either, so this is a safe-by-construction reject, not a parser-flag that could be misconfigured later (Global Constraints).

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS.

- [ ] **Step 13: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green.

- [ ] **Step 14: Commit**

```bash
git add src/core/exceptions.py src/core/config/settings.py src/core/config/__init__.py .env.example src/documents/upload_validation.py tests/support/upload_fixtures.py tests/unit/documents/test_upload_validation.py pyproject.toml uv.lock
git commit -m "feat: add upload error types, settings and the structural safety pipeline (R-02)"
```

---

## Task 2: OOXML content-type, active-content, external-relationship and no-text checks

**Files:**
- Modify: `src/documents/upload_validation.py`
- Modify: `tests/support/upload_fixtures.py`
- Modify: `tests/unit/documents/test_upload_validation.py`

**Interfaces:**
- Consumes: everything from Task 1 — the pipeline so far (size → magic bytes → ZIP structure/bomb limits → XXE guard) runs before any of this task's checks, since those must stay the "cheap and safe first" front of the pipeline.
- Produces: the completed `validate_upload`, now covering every `UploadRejectionReason`.
- Produces (fixtures): `build_docm_bytes() -> bytes`; `build_dotx_bytes() -> bytes`; `build_docx_with_macro_bytes() -> bytes` (adds a `word/vbaProject.bin` entry); `build_docx_with_external_relationship_bytes() -> bytes` (adds an `External` `TargetMode` relationship of a non-hyperlink type, e.g. `attachedTemplate`, to `word/_rels/document.xml.rels`); `build_docx_with_no_text_bytes() -> bytes` (a document with paragraphs that contain only whitespace runs, or none at all).

- [ ] **Step 1: Write the failing OOXML-content-type tests (`.docm`, `.dotx`)**

```python
def test_docm_is_rejected_as_unsupported_file_type() -> None:
    from tests.support.upload_fixtures import build_docm_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docm_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value


def test_dotx_template_is_rejected_as_unsupported_file_type() -> None:
    from tests.support.upload_fixtures import build_dotx_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_dotx_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value
```

- [ ] **Step 2: Run to verify red, then implement the content-type check**

`build_docm_bytes`/`build_dotx_bytes`: take `build_valid_docx_bytes()`, rewrite the `[Content_Types].xml` override for `/word/document.xml` to `...wordprocessingml.document.macroEnabled.main+xml` (docm) or `...wordprocessingml.template.main+xml` (dotx) respectively. In `validate_upload`, after the XXE guard, parse `[Content_Types].xml` (now safe) with `lxml.etree` and confirm the override (or default) content type for `/word/document.xml` is exactly `application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml`; anything else → `UNSUPPORTED_FILE_TYPE`.

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS.

- [ ] **Step 3: Write the failing active-content and external-relationship tests**

```python
def test_a_macro_is_rejected_as_active_content() -> None:
    from tests.support.upload_fixtures import build_docx_with_macro_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docx_with_macro_bytes())
    assert exc_info.value.details["reason"] == (
        UploadRejectionReason.FILE_CONTAINS_ACTIVE_CONTENT.value
    )


def test_an_external_non_hyperlink_relationship_is_rejected() -> None:
    from tests.support.upload_fixtures import build_docx_with_external_relationship_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docx_with_external_relationship_bytes())
    assert exc_info.value.details["reason"] == (
        UploadRejectionReason.FILE_EXTERNAL_REFERENCE.value
    )
```

- [ ] **Step 4: Run to verify red, then implement both checks**

Active content: reject if any ZIP entry name is exactly `word/vbaProject.bin`, or matches `word/embeddings/*.bin`/`word/activeX/*` → `FILE_CONTAINS_ACTIVE_CONTENT`. External relationships: parse every `*.rels` entry; for each `Relationship` element with `TargetMode="External"`, reject unless its `Type` ends with `/hyperlink` → `FILE_EXTERNAL_REFERENCE`.

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS.

- [ ] **Step 5: Write the failing no-text test**

```python
def test_a_document_with_no_extractable_text_is_rejected() -> None:
    from tests.support.upload_fixtures import build_docx_with_no_text_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docx_with_no_text_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_NO_TEXT.value
```

- [ ] **Step 6: Run to verify red, then implement the no-text check as the final pipeline step**

Only reached once every earlier check has passed, so it's safe to open the bytes with `docx.Document(io.BytesIO(data))` here. Reject if every paragraph's `.text.strip()` is empty → `FILE_NO_TEXT`.

Run: `uv run pytest tests/unit/documents/test_upload_validation.py -v`
Expected: PASS.

- [ ] **Step 7: Run the full suite, lint and types**

Run: `uv run pytest tests/ -q && uv run ruff check src tests && uv run ruff format --check src tests && uv run mypy src`
Expected: all green — every `UploadRejectionReason` value now has at least one passing and one failing (accepted) test case, matching the roadmap's "one test per rejection case" acceptance criterion.

- [ ] **Step 8: Commit**

```bash
git add src/documents/upload_validation.py tests/support/upload_fixtures.py tests/unit/documents/test_upload_validation.py
git commit -m "feat: add OOXML content-type, active-content, external-relationship and no-text checks (R-02)"
```
