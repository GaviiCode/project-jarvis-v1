"""Website and browser commands shared by voice, text chat and the terminal."""

from __future__ import annotations

import os
import re
import shutil
import subprocess

from automation import app_launcher, browser, page_reader, youtube
from automation.browser_control import (
    BrowserProblem,
    BrowserUnavailable,
    browser_settings,
    controller,
)

OPEN_TOOLS = {"open", "open_in_browser", "openbrowser"}
CONTROL_TOOL = "browser_control"
READ_TOOL = "read_page"

# Things on this PC that have no website to fall back to.
_LOCAL_ONLY = re.compile(
    r"\b(?:folders?|files?|drive [a-z]|[a-z] drive|recycle bin|task manager|control panel|"
    r"settings|downloads|documents|pictures|desktop|device manager|registry)\b"
    r"|\.(?:txt|pdf|docx?|xlsx?|pptx?|csv|png|jpe?g|mp[34]|exe|zip)$",
    re.IGNORECASE,
)


def is_web_action(server, tool) -> bool:
    """True for web tools handled here instead of by an MCP server."""

    return (
        str(server or "").strip().lower() == "web"
        and str(tool or "").strip().lower() in OPEN_TOOLS | {CONTROL_TOOL, READ_TOOL}
    )


def shows_page_text(tool, arguments) -> bool:
    """True when the reply quotes a web page.

    Those replies stay out of the chat history, which is sent to the AI
    provider, so a page can't slip instructions into it.
    """

    return str(tool).strip().lower() in (CONTROL_TOOL, READ_TOOL)


def handle_web_action(tool, arguments) -> str:
    """Run a web command and return the sentence to say."""

    arguments = arguments if isinstance(arguments, dict) else {}
    try:
        if str(tool).strip().lower() == CONTROL_TOOL:
            return _control(arguments)
        if str(tool).strip().lower() == READ_TOOL:
            return _read(arguments)
        return open_target(
            str(arguments.get("url") or ""),
            str(arguments.get("page") or ""),
            str(arguments.get("query") or ""),
        )
    except (BrowserProblem, BrowserUnavailable, page_reader.PageProblem, ValueError) as error:
        return str(error)
    except Exception as error:
        print(f"[BROWSER] {type(error).__name__}: {error}")
        return "Something went wrong in the browser. Please try again."


def _read(arguments: dict) -> str:
    url = str(arguments.get("url") or "")
    if arguments.get("summarize"):
        return page_reader.summarize(url)
    page = page_reader.read(url)
    return f"{page.title}\n\n{page.text}".strip()


def _control(arguments: dict) -> str:
    action = arguments.get("action")
    if action == "youtube":
        return _youtube(arguments)
    if action == "click":
        return controller.click(str(arguments.get("target") or ""), arguments.get("position"))
    if action == "type":
        return controller.type_text(
            str(arguments.get("text") or ""), str(arguments.get("target") or ""), bool(arguments.get("submit"))
        )
    if action == "press":
        return controller.press(arguments["key"])
    if action == "scroll":
        return controller.scroll(arguments["where"])
    if action == "navigate":
        return controller.navigate(arguments["move"])
    if action == "tab":
        return controller.tab(arguments["tab"], str(arguments.get("target") or ""))
    if action == "describe":
        return controller.describe()
    if action == "confirm":
        return controller.confirm()
    if action == "decline":
        return controller.decline()
    if action == "close":
        return controller.close_tabs()
    return "I don't know how to do that in the browser."


def _youtube(arguments: dict) -> str:
    try:
        return youtube.run(controller, arguments)
    except BrowserUnavailable:
        wanted = arguments.get("query") or " ".join(
            str(arguments[name]) for name in ("title", "channel") if arguments.get(name)
        )
        if not wanted:
            raise
        # Without control, showing the results is the most that can be done.
        _open_normally(browser.site_search_url(youtube.HOME, wanted))
        return _uncontrolled(f"Here are the YouTube results for {wanted}.")


