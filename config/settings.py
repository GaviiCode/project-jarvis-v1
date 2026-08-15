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
            "JARVIS",
        )
    ).strip()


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