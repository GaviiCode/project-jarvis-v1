import re


# Calls that wake April without her name. The whole sentence must be a call,
# so "I have to wake up early" does not count.
_WAKE_CALL = r"(?:(?:time to )?wake up|wakey wakey|rise and shine)"
_WAKE_EXTRA = r"(?:hey|hi|hello|ok|okay|please|now|april|jarvis)"

_WAKE_CALL_ONLY = re.compile(
    rf"(?:{_WAKE_EXTRA} )*{_WAKE_CALL}(?: (?:{_WAKE_CALL}|{_WAKE_EXTRA}))*"
)

_LEADING_WAKE_CALL = re.compile(
    rf"^\W*(?:(?:wake\W+up|wakey\W+wakey|rise\W+and\W+shine)\b\W*)+",
    re.IGNORECASE,
)


def is_wake_call(text):
    """True for "wake up", "wake up, wake up", "hey, wake up please"..."""

    normalized = " ".join(re.sub(r"[^\w\s]", " ", str(text or "").lower()).split())

    return bool(_WAKE_CALL_ONLY.fullmatch(normalized))


NAMES = ("april", "jarvis")

# "April" is also a month, and people talk about her: these are not calls.
_BEFORE_A_MENTION = frozenset(
    "in of last next this since until till by for from during before after about "
    "to with told mid early late every my your his her their and or named called".split()
)
_AFTER_A_MENTION = re.compile(
    r"(?:was|were|has|had|said|says|told|fools?|and (?:may|march)"
    r"|is(?! (?:it|there|that|this|my))|\d+(?:st|nd|rd|th)|\d{4}|\d{1,2}$)\b"
)
_BEFORE_A_CALL = frozenset("hey hi hello ok okay yo so and please now".split())


def _only_mentioned(words, index):
    """True when the name at index is talked about, as in "in April"."""

    return (
        index > 0 and words[index - 1] in _BEFORE_A_MENTION
    ) or bool(_AFTER_A_MENTION.match(" ".join(words[index + 1:])))


def calls_by_name(text):
    """True for "April, what's the time" and "what's the time, Jarvis"."""

    words = re.sub(r"[^\w\s]", " ", str(text or "").lower()).split()
    for index, word in enumerate(words):
        if word not in NAMES:
            continue
        greeted = all(before in _BEFORE_A_CALL for before in words[:index])
        mentioned = _only_mentioned(words, index)
        if greeted and (not mentioned or words[index - 1:index] == ["and"]):
            return True
        if index == len(words) - 1 and not mentioned:
            return True
    return False


