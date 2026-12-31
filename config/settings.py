import json
import os


# ============================================================
# JARVIS CONFIGURATION
# ============================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)
    )
)

CONFIG_PATH = os.path.join(
    BASE_DIR,
    "data",
    "config.json",
)


# ============================================================
# LOAD CONFIG
# ============================================================

def load_config():
    """
    Load the main JARVIS configuration file.
    """

    if not os.path.exists(CONFIG_PATH):

        raise FileNotFoundError(
            f"JARVIS configuration file not found:\n"
            f"{CONFIG_PATH}"
        )

    try:

        with open(
            CONFIG_PATH,
            "r",
            encoding="utf-8",
        ) as file:

            return json.load(file)

    except json.JSONDecodeError as e:

        raise ValueError(
            "JARVIS configuration contains "
            f"invalid JSON:\n{e}"
        )


# ============================================================
# SAVE CONFIG
# ============================================================

def save_config(config):
    """
    Save the complete JARVIS configuration.
    """

    os.makedirs(
        os.path.dirname(CONFIG_PATH),
        exist_ok=True,
    )

    with open(
        CONFIG_PATH,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            config,
            file,
            indent=4,
            ensure_ascii=False,
        )

        file.write("\n")


# ============================================================
# ASSISTANT SETTINGS
# ============================================================

def get_assistant_name():
    """
    Return the configured assistant name.
    """

    config = load_config()

    assistant = config.get(
        "assistant",
        {},
    )

    return str(
        assistant.get(
            "name",
            "April",
        )
    ).strip()


def get_humor_level():
    """Return April's persistent humor level from 0 (deadpan) to 100."""

    config = load_config()
    assistant = config.get("assistant", {})
    try:
        level = int(assistant.get("humor", 75))
    except (TypeError, ValueError):
        level = 75
    return max(0, min(100, level))


def set_humor_level(level):
    """Persist April's humor level and return the normalized value."""

    try:
        normalized = int(level)
    except (TypeError, ValueError) as error:
        raise ValueError("Humor must be a number from 0 to 100.") from error

    if not 0 <= normalized <= 100:
        raise ValueError("Humor must be a number from 0 to 100.")

    config = load_config()
    config.setdefault("assistant", {})["humor"] = normalized
    save_config(config)
    return normalized


def get_wake_phrase():
    """
    Return the configured wake phrase.
    """

    config = load_config()

    assistant = config.get(
        "assistant",
        {},
    )

    wake_phrase = str(
        assistant.get(
            "wake_phrase",
            "",
        )
    ).strip()

    if not wake_phrase:

        raise ValueError(
            "No wake phrase is configured "
            "in data/config.json"
        )

    return wake_phrase


def set_wake_phrase(wake_phrase):
    """
    Change the configured wake phrase
    and permanently save it.
    """

    wake_phrase = str(
        wake_phrase
    ).strip()

    if not wake_phrase:

        raise ValueError(
            "Wake phrase cannot be empty."
        )

    config = load_config()

    if "assistant" not in config:

        config["assistant"] = {}

    config["assistant"][
        "wake_phrase"
    ] = wake_phrase

    save_config(config)

    return wake_phrase


def get_interruption_settings():
    """How talking over April stops her: {"any_word", "threshold"}."""

    saved = load_config().get("interruption", {})
    try:
        threshold = float(saved.get("threshold", 0.015))
    except (TypeError, ValueError):
        threshold = 0.015
    return {
        "any_word": bool(saved.get("any_word", True)),
        "threshold": max(0.001, min(0.5, threshold)),
    }


DEFAULT_VOCABULARY = [
    "April", "Jarvis", "Spotify", "YouTube", "Gmail", "Chrome",
    "WhatsApp", "VS Code",
]


def get_speech_settings():
    """How commands become text, and which speech is ignored.

    engine "groq" sends recordings of commands to Groq; anything else keeps
    them on this PC. vocabulary lists the user's own names and words.
    english_only ignores other languages. only_when_addressed ignores what
    was said to someone else.
    """

    saved = load_config().get("speech", {})
    engine = str(saved.get("engine", "groq")).strip().lower()
    words = saved.get("vocabulary", [])
    if not isinstance(words, list):
        words = []
    words = [str(word).strip() for word in words if str(word).strip()]
    return {
        "engine": "groq" if engine == "groq" else "local",
        "english_only": saved.get("english_only", True) is not False,
        "only_when_addressed": saved.get("only_when_addressed", True) is not False,
        # The user's words come first: only so many fit in the hint.
        "vocabulary": list(dict.fromkeys(words + DEFAULT_VOCABULARY))[:60],
    }


def set_interruption_threshold(threshold):
    """Save how loudly someone must talk to stop April."""

    config = load_config()
    config.setdefault("interruption", {})["threshold"] = round(float(threshold), 4)
    save_config(config)
