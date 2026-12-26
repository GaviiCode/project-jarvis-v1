"""Show live which claps April recognizes. Records and saves nothing.

Run from the project folder:  .venv\\Scripts\\python.exe scripts\\test_claps.py
"""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from voice.audio import AudioNormalizer  # noqa: E402
from voice.clap_detector import ClapDetector  # noqa: E402
from voice.microphone import MicrophoneManager  # noqa: E402

SECONDS = 30


def main():
    claps = ClapDetector()
    counts = {"single": 0, "double": 0}
    loudest = 0.0
    end = None

    for chunk in AudioNormalizer(MicrophoneManager()).stream():
        if end is None:
            end = time.monotonic() + SECONDS
            print(f"\nClap once, or twice quickly. Listening for {SECONDS} seconds...\n")

        loudest = max(loudest, float(np.abs(chunk).max()))
        found = claps.process(chunk)

        if found:
            counts[found] += 1
            print(f"  {found.upper()} CLAP - April would wake up")
            claps.rejected = None
        elif claps.rejected:
            print(f"  Heard a sharp sound but ignored it: {claps.rejected}")
            claps.rejected = None

        if time.monotonic() > end:
            break

    print(f"\nSingle: {counts['single']}   Double: {counts['double']}   Loudest sound: {loudest:.0%}")
    if loudest < ClapDetector.SINGLE_PEAK:
        print("Everything was very quiet. Raise the microphone volume, or turn off its noise suppression.")


if __name__ == "__main__":
    main()
