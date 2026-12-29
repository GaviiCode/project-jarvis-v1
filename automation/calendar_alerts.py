"""Tells the user shortly before a calendar event starts."""

from __future__ import annotations

import ctypes
import json
import os
import threading
from datetime import datetime, timedelta
from pathlib import Path

from automation import calendar_auth
from automation import google_calendar as google
from config.gmail_accounts import _config_root, replace_file

CHECK_SECONDS = 60
DEFAULT_MINUTES = 10

_lock = threading.RLock()
_stop = threading.Event()
_thread: threading.Thread | None = None
_speaker = None


def settings_path() -> Path:
    return _config_root() / "calendar.json"


def _load() -> dict:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {"alerts": True, "minutes": DEFAULT_MINUTES, "told": {}} | data


def _save(data: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    replace_file(temporary, path)


def change_settings(on: bool, minutes: int | None = None) -> dict:
    with _lock:
        data = _load()
        data["alerts"] = on
        if minutes is not None:
            data["minutes"] = minutes
        _save(data)
        return data


def say(text: str) -> None:
    """Say something that isn't an answer, if April's voice is running."""

    print(f"[CALENDAR] {text}")
    if _speaker is not None:
        _speaker(text)


def _popup(text: str) -> None:
    if os.name != "nt":
        return
    # The box waits for a click, and stays above other windows.
    threading.Thread(
        target=lambda: ctypes.windll.user32.MessageBoxW(0, text, "APRIL Calendar", 0x40 | 0x40000),
        name="calendar-popup", daemon=True,
    ).start()


def due(now: datetime) -> list[str]:
    """What to announce now. Each event start is announced once, also after a restart."""

    with _lock:
        data = _load()
    if not data["alerts"]:
        return []
    events = google.list_events(now, now + timedelta(minutes=data["minutes"], seconds=30))
    texts = []
    with _lock:
        data = _load()
        for event in events:
            start, _, all_day = google.times(event)
            declined = any(
                guest.get("self") and guest.get("responseStatus") == "declined" for guest in event.get("attendees", [])
            )
            # A minute's grace, so an event isn't missed between two checks.
            if all_day or declined or start < now - timedelta(seconds=CHECK_SECONDS + 30):
                continue
            key = f"{event['id']} {start.isoformat()}"
            if key in data["told"]:
                continue
            data["told"][key] = start.isoformat()
            minutes = round((start - now).total_seconds() / 60)
            title = " ".join(str(event.get("summary") or "An event").split())[:100]
            texts.append(
                f"{title} starts now." if minutes <= 0
                else f"{title} starts in {minutes} minute{'s' * (minutes != 1)}."
            )
        if texts:
            old = (now - timedelta(days=1)).isoformat()
            data["told"] = {key: start for key, start in data["told"].items() if start > old}
            _save(data)
    return texts


def _watch() -> None:
    problem = None
    while not _stop.wait(CHECK_SECONDS):
        if not calendar_auth.is_connected():
            continue
        try:
            for text in due(datetime.now()):
                _popup(text)
                say(text)
            problem = None
        except calendar_auth.NotConnected as error:
            # The sign-in can run out, and then alerts would stop without a word.
            if problem != str(error):
                problem = str(error)
                _popup(problem)
                say(problem)
        except Exception as error:
            if problem != type(error).__name__:
                problem = type(error).__name__
                print(f"[CALENDAR] Could not check for alerts: {error}")


def start(speaker=None) -> None:
    global _thread, _speaker
    with _lock:
        _speaker = speaker or _speaker
        if _thread is None or not _thread.is_alive():
            _stop.clear()
            _thread = threading.Thread(target=_watch, name="calendar-alerts", daemon=True)
            _thread.start()


def stop() -> None:
    _stop.set()
