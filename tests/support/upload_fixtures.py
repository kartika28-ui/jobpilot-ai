"""Builders for valid and deliberately invalid/malicious DOCX byte strings,
used to exercise every rejection case in `src.documents.upload_validation`.
"""

import io
import struct
import zipfile

import docx

_OLE_SECTOR_SIZE = 512
_OLE_FREESECT = 0xFFFFFFFF
_OLE_ENDOFCHAIN = 0xFFFFFFFE
_OLE_FATSECT = 0xFFFFFFFD
_OLE_NOSTREAM = 0xFFFFFFFF
_OLE_STREAM_SIZE = 4096  # >= the mini-stream cutoff, so readers use the regular FAT chain


def build_valid_docx_bytes() -> bytes:
    document = docx.Document()
    document.add_paragraph("A real resume paragraph with real text.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_pdf_bytes() -> bytes:
    return b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n%%EOF"


def _ole_dir_entry(
    name: str, obj_type: int, left: int, right: int, child: int, start_sector: int, size: int
) -> bytes:
    name_utf16 = name.encode("utf-16-le") + b"\x00\x00"
    name_field = name_utf16.ljust(64, b"\x00")
    return (
        name_field
        + struct.pack("<H", len(name_utf16))
        + struct.pack("<B", obj_type)
        + struct.pack("<B", 1)  # color flag: black
        + struct.pack("<I", left)
        + struct.pack("<I", right)
        + struct.pack("<I", child)
        + b"\x00" * 16  # CLSID
        + struct.pack("<I", 0)  # state bits
        + b"\x00" * 8  # created
        + b"\x00" * 8  # modified
        + struct.pack("<I", start_sector)
        + struct.pack("<Q", size)
    )


def _build_minimal_ole_bytes(stream_names: list[str]) -> bytes:
    """A minimal, valid OLE/CFBF (Compound File Binary Format) file
    containing the given empty streams, laid out as: header, one FAT
    sector, one directory sector, then each stream's data sectors in
    order. Every stream is padded to exactly 4096 bytes so it's stored via
    the regular FAT chain rather than the mini-stream, which this builder
    doesn't implement."""
    sectors_per_stream = _OLE_STREAM_SIZE // _OLE_SECTOR_SIZE
    first_stream_sector = 2  # sector 0 = FAT, sector 1 = directory
    stream_start_sectors = [
        first_stream_sector + i * sectors_per_stream for i in range(len(stream_names))
    ]

    fat_entries = [_OLE_FREESECT] * 128
    fat_entries[0] = _OLE_FATSECT
    fat_entries[1] = _OLE_ENDOFCHAIN
    for start in stream_start_sectors:
        for i in range(sectors_per_stream - 1):
            fat_entries[start + i] = start + i + 1
        fat_entries[start + sectors_per_stream - 1] = _OLE_ENDOFCHAIN
    fat_sector = b"".join(struct.pack("<I", e) for e in fat_entries)

    entries = [
        _ole_dir_entry(
            "Root Entry",
            5,
            _OLE_NOSTREAM,
            _OLE_NOSTREAM,
            1 if stream_names else _OLE_NOSTREAM,
            _OLE_ENDOFCHAIN,
            0,
        )
    ]
    for i, name in enumerate(stream_names):
        slot = i + 1
        right = slot + 1 if slot < len(stream_names) else _OLE_NOSTREAM
        entries.append(
            _ole_dir_entry(
                name,
                2,
                _OLE_NOSTREAM,
                right,
                _OLE_NOSTREAM,
                stream_start_sectors[i],
                _OLE_STREAM_SIZE,
            )
        )
    while len(entries) < 4:
        entries.append(b"\x00" * 128)
    directory_sector = b"".join(entries)

    stream_data = b"\x00" * (len(stream_names) * sectors_per_stream * _OLE_SECTOR_SIZE)

    difat = [_OLE_FREESECT] * 109
    difat[0] = 0
    header = (
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        + b"\x00" * 16
        + struct.pack("<H", 0x003E)
        + struct.pack("<H", 0x0003)
        + struct.pack("<H", 0xFFFE)
        + struct.pack("<H", 9)
        + struct.pack("<H", 6)
        + b"\x00" * 6
        + struct.pack("<I", 0)
        + struct.pack("<I", 1)
        + struct.pack("<I", 1)
        + struct.pack("<I", 0)
        + struct.pack("<I", _OLE_STREAM_SIZE)
        + struct.pack("<I", _OLE_ENDOFCHAIN)
        + struct.pack("<I", 0)
        + struct.pack("<I", _OLE_ENDOFCHAIN)
        + struct.pack("<I", 0)
        + b"".join(struct.pack("<I", e) for e in difat)
    )

    return header + fat_sector + directory_sector + stream_data


def build_legacy_doc_bytes() -> bytes:
    return _build_minimal_ole_bytes(["WordDocument"])


def build_encrypted_docx_bytes() -> bytes:
    return _build_minimal_ole_bytes(["EncryptionInfo", "EncryptedPackage"])


def build_truncated_zip_bytes() -> bytes:
    return build_valid_docx_bytes()[:200]


def build_zip_bomb_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("word/document.xml", b"\x00" * (200 * 1024 * 1024))
    return buffer.getvalue()


def build_zip_bomb_with_lied_size_bytes() -> bytes:
    """A ZIP whose one entry really does inflate to 60 MiB, but whose local
    and central-directory headers both claim the entry is only 100 bytes
    uncompressed. ``info.file_size`` is attacker-controlled metadata, not a
    verified fact -- a check that trusts it rather than the bytes actually
    produced during decompression can be bypassed this way."""
    real_size = 60 * 1024 * 1024
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("word/document.xml", b"\x00" * real_size)
    raw = buffer.getvalue()
    lied_size = 100
    return raw.replace(struct.pack("<I", real_size), struct.pack("<I", lied_size))


def _rewrite_zip_entry(data: bytes, entry_name: str, new_content: bytes) -> bytes:
    in_buffer = io.BytesIO(data)
    out_buffer = io.BytesIO()
    with (
        zipfile.ZipFile(in_buffer) as src,
        zipfile.ZipFile(out_buffer, "w", zipfile.ZIP_DEFLATED) as dst,
    ):
        for item in src.infolist():
            content = new_content if item.filename == entry_name else src.read(item.filename)
            dst.writestr(item, content)
    return out_buffer.getvalue()


_MAIN_DOCUMENT_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
)


