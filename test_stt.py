from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText


print("================================")
print("       JARVIS STT TEST")
print("================================")
print()


# --------------------------------
# MICROPHONE
# --------------------------------

print("[MIC] Initializing...")

microphone = MicrophoneManager()

active = microphone.get_active_microphone()

if active is None:
    raise RuntimeError("No microphone found.")

print(f"[MIC] Using: {active['name']}")
print()


# --------------------------------
# AUDIO
# --------------------------------

audio = AudioNormalizer(microphone)

print("[AUDIO] Audio pipeline ready.")
print()


# --------------------------------
# VAD
# --------------------------------

vad = VoiceActivityDetector()

print()


# --------------------------------
# SPEECH CAPTURE
# --------------------------------

capture = SpeechCapture(
    audio,
    vad,
)

print()


# --------------------------------
# STT
# --------------------------------

stt = SpeechToText(
    model_size="base",
    device="cpu",
    compute_type="int8",
)

print()
print("================================")
print("           READY")
print("================================")
print()
print("Say something to JARVIS.")
print("Press Ctrl+C to stop.")
print()


try:

    while True:

        print()
        print("[CAPTURE] Waiting for speech...")

        speech = capture.listen()

        if speech is None:
            continue

        if len(speech) == 0:
            continue

        print(
            f"[CAPTURE] Captured "
            f"{len(speech)} samples "
            f"({len(speech) / 16000:.2f} seconds)"
        )

        print()

        text = stt.transcribe(speech)

        print()
        print("================================")
        print(f"[JARVIS HEARD] {text}")
        print("================================")


except KeyboardInterrupt:

    print()
    print("[STT] Test stopped.")