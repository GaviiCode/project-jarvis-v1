"""The window with Google's weather forecast that April opens and closes."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from urllib.parse import urlencode

OPEN_SECONDS = 10
_BROWSERS = ("chrome.exe", "msedge.exe")

_lock = threading.RLock()
# The window April opened: its handle and the process it belongs to.
_window: tuple[int, int] | None = None


def forecast_url(place: str) -> str:
    return "https://www.google.com/search?" + urlencode({"hl": "en", "q": f"weather in {place}"})


def _command(url: str) -> list[str] | None:
    from automation.browser_control import browser_settings
    from automation.web_commands import _chrome_path

    chrome = _chrome_path()
    if chrome:
        return [chrome, f"--profile-directory={browser_settings()[1]}", f"--app={url}", "--window-size=900,700"]
    folders = (os.environ.get(name, "") for name in ("PROGRAMFILES(X86)", "PROGRAMFILES"))
    edges = (os.path.join(folder, r"Microsoft\Edge\Application\msedge.exe") for folder in folders)
    edge = next(filter(os.path.isfile, edges), None) or shutil.which("msedge.exe")
    return [edge, f"--app={url}", "--window-size=900,700"] if edge else None


def show(place: str) -> None:
    """Show Google's forecast in a window of its own, in place of the last one."""

    threading.Thread(target=_show, args=(place,), name="weather-window", daemon=True).start()


def _show(place: str) -> None:
    global _window
    try:
        from vision import screen

        with _lock:
            close()
            command = _command(forecast_url(place))
            if command is None:
                print("[WEATHER] No Chrome or Edge to show the forecast in.")
                return
            before = {window.handle for window in screen.open_windows()}
            subprocess.Popen(command)
            end = time.monotonic() + OPEN_SECONDS
            while time.monotonic() < end:
                time.sleep(0.2)
                for window in screen.open_windows():
                    title = window.title.lower()
                    if window.handle not in before and window.process in _BROWSERS and (
                        title.startswith("weather in ") or "google.com" in title
                    ):
                        _window = (window.handle, window.pid)
                        return
            print("[WEATHER] The forecast window didn't appear.")
    except Exception as error:
        print(f"[WEATHER] Could not show the forecast window: {type(error).__name__}: {error}")


def is_open() -> bool:
    """Whether the window April opened is still there."""

    with _lock:
        if _window is None:
            return False
        from vision import screen

        # Windows can give an old handle to a new window.
        window = screen.read_window(_window[0])
        return window.pid == _window[1] and window.process in _BROWSERS


def in_front() -> bool:
    if _window is None:
        return False
    from vision import screen

    return screen._user32().GetForegroundWindow() == _window[0] and is_open()


def close() -> bool:
    """Close the window April opened, and no other. Returns whether it was open."""

    global _window
    with _lock:
        if not is_open():
            _window = None
            return False
        from control.actions import _change_window
        from vision import screen

        _change_window(screen.read_window(_window[0]), "close")
        for _ in range(20):
            if not is_open():
                break
            time.sleep(0.1)
        else:
            raise OSError("the window stayed open")
        _window = None
        return True
