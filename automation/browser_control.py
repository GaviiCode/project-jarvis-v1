"""Lets JARVIS drive tabs in the user's own Chrome profile.

The connection goes through Microsoft's Playwright Extension, which gives
JARVIS only the tabs it opens and any the user shares with it.

Playwright objects may only be used on the thread that made them, while voice,
text chat and the terminal all call from different threads. One worker thread
therefore owns the browser, and every public method queues work for it.
"""

from __future__ import annotations

import os
import queue
import re
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from urllib.parse import quote

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
BLANK_PAGES = ("about:blank", "chrome://newtab/", "edge://newtab/")
CHANNELS = ("chrome", "msedge")

CONFIRM_SECONDS = 60
RECENT_SECONDS = 300
CALL_TIMEOUT = 75
ACTION_TIMEOUT_MS = 8_000
PAGE_TIMEOUT_MS = 25_000
CONNECT_TIMEOUT_MS = 25_000

_RISKY = re.compile(
    r"\b(?:buy|pay|payment|purchase|order|checkout|check out|send|post|publish|tweet|reply|"
    r"delete|remove|erase|submit|confirm|subscribe|unsubscribe|transfer|donate|book|reserve|"
    r"place bid|deactivate|cancel (?:my |your )?(?:order|subscription|membership|account))\b",
    re.IGNORECASE,
)
_SECRET = re.compile(
    r"passw|passcode|passphrase|\bpin\b|card.?(?:number|no\b|num)|credit.?card|debit.?card|"
    r"\bcvv|\bcvc|security.?code|\bssn\b|social.?security|\biban\b|account.?number|"
    r"routing|one.?time|\botp\b|verification.?code|expir(?:y|ation)|api.?key",
    re.IGNORECASE,
)

_CLICK_ROLES = ("button", "link", "tab", "menuitem", "checkbox", "radio", "option", "switch")
_FIELD_ROLES = ("searchbox", "textbox", "combobox")

_DESCRIBE_JS = """el => {
    const form = el.form || el.closest('form');
    const submits = !!form && (el.type === 'submit' || el.type === 'image');
    return {
        label: (el.getAttribute('aria-label') || el.innerText || el.value || el.title || el.alt
            || el.querySelector('img[alt]')?.alt || '')
            .replace(/\\s+/g, ' ').trim().slice(0, 80),
        href: el.href || '',
        posts: submits && form.method === 'post',
    };
}"""

_FIELD_JS = """el => {
    const labels = Array.from(el.labels || []).map(l => l.innerText).join(' ');
    return {
        type: (el.type || '').toLowerCase(),
        autocomplete: (el.autocomplete || '').toLowerCase(),
        hints: [labels, el.name, el.id, el.placeholder, el.getAttribute('aria-label')]
            .filter(Boolean).join(' '),
    };
}"""

# What pressing Enter would act on.
_ENTER_JS = """() => {
    const el = document.activeElement;
    if (!el || el === document.body) return {label: '', sends: false};
    const form = el.form || el.closest('form');
    const role = el.getAttribute('role') || '';
    const search = el.type === 'search' || el.name === 'q' || /combobox|searchbox/.test(role)
        || /search/i.test((el.placeholder || '') + (el.getAttribute('aria-label') || ''));
    const button = form && form.querySelector('[type=submit], button:not([type])');
    const isControl = /^(BUTTON|A)$/.test(el.tagName);
    return {
        label: isControl ? (el.getAttribute('aria-label') || el.innerText || '')
            : (button ? (button.getAttribute('aria-label') || button.innerText || button.value || '') : ''),
        sends: (!!form && form.method === 'post')
            || (!search && (el.isContentEditable || el.tagName === 'TEXTAREA')),
    };
}"""

