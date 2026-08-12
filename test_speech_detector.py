import time

from voice.audio import AudioNormalizer
from voice.microphone import MicrophoneManager
from voice.speech_detector import SpeechDetector


print("================================")
print("   JARVIS SPEECH DETECTOR TEST")
print("================================")


# --------------------------------
# MICROPHONE
# --------------------------------

print("\n[MIC] Initializing microphone...")

microphone = MicrophoneManager()

active_mic = microphone.get_active_microphone()

if active_mic is None:
    raise RuntimeError("No microphone available.")

print(f"[MIC] Using: {active_mic['name']}")


# --------------------------------
# AUDIO
# --------------------------------

audio = AudioNormalizer(microphone)

print("\n[AUDIO] Audio pipeline ready.")


# --------------------------------
# VAD
# --------------------------------

detector = SpeechDetector(
    threshold=0.5,
    speech_start_chunks=2,
    silence_end_chunks=8,
)


# --------------------------------
# LISTEN
# --------------------------------

print("\n================================")
print("           LISTENING")
print("================================")
print()
print("Speak normally.")
print("The detector will report:")
print("  SPEECH START")
print("  SPEECH")
print("  SPEECH END")
print()
print("Press Ctrl+C to stop.")
print()


try:

    for chunk in audio.stream():

        # Silero requires exactly 512 samples.
        if len(chunk) != detector.CHUNK_SIZE:

            print(
                f"[AUDIO] Ignoring chunk: "
                f"{len(chunk)} samples"
            )

            continue

        result = detector.process(chunk)

        probability = result["probability"]

        if result["speech_started"]:

            print(
                f"\n[VAD] >>> SPEECH START "
                f"probability={probability:.3f}"
            )

        elif result["speech_ended"]:

            print(
                f"\n[VAD] <<< SPEECH END "
                f"probability={probability:.3f}"
            )

        elif result["is_speech"]:

            print(
                f"[VAD] SPEECH "
                f"probability={probability:.3f}"
            )

        else:

            print(
                f"[VAD] SILENCE "
                f"probability={probability:.3f}"
            )

except KeyboardInterrupt:

    print("\n")
    print("[VAD] Test stopped.")

finally:

    detector.reset()

    print("\n================================")
    print("      SPEECH DETECTOR TEST")
    print("             COMPLETE")
    print("================================")