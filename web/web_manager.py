from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from ddgs import DDGS


@dataclass
class WebResult:
    title: str
    url: str
    snippet: str

    def as_dict(self) -> dict[str, str]:
        return {
            "title": self.title,
            "url": self.url,
            "snippet": self.snippet,
        }


class WebManager:
    """
    JARVIS web access layer.

    Provides:
        - web search
        - news search
        - URL extraction
        - lightweight research

    This layer is intentionally independent from the
    Groq/Ollama/Gemini provider system.
    """

    DEFAULT_RESULTS = 5
    MAX_RESULTS = 10
    SEARCH_TIMEOUT = 10

    def __init__(
        self,
        region: str = "in-en",
    ):
        self.region = region
        self.available = False

        try:
            self._ddgs = DDGS(
                timeout=self.SEARCH_TIMEOUT
            )
            self.available = True

        except Exception as error:

            print(
                "[WEB] Failed to initialize search backend:"
                f" {error}"
            )

            self._ddgs = None

    # =========================================================
    # STATUS
    # =========================================================

    def is_ready(self) -> bool:
        return (
            self.available
            and self._ddgs is not None
        )

    # =========================================================
    # SEARCH
    # =========================================================

    def search(
        self,
        query: str,
        max_results: int = DEFAULT_RESULTS,
    ) -> list[WebResult]:

        if not self.is_ready():

            raise RuntimeError(
                "Web search system is not available."
            )

        query = str(query).strip()

        if not query:

            raise ValueError(
                "Search query cannot be empty."
            )

        max_results = max(
            1,
            min(
                int(max_results),
                self.MAX_RESULTS,
            ),
        )

        print(
            "[WEB] Searching:"
            f" {query}"
        )

        try:

            raw_results = self._ddgs.text(
                query,
                region=self.region,
                safesearch="moderate",
                max_results=max_results,
                backend="auto",
            )

        except Exception as error:

            raise RuntimeError(
                f"Web search failed: {error}"
            ) from error

        results = []

        for item in raw_results or []:

            title = str(
                item.get(
                    "title",
                    "",
                )
            ).strip()

            url = str(
                item.get(
                    "href",
                    item.get(
                        "url",
                        "",
                    ),
                )
            ).strip()

            snippet = str(
                item.get(
                    "body",
                    item.get(
                        "snippet",
                        "",
                    ),
                )
            ).strip()

            if not url:
                continue

            results.append(
                WebResult(
                    title=title,
                    url=url,
                    snippet=snippet,
                )
            )

        print(
            "[WEB] Results:"
            f" {len(results)}"
        )

        return results

    # =========================================================
    # NEWS
    # =========================================================

    def search_news(
        self,
        query: str,
        max_results: int = DEFAULT_RESULTS,
    ) -> list[WebResult]:

        if not self.is_ready():

            raise RuntimeError(
                "Web search system is not available."
            )

        query = str(query).strip()

        if not query:

            raise ValueError(
                "News query cannot be empty."
            )

        max_results = max(
            1,
            min(
                int(max_results),
                self.MAX_RESULTS,
            ),
        )

        print(
            "[WEB] Searching news:"
            f" {query}"
        )

        try:

            raw_results = self._ddgs.news(
                query,
                region=self.region,
                safesearch="moderate",
                max_results=max_results,
            )

        except Exception as error:

            raise RuntimeError(
                f"News search failed: {error}"
            ) from error

        results = []

        for item in raw_results or []:

            results.append(
                WebResult(
                    title=str(
                        item.get(
                            "title",
                            "",
                        )
                    ).strip(),

                    url=str(
                        item.get(
                            "url",
                            item.get(
                                "href",
                                "",
                            ),
                        )
                    ).strip(),

                    snippet=str(
                        item.get(
                            "body",
                            item.get(
                                "snippet",
                                "",
                            ),
                        )
                    ).strip(),
                )
            )

        return [
            result
            for result in results
            if result.url
        ]

    # =========================================================
    # OPEN / EXTRACT PAGE
    # =========================================================

    def open_url(
        self,
        url: str,
    ) -> dict[str, Any]:

        if not self.is_ready():

            raise RuntimeError(
                "Web system is not available."
            )

        url = str(url).strip()

        if not url:

            raise ValueError(
                "URL cannot be empty."
            )

        parsed = urlparse(url)

        if parsed.scheme not in (
            "http",
            "https",
        ):

            raise ValueError(
                "Only HTTP and HTTPS URLs are supported."
            )

        print(
            "[WEB] Opening:"
            f" {url}"
        )

        try:

            extracted = self._ddgs.extract(
                url,
                fmt="text_markdown",
            )

        except Exception as error:

            raise RuntimeError(
                f"Failed to read webpage: {error}"
            ) from error

        content = str(
            extracted.get(
                "content",
                "",
            )
        )

        return {
            "url": str(
                extracted.get(
                    "url",
                    url,
                )
            ),
            "content": content,
        }

    # =========================================================
    # FORMAT SEARCH RESULTS
    # =========================================================

    @staticmethod
    def format_results(
        results: list[WebResult],
    ) -> str:

        if not results:

            return (
                "No web results were found."
            )

        lines = [
            "Web search results:"
        ]

        for index, result in enumerate(
            results,
            start=1,
        ):

            lines.append(
                f"\n[{index}] {result.title}"
            )

            lines.append(
                f"URL: {result.url}"
            )

            if result.snippet:

                lines.append(
                    f"Snippet: {result.snippet}"
                )

        return "\n".join(lines)

    # =========================================================
    # RESEARCH
    # =========================================================

    def research(
        self,
        query: str,
        max_results: int = 5,
        pages_to_read: int = 3,
    ) -> dict[str, Any]:

        """
        Basic multi-source research.

        Phase 1 deliberately keeps this lightweight.
        A later phase will let the LLM decide which
        pages to investigate.
        """

        results = self.search(
            query,
            max_results=max_results,
        )

        pages = []

        for result in results[
            :pages_to_read
        ]:

            try:

                page = self.open_url(
                    result.url
                )

                pages.append(
                    {
                        "title": result.title,
                        "url": result.url,
                        "snippet": result.snippet,
                        "content": page.get(
                            "content",
                            "",
                        ),
                    }
                )

            except Exception as error:

                print(
                    "[WEB] Could not read:"
                    f" {result.url}"
                    f" ({error})"
                )

        return {
            "query": query,
            "results": [
                result.as_dict()
                for result in results
            ],
            "pages": pages,
        }