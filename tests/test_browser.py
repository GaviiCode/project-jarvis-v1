from automation.browser import open_default_browser


def test_browser_rejects_non_web_urls():
    assert "Only HTTP and HTTPS" in open_default_browser("file:///tmp/test.html")
