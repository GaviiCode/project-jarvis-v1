"""Keep the JARVIS backend running until the user stops it.

Starts the backend again after a crash or a freeze, and keeps Windows from
going to sleep by itself in the meantime. Ctrl+C or closing the window stops it.

    python scripts/keep_running.py api.server:app --host 127.0.0.1 --port 8000
"""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / ".runtime" / "backend_restarts.log"

CHECK_SECONDS = 15
ANSWER_SECONDS = 10
# About two minutes or more without an answer, so a slow moment is no freeze.
FAILED_CHECKS = 8

FIRST_WAIT = 2
LONGEST_WAIT = 60
# After running this long, the next crash is treated as a first one.
STABLE_SECONDS = 600

# Exit code after Ctrl+C or a closed window.
CLOSED_BY_USER = 0xC000013A


def prepare_windows():
    if os.name != "nt":
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetStdHandle.restype = ctypes.c_void_p

    # ES_CONTINUOUS | ES_SYSTEM_REQUIRED: the screen may still turn off.
    kernel.SetThreadExecutionState(ctypes.c_uint(0x80000000 | 0x00000001))

    # A click in the window would select text, and that pauses the program
    # until a key is pressed. Turn off ENABLE_QUICK_EDIT_MODE.
    console = ctypes.c_void_p(kernel.GetStdHandle(ctypes.c_ulong(-10 & 0xFFFFFFFF)))
    mode = ctypes.c_ulong()
    if kernel.GetConsoleMode(console, ctypes.byref(mode)):
        kernel.SetConsoleMode(console, (mode.value & ~0x0040) | 0x0080)


def note(text):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}"
    print(f"\n[KEEP RUNNING] {line}\n", flush=True)
    try:
        LOG.parent.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
    except OSError:
        pass


def ask_health(url):
    """The backend's health answer, or None."""

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=ANSWER_SECONDS) as answer:
            return json.load(answer)
    except Exception:
        return None


def watch(process, url):
    """Wait until the backend ends. Returns (exit code or None if frozen, awake)."""

    seen, failed, awake = False, 0, True
    while True:
        try:
            return process.wait(CHECK_SECONDS), awake
        except subprocess.TimeoutExpired:
            pass
        health = ask_health(url)
        if health is not None:
            seen, failed = True, 0
            awake = bool(health.get("awake", True))
        elif seen:
            failed += 1
            if failed >= FAILED_CHECKS:
                process.kill()
                process.wait()
                return None, awake


def main():
    options = argparse.ArgumentParser()
    options.add_argument("app")
    options.add_argument("--host", default="127.0.0.1")
    options.add_argument("--port", default="8000")
    options = options.parse_args()

    prepare_windows()
    command = [
        sys.executable, "-m", "uvicorn", options.app,
        "--host", options.host, "--port", options.port,
    ]
    # Show where Python was if a sound or speech library crashes it.
    environment = {**os.environ, "PYTHONFAULTHANDLER": "1"}
    pause = FIRST_WAIT

    while True:
        started = time.monotonic()
        process = subprocess.Popen(command, cwd=ROOT, env=environment)
        try:
            code, awake = watch(process, f"http://{options.host}:{options.port}/health")
            if code in (0, CLOSED_BY_USER):
                return 0
            if time.monotonic() - started > STABLE_SECONDS:
                pause = FIRST_WAIT
            problem = "stopped answering" if code is None else f"crashed (code {code & 0xFFFFFFFF:#x})"
            note(f"The backend {problem}. Starting it again in {pause} seconds.")
            # April stays asleep if she was.
            environment["JARVIS_START_ASLEEP"] = "" if awake else "1"
            time.sleep(pause)
            pause = min(pause * 2, LONGEST_WAIT)
        except KeyboardInterrupt:
            # The backend got the same Ctrl+C. Let it close properly.
            try:
                process.wait(20)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                process.kill()
            return 0


if __name__ == "__main__":
    sys.exit(main())
