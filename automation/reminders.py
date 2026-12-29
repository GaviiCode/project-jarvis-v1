"""Persistent reminders with desktop and optional Gmail notifications."""

from __future__ import annotations

import ctypes
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path


def _store_path() -> Path:
    if os.name == "nt" and os.environ.get("APPDATA"):
        root = Path(os.environ["APPDATA"]) / "JARVIS"
    else:
        root = Path.home() / ".config" / "jarvis"
    root.mkdir(parents=True, exist_ok=True)
    return root / "reminders.json"


_AMOUNTS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december")
# When only a part of the day is given.
_PART_HOURS = {"morning": 9, "afternoon": 15, "evening": 18, "night": 20}

_IN = rf"in (?:half an hour|(?:\d+|{'|'.join(_AMOUNTS)}) (?:minute|hour|day|week)s?)"
_MONTH = rf"(?:{'|'.join(f'{name}|{name[:3]}' for name in _MONTHS)})"
_DATE = (
    r"(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4}|"
    rf"{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?(?:,? \d{{4}})?|\d{{1,2}}(?:st|nd|rd|th)? (?:of )?{_MONTH}(?:,? \d{{4}})?)"
)
_DAY = (
    rf"(?:(?:today|tomorrow|(?:on )?(?:this |next )?(?:{'|'.join(_WEEKDAYS)}))(?: (?:morning|afternoon|evening|night))?|"
    rf"this (?:morning|afternoon|evening)|tonight|on (?:the )?{_DATE})"
)
_CLOCK = r"(?:(?:at|by|for|@) \d{1,2}(?::\d{2})?(?: ?[ap]m)?|\d{1,2}(?::\d{2})? ?[ap]m)"
# Every way to say when, for finding it inside a sentence.
WHEN = rf"(?:{_IN}|{_DAY},? {_CLOCK}|{_CLOCK},? {_DAY}|{_DAY}|{_CLOCK})"


def tidy_time_words(text: str) -> str:
    """Write times one way: "5 P.M." as "5 pm" and "noon" as "12 pm"."""

    text = re.sub(r"\s+", " ", text.lower().strip())
    text = re.sub(r"(?<=\d)( ?)([ap])\.? ?m\b\.?", r"\1\2m", text)
    text = re.sub(r"\b(at|by|for) (?:noon|midday)\b", r"\1 12 pm", text)
    text = re.sub(r"\b(at|by|for) midnight\b", r"\1 12 am", text)
    return re.sub(r" o'?clock\b", "", text)


def _find_date(text: str, now: datetime) -> tuple[datetime | None, bool]:
    """The day a phrase names, at midnight, and whether it names one at all."""

    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if "tomorrow" in text:
        return today + timedelta(days=1), True
    for number, name in enumerate(_WEEKDAYS):
        if name in text:
            return today + timedelta(days=(number - now.weekday()) % 7), True
    found = re.search(rf"\bon (?:the )?({_DATE})", text)
    if not found:
        return today, False
    date_text = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b|\bof |,", "", found.group(1))
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(date_text, fmt), True
        except ValueError:
            pass
        if fmt[1] == "Y" or "-" in fmt:
            continue
        try:  # No year was said: the next time that date comes round.
            date = datetime.strptime(f"{date_text} {now.year}", fmt)
            return (date if date >= today else date.replace(year=now.year + 1)), True
        except ValueError:
            pass
    return None, True


