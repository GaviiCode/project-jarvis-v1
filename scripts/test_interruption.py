"""Set and try out how loudly you must talk to stop April.

Close April first. Run from the project folder:
    .venv\\Scripts\\python.exe scripts\\test_interruption.py          only try it
    .venv\\Scripts\\python.exe scripts\\test_interruption.py --save   measure your voice first

Listens to the microphone, but keeps no recording.
"""

import sys
import time
import winsound
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.settings import (  # noqa: E402
    get_interruption_settings,
    set_interruption_threshold,
)
from voice.interruption import (  # noqa: E402
    BLOCK,
    RATE,
    InterruptionDetector,
    InterruptionListener,
    Settings,
    read_wav,
    rms,
)
from voice.microphone import MicrophoneManager  # noqa: E402
from voice.stt import SpeechToText  # noqa: E402
from voice.tts_engine import TextToSpeech  # noqa: E402
from voice.vad import VoiceActivityDetector  # noqa: E402

SPEECH = (
    "I am going to keep talking for a while, so you can try to stop me. "
    "First stay silent, and check that I do not interrupt myself. "
    "Then clap, type on the keyboard, or whisper something. I should carry on. "
    "When you are ready, say anything you like in your normal voice, and I will stop."
)


def measure(vad, device):
    """Return the usual loudness of the user's speech, or None."""

    import sounddevice as sd

    print("\nSay a few sentences in your normal voice, from where you usually sit...")
    levels = []
    with sd.InputStream(
        samplerate=RATE, channels=1, dtype="float32", blocksize=BLOCK, device=device
    ) as stream:
        for _ in range(8 * RATE // BLOCK):
            block = stream.read(BLOCK)[0][:, 0]
            if vad.speech_probability(block) > 0.6:
                levels.append(rms(block))
    return float(np.median(levels)) if len(levels) > 30 else None


def main():
    device = MicrophoneManager().get_active_microphone()["index"]
    vad = VoiceActivityDetector(
        VoiceActivityDetector.INTERRUPTION_NOISE_FLOOR_RMS
    )
    stt = SpeechToText(local_files_only=True)
    tts = TextToSpeech()

    if "--save" in sys.argv:
        voice = measure(vad, device)
        if voice is None:
            print("I heard too little speech, so nothing was changed.")
            return
        set_interruption_threshold(voice / 2)
        print(f"Your voice: {voice:.4f}. Saved a threshold of {voice / 2:.4f}.")

    settings = Settings(**get_interruption_settings())
    print(f"\nThreshold: {settings.threshold}. April starts talking now.\n")
    detector = InterruptionDetector(
        vad.speech_probability,
        lambda audio: stt.recognize_quickly(audio, expected="April, stop. Wait."),
        settings=settings,
    )
    listener = InterruptionListener(detector, device)
    filename = tts.synthesize(SPEECH)
    audio = read_wav(filename)
    listener.april_plays(audio, SPEECH)
    winsound.PlaySound(filename, winsound.SND_FILENAME | winsound.SND_ASYNC)
    end = time.monotonic() + len(audio) / RATE + 0.5

    try:
        heard = listener.run(lambda: time.monotonic() < end)
    finally:
        winsound.PlaySound(None, winsound.SND_PURGE)
        tts.cleanup(filename)

    print(f"\nStopped by: {heard}" if heard else "\nApril finished without being stopped.")


if __name__ == "__main__":
    main()
