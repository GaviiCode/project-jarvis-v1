from voice.stt import SpeechToText


print("================================")
print("     JARVIS FIXED STT TEST")
print("================================")

try:
    stt = SpeechToText()

    text = stt.listen(duration=5)

    print()
    print("================================")
    print("JARVIS HEARD:")
    print(text)
    print("================================")

except Exception as e:
    print()
    print("================================")
    print("STT ERROR:")
    print(type(e).__name__)
    print(str(e))
    print("================================")

    import traceback
    traceback.print_exc()