"""Portable Windows application discovery and launching."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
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
}


def _normalise(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", " ", str(value).lower())
    return re.sub(r"\s+", " ", value).strip()


def _start_menu_roots() -> tuple[Path, ...]:
    roots = []
    app_data = os.environ.get("APPDATA")
    program_data = os.environ.get("PROGRAMDATA")
    if app_data:
        roots.append(Path(app_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    if program_data:
        roots.append(Path(program_data) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return tuple(root for root in roots if root.is_dir())


def _candidate_names(path: Path) -> set[str]:
    stem = _normalise(path.stem)
    return {stem, _normalise(path.name)} - {""}


def _find_start_menu_app(request: str) -> Path | None:
    wanted = _normalise(request)
    if not wanted:
        return None

    candidates: list[tuple[int, Path]] = []
    for root in _start_menu_roots():
        try:
            entries = root.rglob("*")
        except OSError:
            continue
        for entry in entries:
            if entry.suffix.lower() not in {".lnk", ".url", ".exe"}:
                continue
            names = _candidate_names(entry)
            if wanted in names:
                candidates.append((0, entry))
            elif any(wanted in name or name in wanted for name in names):
                candidates.append((1, entry))
    candidates.sort(key=lambda item: (item[0], str(item[1]).lower()))
    return candidates[0][1] if candidates else None


def launch_application(name: str) -> str:
    """Launch an installed Windows app without assuming a user or install path."""

    request = _normalise(name)
    if not request:
        return "Tell me which application to open."

    if os.name != "nt":
        return "Local application launching is currently supported on Windows."

    alias = WINDOWS_ALIASES.get(request)
    if alias:
        try:
            subprocess.Popen([alias], shell=False)
            return f"Opening {name}."
        except OSError:
            pass

    start_menu_app = _find_start_menu_app(request)
    if start_menu_app:
        try:
            os.startfile(str(start_menu_app))
            return f"Opening {start_menu_app.stem}."
        except OSError as error:
            return f"I found {start_menu_app.stem}, but could not open it: {error}"

    executable = shutil.which(request) or shutil.which(request.replace(" ", ""))
    if executable:
        try:
            subprocess.Popen([executable], shell=False)
            return f"Opening {name}."
        except OSError as error:
            return f"I found {name}, but could not open it: {error}"

    return (
        f"I could not find an installed application named {name}. "
        "Try saying the exact app name or install it first."
    )


def application_available(name: str) -> bool:
    """Return whether a local app can be resolved without launching it."""

    request = _normalise(name)
    if not request or os.name != "nt":
        return False
    if request in WINDOWS_ALIASES:
        return True
    if _find_start_menu_app(request):
        return True
    return bool(shutil.which(request) or shutil.which(request.replace(" ", "")))