_SCROLL_JS = """where => {
    const root = document.scrollingElement || document.documentElement;
    let target = root;
    if (root.scrollHeight <= root.clientHeight + 5) {
        let area = 0;
        for (const el of document.querySelectorAll('main, div, section, ul')) {
            const size = el.clientWidth * el.clientHeight;
            if (size > area && el.scrollHeight > el.clientHeight + 20
                && /auto|scroll/.test(getComputedStyle(el).overflowY)) { area = size; target = el; }
        }
    }
    const step = window.innerHeight * 0.8;
    const top = {up: target.scrollTop - step, down: target.scrollTop + step,
                 top: 0, bottom: target.scrollHeight}[where];
    target.scrollTo({top, behavior: 'instant'});
}"""

_LINKS_JS = """() => Array.from(document.querySelectorAll('a[href]')).slice(0, 1500).map(a =>
    [(a.innerText || a.getAttribute('aria-label') || a.title || '').replace(/\\s+/g, ' ').trim().slice(0, 120), a.href])"""

_SUMMARY_JS = """() => {
    const shown = el => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    const texts = (selector, limit) => {
        const out = [];
        for (const el of document.querySelectorAll(selector)) {
            const text = (el.innerText || el.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim();
            if (text && text.length <= 80 && shown(el) && !out.includes(text)) out.push(text);
            if (out.length >= limit) break;
        }
        return out;
    };
    return {headings: texts('h1, h2, h3', 5), controls: texts('button, nav a, header a, [role=button]', 8)};
}"""


class BrowserUnavailable(RuntimeError):
    """The controlled browser could not be started."""


class BrowserProblem(RuntimeError):
    """Something the user should hear, such as 'I can't find that button'."""


def browser_settings() -> tuple[str, str]:
    """(extension token, Chrome profile folder), read fresh so edits apply at once."""

    values = dotenv_values(ENV_FILE) if ENV_FILE.is_file() else {}

    def setting(name):
        return (values.get(name) or os.environ.get(name) or "").strip()

    token = setting("JARVIS_BROWSER_TOKEN")
    # The extension's copy button includes the variable name.
    token = token.rsplit("=", 1)[-1].strip() if token.startswith("PLAYWRIGHT_") else token
    return token, setting("JARVIS_CHROME_PROFILE") or "Default"


def _short(error: Exception) -> str:
    return str(error).strip().splitlines()[0][:160] if str(error).strip() else type(error).__name__


