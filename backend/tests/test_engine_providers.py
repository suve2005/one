from app.services.engine_providers import get_provider, list_models, list_providers, is_supported_model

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
