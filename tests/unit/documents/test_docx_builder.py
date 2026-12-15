from pathlib import Path

from tests.support.docx_builder import (
    build_broken_variant,
    build_free_form_resume,
    build_template_layout_lookalike,
)

TEMPLATE_PATH = Path("assets/templates/jobpilot-resume-template.docx")


def test_builders_produce_in_memory_documents_unrelated_to_the_real_template_path() -> None:
    before = TEMPLATE_PATH.stat().st_mtime_ns
    lookalike = build_template_layout_lookalike()
    free_form = build_free_form_resume()
    after = TEMPLATE_PATH.stat().st_mtime_ns

    assert before == after  # the real file was never touched
    assert lookalike.paragraphs[0].text != "RAHUL SHOY"  # different sample content, not a copy
    assert free_form.paragraphs[0].text != "RAHUL SHOY"


def test_broken_variant_overrides_one_property_without_mutating_the_base() -> None:
    base = build_template_layout_lookalike()
    base_first_run_bold = base.paragraphs[0].runs[0].bold

    broken = build_broken_variant(base, name_bold=False)

    assert broken.paragraphs[0].runs[0].bold is False
    assert base.paragraphs[0].runs[0].bold == base_first_run_bold
