"""Deterministic resume-upload safety checks (resume-processing.md §2).

Every uploaded resume is untrusted input (CLAUDE.md §11). This module runs a
fixed, ordered pipeline against raw bytes -- cheapest and safest checks
first -- before anything is handed to a real XML or python-docx parser, and
raises ``UploadValidationError`` with a specific ``UploadRejectionReason`` on
the first check that fails.
"""

import io
import zipfile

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
_MAX_COMPRESSION_RATIO = 100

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

        total_uncompressed += info.file_size
        compression_ratio = info.file_size / max(info.compress_size, 1)
        if compression_ratio > _MAX_COMPRESSION_RATIO:
            raise UploadValidationError(UploadRejectionReason.FILE_SUSPICIOUS)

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
        content = zf.read(info.filename)
        if b"<!DOCTYPE" in content or b"<!ENTITY" in content:
            raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT)


def _check_ooxml_main_content_type(zf: zipfile.ZipFile) -> None:
    try:
        content_types_xml = zf.read("[Content_Types].xml")
    except KeyError as exc:
        raise UploadValidationError(UploadRejectionReason.UNSUPPORTED_FILE_TYPE) from exc

    try:
        root = etree.fromstring(content_types_xml)
    except etree.XMLSyntaxError as exc:
        raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc

    override = root.find(f'{{{_CONTENT_TYPES_NS}}}Override[@PartName="{_MAIN_DOCUMENT_PART_NAME}"]')
    if override is None or override.get("ContentType") != _MAIN_DOCUMENT_CONTENT_TYPE:
        raise UploadValidationError(UploadRejectionReason.UNSUPPORTED_FILE_TYPE)


def _check_no_active_content(zf: zipfile.ZipFile) -> None:
    for name in zf.namelist():
        if (
            name == "word/vbaProject.bin"
            or name.startswith("word/activeX/")
            or (name.startswith("word/embeddings/") and name.endswith(".bin"))
        ):
            raise UploadValidationError(UploadRejectionReason.FILE_CONTAINS_ACTIVE_CONTENT)


def _check_no_disallowed_external_relationships(zf: zipfile.ZipFile) -> None:
    for name in zf.namelist():
        if not name.endswith(".rels"):
            continue
        try:
            root = etree.fromstring(zf.read(name))
        except etree.XMLSyntaxError as exc:
            raise UploadValidationError(UploadRejectionReason.FILE_CORRUPT) from exc

        for relationship in root.findall(f"{{{_RELATIONSHIPS_NS}}}Relationship"):
            if relationship.get("TargetMode") != "External":
                continue
            rel_type = relationship.get("Type") or ""
            if not rel_type.endswith(_HYPERLINK_RELATIONSHIP_SUFFIX):
                raise UploadValidationError(UploadRejectionReason.FILE_EXTERNAL_REFERENCE)


def _check_has_extractable_text(data: bytes) -> None:
    # Only reached once every earlier check has passed, so it's safe to open
    # the bytes with python-docx here.
    document = docx.Document(io.BytesIO(data))
    has_text = any(paragraph.text.strip() for paragraph in document.paragraphs)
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
    _check_no_xxe_payload(zf)
    _check_ooxml_main_content_type(zf)
    _check_no_active_content(zf)
    _check_no_disallowed_external_relationships(zf)
    _check_has_extractable_text(data)
