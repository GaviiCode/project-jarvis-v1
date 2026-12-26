"""Browser actions that use the operating system's default browser."""

from __future__ import annotations

import webbrowser
import re
from urllib.parse import urlparse

from ddgs import DDGS


WEBSITE_ALIASES = {
    "spotify": "https://open.spotify.com",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "wikipedia": "https://www.wikipedia.org",
    "gmail": "https://mail.google.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "reddit": "https://www.reddit.com",
    "linkedin": "https://www.linkedin.com",
}


def resolve_browser_url(url: str) -> str:
    """Resolve a URL or natural website request to a real HTTP(S) URL."""

    value = str(url or "").strip()

    # Providers sometimes wrap a URL in Markdown before returning it from an
    # intent/tool call. Strip that presentation layer before browser routing.
    markdown_url = re.search(
        r"\]\((https?://[^)\s]+)\)",
        value,
        re.IGNORECASE,
    )
    if markdown_url:
        value = markdown_url.group(1)

    parsed = urlparse(value)

    if parsed.scheme and parsed.scheme not in {"http", "https"}:
        raise ValueError("Only HTTP and HTTPS URLs can be opened.")

    # Common service names should open their actual homepages instead of being
    # sent to a search engine as a literal query such as ``spotify/``.
    alias_key = re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
    alias_key = re.sub(
        r"\b(the|website|webpage|site|homepage|home page)\b",
        " ",
        alias_key,
    )
    alias_key = re.sub(r"\s+", " ", alias_key).strip()
    if alias_key in WEBSITE_ALIASES:
        return WEBSITE_ALIASES[alias_key]

    if not parsed.scheme or not parsed.netloc or re.search(r"\s", value):
        if re.match(r"^(?:www\.)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/.*)?$", value):
            value = "https://" + value
            parsed = urlparse(value)
        else:
            try:
                with DDGS() as search:
                    results = list(search.text(value, max_results=1))
                if not results or not results[0].get("href"):
                    raise LookupError(f"I could not find a webpage for: {value}")
                value = str(results[0]["href"])
            except Exception as error:
                if isinstance(error, LookupError):
                    raise
                raise RuntimeError(f"I could not find a webpage for {value}: {error}")

    return value


def open_default_browser(url: str) -> str:
    """Open an HTTP(S) URL without selecting a browser or install path."""

    try:
        value = resolve_browser_url(url)
        webbrowser.open_new_tab(value)
        return f"Opened in your default browser: {value}"
    except Exception as error:
        return f"I could not open the default browser: {error}"
