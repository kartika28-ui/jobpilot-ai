"""Deterministic resume-upload safety checks (resume-processing.md §2).

Every uploaded resume is untrusted input (CLAUDE.md §11). This module runs a
fixed, ordered pipeline against raw bytes -- cheapest and safest checks
first -- before anything is handed to a real XML or python-docx parser, and
raises ``UploadValidationError`` with a specific ``UploadRejectionReason`` on
the first check that fails.
"""

import io
import zipfile
import zlib

import docx
import olefile
from lxml import etree

from src.core.config import get_settings
from src.core.exceptions import UploadRejectionReason, UploadValidationError

_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ENCRYPTION_STREAM_NAME = "EncryptionInfo"

_MAX_ZIP_ENTRIES = 1000
_MAX_UNCOMPRESSED_TOTAL_BYTES = 50 * 1024 * 1024
_DECOMPRESSION_CHUNK_SIZE = 65536

# Surfaced by adversarial testing of untrusted ZIP/XML/OOXML content during
# final review: a truncated deflate stream, a CRC mismatch, a ZIP-level
# encrypted entry, a part referenced but missing, and malformed XML inside
# a part all raise one of these from inside zipfile/lxml/python-docx. Every
# upload is untrusted input (CLAUDE.md §11), so none of these may escape as
# a raw exception -- they must become a classified UploadValidationError.
_CONTENT_PARSING_ERRORS: tuple[type[Exception], ...] = (
    zipfile.BadZipFile,
    zlib.error,
    RuntimeError,
    KeyError,
    ValueError,
    OSError,
    etree.XMLSyntaxError,
)

_CONTENT_TYPES_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
_MAIN_DOCUMENT_PART_NAME = "/word/document.xml"
_MAIN_DOCUMENT_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
)

_RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_HYPERLINK_RELATIONSHIP_SUFFIX = "/hyperlink"


def _classify_non_zip_file(data: bytes) -> UploadRejectionReason:
    if not data.startswith(_OLE_MAGIC):
        return UploadRejectionReason.UNSUPPORTED_FILE_TYPE

    # Legacy .doc and an MS-OFFCRYPTO-encrypted .docx share the same OLE/CFBF
    # signature; only the stream directory tells them apart (Review Focus #2).
    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            stream_names = {"/".join(path) for path in ole.listdir()}
    except OSError:
        return UploadRejectionReason.UNSUPPORTED_FILE_TYPE

    if _ENCRYPTION_STREAM_NAME in stream_names:
        return UploadRejectionReason.FILE_ENCRYPTED
    return UploadRejectionReason.UNSUPPORTED_FILE_TYPE


def _read_entry_bytes_bounded(zf: zipfile.ZipFile, name: str, max_bytes: int) -> bytes:
    """Read one ZIP entry's full decompressed content, in bounded chunks.

    ``ZipFile.read(name)``/``ZipExtFile.read()`` with no size argument asks
    zlib to decompress up to a very large amount in a single call, which can
    fully inflate an oversized stream into memory before the entry's
    (possibly lied-about) declared size is ever consulted -- confirmed
    against CPython's zipfile source and empirically (final review Critical
    finding #1). Reading in small, explicitly-sized chunks instead keeps
    each individual decompression call's output bounded by the chunk size,
    regardless of what the entry's metadata claims.
    """
    chunks = []
    total = 0
    with zf.open(name) as stream:
        while True:
            chunk = stream.read(_DECOMPRESSION_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise UploadValidationError(UploadRejectionReason.FILE_SUSPICIOUS)
            chunks.append(chunk)
    return b"".join(chunks)


def _check_zip_structure(data: bytes) -> zipfile.ZipFile:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc

    infos = zf.infolist()
    if len(infos) > _MAX_ZIP_ENTRIES:
        raise UploadValidationError(UploadRejectionReason.FILE_SUSPICIOUS)

    total_uncompressed = 0
    for info in infos:
        if info.filename.startswith("/") or ".." in info.filename.split("/"):
            raise UploadValidationError(UploadRejectionReason.FILE_SUSPICIOUS)

        # `info.file_size` is metadata the uploader wrote into the ZIP's own
        # index -- not a verified fact (Review Focus #1). Each entry is
        # decompressed here, bounded by the remaining cumulative budget, to
        # establish the real total before anything else in the pipeline
        # reads any entry's content.
        remaining_budget = _MAX_UNCOMPRESSED_TOTAL_BYTES - total_uncompressed
        try:
            content = _read_entry_bytes_bounded(zf, info.filename, remaining_budget)
        except _CONTENT_PARSING_ERRORS as exc:
            raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc
        total_uncompressed += len(content)
        if total_uncompressed > _MAX_UNCOMPRESSED_TOTAL_BYTES:
            raise UploadValidationError(UploadRejectionReason.FILE_SUSPICIOUS)

    return zf


def _check_no_xxe_payload(zf: zipfile.ZipFile) -> None:
    # A legitimate OOXML part never contains a DOCTYPE or ENTITY
    # declaration, so rejecting their mere presence is a safe-by-construction
    # guard -- not a parser flag that could be misconfigured later.
    for info in zf.infolist():
        if not (info.filename.endswith(".xml") or info.filename.endswith(".rels")):
            continue
        content = _read_entry_bytes_bounded(zf, info.filename, _MAX_UNCOMPRESSED_TOTAL_BYTES)
        if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
            raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT)


