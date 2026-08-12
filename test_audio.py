from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer


print("================================")
print("       JARVIS AUDIO TEST")
print("================================")

microphone = MicrophoneManager()
audio = AudioNormalizer(microphone)

print()
print("[AUDIO] Testing microphone...")
print()

samples = audio.record(duration=3)

print()
print("================================")
print("      AUDIO TEST COMPLETE")
print("================================")
print(f"Samples: {len(samples)}")
print(f"Sample rate: {audio.TARGET_SAMPLE_RATE} Hz")
print(
    f"Duration: "
    f"{len(samples) / audio.TARGET_SAMPLE_RATE:.2f} seconds"
)
print("Channels: 1")
print("================================")