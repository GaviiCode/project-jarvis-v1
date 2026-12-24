from voice.interruption_parser import InterruptionParser


def test_short_stop_commands_are_interruptions():
    for text in (
        "April", "Jarvis", "stop", "April, stop", "hey Jarvis",
        "be quiet", "stop talking", "never mind", "that's enough",
    ):
        assert InterruptionParser.is_interruption(text)


def test_normal_requests_are_not_interruptions():
    for text in (
        "Hey Jarvis, search my email for April",
        "stop by the store and get milk",
        "tell me about silence in music",
        "what does April mean",
    ):
        assert not InterruptionParser.is_interruption(text)
