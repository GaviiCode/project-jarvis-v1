"""Turn calls from your phone on or off. Opened by phone_call.bat.

    python scripts/phone_call.py          choose a PIN and turn calls on
    python scripts/phone_call.py off      turn calls off
"""

import getpass
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DOWNLOAD = "https://tailscale.com/download"
PATH = "--set-path=/call"
# Only /call is passed on, never the rest of JARVIS.
TARGET = "http://127.0.0.1:8000/call"


def find_tailscale():
    installed = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
    return shutil.which("tailscale") or (str(installed) if installed.is_file() else None)


def address(tailscale):
    """The name of this PC for the user's own devices, or None when signed out."""

    done = subprocess.run([tailscale, "status", "--json"], capture_output=True, text=True, encoding="utf-8", timeout=20)
    try:
        status = json.loads(done.stdout)
        if status.get("BackendState") != "Running":
            return None
        return status["Self"]["DNSName"].rstrip(".") or None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def choose_pin():
    from api import phone_call

    if phone_call.PIN_PATH.exists():
        if input("A PIN is already set. Type N for a new one, or press Enter to keep it: ").strip().lower() != "n":
            return
    while True:
        pin = getpass.getpass("Choose a PIN of 6 to 12 digits (it stays hidden while you type): ").strip()
        try:
            if pin != getpass.getpass("Type it again: ").strip():
                raise ValueError("The two PINs were different.")
            phone_call.set_pin(pin)
            print("PIN saved.\n")
            return
        except ValueError as problem:
            print(f"{problem}\n")


def main(arguments):
    tailscale = find_tailscale()
    if tailscale is None:
        print("Calls need Tailscale, a free app that connects your phone and this PC privately.\n")
        print(f"1. Install it on this PC and on your phone: {DOWNLOAD}")
        print("2. Sign in with the same account on both.")
        print("3. Run phone_call.bat again.")
        return 1

    if arguments == ["off"]:
        return subprocess.run([tailscale, "serve", "--https=443", PATH, "off"]).returncode

    name = address(tailscale)
    if name is None:
        print("Tailscale isn't connected. Open it, sign in, then run phone_call.bat again.")
        return 1

    choose_pin()
    print("Turning calls on. If Tailscale shows a link, open it once to allow HTTPS.\n")
    if subprocess.run([tailscale, "serve", "--bg", PATH, TARGET]).returncode:
        print("\nTailscale could not turn calls on. Its message is above.")
        return 1
    print("\nCalls are on. With Tailscale connected on your phone, open this page:\n")
    print(f"    https://{name}/call\n")
    print("JARVIS must be running on this PC. To turn calls off: phone_call.bat off")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (KeyboardInterrupt, EOFError):
        sys.exit(1)