def _check_ooxml_main_content_type(zf: zipfile.ZipFile) -> None:
    try:
        content_types_xml = _read_entry_bytes_bounded(
            zf, "[Content_Types].xml", _MAX_UNCOMPRESSED_TOTAL_BYTES
        )
    except KeyError as exc:
        raise UploadValidationError(UploadRejectionReason.UNSUPPORTED_FILE_TYPE) from exc

    try:
        root = etree.fromstring(content_types_xml)
    except etree.XMLSyntaxError as exc:
        raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc

    override = root.find(f'{{{_CONTENT_TYPES_NS}}}Override[@PartName="{_MAIN_DOCUMENT_PART_NAME}"]')
    if override is None or override.get("ContentType") != _MAIN_DOCUMENT_CONTENT_TYPE:
        raise UploadValidationError(UploadRejectionReason.UNSUPPORTED_FILE_TYPE)


_ACTIVE_CONTENT_EMBEDDED_EXTENSIONS = (".bin", ".xlsm", ".pptm", ".docm", ".xlam", ".ole")


def _check_no_active_content(zf: zipfile.ZipFile) -> None:
    # OOXML part names are not reliably case-normalised inside a ZIP, so
    # every comparison here is case-insensitive (final review Important
    # finding #4) -- and embedded macro-enabled Office documents are active
    # content too, not just the obvious .bin extension.
    for name in zf.namelist():
        lower_name = name.lower()
        if (
            lower_name == "word/vbaproject.bin"
            or lower_name.startswith("word/activex/")
            or (
                lower_name.startswith("word/embeddings/")
                and lower_name.endswith(_ACTIVE_CONTENT_EMBEDDED_EXTENSIONS)
            )
        ):
            raise UploadValidationError(UploadRejectionReason.FILE_CONTAINS_ACTIVE_CONTENT)


def _check_no_disallowed_external_relationships(zf: zipfile.ZipFile) -> None:
    for name in zf.namelist():
        if not name.endswith(".rels"):
            continue
        content = _read_entry_bytes_bounded(zf, name, _MAX_UNCOMPRESSED_TOTAL_BYTES)
        try:
            root = etree.fromstring(content)
        except etree.XMLSyntaxError as exc:
            raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc

        for relationship in root.findall(f"{{{_RELATIONSHIPS_NS}}}Relationship"):
            if relationship.get("TargetMode") != "External":
                continue
            rel_type = relationship.get("Type") or ""
            if not rel_type.endswith(_HYPERLINK_RELATIONSHIP_SUFFIX):
                raise UploadValidationError(UploadRejectionReason.FILE_EXTERNAL_REFERENCE)


def _table_has_text(table: "docx.table.Table") -> bool:
    for row in table.rows:
        for cell in row.cells:
            if any(paragraph.text.strip() for paragraph in cell.paragraphs):
                return True
            if any(_table_has_text(nested) for nested in cell.tables):
                return True
    return False


def _check_has_extractable_text(data: bytes) -> None:
    # Only reached once every earlier check has passed, so it's safe to open
    # the bytes with python-docx here. Uploads may use any layout
    # (CLAUDE.md §4.2), including a resume laid out entirely in a table, so
    # table cells count as extractable text too, not just top-level
    # paragraphs (final review Important finding #3).
    document = docx.Document(io.BytesIO(data))
    has_text = any(paragraph.text.strip() for paragraph in document.paragraphs) or any(
        _table_has_text(table) for table in document.tables
    )
    if not has_text:
        raise UploadValidationError(UploadRejectionReason.FILE_NO_TEXT)


def validate_upload(data: bytes, *, max_bytes: int | None = None) -> None:
    resolved_max_bytes = (
        max_bytes if max_bytes is not None else get_settings().resume.max_upload_bytes
    )

    if len(data) == 0:
        raise UploadValidationError(UploadRejectionReason.FILE_EMPTY)

    if len(data) > resolved_max_bytes:
        raise UploadValidationError(UploadRejectionReason.FILE_TOO_LARGE)

    if not data.startswith(_ZIP_MAGIC):
        raise UploadValidationError(_classify_non_zip_file(data))

    zf = _check_zip_structure(data)

    try:
        _check_no_xxe_payload(zf)
        _check_ooxml_main_content_type(zf)
        _check_no_active_content(zf)
        _check_no_disallowed_external_relationships(zf)
        _check_has_extractable_text(data)
    except UploadValidationError:
        raise
    except _CONTENT_PARSING_ERRORS as exc:
        raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc
