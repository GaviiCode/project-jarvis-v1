"""Drives a real, hidden Chrome or Edge against pages served from this PC."""

import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from automation import browser_control
from automation.browser_control import BrowserController, BrowserProblem, BrowserUnavailable

HOME = """<title>Shop</title><h1>Welcome</h1>
<nav><a href="/about">About us</a> <a href="/tab" target="_blank">Help</a></nav>
<button onclick="document.title='clicked'">Show more</button>
<button onclick="document.title='bought'">Buy now</button>
<button onclick="document.title='red'">Color red</button>
<button onclick="document.title='blue'">Color blue</button>
<button aria-labelledby="hid">&nbsp;</button><span id="hid" hidden>Mystery</span>
<form action="/find"><input type="search" name="q" aria-label="Search"></form>
<form action="/login" method="post"><input name="user" aria-label="Username">
<input type="password" aria-label="Secret word"><input aria-label="Card number"><button>Go</button></form>
<div style="height:4000px"></div><footer><a href="/about">About us</a></footer>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            time.sleep(1.5)
        if self.path == "/stuck":
            time.sleep(3)
        body = HOME if self.path == "/" else f"<title>{self.path}</title><h1>Page</h1>"
        if self.path == "/file":
            self.send_response(200)
            self.send_header("Content-Disposition", "attachment; filename=jarvis-test.bin")
        else:
            self.send_response(404 if self.path == "/missing" else 200)
            self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body.encode())
        if self.path == "/unfinished":
            self.wfile.flush()
            time.sleep(3)

    do_POST = do_GET

    def log_message(self, *_args):
        pass


@pytest.fixture(scope="module")
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    controller = BrowserController(tmp_path_factory.mktemp("profile"), headless=True)
    try:
        controller.open("about:blank")
    except BrowserUnavailable as error:
        pytest.skip(f"No Chrome or Edge to test with: {error}")
    yield controller
    controller.close()


@pytest.fixture
def browser(shared, site):
    shared.open(site + "/", new_tab=False)
    return shared


def title(browser):
    return browser._call(lambda: browser._page.title())


def test_click_and_history(browser, site):
    assert browser.click("show more") == 'Clicked "Show more".'
    assert title(browser) == "clicked"
    # The menu and footer links are the same, so there is nothing to ask.
    browser.click("About us")
    assert browser.current_url() == site + "/about"
    browser.navigate("back")
    assert browser.current_url() == site + "/"


def test_ambiguous_click_offers_a_choice(browser):
    assert "1, Color red; 2, Color blue" in browser.click("color")
    browser.click("", 2)
    assert title(browser) == "blue"
    browser.click("color", 1)
    assert title(browser) == "red"


def test_waits_for_a_slow_page_after_a_click(browser, site):
    browser._call(lambda: browser._page.evaluate(
        "document.body.insertAdjacentHTML('beforeend', '<a href=\"/slow\">Slow page</a>')"
    ))
    browser.click("slow page")
    assert browser.current_url() == site + "/slow"


def test_page_that_never_starts_loading_is_not_called_open(browser, site):
    def limit(milliseconds):
        browser._call(lambda: browser._context.set_default_navigation_timeout(milliseconds))

    limit(1000)
    try:
        with pytest.raises(BrowserProblem, match="isn't loading"):
            browser.open(site + "/stuck", new_tab=False)
        # One that has begun is only slow, and keeps loading.
        assert browser.open(site + "/unfinished", new_tab=False) == 0
        assert browser.current_url() == site + "/unfinished"
    finally:
        limit(browser_control.PAGE_TIMEOUT_MS)


def test_search_box_hidden_behind_a_button(browser, site):
    browser._call(lambda: browser._page.set_content(
        "<button onclick=\"document.querySelector('form').hidden=false\">Search</button>"
        f"<form hidden action='{site}/find'><input name='q' aria-label='Search'></form>"
    ))
    browser.type_text("shoes", "search", submit=True)
    assert browser.current_url() == site + "/find?q=shoes"


def test_missing_button(browser):
    with pytest.raises(BrowserProblem, match="can't find"):
        browser.click("unicorn")


def test_buying_needs_a_yes(browser):
    assert "Say yes or no" in browser.click("buy now")
    assert title(browser) == "Shop"
    assert browser.has_pending()
    assert browser.decline() == "Okay, I won't."
    assert "nothing waiting" in browser.confirm()
    browser.click("buy now")
    browser.confirm()
    assert title(browser) == "bought"


def test_yes_is_ignored_when_late_or_after_the_page_changed(browser, site):
    browser.click("buy now")
    browser._pending["until"] = time.monotonic() - 1
    assert not browser.has_pending()
    assert "nothing waiting" in browser.confirm()

    browser.click("buy now")
    browser._call(lambda: browser._page.goto(site + "/about"))
    assert "page changed" in browser.confirm()


def test_typing_and_enter(browser, site):
    browser.type_text("red shoes", "search box", submit=True)
    assert browser.current_url() == site + "/find?q=red+shoes"


def test_enter_in_a_form_that_sends_needs_a_yes(browser, site):
    assert "Say yes or no" in browser.type_text("sam", "username", submit=True)
    assert browser.current_url() == site + "/"
    browser.confirm()
    assert browser.current_url() == site + "/login"


@pytest.mark.parametrize("field", ["secret word", "card number"])
def test_private_boxes_are_refused(browser, field):
    with pytest.raises(BrowserProblem, match="type it yourself"):
        browser.type_text("1234", field)


def test_scroll(browser):
    browser.scroll("bottom")
    assert browser._call(lambda: browser._page.evaluate("scrollY")) > 1000
    browser.scroll("top")
    assert browser._call(lambda: browser._page.evaluate("scrollY")) == 0


def test_tabs(browser, site):
    browser.click("Help")
    assert browser.current_url() == site + "/tab"
    browser.tab("previous")
    assert browser.current_url() == site + "/"
    browser.tab("next")
    assert "Closed that tab" in browser.tab("close")
    assert browser.current_url() == site + "/"


def test_page_summary_links_and_status(browser, site):
    assert "This is Shop on 127.0.0.1" in browser.describe()
    assert ("About us", site + "/about") in browser.links()
    assert browser.open(site + "/missing", new_tab=False) == 404


def test_bad_address(browser):
    with pytest.raises(BrowserProblem, match="does not exist"):
        browser.open("https://no-such-site.invalid/")


def test_a_bad_address_does_not_break_the_next_page(browser, site):
    for _ in range(5):
        with pytest.raises(BrowserProblem):
            browser.open("https://no-such-site.invalid/", new_tab=False)
        assert browser.open(site + "/", new_tab=False) == 200


def test_links_with_the_same_name_use_the_first(browser):
    browser._call(lambda: browser._page.evaluate(
        "document.body.insertAdjacentHTML('beforeend', '<a href=\"/other\">About us</a>')"
    ))
    browser.click("About us")
    assert browser.current_url().endswith("/about")


def test_reopens_after_the_window_is_closed(browser, site):
    browser._call(lambda: browser._context.close())
    time.sleep(1.5)
    assert not browser.is_open()
    with pytest.raises(BrowserProblem, match="No page is open"):
        browser.scroll("down")
    assert browser.open(site + "/") == 200
    assert browser.is_open()


def test_a_button_without_a_readable_name_needs_a_yes(browser):
    assert "no readable name" in browser.click("mystery")
    assert browser.has_pending()


# ------------------------------------------------------------
# Connecting to a Chrome that is already running
# ------------------------------------------------------------

@pytest.fixture
def running_chrome(tmp_path, site):
    """A throwaway Chrome standing in for the user's, with one tab of their own."""
    from automation.web_commands import _chrome_path

    chrome = _chrome_path()
    if not chrome:
        pytest.skip("Chrome is not installed")
    process = subprocess.Popen([
        chrome, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={tmp_path}",
        "--no-first-run", site + "/mine",
    ], stderr=subprocess.DEVNULL)
    port_file = tmp_path / "DevToolsActivePort"
    for _ in range(100):
        if port_file.is_file() and port_file.read_text().strip():
            break
        time.sleep(0.1)
    yield "http://127.0.0.1:" + port_file.read_text().splitlines()[0]
    process.kill()
    process.wait()


