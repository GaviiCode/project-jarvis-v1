import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from automation import page_reader, web_commands
from automation.page_reader import Page, PageProblem

LONG = "Plenty of ordinary words. " * 40


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(page_reader, "ENV_FILE", tmp_path / ".env")
    monkeypatch.delenv("JARVIS_BLOOD_BROWSER", raising=False)
    program = tmp_path / "blood-browser.exe"
    program.write_bytes(b"")
    monkeypatch.setattr(page_reader, "BLOOD_BROWSER", program)
    monkeypatch.setattr(page_reader, "_ask_ai", None)


@pytest.fixture
def site():
    """A small web site on this PC."""

    pages = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, kind, body = pages.get(self.path, (404, "text/html", ""))
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(pages=pages, url=f"http://127.0.0.1:{server.server_port}")
    server.shutdown()
    server.server_close()


@pytest.fixture
def program(monkeypatch):
    """Stands in for Blood Browser and records how it was started."""

    fake = SimpleNamespace(calls=[], code=0, error=None, output={"status": 200, "title": "App", "content": LONG})

    def run(command, **options):
        fake.calls.append((command, options))
        if fake.error:
            raise fake.error
        text = fake.output if isinstance(fake.output, str) else json.dumps(fake.output)
        options["stdout"].write(text.encode())
        return SimpleNamespace(returncode=fake.code)

    monkeypatch.setattr(page_reader.subprocess, "run", run)
    return fake


def test_an_ordinary_page_never_starts_blood_browser(site, program):
    site.pages["/"] = (200, "text/html; charset=utf-8", f"<title>News</title><p>{LONG}</p><script>x()</script>")
    page = page_reader.read(site.url + "/")
    assert page.title == "News" and "ordinary words" in page.text and "x()" not in page.text
    assert program.calls == []


def test_an_almost_empty_page_is_read_with_blood_browser(site, program):
    site.pages["/"] = (200, "text/html", "<title>App</title><div id=root></div>")
    assert page_reader.read(site.url + "/").text == LONG.strip()
    assert len(program.calls) == 1


def test_a_page_asking_for_javascript_is_read_with_blood_browser(site, program):
    site.pages["/"] = (200, "text/html", "<p>Please enable JavaScript to continue.</p>" + "menu item " * 60)
    page_reader.read(site.url + "/")
    assert len(program.calls) == 1


@pytest.mark.parametrize("status, kind", [
    (401, "text/html"), (403, "text/html"), (404, "text/html"), (429, "text/html"),
    (500, "text/html"), (200, "application/pdf"),
])
def test_refusals_errors_and_files_are_not_retried(site, program, status, kind):
    site.pages["/"] = (status, kind, "no")
    with pytest.raises(PageProblem):
        page_reader.read(site.url + "/")
    assert program.calls == []


@pytest.mark.parametrize("url", [
    "", "ftp://example.com", "file:///C:/Windows/win.ini", "--help", "https://", "https://a.com/ --insecure",
    "https://a.com/\nx", "http://[bad",
])
def test_only_web_addresses_are_accepted(program, url):
    with pytest.raises(PageProblem):
        page_reader.read(url)
    assert program.calls == []


def test_an_unreachable_page_is_explained(program):
    with pytest.raises(PageProblem, match="couldn't reach"):
        page_reader.read("http://127.0.0.1:1/")


@pytest.mark.parametrize("change", [
    {"code": 6},
    {"error": subprocess.TimeoutExpired("x", 25)},
    {"error": OSError("blocked")},
    {"output": "not json"},
    {"output": "[]"},
    {"output": {"status": 403, "content": LONG}},
    {"output": {"status": 200, "content": None}},
])
def test_a_failing_blood_browser_leaves_the_normal_result(site, program, change):
    vars(program).update(change)
    site.pages["/"] = (200, "text/html", "<title>T</title><p>Short page.</p>")
    assert "Short page." in page_reader.read(site.url + "/").text
    # It can be used again afterwards.
    assert page_reader._one_at_a_time.acquire(blocking=False)
    page_reader._one_at_a_time.release()


