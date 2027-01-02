"""Server mode: JARVIS without a microphone, speakers or a desktop.

For a computer nobody sits at, such as a Linux server. Chat, memory, reminders
and the Gmail, web and Spotify connectors work; voice and PC control do not.

On Windows it is off unless JARVIS_SERVER_MODE=1 is set before the start.
Elsewhere it is always on, because the voice system needs Windows.
"""

import os


def _wanted(value, system):
    return system != "nt" or str(value or "").strip().lower() in ("1", "true", "yes", "on")


SERVER_MODE = _wanted(os.environ.get("JARVIS_SERVER_MODE"), os.name)
