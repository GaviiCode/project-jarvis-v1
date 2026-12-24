"""Conservative parser for spoken commands that cancel JARVIS output."""

from __future__ import annotations

import re


class InterruptionParser:
    """Recognize short, unambiguous requests to stop speaking."""

    MAX_WORDS = 6
    WAKE_NAMES = frozenset({"april", "jarvis"})
    STOP_WORDS = frozenset({"stop", "cancel", "enough", "quiet", "silence"})
    EXACT_PHRASES = frozenset(
        {
            "be quiet", "shut up", "stop talking", "stop speaking",
            "stop answering", "stop responding", "do not answer",
            "dont answer", "do not speak", "dont speak", "cancel that",
            "never mind", "forget it", "thats enough", "that is enough",
            "hold on", "wait",
        }
    )

    @classmethod
    def normalize(cls, text: str) -> str:
        text = re.sub(r"[^a-zA-Z0-9\s']", " ", str(text).lower())
        text = re.sub(r"\s+", " ", text).strip()
        return text.replace("'", "")

    @classmethod
    def is_interruption(cls, text: str | None) -> bool:
        if not text:
            return False
        normalized = cls.normalize(text)
        if not normalized:
            return False
        if normalized in cls.EXACT_PHRASES:
            return True
        words = normalized.split()
        if len(words) > cls.MAX_WORDS:
            return False
        if any(word in cls.WAKE_NAMES for word in words):
            if len(words) == 1:
                return True
            if any(word in cls.STOP_WORDS for word in words):
                return True
            if len(words) <= 3 and words[0] in {"hey", "hi", "okay", "ok"}:
                return True
        if words[0] in cls.STOP_WORDS:
            return True
        if words[-1] in cls.STOP_WORDS and len(words) <= 3:
            return True
        return False


def is_interruption(text: str | None) -> bool:
    return InterruptionParser.is_interruption(text)
