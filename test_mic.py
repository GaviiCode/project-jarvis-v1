import sounddevice as sd
import numpy as np
import wave

DEVICE = 1
SAMPLE_RATE = 16000
CHANNELS = 1
DURATION = 5
OUTPUT = "test_mic.wav"

print("Microphone test")
print("Speak for 5 seconds...")

audio = sd.rec(
    int(DURATION * SAMPLE_RATE),
    samplerate=SAMPLE_RATE,
    channels=CHANNELS,
    dtype="int16",
    device=DEVICE,
)

sd.wait()

with wave.open(OUTPUT, "wb") as wf:
    wf.setnchannels(CHANNELS)
    wf.setsampwidth(2)
    wf.setframerate(SAMPLE_RATE)
    wf.writeframes(audio.tobytes())

print(f"Recording complete: {OUTPUT}")