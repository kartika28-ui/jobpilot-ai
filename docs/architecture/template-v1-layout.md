# Approved Template Layout Map

**File:** `assets/templates/jobpilot-resume-template.docx`
**Version:** 2 (approved 2026-11-24)
**SHA-256:** `c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb`

This document is generated from direct inspection of the committed template
file (`src/documents/template_spec.py::extract_layout_signature`, frozen as
`src/documents/expected_template_layout.json`), per CLAUDE.md §18.16. If the
template is ever revised, regenerate this document from the new file's
inspection — do not hand-edit it to describe a different structure.

The full section order, exact typography table and writing rules are the
authoritative reference in CLAUDE.md §18.1-18.2; this document is the
paragraph-level structural map that section references.

## Paragraph shapes

The template's 31 paragraphs reduce to eight distinct structural shapes.
Several shapes repeat (e.g. every role line in EXPERIENCE has the same run
split); each shape is described once.

### 1. Name / title / contact line (paragraphs 0-2)

- Style: `Normal`, alignment: `CENTER`.
- One run each: name (bold, 22pt), title (regular, 12pt), contact (regular,
  10.5pt, items separated by ` | `).

### 2. Section heading (paragraphs 3, 5, 17, 21, 24)

- Style: `Normal`, one bold run, 12pt, upper case text.
- `space_before` 11.0pt, `space_after` 5.0pt (direct paragraph-level
  override, not inherited from the style).

### 3. Body paragraph (paragraph 4 — SUMMARY text)

- Style: `Normal`, one run, no explicit font or size — resolves through the
  run → style → document `docDefaults` fallback chain to Arial/11pt.

### 4. Role line with tab-aligned dates (paragraphs 6, 12)

- Style: `Normal`, four runs in order: bold job title (11pt), regular
  `  |  Employer – Location` (11pt), a literal tab character run, regular
  dates (11pt).
- Two tab stops: 0.5in (`CLEAR` alignment, no content meaning) and exactly
  7.0in (`RIGHT` alignment) — the dates land at the 7.0in stop.

### 5. Bullet (paragraphs 7-11, 13-16, 26-27, 29-30)

- Style: `List Paragraph`, one run per bullet, 10.5pt.
- `numId` 1 or 3 — both resolve to the same `abstractNumId=1` definition, so
  they render identically; a third abstract numbering definition
  (`abstractNumId=2`) exists in the file but is unused by any paragraph.
- Indentation is **not** on the paragraph's own `pPr`; it comes from the
  numbering level definition (`numbering.xml`, `abstractNumId=1`, level 0):
  left 0.25in, hanging ~0.18in (260 twips).
- Bullet glyph: `numFmt=bullet`, glyph font `Symbol` (set on the abstract
  numbering level's run properties, not per-paragraph).
- `space_after` ~2.0pt (direct override); `space_before` 0.

### 6. Skills line (paragraphs 18-20)

- Style: `Normal`, two runs: bold category label (e.g. "Design Tools:"),
  regular items — both 11pt.

### 7. Education line (paragraphs 22-23)

- Style: `Normal`, 11pt, same two tab stops as the role line (0.5in `CLEAR`,
  7.0in `RIGHT`).
- Run boundaries do **not** align with semantic fields — e.g. paragraph 22
  splits across six runs ("Masters" / " Degree in Design - " / "Harvard" /
  " University, " / "London " / "20XX – 20XX") with no run boundary at the
  qualification/institution/location/date delimiters. Any future parser
  (R-07) must split on the `Qualification - Institution, Location` text
  delimiters, never on run boundaries.
- In the template file itself, the visual gap before the dates is made of
  literal spaces (sized to the sample text); a generated resume (R-14) must
  reproduce the same visual result with a tab character at the 7.0in stop
  instead, since a space-padded gap only lines up for that exact sample
  text's length.

### 8. Project title (paragraphs 25, 28)

- Style: `Normal`, one bold run, 11pt.

## Document-level facts

- Page: 8.5in × 11.0in (US Letter), portrait, single column.
- Margins: 0.75in on all four sides.
- Document default font/size (`docDefaults` in `styles.xml`): Arial, 11pt —
  most runs in the file inherit this rather than setting it directly.
- No tables, text boxes, images, headers, footers, or hyperlink relationships
  exist anywhere in the file.
- Styles present but unused by any content paragraph: `Heading 1`-`6`,
  `Hyperlink`, footnote/endnote styles, `Heading` (added by whatever editor
  last saved the file; uses Liberation Sans — must never be applied to
  generated content), `Body Text`, `List`, `Caption`, `Index`, `Title`,
  `Strong Emphasis`, `Footnote Text`, `Endnote Text`. Content paragraphs use
  only `Normal` and `List Paragraph`.
