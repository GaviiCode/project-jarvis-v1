"""Persistent local Groq API-key pool.

The key file is intentionally kept outside Git. Environment keys are loaded
first, followed by keys added through the local API/settings UI.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
KEYS_PATH = BASE_DIR / "data" / "groq_keys.json"


def _read_store() -> dict:
    if not KEYS_PATH.exists():
        return {"keys": [], "active_index": 0}
    try:
        data = json.loads(KEYS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"keys": [], "active_index": 0}
    except (OSError, json.JSONDecodeError):
        return {"keys": [], "active_index": 0}


def _write_store(data: dict) -> None:
    KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
    KEYS_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def get_groq_keys() -> list[str]:
    load_dotenv(override=True)
    result = []

    # Accept both common spellings:
    # GROQ_API_KEY_2 and GROQ_API_KEY2.
    environment_keys = []
    for name, value in os.environ.items():
        match = re.fullmatch(r"GROQ_API_KEY(?:_?([0-9]+))?", name)
        if not match or not value:
            continue
        order = int(match.group(1) or 1)
        environment_keys.append((order, str(value).strip()))

    for _, value in sorted(environment_keys, key=lambda item: item[0]):
        if value and value not in result:
            result.append(value)

    stored = _read_store().get("keys", [])
    if isinstance(stored, list):
        for value in stored:
            value = str(value or "").strip()
            if value and value not in result:
                result.append(value)
    return result


def get_active_index(count: int) -> int:
    if count <= 0:
        return 0
    try:
        index = int(_read_store().get("active_index", 0))
    except (TypeError, ValueError):
        index = 0
    return max(0, min(count - 1, index))


def set_active_index(index: int, count: int | None = None) -> int:
    keys = get_groq_keys()
    count = len(keys) if count is None else count
    if not 0 <= int(index) < count:
        raise ValueError("Groq key index is out of range.")
    data = _read_store()
    data["active_index"] = int(index)
    _write_store(data)
    return int(index)


def add_groq_key(key: str) -> int:
    value = str(key or "").strip()
    if not value:
        raise ValueError("Groq API key cannot be empty.")
    keys = get_groq_keys()
    if value not in keys:
        data = _read_store()
        stored = data.setdefault("keys", [])
        if value not in stored:
            stored.append(value)
            _write_store(data)
        keys.append(value)
    return keys.index(value)


def remove_groq_key(index: int) -> None:
    keys = get_groq_keys()
    index = int(index)
    if not 0 <= index < len(keys):
        raise ValueError("Groq key index is out of range.")

    # Environment keys are intentionally not deleted by the application.
    env_count = 0
    load_dotenv()
    for position in range(1, 101):
        name = "GROQ_API_KEY" if position == 1 else f"GROQ_API_KEY_{position}"
        if os.getenv(name):
            env_count += 1
        elif position > 1:
            break
    if index < env_count:
        raise ValueError("Remove this key from .env instead of the settings UI.")

    stored_index = index - env_count
    data = _read_store()
    stored = data.get("keys", [])
    if not isinstance(stored, list) or not 0 <= stored_index < len(stored):
        raise ValueError("Groq key is not stored locally.")
    stored.pop(stored_index)
    data["keys"] = stored
    data["active_index"] = min(
        int(data.get("active_index", 0)),
        max(0, len(get_groq_keys()) - 1),
    )
    _write_store(data)


def mask_groq_key(key: str) -> str:
    value = str(key or "")
    if len(value) <= 8:
        return "••••"
    return f"{value[:4]}…{value[-4:]}"
