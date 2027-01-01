"""Packages and microphone, as JSON for JARVIS Setup. Run with JARVIS's own Python."""

import json
import re
import sys
from importlib import metadata
from pathlib import Path


def missing_packages(requirements: Path) -> list[str]:
    missing = []
    for line in requirements.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([A-Za-z0-9][\w.-]*)==(\S+)", line.strip())
        if not match:
            continue
        try:
            same = metadata.version(match[1]).split("+")[0] == match[2].split("+")[0]
        except metadata.PackageNotFoundError:
            same = False
        if not same:
            missing.append(match[1])
    return missing


def microphone() -> dict:
    try:
        import sounddevice

        return {"name": str(sounddevice.query_devices(kind="input")["name"]), "error": ""}
    except Exception as error:
        return {"name": "", "error": f"{type(error).__name__}: {error}"}


if __name__ == "__main__":
    result = {"missing": missing_packages(Path(sys.argv[1])), "microphone": microphone()}
    print(json.dumps(result))