def parse_due_time(value: str, now: datetime | None = None) -> datetime | None:
    """Turn "in an hour" or "friday at 5 pm" into a time, or None if unclear."""

    now = now or datetime.now()
    text = tidy_time_words(value)
    if not re.fullmatch(WHEN, text):
        return None

    match = re.fullmatch(r"in (\w+) (minute|hour|day|week)s?", text)
    if text == "in half an hour":
        return now + timedelta(minutes=30)
    if match:
        amount = _AMOUNTS.get(match.group(1)) or int(match.group(1))
        try:
            return now + timedelta(**{f"{match.group(2)}s": amount})
        except OverflowError:
            return None

    date, named_day = _find_date(text, now)
    if date is None:
        return None
    part = next((name for name in _PART_HOURS if name in text), None)  # "tonight" has "night" in it
    clock = re.search(r"(?:\b(?:at|by|for)|@) (\d{1,2})(?::(\d{2}))?(?: ?([ap]m))?\b", text) or re.search(
        r"\b(\d{1,2})(?::(\d{2}))? ?([ap]m)\b", text
    )
    if clock is None:
        if part:
            result = date.replace(hour=_PART_HOURS[part])
        elif named_day:
            result = date.replace(hour=now.hour, minute=now.minute)
        else:
            return None
    else:
        hour, minute, half = int(clock.group(1)), int(clock.group(2) or 0), clock.group(3)
        if hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
            return None
        if half is None and part and 1 <= hour <= 11:
            half = "am" if part == "morning" else "pm"
        if half:
            hour = hour % 12 + (12 if half == "pm" else 0)
        result = date.replace(hour=hour, minute=minute)
        # A bare "at 7" means the next seven o'clock, morning or evening, but
        # nobody means 1 to 5 in the night without saying so.
        if half is None and not named_day and 1 <= hour <= 11 and not clock.group(1).startswith("0"):
            times = [result + timedelta(hours=12 * step) for step in range(4)]
            result = next(time for time in times if time > now and time.hour >= 6)
    if result <= now:
        if any(name in text for name in _WEEKDAYS):
            result += timedelta(days=7)
        elif named_day:
            return None
        else:
            result += timedelta(days=1)
    return result


class ReminderScheduler:
    def __init__(self, email_callback=None):
        self.email_callback = email_callback
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="JARVIS-Reminders", daemon=True)

    def start(self):
        if not self._thread.is_alive():
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _load(self):
        try:
            return json.loads(_store_path().read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return []

    def _save(self, reminders):
        _store_path().write_text(json.dumps(reminders, indent=2), encoding="utf-8")

    def add(self, due_at: datetime, message: str, email: bool = False, email_to: str = "", online: bool = False):
        """``online`` means that Google emails the user, so April doesn't have to."""

        reminder = {
            "id": uuid.uuid4().hex[:10],
            "due_at": due_at.isoformat(),
            "message": message.strip() or "Your reminder",
            "email": bool(email),
            "email_to": email_to,
            "online": online,
            "done": False,
        }
        with self._lock:
            reminders = self._load()
            reminders.append(reminder)
            self._save(reminders)
        return reminder

    def list_pending(self):
        with self._lock:
            return [item for item in self._load() if not item.get("done")]

    def cancel(self, reminder_id: str):
        with self._lock:
            reminders = self._load()
            for item in reminders:
                if item.get("id") == reminder_id:
                    item["done"] = True
                    self._save(reminders)
                    return True
        return False

    def _notify_desktop(self, message):
        if os.name == "nt":
            try:
                ctypes.windll.user32.MessageBoxW(0, message, "APRIL Reminder", 0x40)
                return
            except Exception:
                pass
        print(f"[REMINDER] {message}")

    def _run(self):
        while not self._stop.wait(1):
            now = datetime.now()
            due = []
            with self._lock:
                reminders = self._load()
                changed = False
                for item in reminders:
                    if item.get("done"):
                        continue
                    try:
                        is_due = datetime.fromisoformat(item["due_at"]) <= now
                    except (KeyError, ValueError):
                        is_due = False
                    if is_due:
                        item["done"] = True
                        due.append(item)
                        changed = True
                if changed:
                    self._save(reminders)
            for item in due:
                message = f"Reminder: {item['message']}"
                self._notify_desktop(message)
                if item.get("email") and self.email_callback:
                    try:
                        self.email_callback(item)
                    except Exception as error:
                        print(f"[REMINDER EMAIL ERROR] {error}")
