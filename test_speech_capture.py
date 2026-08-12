from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.speech_detector import SpeechDetector
from voice.speech_capture import SpeechCapture


print("================================")
print("     JARVIS SPEECH CAPTURE TEST")
print("================================")


print("\n[MIC] Initializing...")

microphone = MicrophoneManager()

active_mic = microphone.get_active_microphone()

if active_mic is None:
    raise RuntimeError("No microphone available.")

print(f"[MIC] Using: {active_mic['name']}")


audio = AudioNormalizer(microphone)

print("\n[AUDIO] Audio pipeline ready.")


detector = SpeechDetector(
    threshold=0.5,
    speech_start_chunks=2,
    silence_end_chunks=8,
)


capture = SpeechCapture(
    audio=audio,
    detector=detector,
)


print("\n================================")
print("           READY")
print("================================")

print()
print("Say a sentence.")
print('For example: "HEY JARVIS, HOW ARE YOU?"')
print()
print("JARVIS will capture your speech")
print("and stop when you stop talking.")
print()
print("Press Ctrl+C to stop.")
print()


try:

    result = capture.listen()

    print("\n================================")
    print("       CAPTURE COMPLETE")
    print("================================")

    print(f"Samples: {len(result)}")

    print(
        f"Sample rate: "
        f"{detector.SAMPLE_RATE} Hz"
    )

    print(
        f"Duration: "
        f"{len(result) / detector.SAMPLE_RATE:.2f} seconds"
    )

    print("Channels: 1")

    print("================================")


except KeyboardInterrupt:

    print("\n[CAPTURE] Test stopped.")

finally:

    capture.reset()