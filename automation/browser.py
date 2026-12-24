"""Browser actions that use the operating system's default browser."""

from __future__ import annotations

import webbrowser
import re
from urllib.parse import urlparse

from ddgs import DDGS


def open_default_browser(url: str) -> str:
    """Open an HTTP(S) URL without selecting a browser or install path."""

    value = str(url or "").strip()
    parsed = urlparse(value)

    if parsed.scheme and parsed.scheme not in {"http", "https"}:
        return "Only HTTP and HTTPS URLs can be opened."

    if not parsed.scheme or not parsed.netloc or re.search(r"\s", value):
        if re.match(r"^(?:www\.)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/.*)?$", value):
            value = "https://" + value
            parsed = urlparse(value)
        else:
            try:
                with DDGS() as search:
                    results = list(search.text(value, max_results=1))
                if not results or not results[0].get("href"):
                    return f"I could not find a webpage for: {value}"
                value = str(results[0]["href"])
            except Exception as error:
                return f"I could not find a webpage for {value}: {error}"

    try:
        webbrowser.open_new_tab(value)
        return f"Opened in your default browser: {value}"
    except Exception as error:
        return f"I could not open the default browser: {error}"
