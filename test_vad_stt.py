from voice.stt import SpeechToText


print("================================")
print("     JARVIS VAD + STT TEST")
print("================================")

stt = SpeechToText()

text = stt.listen(
    max_duration=15,
    silence_duration=1.2,
    threshold=0.015,
)

print("\n================================")
print("JARVIS HEARD:")
print(text)
print("================================")