"""Small, optional bridge from JARVIS to the Hermes Agent CLI.

Hermes owns the OAuth flows and app-specific tools.  JARVIS only forwards an
explicitly addressed request and prints the final response, so Hermes remains
optional and existing JARVIS commands keep their current behavior.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


class HermesBridge:
    """Invoke Hermes for one-shot, tool-using requests."""

    def __init__(self, project_root: str | Path | None = None):
        self.project_root = Path(project_root or Path(__file__).resolve().parent.parent)

    def executable(self) -> str | None:
        configured = os.getenv("HERMES_EXECUTABLE")
        candidates = [configured] if configured else []
        candidates.extend(
            [
                str(self.project_root / ".hermes" / "bin" / "hermes.exe"),
                str(self.project_root / ".hermes" / "bin" / "hermes.cmd"),
                str(self.project_root / ".hermes" / "bin" / "hermes"),
                "hermes",
            ]
        )

        for candidate in candidates:
            if not candidate:
                continue
            path = shutil.which(candidate) if candidate == "hermes" else candidate
            if path and (candidate == "hermes" or Path(path).exists()):
                return path
        return None

    def available(self) -> bool:
        return self.executable() is not None

    def ask(self, request: str, timeout: int = 180) -> str:
        executable = self.executable()
        if not executable:
            raise RuntimeError(
                "Hermes is not installed. Run setup.ps1, then restart JARVIS."
            )

        prompt = (
            "You are the Hermes automation agent connected to this JARVIS request. "
            "Use the appropriate connected tools or skills for Spotify, Gmail, "
            "Google Calendar, Drive, or other apps. Ask for OAuth or confirmation "
            "when required. Do not claim an action succeeded unless the tool reports "
            f"success. User request: {request}"
        )
        env = os.environ.copy()
        env.setdefault("HERMES_HOME", str(self.project_root / ".hermes"))

        result = subprocess.run(
            [executable, "-z", prompt],
            cwd=str(self.project_root),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        output = (result.stdout or result.stderr).strip()
        if result.returncode != 0:
            raise RuntimeError(output or f"Hermes exited with code {result.returncode}.")
        return output or "Hermes completed the request without a response."


def extract_hermes_request(message: str) -> str | None:
    """Return the request when the user explicitly addresses Hermes."""
    value = message.strip()
    lowered = value.lower()
    for prefix in ("hermes,", "hermes:", "ask hermes", "use hermes"):
        if lowered.startswith(prefix):
            request = value[len(prefix):].lstrip(" ,:")
            return request or None
    return None
