"""Synthetic DOCX documents for resume-processing tests.

These builders construct in-memory documents purely through python-docx's
own API (``docx.Document()``, ``add_paragraph``, ``add_run``, ...). None of
them ever opens, copies, or derives from the real approved template at
``assets/templates/jobpilot-resume-template.docx`` -- that file is a
canonical asset (CLAUDE.md §18.1) and must never be touched by test fixtures,
even indirectly. Sample content here uses placeholder names distinct from
the real template's sample ("Rahul Shoy") so a lookalike document is never
mistaken for the canonical asset either.
"""

import io
from typing import Any

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.shared import Inches, Pt


def build_template_layout_lookalike() -> docx.document.Document:
    """A document reproducing the approved template's section order, styles,
    sizes and tab stops (CLAUDE.md §18.1-18.2), with different sample
    content."""
    document = docx.Document()

    name = document.add_paragraph()
    name.alignment = WD_ALIGN_PARAGRAPH.CENTER
    name_run = name.add_run("JANE DOE")
    name_run.bold = True
    name_run.font.size = Pt(22)

    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title.add_run("Software Engineer")
    title_run.font.size = Pt(12)

    contact = document.add_paragraph()
    contact.alignment = WD_ALIGN_PARAGRAPH.CENTER
    contact_run = contact.add_run("jane.doe@example.com | +1 555-0100")
    contact_run.font.size = Pt(10.5)

    for heading_text in ("SUMMARY", "EXPERIENCE", "SKILLS", "EDUCATION", "PROJECTS"):
        heading = document.add_paragraph()
        heading_run = heading.add_run(heading_text)
        heading_run.bold = True
        heading_run.font.size = Pt(12)
        if heading_text == "SUMMARY":
            body = document.add_paragraph()
            body_run = body.add_run("Backend engineer with experience in distributed systems.")
            body_run.font.size = Pt(11)
        if heading_text == "EXPERIENCE":
            role = document.add_paragraph()
            role.paragraph_format.tab_stops.add_tab_stop(Inches(7.0), WD_TAB_ALIGNMENT.RIGHT)
            role_title_run = role.add_run("Software Engineer")
            role_title_run.bold = True
            role_title_run.font.size = Pt(11)
            # En dashes here are intentional: they reproduce the approved
            # template's exact "Employer [en dash] Location" separator
            # (CLAUDE.md §18.2), not a typo for a hyphen.
            employer_run = role.add_run("  |  Example Corp – Remote")  # noqa: RUF001
            employer_run.font.size = Pt(11)
            role.add_run("\t")
            dates_run = role.add_run("January 2022 – Present")  # noqa: RUF001
            dates_run.font.size = Pt(11)

            bullet = document.add_paragraph(style="List Paragraph")
            bullet_run = bullet.add_run("Built an internal tool used by every engineering team.")
            bullet_run.font.size = Pt(10.5)

    return document


def build_free_form_resume() -> docx.document.Document:
    """A plausible, differently structured resume: a single heading
    ('PROFILE') outside the approved set, no tab-stop-aligned dates, left
    aligned throughout."""
    document = docx.Document()

    name = document.add_paragraph()
    name_run = name.add_run("John Smith")
    name_run.bold = True
    name_run.font.size = Pt(18)

    profile_heading = document.add_paragraph()
    profile_heading_run = profile_heading.add_run("PROFILE")
    profile_heading_run.bold = True

    profile_body = document.add_paragraph()
    profile_body.add_run("Marketing specialist with five years of agency experience.")

    role = document.add_paragraph()
    role.add_run("Marketing Specialist, Example Agency (2020-2023)")

    bullet = document.add_paragraph(style="List Bullet")
    bullet.add_run("Ran campaigns for regional clients.")

    return document


def build_broken_variant(base: docx.document.Document, **overrides: Any) -> docx.document.Document:
    """An independent deep copy of ``base`` with named overrides applied.

    python-docx exposes no built-in deep-copy, so the copy is made by
    round-tripping through an in-memory buffer. ``name_bold`` is the only
    override this module currently supports; add more only when a later
    task's tests actually need them.
    """
    buffer = io.BytesIO()
    base.save(buffer)
    buffer.seek(0)
    copy = docx.Document(buffer)

    if "name_bold" in overrides:
        copy.paragraphs[0].runs[0].bold = overrides["name_bold"]

    return copy
