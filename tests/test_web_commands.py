import pytest

from automation import web_commands
from automation.browser_control import BrowserUnavailable


class FakeController:
    def __init__(self, url="", links=(), statuses=None, broken=False):
        self.url, self._links, self.statuses, self.broken = url, list(links), statuses or {}, broken
        self.opened = []
        self.problem = "The token is missing." if broken else ""

    def connect(self):
        return not self.broken

    def open(self, url, new_tab=True):
        if self.broken:
            raise BrowserUnavailable("no browser")
        self.opened.append((url, new_tab))
        self.url = url
        return self.statuses.get(url, 200)

    def links(self):
        return self._links

    def current_url(self):
        return self.url


@pytest.fixture
def use(monkeypatch):
    def install(**options):
        fake = FakeController(**options)
        monkeypatch.setattr(web_commands, "controller", fake)
        monkeypatch.setattr(web_commands.browser, "search_web", lambda *_a, **_k: [])
        return fake
    return install


def test_page_is_opened_from_the_sites_own_links(use):
    fake = use(links=[("Pricing", "https://openai.com/pricing/")])
    assert web_commands.open_target("openai", "pricing") == "Opened pricing on openai.com."
    assert fake.opened == [("https://openai.com", True), ("https://openai.com/pricing/", False)]


def test_follow_up_uses_the_open_site(use):
    fake = use(url="https://stripe.com/careers", links=[("Pricing", "https://stripe.com/pricing")])
    assert web_commands.open_target("", "pricing") == "Opened pricing on stripe.com."
    assert fake.opened == [("https://stripe.com/pricing", False)]


def test_follow_up_without_an_open_site_asks(use):
    use()
    assert "Which website" in web_commands.open_target("", "pricing")


def test_missing_page_is_reported(use):
    use()
    assert "couldn't find a unicorns page" in web_commands.open_target("openai", "unicorns")


def test_unknown_site_says_it_searched(use):
    fake = use()
    assert "couldn't find a website" in web_commands.open_target("zzqqy")
    assert "google.com/search" in fake.opened[0][0]


def test_without_control_the_site_opens_in_the_chosen_profile(use, monkeypatch):
    use(broken=True)
    started = []
    monkeypatch.setattr(web_commands, "_chrome_path", lambda: "chrome.exe")
    monkeypatch.setattr(web_commands, "browser_settings", lambda: ("", "Profile 1"))
    monkeypatch.setattr(web_commands.subprocess, "Popen", started.append)
    reply = web_commands.open_target("youtube")
    assert reply == "Opened youtube.com. I can't click or type there yet. The token is missing."
    # A page inside a site opens one tab, not the homepage as well.
    web_commands.open_target("openai", "pricing")
    assert started == [
        ["chrome.exe", "--profile-directory=Profile 1", "https://www.youtube.com"],
        ["chrome.exe", "--profile-directory=Profile 1", "https://openai.com"],
    ]


def test_without_chrome_the_default_browser_is_used(use, monkeypatch):
    use(broken=True)
    opened = []
    monkeypatch.setattr(web_commands, "_chrome_path", lambda: None)
    monkeypatch.setattr(web_commands.browser.webbrowser, "open_new_tab", opened.append)
    web_commands.open_target("youtube")
    assert opened == ["https://www.youtube.com"]


def test_app_first_then_site(use, monkeypatch):
    fake = use()
    monkeypatch.setattr(web_commands.app_launcher, "try_launch", lambda name, loose: "Opening Discord.")
    assert web_commands.open_app_or_site("discord") == "Opening Discord."
    assert fake.opened == []
    monkeypatch.setattr(web_commands.app_launcher, "try_launch", lambda name, loose: None)
    assert web_commands.open_app_or_site("netflix") == "Opened netflix.com."
    assert "could not find" in web_commands.open_app_or_site("netflix", "app")
    assert "could not find" in web_commands.open_app_or_site("my homework folder")
    assert "could not find" in web_commands.open_app_or_site("report.pdf")
    assert len(fake.opened) == 1


def test_only_web_open_and_control_are_handled_here():
    assert web_commands.is_web_action("web", "open_in_browser")
    assert web_commands.is_web_action("web", "browser_control")
    assert not web_commands.is_web_action("web", "web_search")
    assert not web_commands.is_web_action("gmail", "open")
