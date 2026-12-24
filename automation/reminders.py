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


def parse_due_time(value: str, now: datetime | None = None) -> datetime | None:
    now = now or datetime.now()
    text = re.sub(r"\s+", " ", value.lower().strip())

    match = re.fullmatch(
        r"in (\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(minute|hour|day|week)s?",
        text,
    )
    if match:
        amount_words = {
            "a": 1, "an": 1, "one": 1, "two": 2, "three": 3,
            "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10,
        }
        amount = amount_words.get(match.group(1))
        if amount is None:
            amount = int(match.group(1))
        unit = match.group(2)
        return now + {
            "minute": timedelta(minutes=amount),
            "hour": timedelta(hours=amount),
            "day": timedelta(days=amount),
            "week": timedelta(weeks=amount),
        }[unit]

    time_match = re.search(r"(?:at|@)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2) or 0)
        meridiem = time_match.group(3)
        if meridiem:
            if hour == 12:
                hour = 0
            if meridiem == "pm":
                hour += 12
        target_date = now.date()
        if text.startswith("tomorrow"):
            target_date += timedelta(days=1)
        elif text.startswith("on "):
            date_text = text[3:].split(" at ", 1)[0]
            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%B %d %Y", "%b %d %Y", "%B %d", "%b %d"):
                try:
                    parsed = datetime.strptime(date_text, fmt)
                    target_date = parsed.replace(year=now.year).date() if "%Y" not in fmt else parsed.date()
                    break
                except ValueError:
                    continue
        result = datetime.combine(target_date, datetime.min.time()).replace(hour=hour, minute=minute)
        if result <= now and text.startswith(("today", "at", "@")):
            result += timedelta(days=1)
        return result

    if text == "tomorrow":
        return now + timedelta(days=1)
    return None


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

    def add(self, due_at: datetime, message: str, email: bool = False, email_to: str = ""):
        reminder = {
            "id": uuid.uuid4().hex[:10],
            "due_at": due_at.isoformat(),
            "message": message.strip() or "Your reminder",
            "email": bool(email),
            "email_to": email_to,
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
