"""The approved resume template's verified, machine-checked layout signature.

Most runs in the approved template carry no explicit font or size — Arial at
11pt is inherited from the document's ``docDefaults``, not set per run or even
per style (CLAUDE.md §18.2). ``effective_font``/``effective_size_pt`` resolve
that fallback chain so a signature built from this module reflects what the
document actually renders as, not what each run happens to say directly.
"""

import hashlib
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any

import docx
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from pydantic import BaseModel, ConfigDict

from src.core.config import get_settings

if TYPE_CHECKING:
    from docx.document import Document
    from docx.text.paragraph import Paragraph
    from docx.text.run import Run

_HALF_POINTS_PER_POINT = 2
_EMU_PER_INCH = 914400
_EMU_PER_POINT = 12700


class RunSignature(BaseModel):
    model_config = ConfigDict(frozen=True)

    is_tab: bool
    bold: bool | None
    italic: bool | None
    effective_size_pt: float
    effective_font: str


class ParagraphSignature(BaseModel):
    model_config = ConfigDict(frozen=True)

    style_name: str
    alignment: str | None
    space_before_pt: float | None
    space_after_pt: float | None
    left_indent_in: float | None
    hanging_indent_in: float | None
    tab_stops_in: tuple[float, ...]
    num_id: int | None
    runs: tuple[RunSignature, ...]


class TemplateLayoutSignature(BaseModel):
    model_config = ConfigDict(frozen=True)

    paragraph_count: int
    page_width_in: float
    page_height_in: float
    margin_in: float
    default_font: str
    default_size_pt: float
    paragraphs: tuple[ParagraphSignature, ...]


class TemplateIntegrityError(Exception):
    """Raised when the template file on disk doesn't match the frozen,
    product-owner-approved checksum or structural signature."""


def _load_expected_layout() -> TemplateLayoutSignature:
    # A frozen recording of the real template's structure, captured once and
    # committed as source (CLAUDE.md §18.1 item 7) — never recomputed from
    # the live file, which would make every comparison tautological.
    data = resources.files("src.documents").joinpath("expected_template_layout.json").read_text()
    return TemplateLayoutSignature.model_validate_json(data)


EXPECTED_LAYOUT = _load_expected_layout()


def load_verified_template(
    path: str | None = None, expected_sha256: str | None = None
) -> "Document":
    settings = get_settings().template
    resolved_path = path if path is not None else settings.path
    resolved_sha256 = expected_sha256 if expected_sha256 is not None else settings.sha256

    with Path(resolved_path).open("rb") as f:
        actual_sha256 = hashlib.sha256(f.read()).hexdigest()

    if actual_sha256 != resolved_sha256:
        message = f"template checksum mismatch: expected {resolved_sha256}, got {actual_sha256}"
        raise TemplateIntegrityError(message)

    document = docx.Document(resolved_path)
    actual_signature = extract_layout_signature(document)
    if actual_signature != EXPECTED_LAYOUT:
        message = "template structural signature does not match the approved layout"
        raise TemplateIntegrityError(message)

    return document


def _doc_default_rpr(paragraph: "Paragraph") -> Any | None:
    # DocumentPart (the real runtime type of `.part` here) has `.document`;
    # the stubs only type `.part` as the narrower StoryPart, which doesn't.
    styles_element = paragraph.part.document.styles.element  # type: ignore[attr-defined]
    doc_defaults = styles_element.find(qn("w:docDefaults"))
    if doc_defaults is None:
        return None
    rpr_default = doc_defaults.find(qn("w:rPrDefault"))
    if rpr_default is None:
        return None
    return rpr_default.find(qn("w:rPr"))


def effective_font(run: "Run", paragraph: "Paragraph") -> str:
    if run.font.name is not None:
        return run.font.name

    style_font_name = paragraph.style.font.name if paragraph.style is not None else None
    if style_font_name is not None:
        return str(style_font_name)

    rpr = _doc_default_rpr(paragraph)
    if rpr is not None:
        r_fonts = rpr.find(qn("w:rFonts"))
        if r_fonts is not None:
            ascii_font = r_fonts.get(qn("w:ascii"))
            if ascii_font is not None:
                return str(ascii_font)

    message = "no font found in run, style, or document defaults"
    raise ValueError(message)


def effective_size_pt(run: "Run", paragraph: "Paragraph") -> float:
    if run.font.size is not None:
        return float(run.font.size.pt)

    style_font_size = paragraph.style.font.size if paragraph.style is not None else None
    if style_font_size is not None:
        return float(style_font_size.pt)

    rpr = _doc_default_rpr(paragraph)
    if rpr is not None:
        sz = rpr.find(qn("w:sz"))
        if sz is not None:
            half_points = sz.get(qn("w:val"))
            if half_points is not None:
                return float(half_points) / _HALF_POINTS_PER_POINT

    message = "no size found in run, style, or document defaults"
    raise ValueError(message)


def _num_id(paragraph: "Paragraph") -> int | None:
    p_pr = paragraph._p.pPr
    if p_pr is None:
        return None
    num_pr = p_pr.find(qn("w:numPr"))
    if num_pr is None:
        return None
    num_id_element = num_pr.find(qn("w:numId"))
    if num_id_element is None:
        return None
    value = num_id_element.get(qn("w:val"))
    return int(value) if value is not None else None