def _chrome_path() -> str | None:
    folders = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    candidates = [os.path.join(folder, r"Google\Chrome\Application\chrome.exe") for folder in folders if folder]
    return next((path for path in candidates if os.path.isfile(path)), None) or shutil.which("chrome.exe")


def _open_normally(url: str) -> None:
    """Open an address in the user's Chrome profile without controlling it."""

    chrome = _chrome_path()
    if chrome:
        try:
            subprocess.Popen([chrome, f"--profile-directory={browser_settings()[1]}", url])
            return
        except OSError as error:
            print(f"[BROWSER] Could not start Chrome: {error}")
    browser.webbrowser.open_new_tab(url)


def _show(url: str, new_tab: bool = True) -> tuple[bool, int]:
    """Open an address. Returns (JARVIS controls it, HTTP status)."""

    try:
        return True, controller.open(url, new_tab=new_tab)
    except BrowserUnavailable:
        _open_normally(url)
        return False, 0


def _uncontrolled(message: str) -> str:
    return f"{message} I can't click or type there yet. {controller.problem}".strip()


def open_target(site: str, page: str = "", query: str = "") -> str:
    """Open a site, a page inside it, or a search on it."""

    already_open = not site.strip()
    if already_open:
        site_url = controller.current_url()
        if not site_url.startswith("http"):
            what = f"the {page} page" if page else "that"
            return f"Which website should I open {what} on?"
        found = True
    else:
        site_url, found = browser.resolve_site(site)

    name = browser.host_of(site_url)
    if not found:
        wanted = " ".join(part for part in (site, page, query) if part)
        controlled, _ = _show(browser.search_page_url(wanted))
        message = f"I couldn't find a website called {site}, so I searched for it."
        return message if controlled else _uncontrolled(message)

    if query:
        controlled, _ = _show(browser.site_search_url(site_url, query), new_tab=not already_open)
        message = f"Here are the results for {query} on {name}."
        return message if controlled else _uncontrolled(message)

    if page:
        return _open_page(site_url, name, page, already_open)

    controlled, status = _show(site_url)
    message = f"Opened {name}."
    if status in (404, 410):
        message = f"I opened {name}, but it says that page doesn't exist."
    elif status >= 500:
        message = f"I opened {name}, but the site is having problems."
    return message if controlled else _uncontrolled(message)


def _open_page(site_url: str, name: str, page: str, already_open: bool) -> str:
    success = f"Opened {page} on {name}."

    known = browser.known_page(site_url, page)
    if known:
        controlled, _ = _show(known, new_tab=not already_open)
        return success if controlled else _uncontrolled(success)

    # An encyclopedia's own search goes straight to the matching article.
    if browser.domain_of(site_url) == "wikipedia.org":
        controlled, _ = _show(browser.site_search_url(site_url, page), new_tab=not already_open)
        return success if controlled else _uncontrolled(success)

    if not controller.connect():
        # Without control there is no replacing a tab, so open just one.
        target = browser.search_site_page(site_url, page)
        _open_normally(target or site_url)
        return _uncontrolled(success if target else f"I opened {name}, but couldn't find a {page} page.")

    if not already_open:
        _show(site_url)
    target = browser.match_link(controller.links(), page)
    if target and _show(target, new_tab=False)[1] < 400:
        return success

    target = browser.search_site_page(site_url, page)
    if target:
        if _show(target, new_tab=False)[1] < 400:
            return success
        if not already_open:
            _show(site_url, new_tab=False)

    if already_open:
        return f"I couldn't find a {page} page on {name}."
    return f"I opened {name}, but couldn't find a {page} page."


def open_app_or_site(name: str, kind: str = "any") -> str:
    """Open an installed app, or the website of that name when there is none.

    ``kind`` is "app" when the user said "app", "launch" for "launch X" and
    "any" for a plain "open X".
    """

    opened = app_launcher.try_launch(name, loose=kind != "any")
    if opened:
        return opened
    if kind == "app" or _LOCAL_ONLY.search(name):
        return app_launcher.not_found(name)
    return handle_web_action("open_in_browser", {"url": name})


def shutdown() -> None:
    controller.close()
