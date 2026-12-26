import re

from config.settings import get_wake_phrase
from voice.wake_word import is_wake_call


class WakeWordDetector:
    """
    JARVIS Wake Word Detector

    The wake phrase is loaded from:
        data/config.json

    The phrase is NOT hard-coded.

    Both the configured wake phrase and Whisper's
    transcription are normalized before comparison,
    allowing punctuation/capitalization differences.

    Examples that can match:

        jarvis wake up
        Jarvis wake up
        Jarvis, wake up.
        JARVIS WAKE UP!
        jarvis, wake up!
    """

    def __init__(self):
        self.reload()

    # ========================================================
    # NORMALIZATION
    # ========================================================

    @staticmethod
    def normalize(text):
        """
        Normalize text for reliable wake phrase matching.

        Example:

            "Jarvis, wake up!"

        becomes:

            "jarvis wake up"
        """

        if text is None:
            return ""

        text = str(text).lower().strip()

        # Replace punctuation/symbols with spaces.
        text = re.sub(
            r"[^a-z0-9\s]",
            " ",
            text,
        )

        # Collapse multiple spaces.
        text = re.sub(
            r"\s+",
            " ",
            text,
        )

        return text.strip()

    # ========================================================
    # LOAD CONFIGURATION
    # ========================================================

    def reload(self):
        """
        Reload the wake phrase from config.json.

        This allows the phrase to be changed without
        modifying this Python file.
        """

        configured_phrase = get_wake_phrase()

        normalized_phrase = self.normalize(
            configured_phrase
        )

        if not normalized_phrase:
            raise ValueError(
                "Configured wake phrase is empty."
            )

        self.wake_phrase = configured_phrase.strip()

        self.normalized_wake_phrase = (
            normalized_phrase
        )

        print(
            f"[WAKE] Configured wake phrase: "
            f"'{self.wake_phrase}'"
        )

    # ========================================================
    # MATCH
    # ========================================================

    def matches(self, text):
        """
        Determine whether the supplied transcription
        contains the configured wake phrase.
        """

        if not text:
            return False

        normalized_text = self.normalize(
            text
        )

        if not normalized_text:
            return False

        # Exact match.
        if (
            normalized_text
            == self.normalized_wake_phrase
        ):
            return True

        # Also allow the wake phrase to appear
        # inside a slightly longer transcription.
        #
        # Example:
        #
        # "hey Jarvis, wake up"
        #
        # can still wake JARVIS.
        if (
            self.normalized_wake_phrase
            in normalized_text
        ):
            return True

        # "Wake up", "wake up, wake up"... without the name.
        return is_wake_call(normalized_text)

    # ========================================================
    # INFO
    # ========================================================

    def get_wake_phrase(self):
        """
        Return the configured wake phrase.
        """

        return self.wake_phrase