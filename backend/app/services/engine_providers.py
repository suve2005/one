"""Curated AI provider/model catalogue matching the frontend labels."""

from copy import deepcopy

_PROVIDER_CATALOG = {
    "openai": {
        "id": "openai", "name": "OpenAI",
        "description": "OpenAI hosted models.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["GPT-4.1", "GPT-4.1 mini", "GPT-4.1 nano", "GPT-4o", "GPT-4o mini", "o3", "o4-mini"],
    },
    "anthropic": {
        "id": "anthropic", "name": "Anthropic",
        "description": "Claude models from Anthropic.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["Claude Opus 4", "Claude Sonnet 4", "Claude Sonnet 3.7", "Claude Haiku 3.5"],
    },
    "google-gemini": {
        "id": "google-gemini", "name": "Google Gemini",
        "description": "Gemini models from Google AI.",
        "requires_api_key": True, "supports_base_url": False,
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "models": ["Gemini 2.5 Pro", "Gemini 2.5 Flash", "Gemini 2.5 Flash-Lite", "Gemini 2.0 Flash"],
    },
    "xai": {
        "id": "xai", "name": "xAI",
        "description": "Grok models from xAI.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["Grok 3", "Grok 3 Mini", "Grok 2"],
    },
    "deepseek": {
        "id": "deepseek", "name": "DeepSeek",
        "description": "DeepSeek hosted models.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["DeepSeek V3", "DeepSeek R1", "DeepSeek Chat", "DeepSeek Reasoner"],
    },
    "mistral": {
        "id": "mistral", "name": "Mistral",
        "description": "Mistral and Codestral models.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["Mistral Large", "Mistral Small", "Codestral", "Ministral 8B"],
    },
    "groq": {
        "id": "groq", "name": "Groq",
        "description": "Fast inference API from Groq.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["Llama 3.3 70B", "Llama 3.1 8B", "DeepSeek R1 Distill", "Qwen 2.5"],
    },
    "ollama": {
        "id": "ollama", "name": "Ollama",
        "description": "Models served by a local Ollama instance.",
        "requires_api_key": False, "supports_base_url": True,
        "models": ["Llama 3.3", "Llama 3.2", "Mistral", "Gemma 3", "Qwen 2.5", "DeepSeek R1"],
    },
    "openrouter": {
        "id": "openrouter", "name": "OpenRouter",
        "description": "A unified API for multiple model providers.",
        "requires_api_key": True, "supports_base_url": False,
        "models": ["OpenAI GPT-4o", "Anthropic Claude Sonnet", "Google Gemini Flash", "DeepSeek R1", "Meta Llama 3.3"],
    },
}

def list_providers() -> list[dict]:
    return [
        {k: deepcopy(v) for k, v in p.items() if k != "models"}
        for p in _PROVIDER_CATALOG.values()
    ]

def get_provider(provider_id: str) -> dict | None:
    provider = _PROVIDER_CATALOG.get(provider_id.strip().lower())
    if not provider:
        return None
    result = deepcopy(provider)
    result["models"] = [{"id": model, "name": model} for model in result["models"]]
    return result

def list_models(provider_id: str) -> list[dict] | None:
    provider = get_provider(provider_id)
    return provider["models"] if provider else None

def is_supported_model(provider_id: str, model_id: str) -> bool:
    provider = _PROVIDER_CATALOG.get(provider_id.strip().lower())
    return bool(provider and model_id in provider["models"])