class BrowserController:
    def __init__(self, profile_dir: Path | None = None, headless: bool = False, endpoint: str | None = None):
        """By default, connect to the user's Chrome.

        The tests use ``profile_dir`` for a throwaway browser of their own, or
        ``endpoint`` for one that is already running.
        """
        self.profile_dir = Path(profile_dir) if profile_dir else None
        self.headless = headless
        self.endpoint = endpoint
        self.problem = ""
        self._jobs: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        # Owned by the worker thread.
        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None
        self._own: set = set()
        self._choices: list = []
        # Read from other threads.
        self._open = False
        self._last_used = 0.0
        self._pending: dict | None = None
        self._url = ""

    # --------------------------------------------------------
    # State other modules may read at any time
    # --------------------------------------------------------

    def is_open(self) -> bool:
        return self._open

    def used_recently(self) -> bool:
        return self._open and time.monotonic() - self._last_used < RECENT_SECONDS

    def has_pending(self) -> bool:
        pending = self._pending
        return pending is not None and time.monotonic() < pending["until"]

    def current_url(self) -> str:
        return self._url if self._open else ""

    # --------------------------------------------------------
    # Worker thread
    # --------------------------------------------------------

    def _call(self, job, timeout: float = CALL_TIMEOUT):
        future: Future = Future()
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._work, name="jarvis-browser", daemon=True)
                self._thread.start()
            self._jobs.put((job, future))
        try:
            return future.result(timeout=timeout)
        except FutureTimeout:
            future.cancel()
            raise BrowserProblem("The browser is taking too long to respond.") from None

    def _work(self) -> None:
        while True:
            try:
                job, future = self._jobs.get(timeout=1)
            except queue.Empty:
                self._idle()
                continue
            if job is None:
                self._close()
                future.set_result(None)
                return
            if not future.set_running_or_notify_cancel():
                continue
            try:
                result = job()
                self._last_used = time.monotonic()
                self._remember()
                future.set_result(result)
            except Exception as error:
                self._remember()
                future.set_exception(error)

    def _connected(self) -> bool:
        return self._context is not None and (self._browser is None or self._browser.is_connected())

    def _idle(self) -> None:
        """Let Playwright notice new tabs and a window the user has closed."""
        if not self._connected():
            self._remember()
            return
        try:
            pages = self._context.pages
            if pages:
                pages[-1].wait_for_timeout(1)
        except Exception:
            pass
        self._remember()

    def _remember(self) -> None:
        try:
            if self._connected() and self._context.pages:
                if self._page is None or self._page.is_closed():
                    self._page = self._context.pages[-1]
                self._url = self._page.url
                self._open = True
                return
        except Exception:
            pass
        self._open = False
        self._pending = None

    def _close(self) -> None:
        # Closing a connected browser only disconnects. Closing its context would
        # close the user's tabs, so that is only done to a browser we launched.
        ours = self._browser or self._context
        for thing, method in ((ours, "close"), (self._playwright, "stop")):
            try:
                if thing is not None:
                    getattr(thing, method)()
            except Exception:
                pass
        self._browser = self._context = self._playwright = self._page = None
        self._own = set()
        self._choices = []
        self._open = False
        self._pending = None

    def _start(self) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise self._unavailable("Playwright is not installed. Run setup again.") from error

        token = ""
        try:
            if self.profile_dir is not None:
                self._playwright = sync_playwright().start()
                self._launch()
            else:
                address, headers = self.endpoint, {}
                if address is None:
                    token, profile = browser_settings()
                    if not token:
                        raise self._unavailable(
                            "The one-time Chrome setup isn't finished: the Playwright Extension "
                            "token is missing from the .env file."
                        )
                    address = "extension://chrome/" + quote(profile)
                    headers = {
                        "x-playwright-extension-token": token,
                        "x-playwright-extension-client-name": "JARVIS",
                        "x-playwright-extension-tab-group-title": "JARVIS",
                        "x-playwright-extension-tab-group-color": "blue",
                    }
                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.connect_over_cdp(
                    address,
                    headers=headers,
                    # Leave the user's own download and display settings alone.
                    no_defaults=True,
                    timeout=CONNECT_TIMEOUT_MS,
                )
                self._browser.on("disconnected", self._on_closed)
                self._context = self._browser.contexts[0]
        except BrowserUnavailable:
            self._close()
            raise
        except Exception as error:
            self._close()
            text = _short(error)
            if token:
                text = text.replace(token, "[token]").replace(quote(token, safe=""), "[token]")
            print(f"[BROWSER] Could not connect: {text}")
            if "Extension not found" in text:
                reason = "The Playwright Extension isn't installed in that Chrome profile."
            elif "did not connect" in text or "Timeout" in text:
                reason = "Chrome's Playwright Extension didn't answer. Check that its token in the .env file is right."
            else:
                reason = "I couldn't connect to Chrome."
            raise self._unavailable(reason) from None

        self.problem = ""
        self._context.set_default_timeout(ACTION_TIMEOUT_MS)
        self._context.set_default_navigation_timeout(PAGE_TIMEOUT_MS)
        self._context.on("page", self._on_new_tab)
        self._context.on("close", self._on_closed)
        # A blank tab made for this connection is ours; anything else is the user's.
        blank = [page for page in self._context.pages if page.url in BLANK_PAGES]
        if self.endpoint is not None or not blank:
            blank = [self._context.new_page()]
        self._page = blank[-1]
        self._own = set(blank)
        if self.profile_dir is not None:
            self._keep_downloads()

    def _launch(self) -> None:
        """Start a separate browser with its own profile. Used by the tests."""
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        problem = None
        for channel in CHANNELS:
            try:
                self._context = self._playwright.chromium.launch_persistent_context(
                    str(self.profile_dir), channel=channel, headless=self.headless,
                    no_viewport=True, chromium_sandbox=True, timeout=30_000,
                )
                return
            except Exception as error:
                problem = problem or error
        raise problem

    def _unavailable(self, reason: str) -> BrowserUnavailable:
        self.problem = reason
        return BrowserUnavailable(reason)

    def _new_page(self):
        self._page = self._context.new_page()
        self._own.add(self._page)
        return self._page

    def _keep_downloads(self) -> None:
        """Save downloads normally; Playwright would delete them on exit."""
        try:
            session = self._context.new_cdp_session(self._page)
            session.send("Browser.setDownloadBehavior", {
                "behavior": "allow", "downloadPath": str(Path.home() / "Downloads"),
            })
        except Exception as error:
            print(f"[BROWSER] Could not set the download folder: {_short(error)}")

    def _on_new_tab(self, page) -> None:
        self._page = page

    def _on_closed(self, *_args) -> None:
        self._open = False

    def _live_page(self, start: bool = False):
        self._idle()
        alive = False
        if self._connected():
            try:
                alive = bool(self._context.pages)
            except Exception:
                alive = False
        if not alive:
            self._close()
            if not start:
                raise BrowserProblem("No page is open. Tell me which website to open first.")
            self._start()
        if self._page is None or self._page.is_closed():
            self._page = self._context.pages[-1]
        return self._page

    # --------------------------------------------------------
    # Opening pages
    # --------------------------------------------------------

    def connect(self) -> bool:
        """Connect if needed. False means pages can only be opened, not controlled."""
        try:
            self._call(lambda: self._live_page(start=True) and None)
            return True
        except BrowserUnavailable:
            return False

    def open(self, url: str, new_tab: bool = True) -> int:
        """Load an address and return its HTTP status (0 when unknown)."""

        def job():
            self._pending, self._choices = None, []
            page = self._live_page(start=True)
            if new_tab and page.url not in BLANK_PAGES:
                page = self._new_page()
            before = page.url
            try:
                response = self._goto(page, url)
            except Exception as error:
                text = str(error)
                if "ERR_NAME_NOT_RESOLVED" in text:
                    raise BrowserProblem(f"The address {url} does not exist.") from None
                if "ERR_ABORTED" in text or "Download is starting" in text:
                    return 0
                if "Timeout" in text:
                    page.bring_to_front()
                    if page.url == before != url:
                        raise BrowserProblem(
                            "That page isn't loading in Chrome. If it stays blank, restart Chrome and try again."
                        ) from None
                    # Slow pages usually keep loading in the window.
                    return 0
                raise BrowserProblem(f"That page would not load: {_short(error)}") from None
            page.bring_to_front()
            return response.status if response else 0

        return self._call(job)

    @staticmethod
    def _goto(page, url: str):
        """Load a page, retrying if the last failed page gets in the way.

        After a bad address, Chrome's own error page can arrive late and cancel
        the next load.
        """
        for attempt in range(3):
            try:
                return page.goto(url, wait_until="domcontentloaded")
            except Exception as error:
                if attempt == 2 or "chrome-error://" not in str(error):
                    raise
                page.wait_for_timeout(200)

    def links(self) -> list[tuple[str, str]]:
        def job():
            page = self._live_page()
            found = page.evaluate(_LINKS_JS)
            if len(found) < 5:
                # Menus built by scripts appear a moment after the page.
                page.wait_for_timeout(2000)
                found = page.evaluate(_LINKS_JS)
            return [(text, href) for text, href in found]

        return self._call(job)

    # --------------------------------------------------------
    # Clicking
    # --------------------------------------------------------

    def _find(self, makers) -> list:
        """Visible matches from the first way of looking that finds any."""
        for make in makers:
            locator = make()
            found = []
            for index in range(min(locator.count(), 30)):
                item = locator.nth(index)
                if item.is_visible():
                    found.append(item)
            if found:
                return found
        return []

    def _find_clickable(self, page, target: str) -> list:
        def by_role(name):
            combined = None
            for role in _CLICK_ROLES:
                part = page.get_by_role(role, name=name)
                combined = part if combined is None else combined.or_(part)
            return combined

        whole = re.compile(rf"^\s*{re.escape(target)}\s*$", re.IGNORECASE)
        return self._find((
            lambda: by_role(whole),
            lambda: by_role(target),
            lambda: page.get_by_text(whole),
            lambda: page.get_by_text(target),
        ))

    def click(self, target: str, position: int | None = None) -> str:
        """Click something by its visible name. ``position`` is 1-based; -1 is last."""

        return self._call(lambda: self._click_now(target, position))

    def _click_now(self, target: str, position: int | None) -> str:
        """The work of click(). Only for the worker thread."""
        choices, self._choices, self._pending = self._choices, [], None
        page = self._live_page()
        found = self._find_clickable(page, target) if target else choices
        if not found:
            raise BrowserProblem(
                f"I can't find \"{target}\" on this page." if target
                else "Tell me the name of what to click."
            )
        handles = [item.element_handle() if hasattr(item, "element_handle") else item for item in found]
        details = [handle.evaluate(_DESCRIBE_JS) for handle in handles]

        if position is not None:
            index = position - 1 if position > 0 else len(handles) + position
            if not 0 <= index < len(handles):
                raise BrowserProblem(f"There are only {len(handles)} matches on this page.")
        else:
            # Links that share a name (menu and footer, say) are not a choice
            # anyone can make by voice, so the first one is used.
            distinct = {item["label"].lower() for item in details}
            if len(distinct) > 1:
                self._choices = handles
                names = "; ".join(
                    f"{number}, {item['label'] or 'unnamed'}"
                    for number, item in enumerate(details[:5], 1)
                )
                more = f" and {len(details) - 5} more" if len(details) > 5 else ""
                return f"I found several: {names}{more}. Say \"click number\" and which one."
            index = 0

        handle, detail = handles[index], details[index]
        label = detail["label"] or target or "it"
        if not detail["label"]:
            return self._ask(page, "click a button that has no readable name", handle=handle)
        if detail["posts"] or _RISKY.search(label) or _RISKY.search(target):
            return self._ask(page, f"click \"{label}\"", handle=handle, label=detail["label"])
        return self._press(page, handle, label)

    def _press(self, page, handle, label: str) -> str:
        try:
            self._act(page, handle.click)
        except Exception as error:
            raise BrowserProblem(f"I found \"{label}\" but could not click it: {_short(error)}") from None
        return f"Clicked \"{label}\"."

    @staticmethod
    def _act(page, action) -> None:
        """Do something, then wait for any page load it starts.

        Without the wait, the next command could run against the old page.
        """
        started, arrived = [], []

        def on_request(request):
            try:
                if request.is_navigation_request() and request.frame == page.main_frame:
                    started.append(request)
            except Exception:
                pass

        def on_arrival(frame):
            if frame.parent_frame is None:
                arrived.append(frame)

        def on_failure(request):
            # Downloads and cancelled loads never arrive anywhere.
            if request in started:
                arrived.append(request)

        listeners = (("request", on_request), ("framenavigated", on_arrival), ("requestfailed", on_failure))
        for name, listener in listeners:
            page.on(name, listener)
        try:
            action()
            try:
                page.wait_for_timeout(500)
                deadline = time.monotonic() + 8
                while started and not arrived and time.monotonic() < deadline:
                    page.wait_for_timeout(100)
                page.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
        finally:
            for name, listener in listeners:
                try:
                    page.remove_listener(name, listener)
                except Exception:
                    pass

    # --------------------------------------------------------
    # "Yes" before anything that buys, sends or deletes
    # --------------------------------------------------------

    def _ask(self, page, what: str, handle=None, label: str = "") -> str:
        self._pending = {
            "what": what, "page": page, "url": page.url, "handle": handle, "label": label,
            "until": time.monotonic() + CONFIRM_SECONDS,
        }
        return f"This will {what} on {_host(page.url)}. Should I go ahead? Say yes or no."

    def confirm(self) -> str:
        def job():
            waiting, pending = self.has_pending(), self._pending
            self._pending = None
            if not waiting:
                return "There is nothing waiting for a yes."
            page = self._live_page()
            if page is not pending["page"] or page.url != pending["url"]:
                return "The page changed, so I didn't do it. Ask me again if you still want to."
            handle = pending["handle"]
            if handle is None:
                self._act(page, lambda: page.keyboard.press("Enter"))
                return "Done. I pressed enter."
            try:
                label = handle.evaluate(_DESCRIBE_JS)["label"]
            except Exception:
                label = None
            if label != pending["label"]:
                return "That button changed, so I didn't click it. Ask me again if you still want to."
            return self._press(page, handle, label or "it")

        return self._call(job)

    def decline(self) -> str:
        self._pending = None
        return "Okay, I won't."

    # --------------------------------------------------------
    # Typing and keys
    # --------------------------------------------------------

    def _find_field(self, page, target: str):
        if target:
            name = re.sub(r"\s+(?:field|box|bar|input)$", "", target, flags=re.IGNORECASE).strip()

            def by_role():
                combined = None
                for role in _FIELD_ROLES:
                    part = page.get_by_role(role, name=name)
                    combined = part if combined is None else combined.or_(part)
                return combined

            makers = [by_role, lambda: page.get_by_label(name), lambda: page.get_by_placeholder(name)]
            if name.lower() == "search":
                makers.append(lambda: page.locator("input[type=search], [role=searchbox], input[name=q], textarea[name=q]"))
            found = self._find(makers)
            if not found and name.lower() == "search":
                # Small windows hide the search box behind a search button.
                opener = self._find((
                    lambda: page.get_by_role("button", name="search").or_(page.get_by_role("link", name="search")),
                ))
                if opener:
                    self._act(page, opener[0].click)
                    found = self._find(makers)
            if not found:
                raise BrowserProblem(f"I can't find a \"{target}\" box on this page.")
            return found[0]

        focused = page.locator(":focus")
        if focused.count() and focused.first.is_editable():
            return focused.first
        found = self._find((
            lambda: page.locator("input[type=search], [role=searchbox], input[name=q], textarea[name=q]"),
            lambda: page.locator(
                "input:not([type]), input[type=text], input[type=email], input[type=url], "
                "input[type=tel], input[type=number], textarea, [contenteditable=true]"
            ),
        ))
        if len(found) == 1:
            return found[0]
        raise BrowserProblem(
            "Which box should I type in? Say, for example, type hello in the search box."
            if found else "I can't find anywhere to type on this page."
        )

    def type_text(self, text: str, target: str = "", submit: bool = False) -> str:
        def job():
            self._pending, self._choices = None, []
            page = self._live_page()
            try:
                field = self._find_field(page, target)
                info = field.evaluate(_FIELD_JS)
            except BrowserProblem:
                raise
            except Exception as error:
                raise BrowserProblem(f"I could not use that box: {_short(error)}") from None
            if (
                info["type"] == "password"
                or re.search(r"cc-|password|one-time-code", info["autocomplete"])
                or _SECRET.search(info["hints"])
            ):
                raise BrowserProblem("That box is for private details, so please type it yourself.")
            try:
                field.fill(text)
                field.focus()
            except Exception as error:
                raise BrowserProblem(f"I could not type there: {_short(error)}") from None
            return self._enter(page) if submit else "Typed it."

        return self._call(job)

    def _enter(self, page) -> str:
        info = page.evaluate(_ENTER_JS)
        if info["sends"] or _RISKY.search(info["label"]):
            return self._ask(page, "press enter, which may send or submit this,")
        self._act(page, lambda: page.keyboard.press("Enter"))
        return "Pressed enter."

    def press(self, key: str) -> str:
        def job():
            self._pending = None
            page = self._live_page()
            if key == "Enter":
                return self._enter(page)
            page.keyboard.press(key)
            return f"Pressed {key.lower()}."

        return self._call(job)

    # --------------------------------------------------------
    # Moving around
    # --------------------------------------------------------

    def scroll(self, where: str) -> str:
        def job():
            self._live_page().evaluate(_SCROLL_JS, where)
            return f"Scrolled {'to the ' if where in ('top', 'bottom') else ''}{where}."

        return self._call(job)

    def navigate(self, action: str) -> str:
        def job():
            self._pending, self._choices = None, []
            page = self._live_page()
            before = page.url
            move = {"back": page.go_back, "forward": page.go_forward, "refresh": page.reload}[action]
            try:
                if action == "refresh":
                    move(wait_until="domcontentloaded")
                else:
                    # Chrome can restore these pages from memory, and then no
                    # "loaded" event ever comes.
                    move(wait_until="commit", timeout=3000)
            except Exception as error:
                if not re.search("Timeout|ERR_ABORTED", str(error)):
                    raise BrowserProblem(f"I could not do that: {_short(error)}") from None
            if action == "refresh":
                return "Refreshed the page."
            # The address can change slightly after the move itself returns.
            deadline = time.monotonic() + 2
            while page.url == before and time.monotonic() < deadline:
                page.wait_for_timeout(50)
            if page.url == before:
                return f"There is no page to go {action} to."
            return f"Went {action} to {_host(page.url)}."

        return self._call(job)

    def tab(self, action: str, target: str = "") -> str:
        def job():
            self._pending, self._choices = None, []
            page = self._live_page(start=action == "new")
            pages = self._context.pages
            if action == "new":
                if page.url not in BLANK_PAGES:
                    self._new_page()
                self._page.bring_to_front()
                return "Opened a new tab."
            if action == "close":
                if len(pages) == 1:
                    page.close()
                    self._close()
                    return "Closed the last tab."
                index = pages.index(page)
                page.close()
                self._page = self._context.pages[max(0, index - 1)]
                self._page.bring_to_front()
                return f"Closed that tab. Now on {_host(self._page.url)}."
            if action in ("next", "previous"):
                step = 1 if action == "next" else -1
                chosen = pages[(pages.index(page) + step) % len(pages)]
            elif target.isdigit():
                if not 1 <= int(target) <= len(pages):
                    raise BrowserProblem(f"There are only {len(pages)} tabs open.")
                chosen = pages[int(target) - 1]
            else:
                wanted = re.sub(r"[^a-z0-9]", "", target.lower())
                chosen = next((
                    item for item in pages
                    if wanted in re.sub(r"[^a-z0-9]", "", (_host(item.url) + item.title()).lower())
                ), None)
                if chosen is None:
                    raise BrowserProblem(f"No open tab matches {target}.")
            self._page = chosen
            chosen.bring_to_front()
            return f"Switched to {_host(chosen.url)}."

        return self._call(job)

    def describe(self) -> str:
        def job():
            page = self._live_page()
            summary = page.evaluate(_SUMMARY_JS)
            parts = [f"This is {page.title()[:100] or 'an untitled page'} on {_host(page.url)}."]
            if summary["headings"]:
                parts.append("Headings: " + "; ".join(summary["headings"]) + ".")
            if summary["controls"]:
                parts.append("You can click: " + "; ".join(summary["controls"]) + ".")
            return " ".join(parts)

        return self._call(job)

    # --------------------------------------------------------
    # Closing
    # --------------------------------------------------------

    def close_tabs(self) -> str:
        """Close the tabs JARVIS opened, leaving the user's own tabs alone."""

        def job():
            self._live_page()
            for page in list(self._context.pages):
                try:
                    if page in self._own or page.opener() is not None:
                        page.close()
                except Exception:
                    pass
            self._close()
            return "Closed the tabs I opened."

        return self._call(job)

    def close(self) -> None:
        """Let go of the browser. The user's Chrome and its tabs stay open."""
        with self._lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                return
            future: Future = Future()
            self._jobs.put((None, future))
            self._thread = None
        thread.join(timeout=15)


def _host(url: str) -> str:
    match = re.match(r"https?://(?:www\.)?([^/:?#]+)", url)
    return match.group(1) if match else "a blank page"


controller = BrowserController()
