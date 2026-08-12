import requests

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText


API_URL = "http://127.0.0.1:8000/chat"


print("================================")
print("     JARVIS VOICE TEST")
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
print("================================")
print("           READY")
print("================================")
print()
print("Say something to JARVIS.")
print("Example:")
print('"Hey JARVIS, what is the current model?"')
print()
print("Press Ctrl+C to stop.")
print()


# ============================================================
# MAIN LOOP
# ============================================================

try:

    while True:

        print()
        print("[VOICE] Waiting for speech...")

        speech = capture.listen()

        if speech is None:
            continue

        if len(speech) == 0:
            continue

        print()
        print("[STT] Transcribing...")

        text = stt.transcribe(speech)

        if not text:
            print("[STT] Nothing recognized.")
            continue

        text = text.strip()

        print()
        print("================================")
        print(f"[USER] {text}")
        print("================================")
        print()

        # ====================================================
        # SEND TRANSCRIPTION TO JARVIS API
        # ====================================================

        print("[JARVIS] Sending request...")

        try:

            response = requests.post(
                API_URL,
                json={
                    "message": text
                },
                stream=True,
                timeout=120,
            )

            response.raise_for_status()

            print()
            print("[JARVIS] ", end="", flush=True)

            for chunk in response.iter_content(
                chunk_size=None,
                decode_unicode=True,
            ):

                if chunk:
                    print(
                        chunk,
                        end="",
                        flush=True,
                    )

            print()
            print()

        except requests.RequestException as e:

            print()
            print("[JARVIS API ERROR]")
            print(e)

            print()
            print(
                "Make sure the backend is running:"
            )
            print()
            print(
                "uvicorn api.server:app "
                "--host 127.0.0.1 "
                "--port 8000"
            )

            print()


except KeyboardInterrupt:

    print()
    print("[VOICE] Test stopped.")