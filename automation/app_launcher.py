"""Portable Windows application discovery and launching."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path


WINDOWS_ALIASES = {
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "notepad": "notepad.exe",
    "paint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "command prompt": "cmd.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "terminal": "wt.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "settings": "ms-settings:",
    "windows settings": "ms-settings:",
}

NICKNAMES = {
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "store": "microsoft store",
}

# Start menu entries that belong to an app but are not the app.
_NOT_AN_APP = re.compile(
    r"\b(?:uninstall\w*|remove|setup|help|manuals?|guide|documentation|docs|readme|read me|"
    r"release notes|website|homepage|faqs?|license|about|support|forum|updates?)\b"
)
# Words that don't change which app is meant: "Google Chrome" is "chrome".
_VENDORS = re.compile(r"^(?:google|microsoft|adobe|mozilla|oracle|apache)\s+")
_EXTRAS = re.compile(
    r"\s+(?:\d+|x64|x86|64 bit|32 bit|studio|browser|launcher|client|desktop|classic|new|ce|preview|community)$"
)

_STORE_CACHE_SECONDS = 600
_store_lock = threading.Lock()
_store_apps: list[tuple[str, str]] = []
_store_read_at: float | None = None


def _normalise(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", " ", str(value).lower())
    return re.sub(r"\s+", " ", value).strip()


def _core(name: str) -> str:
    """'adobe photoshop 2025' -> 'photoshop'."""
    name = _VENDORS.sub("", name)
    while _EXTRAS.search(name):
        name = _EXTRAS.sub("", name)
    return name


def _rank(wanted: str, name: str, loose: bool) -> int | None:
    """How well an app name fits; lower is better and None is no match."""
    if name == wanted:
        return 0
    if _NOT_AN_APP.search(name) and not _NOT_AN_APP.search(wanted):
        return None
    if _core(name) == _core(wanted):
        return 1
    if loose and re.search(rf"\b{re.escape(wanted)}\b", name):
        return 2
    return None


def _start_menu_roots() -> tuple[Path, ...]:
    roots = []
    app_data = os.environ.get("APPDATA")
    program_data = os.environ.get("PROGRAMDATA")
    if app_data:
        roots.append(Path(app_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    if program_data:
        roots.append(Path(program_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return tuple(root for root in roots if root.is_dir())


def _start_menu_entries() -> list[tuple[str, str]]:
    entries = []
    for root in _start_menu_roots():
        try:
            for entry in root.rglob("*"):
                if entry.suffix.lower() in {".lnk", ".url", ".exe"}:
                    entries.append((entry.stem, str(entry)))
        except OSError:
            continue
    return entries


def _store_entries() -> list[tuple[str, str]]:
    """Microsoft Store apps, which have no Start menu shortcut file."""

    global _store_apps, _store_read_at
    with _store_lock:
        if _store_read_at is not None and time.monotonic() - _store_read_at < _STORE_CACHE_SECONDS:
            return _store_apps
        try:
            output = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                 "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)"],
                capture_output=True, timeout=20, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout.decode("utf-8", "replace")
            # Store apps are the ones named Package_publisher!Entry.
            _store_apps = [
                (item["Name"], "shell:AppsFolder\\" + item["AppID"])
                for item in json.loads(output)
                if re.fullmatch(r"[\w.-]+_[a-z0-9]{13}![\w.-]+", item["AppID"])
            ]
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as error:
            print(f"[APPS] Could not list Store apps: {error}")
        _store_read_at = time.monotonic()
        return _store_apps


def _find_app(request: str, loose: bool = True) -> tuple[str, str] | None:
    """Return (name, thing to start) for the best matching installed app."""

    wanted = NICKNAMES.get(_normalise(request), _normalise(request))
    if not wanted:
        return None

    best = None
    for source in (_start_menu_entries, _store_entries):
        for name, target in source():
            normalised = _normalise(name)
            rank = _rank(wanted, normalised, loose)
            if rank is not None:
                key = (rank, len(normalised), normalised)
                if best is None or key < best[0]:
                    best = (key, name, target)
        if best and best[0][0] == 0:
            break
    return (best[1], best[2]) if best else None


def not_found(name: str) -> str:
    return (
        f"I could not find an installed application named {name}. "
        "Try saying the exact app name or install it first."
    )


def try_launch(name: str, loose: bool = True) -> str | None:
    """Launch an installed app, or return None when there isn't one.

    ``loose`` also accepts an app whose longer name contains the request.
    """

    request = _normalise(name)
    if not request or os.name != "nt":
        return None

    alias = WINDOWS_ALIASES.get(request)
    if alias:
        try:
            if alias.endswith(":"):
                os.startfile(alias)
            else:
                subprocess.Popen([alias], shell=False)
            return f"Opening {name}."
        except OSError:
            pass

    app = _find_app(request, loose)
    if app:
        try:
            os.startfile(app[1])
            return f"Opening {app[0]}."
        except OSError as error:
            return f"I found {app[0]}, but could not open it: {error}"

    executable = _executable(request)
    if executable:
        try:
            subprocess.Popen([executable], shell=False)
            return f"Opening {name}."
        except OSError as error:
            return f"I found {name}, but could not open it: {error}"
    return None


def _executable(request: str) -> str | None:
    return shutil.which(request) or shutil.which(request.replace(" ", ""))


def launch_application(name: str) -> str:
    """Launch an installed Windows app without assuming a user or install path."""

    if not _normalise(name):
        return "Tell me which application to open."
    if os.name != "nt":
        return "Local application launching is currently supported on Windows."
    return try_launch(name) or not_found(name)


def application_available(name: str) -> bool:
    """Return whether a local app can be resolved without launching it."""

    request = _normalise(name)
    if not request or os.name != "nt":
        return False
    return bool(request in WINDOWS_ALIASES or _find_app(request) or _executable(request))
