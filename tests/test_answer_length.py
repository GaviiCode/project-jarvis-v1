"""April answers briefly unless she is asked for more."""

import pytest

from core.personality import JarvisPersonality
from providers import provider_manager
from providers.provider_manager import ProviderManager


@pytest.fixture
def manager():
    manager = ProviderManager.__new__(ProviderManager)
    manager.personality = JarvisPersonality()
    return manager


@pytest.mark.parametrize("humor", [0, 40, 70, 100])
@pytest.mark.parametrize("memory", [None, "User: hello\nAPRIL: " + "A long answer. " * 100])
def test_the_length_rule_comes_last(manager, monkeypatch, humor, memory):
    monkeypatch.setattr(provider_manager, "get_humor_level", lambda: humor)

    prompt = manager.build_system_prompt(memory)

    assert prompt.endswith(JarvisPersonality.get_response_length())
    assert prompt.count("ANSWER LENGTH:") == 1


def test_longer_answers_can_still_be_asked_for():
    rule = " ".join(JarvisPersonality.get_response_length().split())

    assert "one or two sentences" in rule
    assert "explain in detail" in rule
    assert "code, a letter or a story" in rule
