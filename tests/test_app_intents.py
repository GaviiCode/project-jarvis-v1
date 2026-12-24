from brain.intent_parser import IntentParser


def test_launch_app_is_not_a_web_intent():
    intent = IntentParser().parse("Jarvis, launch Visual Studio Code")
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "launch_application"
    assert intent.entities["arguments"]["name"] == "Visual Studio Code"


def test_explicit_app_suffix_is_not_confused_with_a_website():
    intent = IntentParser().parse("open the Spotify app")
    assert intent.intent == "local_action"
    assert intent.entities["arguments"]["name"] == "Spotify"


def test_file_explorer_is_always_a_local_app_request():
    intent = IntentParser().parse("open file explorer")
    assert intent.intent == "local_action"
    assert intent.entities["arguments"]["name"] == "file explorer"


def test_website_request_remains_a_web_intent():
    intent = IntentParser().parse("open the Spotify website")
    assert intent.intent == "mcp_tool"
    assert intent.entities["tool"] == "open_in_browser"
