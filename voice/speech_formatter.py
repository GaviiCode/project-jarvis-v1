import re


class SpeechFormatter:
    """
    Converts an LLM response into clean,
    natural speech for JARVIS TTS.

    The original LLM response is never modified.
    This only creates the version sent to TTS.
    """

    def format(self, text):

        if not text:
            return ""

        text = str(text)

        # ==================================================
        # CODE BLOCKS
        # ==================================================

        text = re.sub(
            r"```.*?```",
            " ",
            text,
            flags=re.DOTALL,
        )

        # ==================================================
        # INLINE CODE
        # ==================================================

        text = text.replace("`", "")

        # ==================================================
        # MARKDOWN HEADINGS
        # ==================================================

        text = re.sub(
            r"^\s*#{1,6}\s*",
            "",
            text,
            flags=re.MULTILINE,
        )

        # ==================================================
        # BOLD / ITALIC MARKDOWN
        # ==================================================

        text = text.replace("**", "")
        text = text.replace("__", "")

        # Remove standalone markdown asterisks.
        text = re.sub(
            r"\*",
            "",
            text,
        )

        # Remove standalone underscores.
        text = re.sub(
            r"(?<!\w)_+(?!\w)",
            "",
            text,
        )

        # ==================================================
        # MARKDOWN BULLETS
        # ==================================================

        text = re.sub(
            r"^\s*[-•]\s+",
            "",
            text,
            flags=re.MULTILINE,
        )

        # ==================================================
        # NUMBERED LIST MARKERS
        # ==================================================

        text = re.sub(
            r"^\s*\d+[\.\)]\s+",
            "",
            text,
            flags=re.MULTILINE,
        )

        # ==================================================
        # LINKS
        # ==================================================

        text = re.sub(
            r"https?://\S+",
            "",
            text,
        )

        text = re.sub(
            r"www\.\S+",
            "",
            text,
        )

        # Markdown links:
        # [Google](https://google.com)
        text = re.sub(
            r"\[([^\]]+)\]\([^)]+\)",
            r"\1",
            text,
        )

        # ==================================================
        # EMAIL ADDRESSES
        # ==================================================

        text = re.sub(
            r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b",
            "",
            text,
        )

        # ==================================================
        # COMMON SYMBOLS
        # ==================================================

        text = text.replace("&", " and ")
        text = text.replace("@", " at ")
        text = text.replace("%", " percent ")

        # ==================================================
        # BRACKETS
        # ==================================================

        text = re.sub(
            r"[\[\]\{\}\(\)]",
            " ",
            text,
        )

        # ==================================================
        # REMOVE UNWANTED SYMBOLS
        #
        # Keep:
        # letters
        # numbers
        # normal punctuation
        # ==================================================

        text = re.sub(
            r"[^a-zA-Z0-9\s.,!?;:'\"-]",
            " ",
            text,
        )

        # ==================================================
        # CLEAN DASHES
        # ==================================================

        text = re.sub(
            r"-{2,}",
            " ",
            text,
        )

        # ==================================================
        # REPEATED PUNCTUATION
        # ==================================================

        text = re.sub(
            r"\.{2,}",
            ".",
            text,
        )

        text = re.sub(
            r"!{2,}",
            "!",
            text,
        )

        text = re.sub(
            r"\?{2,}",
            "?",
            text,
        )

        # ==================================================
        # WHITESPACE
        # ==================================================

        text = re.sub(
            r"[ \t]+",
            " ",
            text,
        )

        text = re.sub(
            r"\n\s*\n+",
            ". ",
            text,
        )

        text = re.sub(
            r"\s+\n",
            "\n",
            text,
        )

        # Preserve explicit line breaks as a short spoken pause. Flattening
        # them into a plain space made lists and paragraph transitions sound
        # rushed, while chunk-level TTS could add an unrelated gap elsewhere.
        text = re.sub(
            r"\n+",
            ". ",
            text,
        )

        # ==================================================
        # FINAL CLEANUP
        # ==================================================

        text = text.strip()

        return text
