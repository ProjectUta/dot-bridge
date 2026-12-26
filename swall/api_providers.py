"""Catalog defaults for new entries and the original three credential names."""
import re


CATALOG = [
    dict(id="openai", label="OpenAI", format="openai", base_url="https://api.openai.com/v1",
         models=["gpt-5.4-mini"]),
    dict(id="anthropic", label="Anthropic", format="anthropic", base_url="https://api.anthropic.com/v1",
         models=["claude-haiku-5-5"]),
    dict(id="gemini", label="Gemini", format="gemini", base_url="https://generativelanguage.googleapis.com/v1beta",
         models=["gemini-3.6-flash"]),
    dict(id="deepseek", label="DeepSeek", format="openai", base_url="https://api.deepseek.com", models=[]),
    dict(id="openrouter", label="OpenRouter", format="openai", base_url="https://openrouter.ai/api/v1", models=[]),
    dict(id="groq", label="Groq", format="openai", base_url="https://api.groq.com/openai/v1", models=[]),
    dict(id="mistral", label="Mistral", format="openai", base_url="https://api.mistral.ai/v1", models=[]),
]
BY_ID = {row["id"]: row for row in CATALOG}

# Migration uses the old defaults even if the catalog suggestions later change.
LABELS = {"api-anthropic": "Anthropic API", "api-openai": "OpenAI 兼容 API", "api-gemini": "Gemini API"}
DEFAULTS = {
    "api-anthropic": {"model": "claude-haiku-5-5", "base_url": "https://api.anthropic.com/v1"},
    "api-openai": {"model": "gpt-5.4-mini", "base_url": "https://api.openai.com/v1"},
    "api-gemini": {"model": "gemini-3.6-flash", "base_url": "https://generativelanguage.googleapis.com/v1beta"},
}


def is_entry_id(value):
    return isinstance(value, str) and (value in LABELS or bool(re.fullmatch(r"api-[0-9a-f]{8}", value)))
