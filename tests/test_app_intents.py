from automation import app_launcher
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


def test_plain_open_can_be_an_app_or_a_site():
    arguments = IntentParser().parse("Open Netflix.").entities["arguments"]
    assert arguments == {"name": "Netflix", "kind": "any"}
    assert IntentParser().parse("open the Spotify app").entities["arguments"]["kind"] == "app"
    assert IntentParser().parse("open google chrome").entities["arguments"]["name"] == "google chrome"


def _installed(monkeypatch, shortcuts=(), store=()):
    monkeypatch.setattr(app_launcher, "_start_menu_entries", lambda: [(name, name) for name in shortcuts])
    monkeypatch.setattr(app_launcher, "_store_entries", lambda: [(name, name) for name in store])


def test_app_matching(monkeypatch):
    _installed(
        monkeypatch,
        ["Google Chrome", "Uninstall Discord", "Discord", "OBS Studio", "Git Release Notes",
         "Adobe Photoshop 2025", "Visual Studio Code"],
        ["Netflix"],
    )

    def found(name, loose=False):
        app = app_launcher._find_app(name, loose)
        return app and app[0]

    assert found("chrome") == "Google Chrome"
    assert found("discord") == "Discord"
    assert found("obs") == "OBS Studio"
    assert found("photoshop") == "Adobe Photoshop 2025"
    assert found("vs code") == "Visual Studio Code"
    assert found("netflix") == "Netflix"
    assert found("git") is None
    assert found("x") is None
    assert found("studio code") is None
    assert found("studio code", loose=True) == "Visual Studio Code"
