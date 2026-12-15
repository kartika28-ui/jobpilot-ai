import pytest

from src.core.config import TemplateSettings, get_settings


@pytest.fixture(autouse=True)
def _fresh_settings() -> None:
    get_settings.cache_clear()


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("TEMPLATE_PATH", "TEMPLATE_SHA256"):
        monkeypatch.delenv(key, raising=False)
    settings = TemplateSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.path == "assets/templates/jobpilot-resume-template.docx"
    assert settings.sha256 == "c2414c7f343db71e153ae04187221bdcb444f018ba7af0e1604b26d4dcaf9fcb"


def test_get_settings_exposes_template_section() -> None:
    assert isinstance(get_settings().template, TemplateSettings)
