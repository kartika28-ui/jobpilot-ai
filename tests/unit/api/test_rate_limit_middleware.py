from types import SimpleNamespace

from src.api.middleware.rate_limit import key_for_request
from src.core.config import AuthSettings
from src.core.security.tokens import Role, TokenPayload, create_access_token


def _settings() -> AuthSettings:
    return AuthSettings(_env_file=None, jwt_secret="a-sufficiently-long-test-secret-value")  # type: ignore[call-arg]


def _request(headers: dict[str, str], client_host: str | None = "198.51.100.7") -> SimpleNamespace:
    client = SimpleNamespace(host=client_host) if client_host is not None else None
    return SimpleNamespace(headers=headers, client=client)


def test_keys_by_principal_when_a_valid_bearer_token_is_present() -> None:
    settings = _settings()
    token = create_access_token(
        TokenPayload(candidate_id="c1", email="a@example.com", role=Role.CANDIDATE), settings
    )

    key = key_for_request(_request({"authorization": f"Bearer {token}"}), settings)

    assert key == "principal:c1"


def test_keys_by_ip_when_there_is_no_authorization_header() -> None:
    key = key_for_request(_request({}), _settings())

    assert key == "ip:198.51.100.7"


def test_keys_by_ip_when_the_bearer_token_is_garbage() -> None:
    key = key_for_request(_request({"authorization": "Bearer not-a-real-token"}), _settings())

    assert key == "ip:198.51.100.7"


def test_keys_by_unknown_ip_when_request_client_is_none() -> None:
    key = key_for_request(_request({}, client_host=None), _settings())

    assert key == "ip:unknown"


def test_two_principals_sharing_an_ip_get_different_keys() -> None:
    settings = _settings()
    token_a = create_access_token(
        TokenPayload(candidate_id="a", email="a@example.com", role=Role.CANDIDATE), settings
    )
    token_b = create_access_token(
        TokenPayload(candidate_id="b", email="b@example.com", role=Role.CANDIDATE), settings
    )

    key_a = key_for_request(_request({"authorization": f"Bearer {token_a}"}), settings)
    key_b = key_for_request(_request({"authorization": f"Bearer {token_b}"}), settings)

    assert key_a != key_b
