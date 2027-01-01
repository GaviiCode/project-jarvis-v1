import pytest

from brain import intent_parser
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


def _arguments(message):
    intent = IntentParser().parse(message)
    assert intent.intent == "mcp_tool", message
    assert intent.entities["tool"] == "open_in_browser", message
    return intent.entities["arguments"]


@pytest.mark.parametrize("message, expected", [
    ("open youtube", {"url": "youtube"}),
    ("open my gmail inbox", {"url": "gmail inbox"}),
    ("open netflix in the browser", {"url": "netflix"}),
    ("go to github", {"url": "github"}),
    ("open bbc.co.uk", {"url": "bbc.co.uk"}),
    ("open notion.so", {"url": "notion.so"}),
    ("open github dot com", {"url": "github.com"}),
    ("open the bank of america website", {"url": "bank of america"}),
    ("open the careers page of stripe", {"url": "stripe", "page": "careers"}),
    ("open stripe careers page", {"url": "stripe", "page": "careers"}),
    ("open github issues page", {"url": "github", "page": "issues"}),
    ("open wikipedia page for Alan Turing", {"url": "wikipedia", "page": "Alan Turing"}),
    ("open the page about black holes on wikipedia", {"url": "wikipedia", "page": "black holes"}),
    ("open r/python on reddit", {"url": "reddit", "page": "r/python"}),
    ("now open the pricing page", {"url": "", "page": "pricing"}),
    ("open amazon and search for headphones", {"url": "amazon", "query": "headphones"}),
    ("search youtube for lofi", {"url": "youtube", "query": "lofi"}),
])
def test_site_page_and_search_are_separated(message, expected):
    assert _arguments(message) == expected


@pytest.mark.parametrize("message", [
    "go to sleep", "show me my emails", "i want to go to the store", "i want to see a movie",
])
def test_ordinary_sentences_are_not_websites(message):
    assert IntentParser().parse(message).intent == "chat"


def _browser(monkeypatch, is_open=False, recent=False, pending=False):
    monkeypatch.setattr(intent_parser.browser_controller, "is_open", lambda: is_open)
    monkeypatch.setattr(intent_parser.browser_controller, "used_recently", lambda: recent)
    monkeypatch.setattr(intent_parser.browser_controller, "has_pending", lambda: pending)


def test_go_back_only_means_the_browser_after_recent_use(monkeypatch):
    parser = IntentParser()
    _browser(monkeypatch, is_open=True, recent=False)
    assert parser.parse("go back").entities["tool"] == "skipToPrevious"
    _browser(monkeypatch, is_open=True, recent=True)
    assert parser.parse("go back").entities["arguments"] == {"action": "navigate", "move": "back"}
    assert parser.parse("previous song").entities["tool"] == "skipToPrevious"


def test_yes_only_counts_while_a_question_is_waiting(monkeypatch):
    parser = IntentParser()
    _browser(monkeypatch, is_open=True, recent=True)
    assert parser.parse("yes").intent == "chat"
    _browser(monkeypatch, is_open=True, recent=True, pending=True)
    assert parser.parse("yes").entities["arguments"]["action"] == "confirm"
    assert parser.parse("no").entities["arguments"]["action"] == "decline"


def test_typing_only_counts_while_the_browser_is_open(monkeypatch):
    parser = IntentParser()
    _browser(monkeypatch)
    assert parser.parse("type 2 diabetes explained").intent == "chat"
    _browser(monkeypatch, is_open=True)
    assert parser.parse("type hello in the email box and press enter").entities["arguments"] == {
        "action": "type", "text": "hello", "target": "email box", "submit": True,
    }


def test_click_phrases():
    parser = IntentParser()
    assert parser.parse("Click on the Sign in button.").entities["arguments"]["target"] == "Sign in"
    second = parser.parse("click number two").entities["arguments"]
    assert (second["target"], second["position"]) == ("", 2)


@pytest.mark.parametrize("message, url, summarize", [
    ("summarize https://example.com/post", "https://example.com/post", True),
    ("Jarvis, could you please summarise en.wikipedia.org/wiki/Tea?", "https://en.wikipedia.org/wiki/Tea", True),
    ("summarize this article: https://example.com/a?b=1.", "https://example.com/a?b=1", True),
    ("sum up example dot com", "https://example.com", True),
    ("give me a quick summary of bbc.co.uk", "https://bbc.co.uk", True),
    ("what does example.com say", "https://example.com", True),
    ("what is example.com about?", "https://example.com", True),
    ("read example.com", "https://example.com", False),
    ("extract https://example.com/data", "https://example.com/data", False),
])
def test_pages_can_be_read_or_summarized(message, url, summarize):
    intent = IntentParser().parse(message)
    assert intent.intent == "mcp_tool", message
    assert intent.entities["tool"] == "read_page"
    assert intent.entities["arguments"] == {"url": url, "summarize": summarize}


@pytest.mark.parametrize("message", [
    "summarize the french revolution", "what is photosynthesis about", "summarize report.pdf",
    "read notes.md", "what does this mean",
])
def test_requests_without_a_web_address_are_not_pages(message):
    assert IntentParser().parse(message).entities.get("tool") != "read_page"