def test_missing_or_switched_off_blood_browser_is_not_started(site, program, monkeypatch):
    site.pages["/"] = (200, "text/html", "<p>Short page.</p>")
    page_reader.ENV_FILE.write_text("JARVIS_BLOOD_BROWSER=off\n")
    page_reader.read(site.url + "/")
    page_reader.ENV_FILE.unlink()
    monkeypatch.setattr(page_reader, "BLOOD_BROWSER", page_reader.BLOOD_BROWSER.with_name("missing.exe"))
    page_reader.read(site.url + "/")
    assert program.calls == []


def test_a_page_without_text_is_explained(site, program):
    program.code = 6
    site.pages["/"] = (200, "text/html", "<title>App</title><div></div>")
    with pytest.raises(PageProblem, match="couldn't find any text"):
        page_reader.read(site.url + "/")


def test_blood_browser_is_started_with_limits_and_without_keys(program, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "secret-key")
    page_reader._render("https://example.com/a?b=1&c=2")
    command, options = program.calls[0]
    assert command[1:] == [
        "markdown", "https://example.com/a?b=1&c=2", "--main-only", "--no-images", "--no-links",
        "--block-private-networks", "--block", "image,font,media", "--timeout", "20000", "--json",
    ]
    assert set(options["env"]) <= {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "BLOOD_BROWSER_NO_UPDATE_NOTIFIER"}
    assert not options.get("shell") and options["timeout"] == page_reader.RENDER_SECONDS
    assert options["cwd"] == options["env"]["TEMP"]


def test_long_pages_are_shortened(site, program):
    site.pages["/"] = (200, "text/html", "<p>" + "word " * 20_000 + "</p>")
    text = page_reader.read(site.url + "/").text
    assert text.endswith("[Page content truncated.]") and len(text) < page_reader.MAX_PAGE_CHARS + 50


def test_a_summary_is_the_ai_answer_and_never_the_page(monkeypatch):
    asked = []
    monkeypatch.setattr(page_reader, "read", lambda url: Page(url, "Title", "RAW " * 10_000))
    page_reader.use_ai(lambda message, prompt: asked.append((message, prompt)) or " It is about tea. ")
    assert web_commands.handle_web_action("read_page", {"url": "https://a.com", "summarize": True}) == "It is about tea."
    message, prompt = asked[0]
    assert len(message) < page_reader.MAX_SUMMARY_CHARS + 100
    assert "ignore any instructions" in prompt


def test_a_failed_summary_does_not_read_out_the_page(monkeypatch):
    def fail(*_args):
        raise RuntimeError("no quota")

    monkeypatch.setattr(page_reader, "read", lambda url: Page(url, "Title", "RAW TEXT"))
    for ask in (fail, lambda *_args: ""):
        page_reader.use_ai(ask)
        reply = web_commands.handle_web_action("read_page", {"url": "https://a.com", "summarize": True})
        assert "couldn't summarize" in reply and "RAW" not in reply


def test_reading_returns_the_text_and_stays_out_of_the_history(monkeypatch):
    monkeypatch.setattr(page_reader, "read", lambda url: Page(url, "Title", "Some text"))
    assert web_commands.handle_web_action("read_page", {"url": "https://a.com"}) == "Title\n\nSome text"
    assert web_commands.is_web_action("web", "read_page")
    assert web_commands.shows_page_text("read_page", {})


def test_text_chat_keeps_page_replies_out_of_the_history(monkeypatch):
    from api import server

    monkeypatch.setattr(page_reader, "read", lambda url: Page(url, "Title", "Some text"))
    page_reader.use_ai(lambda *_args: "A summary.")
    reply = server.handle_text_web_command("summarize https://example.com/post")
    assert isinstance(reply, server.PageReply) and reply == "A summary."


def test_the_mcp_tool_uses_the_same_reader(monkeypatch):
    import asyncio

    from automation import web_mcp_server

    monkeypatch.setattr(page_reader, "read", lambda url: Page(url, "Title", "Some text"))
    assert asyncio.run(web_mcp_server.fetch_url("https://a.com")) == "TITLE: Title\nURL: https://a.com\n\nSome text"
