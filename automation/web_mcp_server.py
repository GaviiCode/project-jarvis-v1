from __future__ import annotations

import asyncio
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from ddgs import DDGS

from mcp.server.fastmcp import FastMCP


mcp = FastMCP("JARVIS Web")


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 "
    "(KHTML, like Gecko) "
    "Chrome/142.0.0.0 Safari/537.36"
)

DEFAULT_TIMEOUT = 20.0

MAX_SEARCH_RESULTS = 8
MAX_PAGE_CHARS = 30000


# ============================================================
# HELPERS
# ============================================================

def clean_text(text: str) -> str:

    if not text:
        return ""

    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def extract_page_text(
    html: str,
    url: str,
) -> dict:

    soup = BeautifulSoup(
        html,
        "lxml",
    )

    for element in soup(
        [
            "script",
            "style",
            "noscript",
            "svg",
            "iframe",
        ]
    ):

        element.decompose()

    title = ""

    if soup.title:

        title = clean_text(
            soup.title.get_text(
                " ",
                strip=True,
            )
        )

    description = ""

    meta = soup.find(
        "meta",
        attrs={
            "name": "description"
        },
    )

    if meta:

        description = clean_text(
            meta.get(
                "content",
                "",
            )
        )

    text = clean_text(
        soup.get_text(
            " ",
            strip=True,
        )
    )

    if len(text) > MAX_PAGE_CHARS:

        text = text[
            :MAX_PAGE_CHARS
        ]

        text += (
            "\n\n[Page content truncated.]"
        )

    return {
        "url": url,
        "title": title,
        "description": description,
        "text": text,
    }


# ============================================================
# WEB SEARCH
# ============================================================

@mcp.tool()
def web_search(
    query: str,
    max_results: int = MAX_SEARCH_RESULTS,
) -> str:

    """
    Search the public Internet.

    Use this when the user asks for current information,
    websites, news, facts that may have changed, products,
    documentation, or anything requiring Internet research.
    """

    query = str(
        query
    ).strip()

    if not query:

        return (
            "Search failed: empty query."
        )

    max_results = max(
        1,
        min(
            int(max_results),
            MAX_SEARCH_RESULTS,
        ),
    )

    try:

        results = []

        with DDGS() as search:

            for item in search.text(
                query,
                max_results=max_results,
            ):

                results.append(
                    {
                        "title": item.get(
                            "title",
                            "",
                        ),
                        "url": item.get(
                            "href",
                            "",
                        ),
                        "snippet": item.get(
                            "body",
                            "",
                        ),
                    }
                )

        if not results:

            return (
                f"No web results found for: "
                f"{query}"
            )

        output = [
            f"WEB SEARCH RESULTS FOR: {query}",
            "",
        ]

        for index, result in enumerate(
            results,
            start=1,
        ):

            output.append(
                f"[{index}] "
                f"{result['title']}"
            )

            output.append(
                f"URL: {result['url']}"
            )

            if result["snippet"]:

                output.append(
                    f"Snippet: "
                    f"{result['snippet']}"
                )

            output.append("")

        return "\n".join(
            output
        )

    except Exception as error:

        return (
            "Web search failed: "
            f"{type(error).__name__}: "
            f"{error}"
        )


# ============================================================
# OPEN WEBPAGE
# ============================================================

@mcp.tool()
async def open_webpage(
    url: str,
) -> str:

    """
    Open and read a webpage.

    Use this after web_search when JARVIS needs the actual
    contents of a result rather than only the search snippet.
    """

    url = str(
        url
    ).strip()

    if not url:

        return (
            "Open webpage failed: "
            "empty URL."
        )

    parsed = urlparse(
        url
    )

    if parsed.scheme not in (
        "http",
        "https",
    ):

        return (
            "Only HTTP and HTTPS URLs "
            "can be opened."
        )

    try:

        headers = {
            "User-Agent": USER_AGENT,
            "Accept": (
                "text/html,"
                "application/xhtml+xml,"
                "application/xml;q=0.9,"
                "*/*;q=0.8"
            ),
        }

        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
            headers=headers,
        ) as client:

            response = await client.get(
                url
            )

            response.raise_for_status()

            final_url = str(
                response.url
            )

            content_type = (
                response.headers.get(
                    "content-type",
                    "",
                )
                .lower()
            )

            if (
                "text/html"
                not in content_type
                and "application/xhtml"
                not in content_type
            ):

                return (
                    f"URL: {final_url}\n"
                    f"Content-Type: "
                    f"{content_type}\n\n"
                    "This resource is not an "
                    "HTML webpage."
                )

            page = extract_page_text(
                response.text,
                final_url,
            )

        return (
            f"TITLE: {page['title']}\n"
            f"URL: {page['url']}\n\n"
            f"{page['text']}"
        )

    except httpx.HTTPStatusError as error:

        return (
            "Webpage returned HTTP "
            f"{error.response.status_code}: "
            f"{url}"
        )

    except Exception as error:

        return (
            "Failed to open webpage: "
            f"{type(error).__name__}: "
            f"{error}"
        )


# ============================================================
# EXTRACT LINKS
# ============================================================

@mcp.tool()
async def get_webpage_links(
    url: str,
    max_links: int = 50,
) -> str:

    """
    Retrieve links from a webpage.

    Useful when JARVIS needs to navigate from one page
    to another.
    """

    url = str(
        url
    ).strip()

    if not url:

        return "Empty URL."

    max_links = max(
        1,
        min(
            int(max_links),
            100,
        ),
    )

    parsed = urlparse(
        url
    )

    if parsed.scheme not in (
        "http",
        "https",
    ):

        return (
            "Only HTTP and HTTPS URLs "
            "are supported."
        )

    try:

        headers = {
            "User-Agent": USER_AGENT,
        }

        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=DEFAULT_TIMEOUT,
            headers=headers,
        ) as client:

            response = await client.get(
                url
            )

            response.raise_for_status()

            final_url = str(
                response.url
            )

            soup = BeautifulSoup(
                response.text,
                "lxml",
            )

        links = []

        seen = set()

        for anchor in soup.find_all(
            "a",
            href=True,
        ):

            href = anchor.get(
                "href"
            )

            if not href:
                continue

            absolute = urljoin(
                final_url,
                href,
            )

            parsed_link = urlparse(
                absolute
            )

            if parsed_link.scheme not in (
                "http",
                "https",
            ):
                continue

            if absolute in seen:
                continue

            seen.add(
                absolute
            )

            title = clean_text(
                anchor.get_text(
                    " ",
                    strip=True,
                )
            )

            links.append(
                (
                    title
                    if title
                    else "(no title)",
                    absolute,
                )
            )

            if len(links) >= max_links:
                break

        if not links:

            return (
                f"No links found on "
                f"{final_url}"
            )

        output = [
            f"LINKS FROM: {final_url}",
            "",
        ]

        for index, (
            title,
            link,
        ) in enumerate(
            links,
            start=1,
        ):

            output.append(
                f"[{index}] {title}"
            )

            output.append(
                f"URL: {link}"
            )

        return "\n".join(
            output
        )

    except Exception as error:

        return (
            "Failed to extract links: "
            f"{type(error).__name__}: "
            f"{error}"
        )


# ============================================================
# FETCH RAW TEXT
# ============================================================

@mcp.tool()
async def fetch_url(
    url: str,
) -> str:

    """
    Fetch a URL and return readable webpage text.

    This is useful when the user gives JARVIS a URL directly.
    """

    return await open_webpage(
        url
    )


# ============================================================
# SERVER
# ============================================================

if __name__ == "__main__":

    mcp.run(
        transport="stdio"
    )