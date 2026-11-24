import pytest

from src.core.exceptions import (
    ConflictError,
    DomainError,
    ErrorCode,
    NotFoundError,
    ValidationFailedError,
)


def test_domain_error_carries_stable_code_and_message() -> None:
    error = DomainError(code=ErrorCode.RESOURCE_NOT_FOUND, message="gone", status_code=404)

    assert error.code is ErrorCode.RESOURCE_NOT_FOUND
    assert error.message == "gone"
    assert error.status_code == 404
    assert error.details == {}


def test_domain_error_accepts_details() -> None:
    error = DomainError(
        code=ErrorCode.VALIDATION_FAILED, message="bad", status_code=422, details={"field": "x"}
    )

    assert error.details == {"field": "x"}


def test_resource_not_found_default_shape() -> None:
    error = NotFoundError()

    assert error.status_code == 404
    assert error.code is ErrorCode.RESOURCE_NOT_FOUND


def test_conflict_default_shape() -> None:
    error = ConflictError(message="revision mismatch")

    assert error.status_code == 409
    assert error.code is ErrorCode.CONFLICT
    assert error.message == "revision mismatch"


def test_validation_failed_default_shape() -> None:
    error = ValidationFailedError(message="invalid", details={"field": "email"})

    assert error.status_code == 422
    assert error.code is ErrorCode.VALIDATION_FAILED
    assert error.details == {"field": "email"}


@pytest.mark.parametrize("code", list(ErrorCode))
def test_every_error_code_is_a_plain_string(code: ErrorCode) -> None:
    assert code.value.isupper()
