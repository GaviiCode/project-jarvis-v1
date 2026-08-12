from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.voice_engine import VoiceEngine


print("================================")
print("     JARVIS VOICE ENGINE TEST")
print("================================")
print()


# ============================================================
# MICROPHONE
# ============================================================

print("[MIC] Initializing...")

microphone = MicrophoneManager()

active = microphone.get_active_microphone()

if active is None:
    raise RuntimeError("No microphone found.")

print(f"[MIC] Using: {active['name']}")
print()


# ============================================================
# AUDIO
# ============================================================

audio = AudioNormalizer(microphone)

print("[AUDIO] Audio pipeline ready.")
print()


# ============================================================
# VAD
# ============================================================

vad = VoiceActivityDetector()

print()


# ============================================================
# SPEECH CAPTURE
# ============================================================

capture = SpeechCapture(
    audio,
    vad,
)

print()


# ============================================================
# STT
# ============================================================

stt = SpeechToText(
    model_size="base",
    device="cpu",
    compute_type="int8",
)

print()


# ============================================================
# VOICE ENGINE
# ============================================================

voice = VoiceEngine(
    microphone=microphone,
    audio=audio,
    vad=vad,
    capture=capture,
    stt=stt,
)

print()
print("================================")
print("           READY")
print("================================")
print()
print("Speak normally.")
print("Press Ctrl+C to stop.")
print()


# ============================================================
# CALLBACK
# ============================================================

def on_command(text):

    print()
    print("================================")
    print("[JARVIS COMMAND]")
    print(text)
    print("================================")
    print()


# ============================================================
# START
# ============================================================

try:

    voice.start(
        callback=on_command
    )

except KeyboardInterrupt:

    print()
    print("[TEST] Stopping...")

finally:

    voice.stop()
    voice.reset()

    print("[TEST] Complete.")