def _open_tabs(address):
    return urllib.request.urlopen(address + "/json/list", timeout=5).read().decode()


def test_the_users_own_tabs_survive(running_chrome, site):
    controller = BrowserController(endpoint=running_chrome)
    controller.open(site + "/")
    controller.click("About us")
    started = time.monotonic()
    controller.navigate("back")
    assert controller.current_url() == site + "/"
    assert time.monotonic() - started < 6
    controller.click("Help")
    tabs = _open_tabs(running_chrome)
    assert "/mine" in tabs and "/tab" in tabs

    # Quitting JARVIS closes nothing.
    controller.close()
    assert not controller.is_open()
    assert "/tab" in _open_tabs(running_chrome)

    # It reconnects, and "close the browser" closes only what it opened.
    controller.open(site + "/about")
    assert controller.close_tabs() == "Closed the tabs I opened."
    tabs = _open_tabs(running_chrome)
    assert "/mine" in tabs and "/about" not in tabs
    controller.close()


def _connect_error(monkeypatch, tmp_path, env):
    file = tmp_path / ".env"
    file.write_text(env)
    monkeypatch.setattr(browser_control, "ENV_FILE", file)
    monkeypatch.delenv("JARVIS_BROWSER_TOKEN", raising=False)
    monkeypatch.delenv("JARVIS_CHROME_PROFILE", raising=False)
    controller = BrowserController()
    assert controller.connect() is False
    controller.close()
    return controller.problem


def test_missing_token_is_explained(monkeypatch, tmp_path):
    assert "token is missing" in _connect_error(monkeypatch, tmp_path, "JARVIS_BROWSER_TOKEN=\n")


def test_missing_extension_is_explained_without_the_token(monkeypatch, tmp_path, capsys):
    problem = _connect_error(
        monkeypatch, tmp_path, "JARVIS_BROWSER_TOKEN=s3cret-token\nJARVIS_CHROME_PROFILE=No Such Profile\n"
    )
    assert "isn't installed" in problem
    assert "s3cret-token" not in problem + capsys.readouterr().out
