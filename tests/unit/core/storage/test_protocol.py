from src.core.storage.protocol import generate_storage_key


def test_generate_storage_key_includes_the_prefix() -> None:
    key = generate_storage_key("resumes")
    assert key.startswith("resumes/")


def test_generate_storage_key_is_unique_per_call() -> None:
    assert generate_storage_key("resumes") != generate_storage_key("resumes")
