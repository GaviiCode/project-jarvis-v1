import pytest

from automation import browser
from automation.browser import open_default_browser, resolve_browser_url


def test_browser_rejects_non_web_urls():
    assert "Only HTTP and HTTPS" in open_default_browser("file:///tmp/test.html")


def test_browser_resolver_accepts_domains():
    assert resolve_browser_url("accaglobal.com") == "https://accaglobal.com"


def test_browser_resolver_maps_common_service_names():
    assert resolve_browser_url("spotify") == "https://open.spotify.com"
    assert resolve_browser_url("the YouTube website") == "https://www.youtube.com"


def test_a_bare_name_with_https_is_still_a_name():
    assert resolve_browser_url("https://youtube") == "https://www.youtube.com"
    assert resolve_browser_url("https://github/") == "https://github.com"


def test_spoken_and_local_addresses():
    assert resolve_browser_url("github dot com slash torvalds") == "https://github.com/torvalds"
    assert resolve_browser_url("bbc.co.uk") == "https://bbc.co.uk"
    assert resolve_browser_url("localhost:3000") == "http://localhost:3000"


def test_file_names_are_not_addresses():
    assert not browser.is_address("report.pdf")
    assert not browser.is_address("node.js")
    assert browser.is_address("notion.so")


def test_dangerous_schemes_are_rejected():
    for value in ("javascript:alert(1)", "file:///c:/x", "ms-settings:privacy"):
        with pytest.raises(ValueError):
            browser.resolve_site(value)


def _results(monkeypatch, *urls):
    class FakeSearch:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def text(self, _query, max_results):
            return [{"href": url, "title": url} for url in urls][:max_results]

    monkeypatch.setattr(browser, "DDGS", FakeSearch)


def test_unknown_site_prefers_the_matching_domain(monkeypatch):
    _results(
        monkeypatch, "/go/v1/junk", "https://en.wikipedia.org/wiki/Stripe",
        "https://docs.stripe.com/a", "https://stripe.com/gb/login",
    )
    assert browser.resolve_site("stripe") == ("https://stripe.com/", True)


def test_an_empty_search_is_tried_again(monkeypatch):
    answers = iter([[], [{"href": "https://stripe.com/gb"}]])
    monkeypatch.setattr(browser, "search_web", lambda _query: next(answers))
    assert browser.find_site("stripe") == "https://stripe.com/"


def test_dot_com_is_the_last_resort(monkeypatch):
    monkeypatch.setattr(browser, "search_web", lambda _query: [])
    monkeypatch.setattr(browser.httpx, "get", lambda *_a, **_k: None)
    assert browser.find_site("stripe") == "https://www.stripe.com/"

    def refuse(*_a, **_k):
        raise browser.httpx.ConnectError("no such host")

    monkeypatch.setattr(browser.httpx, "get", refuse)
    assert browser.find_site("stripe") is None


def test_only_junk_results_fall_back_to_a_search_page(monkeypatch):
    _results(monkeypatch, "/go/v1/junk", "javascript:x")
    url, found = browser.resolve_site("some odd place")
    assert not found
    assert url.startswith("https://www.google.com/search?q=")


def test_site_search_never_returns_another_domain(monkeypatch):
    _results(monkeypatch, "https://evil.example/careers", "https://stripe.com/careers")
    assert browser.search_site_page("https://stripe.com/", "careers") == "https://stripe.com/careers"


def test_link_matching():
    links = [
        ("Our careers story: how one team grew across ten countries", "https://a.com/blog/1"),
        ("Jobs", "https://a.com/jobs"),
        ("Pricing", "https://a.com/pricing"),
        ("Sign in", "https://a.com/session"),
    ]
    assert browser.match_link(links, "careers") == "https://a.com/jobs"
    assert browser.match_link(links, "pricing") == "https://a.com/pricing"
    assert browser.match_link(links, "login") == "https://a.com/session"
    assert browser.match_link(links, "refunds") is None


def test_known_pages_and_searches():
    assert browser.known_page("https://www.reddit.com", "r/python") == "https://www.reddit.com/r/python"
    assert browser.known_page("https://github.com", "issues") == "https://github.com/issues"
    assert browser.site_search_url("https://www.amazon.in", "usb c") == "https://www.amazon.in/s?k=usb+c"
    assert "site%3Astripe.com" in browser.site_search_url("https://stripe.com", "refunds")
