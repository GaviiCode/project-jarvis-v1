from voice.tts_engine import TextToSpeech


print("================================")
print("       JARVIS TTS TEST")
print("================================")
print()

print("[TTS] Initializing...")

tts = TextToSpeech(
    provider="offline"
)

print()

print("================================")
print("           READY")
print("================================")
print()

tts.speak(
    "Good evening, sir. "
    "JARVIS is online and ready."
)

print()
print("[TTS] Test completed.")