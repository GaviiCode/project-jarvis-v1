from automation.browser import open_default_browser, resolve_browser_url


def test_browser_rejects_non_web_urls():
    assert "Only HTTP and HTTPS" in open_default_browser("file:///tmp/test.html")


def test_browser_resolver_accepts_domains():
    assert resolve_browser_url("accaglobal.com") == "https://accaglobal.com"


def test_browser_resolver_maps_common_service_names():
    assert resolve_browser_url("spotify") == "https://open.spotify.com"
    assert resolve_browser_url("the YouTube website") == "https://www.youtube.com"
