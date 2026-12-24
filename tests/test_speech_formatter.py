from voice.speech_formatter import SpeechFormatter


def test_line_breaks_become_natural_pauses():
    formatted = SpeechFormatter().format("First point\nSecond point")
    assert formatted == "First point. Second point"
