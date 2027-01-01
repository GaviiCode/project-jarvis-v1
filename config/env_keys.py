"""API keys from .env, read each time so that a new key works without a restart."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"


def clean(value) -> str:
    """The key, or "" for blanks and sample text like your_gemini_api_key."""

    value = str(value or "").strip()
    return "" if value.lower().startswith("your_") else value


def read_key(name: str) -> str:
    """The key, or "" when it was skipped. A line in .env wins, even a blank one."""

    saved = dotenv_values(ENV_PATH) if ENV_PATH.exists() else {}
    return clean(saved[name] if name in saved else os.environ.get(name))
