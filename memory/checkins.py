"""When April may ask about something the user told her."""

from __future__ import annotations

import ctypes
import os
import re
import time
from datetime import datetime, timedelta

from memory import personal

QUIET_SECONDS = 600
PRESENT_SECONDS = 300
FIRST_HOUR, LAST_HOUR = 10, 21
MAX_A_DAY = 2
GAP = timedelta(hours=3)

_last_talk = time.monotonic()


def touch() -> None:
    """Somebody just talked or typed to April, or she spoke."""

    global _last_talk
    _last_talk = time.monotonic()


def _in_control() -> bool:
    from control.agent import agent

    return agent.in_control() or agent.is_running()


def _seconds_since_input() -> float:
    """How long the mouse and keyboard have been still."""

    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    info = LastInput(ctypes.sizeof(LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return float("inf")
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000


def _screen_is_free() -> bool:
    """False during a full-screen game, video or presentation, and on the lock screen."""

    state = ctypes.c_int()
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return False
    return state.value in (5, 6)  # accepts notifications, or Windows' own quiet time


def _user_is_free() -> bool:
    return os.name == "nt" and _seconds_since_input() < PRESENT_SECONDS and _screen_is_free()


def may_speak_up(now: datetime | None = None) -> bool:
    """Whether this is a good moment to start talking unasked."""

    now = now or datetime.now()
    return (
        FIRST_HOUR <= now.hour < LAST_HOUR
        and time.monotonic() - _last_talk >= QUIET_SECONDS
        and not _in_control()
        and _user_is_free()
    )


def has_question(now: datetime | None = None) -> bool:
    return personal.has_question(now or datetime.now(), GAP, MAX_A_DAY)


def speak_up(now: datetime | None = None) -> str | None:
    """The question to ask unprompted, or None if the moment has passed."""

    now = now or datetime.now()
    if not may_speak_up(now):
        return None
    question = personal.take_question(now, GAP, MAX_A_DAY)
    return f"Sir, I was wondering: {_inside(question)}" if question else None


def after_updates(now: datetime | None = None) -> str:
    """A question to add once the updates were given or skipped, or "". Never raises."""

    now = now or datetime.now()
    try:
        # In control mode the answer could be taken for a PC task.
        if _in_control():
            return ""
        question = personal.take_question(now, GAP)
        if question is None:
            return personal.take_small_talk(now, GAP) or ""
    except Exception as error:
        print(f"[MEMORY] Could not pick a question: {type(error).__name__}")
        return ""
    return f"By the way, {_inside(question)}" if question else ""


def _inside(question: str) -> str:
    """The question without its capital letter, unless it starts with a name or "I"."""

    if re.match(r"(?:How|What|When|Where|Who|Why|Which|Did|Do|Does|Are|Is|Was|Were|Have|Has|Any|Will|Can)\b", question):
        return question[0].lower() + question[1:]
    return question
