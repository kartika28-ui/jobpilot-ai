import hashlib
import shutil
from pathlib import Path

import docx
import pytest

from src.documents.template_spec import (
    EXPECTED_LAYOUT,
    TemplateIntegrityError,
    effective_font,
    effective_size_pt,
    extract_layout_signature,
    load_verified_template,
)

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


def test_a_single_byte_mutation_fails_the_checksum_check(tmp_path: Path) -> None:
    mutated = tmp_path / "mutated.docx"
    shutil.copy(TEMPLATE_PATH, mutated)
    with mutated.open("r+b") as f:
        f.seek(0)
        byte = f.read(1)
        f.seek(0)
        f.write(bytes([byte[0] ^ 0xFF]))

    with Path(TEMPLATE_PATH).open("rb") as f:
        real_sha256 = hashlib.sha256(f.read()).hexdigest()

    with pytest.raises(TemplateIntegrityError):
        load_verified_template(path=str(mutated), expected_sha256=real_sha256)


def test_a_formatting_only_change_fails_the_signature_check_independently_of_checksum() -> None:
    document = docx.Document(TEMPLATE_PATH)
    document.paragraphs[0].runs[0].bold = False  # was True — flip it in memory only

    mutated_signature = extract_layout_signature(document)

    assert mutated_signature != EXPECTED_LAYOUT


def test_load_verified_template_succeeds_on_the_real_approved_file() -> None:
    document = load_verified_template()
    assert len(document.paragraphs) == 31


def test_load_verified_template_rejects_a_formatting_only_mutation(tmp_path: Path) -> None:
    document = docx.Document(TEMPLATE_PATH)
    document.paragraphs[0].runs[0].bold = False
    mutated = tmp_path / "mutated.docx"
    document.save(mutated)

    with mutated.open("rb") as f:
        mutated_sha256 = hashlib.sha256(f.read()).hexdigest()

    with pytest.raises(TemplateIntegrityError):
        load_verified_template(path=str(mutated), expected_sha256=mutated_sha256)


def test_effective_font_resolves_theme_fonts_without_crashing() -> None:
    # python-docx's own default blank document (used by docx_builder's
    # synthetic fixtures) has no explicit default font anywhere -- its
    # docDefaults and Normal style both point at a theme font instead.
    document = docx.Document()
    paragraph = document.add_paragraph()
    run = paragraph.add_run("sample text")

    assert run.font.name is None
    assert effective_font(run, paragraph) == "Cambria"


def test_effective_font_walks_the_style_basedon_chain() -> None:
    # List Paragraph has no rPr of its own; it must fall through to Normal
    # (its basedOn style) before falling all the way to document defaults,
    # or a font set only on Normal would silently not apply to bullets.
    document = docx.Document()
    document.styles["Normal"].font.name = "Calibri"
    paragraph = document.add_paragraph(style="List Paragraph")
    run = paragraph.add_run("bullet text")

    assert run.font.name is None
    assert paragraph.style.font.name is None  # List Paragraph has no font of its own

    assert effective_font(run, paragraph) == "Calibri"
