from brain.intent_parser import IntentParser


def test_internet_search_intents_use_local_web_tool():
    parser = IntentParser()

    for message in (
        "find the latest AI news on the internet",
        "search the web for Python releases",
    ):
        intent = parser.parse(message)
        assert intent.intent == "mcp_tool"
        assert intent.entities["server"] == "web"
        assert intent.entities["tool"] == "web_search"


def test_open_webpage_uses_default_browser_tool():
    parser = IntentParser()
    for message in (
        "open https://example.com",
        "Jarvis, could you take me to the ACCA Global homepage",
        "please bring up the ACCA Global website",
        "I would like to visit the ACCA Global site",
        "show me accaglobal.com",
    ):
        intent = parser.parse(message)
        assert intent.intent == "mcp_tool"
        assert intent.entities["server"] == "web"
        assert intent.entities["tool"] == "open_in_browser"