def _emu_to_in(value: int | None) -> float | None:
    return value / _EMU_PER_INCH if value is not None else None


def _emu_to_pt(value: int | None) -> float | None:
    return value / _EMU_PER_POINT if value is not None else None


def _tab_stops_in(paragraph: "Paragraph") -> tuple[float, ...]:
    return tuple(
        stop.position / _EMU_PER_INCH
        for stop in paragraph.paragraph_format.tab_stops
        if stop.alignment == WD_TAB_ALIGNMENT.RIGHT
    )


def _run_signature(run: "Run", paragraph: "Paragraph") -> RunSignature:
    return RunSignature(
        is_tab=run.text == "\t",
        bold=run.bold,
        italic=run.italic,
        effective_size_pt=effective_size_pt(run, paragraph),
        effective_font=effective_font(run, paragraph),
    )


def _numbering_indentation(
    paragraph: "Paragraph", num_id: int
) -> tuple[float | None, float | None]:
    """Bullet indentation lives on the numbering level (numbering.xml), not the
    paragraph's own pPr, for list paragraphs in this template."""
    # Same stub gap as `_doc_default_rpr`: `.numbering_part` is real on the
    # runtime DocumentPart but missing from the stubs' narrower StoryPart.
    numbering_part = paragraph.part.numbering_part  # type: ignore[attr-defined]
    numbering_element = numbering_part.element
    num_element = numbering_element.find(f'{qn("w:num")}[@{qn("w:numId")}="{num_id}"]')
    if num_element is None:
        return (None, None)
    abstract_num_id_element = num_element.find(qn("w:abstractNumId"))
    if abstract_num_id_element is None:
        return (None, None)
    abstract_num_id = abstract_num_id_element.get(qn("w:val"))
    abstract_num = numbering_element.find(
        f'{qn("w:abstractNum")}[@{qn("w:abstractNumId")}="{abstract_num_id}"]'
    )
    if abstract_num is None:
        return (None, None)
    level_zero = abstract_num.find(f'{qn("w:lvl")}[@{qn("w:ilvl")}="0"]')
    if level_zero is None:
        return (None, None)
    p_pr = level_zero.find(qn("w:pPr"))
    if p_pr is None:
        return (None, None)
    ind = p_pr.find(qn("w:ind"))
    if ind is None:
        return (None, None)
    left = ind.get(qn("w:left"))
    hanging = ind.get(qn("w:hanging"))
    left_in = int(left) / 1440 if left is not None else None
    hanging_in = int(hanging) / 1440 if hanging is not None else None
    return (left_in, hanging_in)


def _paragraph_signature(paragraph: "Paragraph") -> ParagraphSignature:
    fmt = paragraph.paragraph_format
    alignment = fmt.alignment.name if fmt.alignment is not None else None
    num_id = _num_id(paragraph)

    left_indent_in = _emu_to_in(fmt.left_indent.emu if fmt.left_indent is not None else None)
    hanging_indent_in = _emu_to_in(
        fmt.first_line_indent.emu * -1
        if fmt.first_line_indent is not None and fmt.first_line_indent.emu < 0
        else None
    )
    if left_indent_in is None and num_id is not None:
        left_indent_in, hanging_indent_in = _numbering_indentation(paragraph, num_id)

    return ParagraphSignature(
        style_name=paragraph.style.name if paragraph.style is not None else "",
        alignment=alignment,
        space_before_pt=_emu_to_pt(fmt.space_before.emu if fmt.space_before is not None else None),
        space_after_pt=_emu_to_pt(fmt.space_after.emu if fmt.space_after is not None else None),
        left_indent_in=left_indent_in,
        hanging_indent_in=hanging_indent_in,
        tab_stops_in=_tab_stops_in(paragraph),
        num_id=num_id,
        runs=tuple(_run_signature(run, paragraph) for run in paragraph.runs),
    )


def extract_layout_signature(document: "Document") -> TemplateLayoutSignature:
    section = document.sections[0]
    page_width = section.page_width
    page_height = section.page_height
    top_margin = section.top_margin
    if page_width is None or page_height is None or top_margin is None:
        message = "section is missing page size or margin"
        raise ValueError(message)

    return TemplateLayoutSignature(
        paragraph_count=len(document.paragraphs),
        page_width_in=page_width.inches,
        page_height_in=page_height.inches,
        margin_in=top_margin.inches,
        default_font=_document_default_font(document),
        default_size_pt=_document_default_size_pt(document),
        paragraphs=tuple(_paragraph_signature(p) for p in document.paragraphs),
    )


def _document_default_font(document: "Document") -> str:
    rpr = _doc_default_rpr(document.paragraphs[0])
    if rpr is not None:
        r_fonts = rpr.find(qn("w:rFonts"))
        if r_fonts is not None:
            ascii_font = r_fonts.get(qn("w:ascii"))
            if ascii_font is not None:
                return str(ascii_font)
    message = "no document default font found"
    raise ValueError(message)


def _document_default_size_pt(document: "Document") -> float:
    rpr = _doc_default_rpr(document.paragraphs[0])
    if rpr is not None:
        sz = rpr.find(qn("w:sz"))
        if sz is not None:
            half_points = sz.get(qn("w:val"))
            if half_points is not None:
                return float(half_points) / _HALF_POINTS_PER_POINT
    message = "no document default size found"
    raise ValueError(message)
