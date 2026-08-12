import numpy as np
import torch

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector


print("================================")
print("       JARVIS VAD TEST")
print("================================")
print()

microphone = MicrophoneManager()

mic = microphone.get_active_microphone()

if mic is None:
    raise RuntimeError("No microphone available.")

print(f"[MIC] Using: {mic['name']}")

audio = AudioNormalizer(microphone)

info = audio.get_device_info()

print(f"[MIC] Native rate: {info['sample_rate']} Hz")
print()

print("[VAD] Loading Silero VAD...")

vad = VoiceActivityDetector()

print("[VAD] Silero VAD ready.")
print()

print("[VAD] Listening...")
print("[VAD] Speak normally.")
print("[VAD] Press Ctrl+C to stop.")
print()

try:

    for chunk in audio.stream():

        # Make sure we have float32 audio
        chunk = np.asarray(
            chunk,
            dtype=np.float32,
        )

        # Silero expects 512 samples at 16 kHz
        if len(chunk) < 512:
            continue

        # Process exactly 512 samples
        chunk = chunk[:512]

        probability = vad.speech_probability(chunk)

        if probability >= 0.5:
            state = "SPEECH"
        else:
            state = "SILENCE"

        print(
            f"[VAD] {state} "
            f"probability={probability:.3f}"
        )

except KeyboardInterrupt:

    print()
    print("[VAD] Test stopped.")

except Exception as e:

    print()
    print(f"[VAD] ERROR: {e}")

finally:

    print("[VAD] Done.")