class WakeWordDetector:
    """
    Natural JARVIS wake-intent detector.

    The detector does NOT require one exact wake phrase.

    It recognizes natural ways of directly addressing JARVIS,
    while avoiding waking from ordinary conversations that merely
    mention the name "Jarvis".

    Examples that can wake JARVIS:

        "Jarvis wake up"
        "Hey Jarvis"
        "Hey Jarvis, listen"
        "Jarvis, are you there?"
        "Wake up Jarvis"
        "Jarvis I need you"
        "Okay Jarvis"
        "Jarvis, start listening"

    Examples that should NOT wake JARVIS:

        "What is the weather?"
        "I was talking to Jarvis yesterday"
        "My friend Jarvis said..."
        "Hey computer"
    """

    # ========================================================
    # INITIALIZATION
    # ========================================================

    def __init__(self, wake_phrase: str = "jarvis wake up"):

        self._wake_phrase = ""

        self.set_wake_phrase(wake_phrase)

    # ========================================================
    # WAKE PHRASE PROPERTY
    # ========================================================

    @property
    def wake_phrase(self):
        return self._wake_phrase

    # ========================================================
    # SET WAKE PHRASE
    # ========================================================

    def set_wake_phrase(self, wake_phrase: str):

        if wake_phrase is None:
            raise ValueError(
                "Wake phrase cannot be None."
            )

        wake_phrase = str(wake_phrase).strip()

        if not wake_phrase:
            raise ValueError(
                "Wake phrase cannot be empty."
            )

        self._wake_phrase = wake_phrase

        print(
            f"[WAKE] Wake configuration: "
            f"'{self._wake_phrase}'"
        )

        return self._wake_phrase

    # ========================================================
    # NORMALIZE TEXT
    # ========================================================

    @staticmethod
    def _normalize(text: str) -> str:
        """
        Normalize recognized speech.

        Example:

            "Jarvis, Wake Up!"
                ->
            "jarvis wake up"
        """

        if text is None:
            return ""

        text = str(text).lower().strip()

        # Replace punctuation with spaces.
        text = re.sub(
            r"[^\w\s]",
            " ",
            text,
        )

        # Collapse repeated whitespace.
        text = re.sub(
            r"\s+",
            " ",
            text,
        )

        return text.strip()

    # ========================================================
    # WORDS
    # ========================================================

    @staticmethod
    def _words(text: str):

        normalized = WakeWordDetector._normalize(
            text
        )

        if not normalized:
            return []

        return normalized.split()

    # ========================================================
    # GET JARVIS NAME
    # ========================================================

    def _get_assistant_name(self):
        """
        Extract the assistant's name from the configured
        wake phrase.

        Normally:

            "jarvis wake up"

        becomes:

            "jarvis"

        The first word is treated as the assistant name.
        """

        words = self._words(
            self._wake_phrase
        )

        if not words:
            return "jarvis"

        return words[0]

    # ========================================================
    # DETECT EXPLICIT WAKE PHRASE
    # ========================================================

    def _detect_configured_phrase(
        self,
        normalized_text: str,
    ) -> bool:

        normalized_phrase = self._normalize(
            self._wake_phrase
        )

        if not normalized_text:
            return False

        if not normalized_phrase:
            return False

        if normalized_phrase in NAMES:

            words = normalized_text.split()

            return any(
                word == normalized_phrase
                and not _only_mentioned(words, index)
                for index, word in enumerate(words)
            )

        return normalized_phrase in normalized_text

    # ========================================================
    # DETECT NATURAL WAKE INTENT
    # ========================================================

    def _detect_natural_wake(
        self,
        normalized_text: str,
    ) -> bool:
        """
        Detect natural ways of directly addressing JARVIS.

        The assistant name must be present.

        We then look for a direct-address or activation
        pattern around the name.

        This prevents ordinary sentences such as:

            "I talked to Jarvis yesterday"

        from automatically waking JARVIS.
        """

        words = self._words(
            normalized_text
        )

        if not words:
            return False

        assistant_name = self._get_assistant_name()

        if not assistant_name:
            return False

        # ----------------------------------------------------
        # Find assistant name
        # ----------------------------------------------------

        try:

            name_index = words.index(
                assistant_name
            )

        except ValueError:

            return False

        if _only_mentioned(words, name_index):

            return False

        # ----------------------------------------------------
        # Activation words
        # ----------------------------------------------------

        activation_words = {
            "wake",
            "up",
            "listen",
            "listening",
            "start",
            "activate",
            "attention",
            "ready",
            "respond",
            "answer",
            "help",
        }

        # ----------------------------------------------------
        # Direct-address words
        # ----------------------------------------------------

        direct_address_words = {
            "hey",
            "hi",
            "hello",
            "okay",
            "ok",
            "yo",
        }

        # ----------------------------------------------------
        # Question / presence words
        # ----------------------------------------------------

        presence_words = {
            "there",
            "around",
            "available",
            "awake",
        }

        # ----------------------------------------------------
        # Words immediately around JARVIS
        # ----------------------------------------------------

        before = []

        if name_index > 0:

            before = words[
                max(0, name_index - 2):
                name_index
            ]

        after = words[
            name_index + 1:
            name_index + 4
        ]

        # ----------------------------------------------------
        # Pattern 1
        #
        # "Hey Jarvis"
        # "Hello Jarvis"
        # "Okay Jarvis"
        # ----------------------------------------------------

        if any(
            word in direct_address_words
            for word in before
        ):

            return True

        # ----------------------------------------------------
        # Pattern 2
        #
        # "Jarvis wake"
        # "Jarvis wake up"
        # "Jarvis listen"
        # "Jarvis start listening"
        # ----------------------------------------------------

        if any(
            word in activation_words
            for word in after
        ):

            return True

        # ----------------------------------------------------
        # Pattern 3
        #
        # "Wake up Jarvis"
        # "Listen Jarvis"
        # "Activate Jarvis"
        # ----------------------------------------------------

        if any(
            word in activation_words
            for word in before
        ):

            return True

        # ----------------------------------------------------
        # Pattern 4
        #
        # "Jarvis are you there?"
        # "Jarvis are you awake?"
        # "Jarvis are you available?"
        # ----------------------------------------------------

        if any(
            word in presence_words
            for word in after
        ):

            return True

        # ----------------------------------------------------
        # Pattern 5
        #
        # Very short direct address:
        #
        # "Jarvis"
        #
        # This is intentionally allowed because if the user
        # directly says only the assistant's name, that can
        # reasonably mean they want its attention.
        #
        # We only allow this when JARVIS is the entire
        # recognized utterance.
        # ----------------------------------------------------

        if len(words) == 1:

            return words[0] == assistant_name

        return False

    # ========================================================
    # DETECT
    # ========================================================

    def detect(self, text: str) -> bool:
        """
        Determine whether the recognized speech contains a
        valid request to wake JARVIS.

        First checks the configured phrase.

        Then checks natural wake-intent patterns.
        """

        normalized_text = self._normalize(
            text
        )

        if not normalized_text:
            return False

        # ----------------------------------------------------
        # Exact configured phrase
        # ----------------------------------------------------

        if self._detect_configured_phrase(
            normalized_text
        ):

            print(
                "[WAKE] Configured wake phrase detected."
            )

            return True

        if is_wake_call(normalized_text):

            print(
                "[WAKE] Wake call detected."
            )

            return True

        # ----------------------------------------------------
        # Natural wake intent
        # ----------------------------------------------------

        if self._detect_natural_wake(
            normalized_text
        ):

            print(
                "[WAKE] Natural wake intent detected."
            )

            return True

        return False

    # ========================================================
    # REMOVE WAKE INTENT
    # ========================================================

    def remove_wake_phrase(
        self,
        text: str,
    ) -> str:
        """
        Remove the wake portion from recognized speech.

        This supports both the configured phrase and natural
        wake expressions.

        Examples:

            "Jarvis wake up"
                ->
            ""

            "Hey Jarvis"
                ->
            ""

            "Hey Jarvis what's the weather"
                ->
            "what's the weather"

            "Jarvis wake up what time is it"
                ->
            "what time is it"

            "Wake up Jarvis tell me the time"
                ->
            "tell me the time"
        """

        if text is None:
            return ""

        original_text = str(text).strip()

        if not original_text:
            return ""

        normalized_text = self._normalize(
            original_text
        )

        if not normalized_text:
            return ""

        if is_wake_call(normalized_text):
            return ""

        assistant_name = self._get_assistant_name()

        # ----------------------------------------------------
        # First try the configured wake phrase.
        # ----------------------------------------------------

        normalized_phrase = self._normalize(
            self._wake_phrase
        )

        if normalized_phrase:

            phrase_words = normalized_phrase.split()

            if phrase_words:

                phrase_pattern = (
                    r"[\W_]+".join(
                        re.escape(word)
                        for word in phrase_words
                    )
                )

                pattern = re.compile(
                    phrase_pattern,
                    re.IGNORECASE,
                )

                result = pattern.sub(
                    " ",
                    original_text,
                    count=1,
                )

                result = self._clean_result(
                    result
                )

                # If the configured phrase was actually
                # removed, return the remaining command.
                if self._normalize(result) != normalized_text:

                    # "April, wake up. What's the time?" with the phrase
                    # "april" must not leave "wake up" as a command.
                    if is_wake_call(result):
                        return ""

                    return _LEADING_WAKE_CALL.sub("", result)

        # ----------------------------------------------------
        # Natural patterns
        # ----------------------------------------------------

        words = self._words(
            original_text
        )

        if not words:
            return ""

        try:

            name_index = words.index(
                assistant_name
            )

        except ValueError:

            return original_text

        # ----------------------------------------------------
        # Pattern:
        #
        # "Hey Jarvis ..."
        # "Hello Jarvis ..."
        # "Okay Jarvis ..."
        # ----------------------------------------------------

        direct_words = {
            "hey",
            "hi",
            "hello",
            "okay",
            "ok",
            "yo",
        }

        if (
            name_index > 0
            and words[name_index - 1]
            in direct_words
        ):

            remove_start = name_index - 1

            return self._remove_word_range(
                original_text,
                words,
                remove_start,
                name_index,
            )

        # ----------------------------------------------------
        # Pattern:
        #
        # "Jarvis wake up ..."
        # "Jarvis listen ..."
        # "Jarvis start listening ..."
        # ----------------------------------------------------

        activation_words = {
            "wake",
            "up",
            "listen",
            "listening",
            "start",
            "activate",
            "attention",
            "ready",
            "respond",
            "answer",
            "help",
        }

        end_index = name_index + 1

        while (
            end_index < len(words)
            and end_index
            <= name_index + 3
        ):

            if words[end_index] in activation_words:

                end_index += 1

            else:

                break

        if end_index > name_index + 1:

            return self._remove_word_range(
                original_text,
                words,
                name_index,
                end_index - 1,
            )

        # ----------------------------------------------------
        # Pattern:
        #
        # "Wake up Jarvis ..."
        # "Listen Jarvis ..."
        # ----------------------------------------------------

        if (
            name_index > 0
            and words[name_index - 1]
            in activation_words
        ):

            remove_start = name_index - 1

            return self._remove_word_range(
                original_text,
                words,
                remove_start,
                name_index,
            )

        # ----------------------------------------------------
        # Pattern:
        #
        # "Jarvis are you there"
        # "Jarvis are you awake"
        # ----------------------------------------------------

        presence_words = {
            "there",
            "around",
            "available",
            "awake",
        }

        if (
            name_index + 1 < len(words)
            and words[name_index + 1] in {
                "are",
                "you",
            }
        ):

            end_index = name_index + 1

            while (
                end_index < len(words)
                and end_index
                <= name_index + 4
            ):

                if words[end_index] in (
                    "are",
                    "you",
                    "there",
                    "around",
                    "available",
                    "awake",
                ):

                    end_index += 1

                else:

                    break

            return self._remove_word_range(
                original_text,
                words,
                name_index,
                end_index - 1,
            )

        # ----------------------------------------------------
        # If the utterance is only "Jarvis", there is no
        # remaining command.
        # ----------------------------------------------------

        if (
            len(words) == 1
            and words[0] == assistant_name
        ):

            return ""

        return original_text

    # ========================================================
    # REMOVE WORD RANGE
    # ========================================================

    @staticmethod
    def _remove_word_range(
        original_text,
        normalized_words,
        start_index,
        end_index,
    ):
        """
        Remove a range of words from the original speech.

        This is intentionally implemented using normalized
        word matching so punctuation does not matter.
        """

        if start_index < 0:
            start_index = 0

        if end_index >= len(normalized_words):
            end_index = len(normalized_words) - 1

        if start_index > end_index:
            return original_text.strip()

        words_to_remove = normalized_words[
            start_index:
            end_index + 1
        ]

        if not words_to_remove:
            return original_text.strip()

        pattern = r"[\W_]+".join(
            re.escape(word)
            for word in words_to_remove
        )

        regex = re.compile(
            pattern,
            re.IGNORECASE,
        )

        result = regex.sub(
            " ",
            original_text,
            count=1,
        )

        return WakeWordDetector._clean_result(
            result
        )

    # ========================================================
    # CLEAN RESULT
    # ========================================================

    @staticmethod
    def _clean_result(text):

        if not text:
            return ""

        text = re.sub(
            r"^[\s,;:!?._-]+",
            "",
            text,
        )

        text = re.sub(
            r"[\s,;:!?._-]+$",
            "",
            text,
        )

        text = re.sub(
            r"\s+",
            " ",
            text,
        )

        return text.strip()