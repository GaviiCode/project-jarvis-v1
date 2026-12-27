"""Groq API keys: which exist, which is in use, and which need a rest.

Keys come from .env, any number of each kind:

    GROQ_API_KEY, GROQ_API_KEY_2, ...          everyday questions
    GROQ_SPECIAL_KEY, GROQ_SPECIAL_KEY_2, ...  special tasks, with the best model

Keys added while JARVIS runs are kept in data/groq_keys.json. Neither file
belongs in Git.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import NamedTuple

from dotenv import dotenv_values


BASE_DIR = Path(__file__).resolve().parent.parent
KEYS_PATH = BASE_DIR / "data" / "groq_keys.json"
ENV_PATH = BASE_DIR / ".env"

NORMAL = "normal"
SPECIAL = "special"
GROUPS = (NORMAL, SPECIAL)

_NAMES = {
    NORMAL: re.compile(r"GROQ_API_KEY(?:_?(\d+))?"),
    SPECIAL: re.compile(r"GROQ_SPECIAL_KEY(?:_?(\d+))?"),
}
_STORED = {NORMAL: "keys", SPECIAL: "special_keys"}


class GroqKey(NamedTuple):
    value: str
    group: str
    number: int  # 1 is the first of its group
    in_env: bool

    def __repr__(self):  # never print the key itself
        return f"{self.group} key {self.number}"

    __str__ = __repr__


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def _usable(value) -> str:
    """The key, or "" for blanks and template text like your_groq_api_key."""

    value = str(value or "").strip()
    return "" if value.lower().startswith("your_") else value


def mask_groq_key(key: str) -> str:
    value = str(key or "")
    if len(value) <= 8:
        return "••••"
    return f"{value[:4]}…{value[-4:]}"


def hide_groq_keys(text: str) -> str:
    """The text without any Groq keys, for printing."""

    return re.sub(r"gsk_\w+", "gsk_<hidden>", str(text))


class GroqKeyPool:
    """Hands out keys, starting with the active one of each group.

    A key that has run out rests until Groq accepts it again. Groq counts
    usage per model, so a key can rest for one model and work for another.
    """

    DEFAULT_REST = 60
    BLOCKED_REST = 3600

    def __init__(self, env_path=None, store_path=None, clock=time.monotonic):
        self._env_path = Path(env_path or ENV_PATH)
        self._store_path = Path(store_path or KEYS_PATH)
        self._clock = clock
        self._lock = threading.RLock()
        self._resting = {}  # (fingerprint, model or None for all) -> until

    # -- files ---------------------------------------------------------

    def _read(self) -> dict:
        try:
            data = json.loads(self._store_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict) -> None:
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._store_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, self._store_path)

    def _env(self) -> dict:
        # The file wins: os.environ still holds keys deleted from it.
        values = dotenv_values(self._env_path) if self._env_path.exists() else {}
        if any(p.fullmatch(name) for name in values for p in _NAMES.values()):
            return values
        return dict(os.environ)

    # -- keys ----------------------------------------------------------

    def keys(self, group: str | None = None) -> list[GroqKey]:
        """All keys, or one group's, read fresh so edits to .env just work."""

        env, store, result = self._env(), self._read(), []
        for name in GROUPS if group is None else (group,):
            numbered = sorted(
                (int(match.group(1) or 1), variable)
                for variable in env
                if (match := _NAMES[name].fullmatch(variable))
            )
            stored = store.get(_STORED[name], [])
            found = [(_usable(env[variable]), True) for _, variable in numbered]
            found += [
                (_usable(value), False)
                for value in (stored if isinstance(stored, list) else [])
            ]
            seen = set()
            for value, in_env in found:
                if value and value not in seen:
                    seen.add(value)
                    result.append(GroqKey(value, name, len(seen), in_env))
        return result

    def active(self, group: str = NORMAL) -> GroqKey | None:
        keys = self.keys(group)
        if not keys:
            return None
        store = self._read()
        active = store.get("active")
        if isinstance(active, dict):
            for key in keys:
                if _fingerprint(key.value) == active.get(group):
                    return key
        elif group == NORMAL:
            # Older versions saved a position.
            index = store.get("active_index", 0)
            if isinstance(index, int) and 0 <= index < len(keys):
                return keys[index]
        return keys[0]

    def set_active(self, key: GroqKey) -> None:
        with self._lock:
            data = self._read()
            active = data.get("active")
            if not isinstance(active, dict):
                normal = self.active(NORMAL)
                active = {NORMAL: _fingerprint(normal.value)} if normal else {}
            data["active"] = {**active, key.group: _fingerprint(key.value)}
            data.pop("active_index", None)
            self._write(data)

    def add(self, value: str, group: str = NORMAL) -> GroqKey:
        value = _usable(value)
        if not value or re.search(r"\s", value):
            raise ValueError("That doesn't look like a Groq API key.")
        with self._lock:
            if value not in [key.value for key in self.keys(group)]:
                data = self._read()
                stored = data.get(_STORED[group])
                data[_STORED[group]] = (
                    stored if isinstance(stored, list) else []
                ) + [value]
                self._write(data)
            return next(key for key in self.keys(group) if key.value == value)

    def remove(self, key: GroqKey) -> None:
        if key.in_env:
            raise ValueError("That key is in the .env file. Delete its line there.")
        with self._lock:
            data = self._read()
            data[_STORED[key.group]] = [
                value
                for value in data.get(_STORED[key.group], [])
                if _usable(value) != key.value
            ]
            self._write(data)

    # -- resting -------------------------------------------------------

    def rest_seconds(self, key: GroqKey, model: str) -> float:
        """Seconds until the key can be used again; infinite if rejected."""

        name, now = _fingerprint(key.value), self._clock()
        with self._lock:
            until = max(
                self._resting.get((name, model), 0),
                self._resting.get((name, None), 0),
            )
        return max(0.0, until - now)

    def candidates(self, group: str, model: str) -> list[GroqKey]:
        """Keys to try, in order: the active one, then those after it."""

        keys, active = self.keys(group), self.active(group)
        if active is None:
            return []
        start = active.number - 1
        return [
            key
            for key in keys[start:] + keys[:start]
            if not self.rest_seconds(key, model)
        ]

    def report_failure(self, key: GroqKey, model: str, error: Exception) -> bool:
        """Note a failed request. True if another key may do better."""

        status = getattr(error, "status_code", None)
        body = getattr(error, "body", None)
        details = body.get("error", body) if isinstance(body, dict) else None
        code = details.get("code") if isinstance(details, dict) else None

        if status == 429:
            scope, seconds = model, self._retry_after(error)
        elif status == 401:
            scope, seconds = None, math.inf
        elif code == "organization_restricted":
            scope, seconds = None, self.BLOCKED_REST
        else:
            return status == 403

        with self._lock:
            self._resting[(_fingerprint(key.value), scope)] = self._clock() + seconds
        return True

    def _retry_after(self, error) -> float:
        response = getattr(error, "response", None)
        try:
            seconds = float(response.headers["retry-after"])
        except (AttributeError, KeyError, TypeError, ValueError):
            return self.DEFAULT_REST
        return seconds if 0 < seconds < math.inf else self.DEFAULT_REST


# Shared by chat and speech, so both know which keys have run out.
pool = GroqKeyPool()
