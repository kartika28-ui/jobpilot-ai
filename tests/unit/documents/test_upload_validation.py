import pytest

from src.core.exceptions import UploadRejectionReason, UploadValidationError
from src.documents.upload_validation import validate_upload
from tests.support.upload_fixtures import build_valid_docx_bytes


def test_a_valid_docx_passes() -> None:
    validate_upload(build_valid_docx_bytes())  # must not raise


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


def test_pdf_is_rejected_as_unsupported_file_type() -> None:
    from tests.support.upload_fixtures import build_pdf_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_pdf_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value
    assert exc_info.value.status_code == 415


def test_legacy_doc_is_rejected_as_unsupported_file_type() -> None:
    from tests.support.upload_fixtures import build_legacy_doc_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_legacy_doc_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value


def test_encrypted_docx_is_rejected_with_a_distinct_reason() -> None:
    # Same OLE/CFBF magic bytes as a legacy .doc, but must not collapse into
    # the same reason (Review Focus #2).
    from tests.support.upload_fixtures import build_encrypted_docx_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_encrypted_docx_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_ENCRYPTED.value


def test_png_renamed_to_docx_is_rejected_on_magic_bytes() -> None:
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(png_bytes)
    assert exc_info.value.details["reason"] == UploadRejectionReason.UNSUPPORTED_FILE_TYPE.value


def test_a_truncated_zip_is_rejected_as_corrupt() -> None:
    from tests.support.upload_fixtures import build_truncated_zip_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_truncated_zip_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_CORRUPT.value


def test_a_zip_bomb_is_rejected_as_suspicious() -> None:
    from tests.support.upload_fixtures import build_zip_bomb_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_zip_bomb_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_SUSPICIOUS.value


def test_xxe_payload_in_an_xml_part_is_rejected_as_corrupt() -> None:
    from tests.support.upload_fixtures import build_docx_with_xxe_payload

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docx_with_xxe_payload())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_CORRUPT.value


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
    assert exc_info.value.details["reason"] == (UploadRejectionReason.FILE_EXTERNAL_REFERENCE.value)


def test_a_document_with_no_extractable_text_is_rejected() -> None:
    from tests.support.upload_fixtures import build_docx_with_no_text_bytes

    with pytest.raises(UploadValidationError) as exc_info:
        validate_upload(build_docx_with_no_text_bytes())
    assert exc_info.value.details["reason"] == UploadRejectionReason.FILE_NO_TEXT.value
