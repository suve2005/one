import pytest

from app.services.engine_providers import (
    get_provider,
    is_supported_model,
    list_models,
    list_providers,
    resolve_provider_model_id,
)


def test_provider_catalogue_contains_frontend_providers():
    ids = {item["id"] for item in list_providers()}
    assert ids == {"openai", "anthropic", "google-gemini", "xai", "deepseek", "mistral", "groq", "ollama", "openrouter"}


def test_provider_models_are_available():
    assert list_models("openai")
    assert list_models("OPENAI")
    assert is_supported_model("openai", "GPT-4.1")


def test_unknown_provider_returns_none():
    assert get_provider("unknown") is None
    assert list_models("unknown") is None


@pytest.mark.parametrize(
    ("display_name", "expected_api_id"),
    [
        ("Gemini 2.5 Pro", "gemini-2.5-pro"),
        ("Gemini 2.5 Flash", "gemini-2.5-flash"),
        ("Gemini 2.5 Flash-Lite", "gemini-2.5-flash-lite"),
        ("Gemini 2.0 Flash", "gemini-2.0-flash"),
    ],
)
def test_resolve_provider_model_id_gemini_display_names(display_name, expected_api_id):
    assert resolve_provider_model_id("google-gemini", display_name) == expected_api_id


@pytest.mark.parametrize(
    ("provider_id", "model_key", "expected_api_id"),
    [
        ("GOOGLE-GEMINI", "gemini 2.5 pro", "gemini-2.5-pro"),
        ("  google-gemini  ", "  GEMINI 2.5 FLASH  ", "gemini-2.5-flash"),
        ("Google-Gemini", "gemini 2.5 flash-lite", "gemini-2.5-flash-lite"),
        ("google-gemini", "GEMINI 2.0 FLASH", "gemini-2.0-flash"),
    ],
)
def test_resolve_provider_model_id_case_insensitive_and_trimmed(
    provider_id, model_key, expected_api_id
):
    assert resolve_provider_model_id(provider_id, model_key) == expected_api_id


@pytest.mark.parametrize(
    ("canonical_id", "expected_api_id"),
    [
        ("gemini-2.5-pro", "gemini-2.5-pro"),
        ("gemini-2.5-flash", "gemini-2.5-flash"),
        ("gemini-2.5-flash-lite", "gemini-2.5-flash-lite"),
        ("gemini-2.0-flash", "gemini-2.0-flash"),
        ("GEMINI-2.5-FLASH", "gemini-2.5-flash"),
    ],
)
def test_resolve_provider_model_id_accepts_canonical_api_ids(
    canonical_id, expected_api_id
):
    assert resolve_provider_model_id("google-gemini", canonical_id) == expected_api_id


@pytest.mark.parametrize(
    ("model_key", "model_version", "expected_api_id"),
    [
        ("Gemini 2.5 Flash", "001", "gemini-2.5-flash-001"),
        ("Gemini 2.5 Flash", "-001", "gemini-2.5-flash-001"),
        ("Gemini 2.5 Flash", "  preview.05-20  ", "gemini-2.5-flash-preview.05-20"),
        ("Gemini 2.5 Flash", "", "gemini-2.5-flash"),
        ("Gemini 2.5 Flash", "   ", "gemini-2.5-flash"),
        ("Gemini 2.5 Flash", None, "gemini-2.5-flash"),
        # Deduplicated suffix when base_id already ends with version suffix
        ("Gemini 2.5 Flash-Lite", "lite", "gemini-2.5-flash-lite"),
        ("Gemini 2.5 Flash-Lite", "-LITE", "gemini-2.5-flash-lite"),
        ("Gemini 2.5 Flash", "flash", "gemini-2.5-flash"),
    ],
)
def test_resolve_provider_model_id_valid_and_deduplicated_versions(
    model_key, model_version, expected_api_id
):
    assert (
        resolve_provider_model_id("google-gemini", model_key, model_version)
        == expected_api_id
    )


@pytest.mark.parametrize(
    "invalid_version",
    [
        "001?key=secret",
        "../evil",
        "001/extra",
        "001:generateContent",
        "has space",
        "--001",
        ".001",
        "001#frag",
        "v" * 130,
    ],
)
def test_resolve_provider_model_id_rejects_invalid_model_version(invalid_version):
    assert (
        resolve_provider_model_id("google-gemini", "Gemini 2.5 Flash", invalid_version)
        is None
    )


@pytest.mark.parametrize("provider_id", ["openai", "anthropic", "unknown-provider", ""])
def test_resolve_provider_model_id_unmapped_provider_returns_none(provider_id):
    assert resolve_provider_model_id(provider_id, "Gemini 2.5 Flash") is None


@pytest.mark.parametrize("model_key", ["Gemini 99", "GPT-4.1", "", "   "])
def test_resolve_provider_model_id_unknown_model_returns_none(model_key):
    assert resolve_provider_model_id("google-gemini", model_key) is None


@pytest.mark.parametrize(
    ("provider_id", "model_key", "model_version"),
    [
        (None, "Gemini 2.5 Flash", None),
        (123, "Gemini 2.5 Flash", None),
        ("google-gemini", None, None),
        ("google-gemini", 456, None),
        ("google-gemini", "Gemini 2.5 Flash", 123),
        ("google-gemini", "Gemini 2.5 Flash", ["001"]),
    ],
)
def test_resolve_provider_model_id_non_string_inputs_return_none(
    provider_id, model_key, model_version
):
    assert resolve_provider_model_id(provider_id, model_key, model_version) is None