def _rewrite_main_content_type(new_content_type: str) -> bytes:
    base = build_valid_docx_bytes()
    with io.BytesIO(base) as buffer, zipfile.ZipFile(buffer) as zf:
        content_types = zf.read("[Content_Types].xml").decode()
    rewritten = content_types.replace(_MAIN_DOCUMENT_CONTENT_TYPE, new_content_type)
    return _rewrite_zip_entry(base, "[Content_Types].xml", rewritten.encode())


def build_docm_bytes() -> bytes:
    return _rewrite_main_content_type("application/vnd.ms-word.document.macroEnabled.main+xml")


def build_dotx_bytes() -> bytes:
    return _rewrite_main_content_type(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"
    )


def _add_zip_entry(data: bytes, entry_name: str, content: bytes) -> bytes:
    in_buffer = io.BytesIO(data)
    out_buffer = io.BytesIO()
    with (
        zipfile.ZipFile(in_buffer) as src,
        zipfile.ZipFile(out_buffer, "w", zipfile.ZIP_DEFLATED) as dst,
    ):
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr(entry_name, content)
    return out_buffer.getvalue()


def build_docx_with_macro_bytes() -> bytes:
    base = build_valid_docx_bytes()
    return _add_zip_entry(base, "word/vbaProject.bin", b"\x00" * 16)


def build_docx_with_external_relationship_bytes() -> bytes:
    base = build_valid_docx_bytes()
    with io.BytesIO(base) as buffer, zipfile.ZipFile(buffer) as zf:
        rels = zf.read("word/_rels/document.xml.rels").decode()
    attached_template_rel_type = (
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate"
    )
    external_relationship = (
        f'<Relationship Id="rIdExternal" Type="{attached_template_rel_type}" '
        'Target="http://evil.example.com/template.dotx" TargetMode="External"/>'
    )
    rewritten = rels.replace("</Relationships>", external_relationship + "</Relationships>")
    return _rewrite_zip_entry(base, "word/_rels/document.xml.rels", rewritten.encode())


def build_docx_with_no_text_bytes() -> bytes:
    document = docx.Document()
    document.add_paragraph("   ")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_docx_with_text_only_in_a_table_bytes() -> bytes:
    """A resume laid out entirely in a table -- no top-level paragraph
    carries any text, but a table cell does (CLAUDE.md §4.2: uploads may
    use any layout)."""
    document = docx.Document()
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).paragraphs[0].add_run("Real resume content, inside a table cell.")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def build_docx_with_malformed_main_document_xml() -> bytes:
    base = build_valid_docx_bytes()
    return _rewrite_zip_entry(base, "word/document.xml", b"<broken xml not closed")


def build_docx_with_uppercase_macro_bytes() -> bytes:
    """Same active-content payload as `build_docx_with_macro_bytes`, but at
    a differently-cased path -- OOXML part names inside a ZIP are not
    reliably case-normalised, so a case-sensitive check can be bypassed by
    a differently-cased macro part name."""
    base = build_valid_docx_bytes()
    return _add_zip_entry(base, "word/VBAProject.bin", b"\x00" * 16)


def build_docx_with_xxe_payload() -> bytes:
    base = build_valid_docx_bytes()
    with io.BytesIO(base) as buffer, zipfile.ZipFile(buffer) as zf:
        original = zf.read("word/document.xml")
    payload = (
        b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
    ) + original
    return _rewrite_zip_entry(base, "word/document.xml", payload)
