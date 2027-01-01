"""JARVIS must start, and say what is missing, when the Gemini key is skipped."""

import pytest

from config import env_keys
from providers.gemini_provider import GeminiProvider


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(env_keys, "ENV_PATH", path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return path


@pytest.mark.parametrize("text", [None, "GEMINI_API_KEY=\n", "GEMINI_API_KEY=your_gemini_api_key\n"])
def test_starts_without_a_key_and_explains_on_use(env_file, text):
    if text is not None:
        env_file.write_text(text, encoding="utf-8")
    provider = GeminiProvider()
    with pytest.raises(ValueError, match="Gemini API key"):
        provider.chat("hello")


def test_key_added_later_works_without_a_restart(env_file, monkeypatch):
    provider = GeminiProvider()
    # What load_dotenv leaves behind when the key was blank at startup.
    monkeypatch.setenv("GEMINI_API_KEY", "")
    env_file.write_text("GEMINI_API_KEY=AIzaFirst\n", encoding="utf-8")
    first = provider.client
    assert provider.client is first
    env_file.write_text("GEMINI_API_KEY=AIzaSecond\n", encoding="utf-8")
    assert provider.client is not first


def test_all_providers_load_with_no_keys(env_file, tmp_path, monkeypatch):
    from config import groq_keys
    from providers.provider_manager import ProviderManager

    monkeypatch.setattr(groq_keys.pool, "_env_path", env_file)
    monkeypatch.setattr(groq_keys.pool, "_store_path", tmp_path / "groq_keys.json")
    for name in ("GROQ_API_KEY", "GROQ_API_KEY2", "GROQ_API_KEY3"):
        monkeypatch.delenv(name, raising=False)
    env_file.write_text("GROQ_API_KEY=\nGEMINI_API_KEY=\n", encoding="utf-8")
    assert set(ProviderManager().providers) == {"groq", "ollama", "gemini"}
