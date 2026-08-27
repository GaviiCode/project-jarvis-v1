import time

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText


print()
print("=" * 70)
print(" JARVIS BACKEND VOICE TEST")
print("=" * 70)
print()


# ============================================================
# 1. MICROPHONE
# ============================================================

print("[1/4] Initializing microphone...")

microphone = MicrophoneManager()

active = microphone.get_active_microphone()

if active is None:
    raise RuntimeError("No microphone detected.")

print()
print("[MIC] Active microphone:")
print(active)
print()


# ============================================================
# 2. AUDIO + VAD
# ============================================================

print("[2/4] Initializing audio pipeline...")

audio = AudioNormalizer(microphone)

print("[VAD] Loading Silero...")

vad = VoiceActivityDetector()

print("[CAPTURE] Initializing speech capture...")

capture = SpeechCapture(
    audio,
    vad,
)

print()
print("=" * 70)
print(" SPEECH TEST")
print("=" * 70)
print()
print("Say something normally.")
print()
print("For example:")
print("  hello")
print("  Jarvis")
print("  hello Jarvis")
print("  what time is it")
print()
print("The backend will print what Whisper actually hears.")
print()
print("Waiting...")
print()


# ============================================================
# 3. STT
# ============================================================

print("[3/4] Loading Whisper...")

stt = SpeechToText(
    model_size="base",
    device="cpu",
    compute_type="int8",
)

print()
print("[STT] Whisper ready.")
print()


# ============================================================
# 4. LISTEN LOOP
# ============================================================

print("=" * 70)
print(" BACKEND LISTENING")
print("=" * 70)
print()

try:

    while True:

        print()
        print("[LISTEN] Waiting for speech...")

        started = time.monotonic()

        speech = capture.listen()

        elapsed = (
            time.monotonic()
            - started
        )

        if speech is None:

            print(
                f"[LISTEN] No speech captured "
                f"({elapsed:.2f}s)"
            )

            continue

        if len(speech) == 0:

            print(
                "[LISTEN] Empty audio."
            )

            continue

        print()
        print(
            f"[CAPTURE] Got {len(speech)} samples"
        )

        print(
            f"[CAPTURE] Duration: "
            f"{len(speech) / 16000:.2f}s"
        )

        print(
            f"[CAPTURE] Capture time: "
            f"{elapsed:.2f}s"
        )

        print()

        print("[STT] Transcribing...")

        text = stt.transcribe(
            speech
        )

        print()
        print("=" * 70)
        print("[WHISPER HEARD]")
        print(repr(text))
        print("=" * 70)

        if not text:

            print(
                "[WARNING] Whisper returned nothing."
            )

        else:

            print(
                f"[TEXT] {text.strip()}"
            )

        print()


except KeyboardInterrupt:

    print()
    print("=" * 70)
    print(" TEST STOPPED")
    print("=" * 70)