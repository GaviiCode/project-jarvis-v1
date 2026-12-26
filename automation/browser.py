"""Turn spoken or typed site names into real web addresses."""

from __future__ import annotations

import re
import webbrowser
from urllib.parse import quote_plus, urljoin, urlparse

import httpx
from ddgs import DDGS


WEBSITE_ALIASES = {
    "spotify": "https://open.spotify.com",
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "wikipedia": "https://www.wikipedia.org",
    "gmail": "https://mail.google.com",
    "gmail inbox": "https://mail.google.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "reddit": "https://www.reddit.com",
    "linkedin": "https://www.linkedin.com",
    "browser": "https://www.google.com",
    "chrome": "https://www.google.com",
    "youtube music": "https://music.youtube.com",
    "youtube studio": "https://studio.youtube.com",
    "google maps": "https://www.google.com/maps",
    "google drive": "https://drive.google.com",
    "google docs": "https://docs.google.com/document",
    "google sheets": "https://docs.google.com/spreadsheets",
    "google slides": "https://docs.google.com/presentation",
    "google calendar": "https://calendar.google.com",
    "google photos": "https://photos.google.com",
    "google translate": "https://translate.google.com",
    "google news": "https://news.google.com",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com",
    "amazon india": "https://www.amazon.in",
    "prime video": "https://www.primevideo.com",
    "flipkart": "https://www.flipkart.com",
    "ebay": "https://www.ebay.com",
    "github": "https://github.com",
    "gitlab": "https://gitlab.com",
    "stack overflow": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "tiktok": "https://www.tiktok.com",
    "pinterest": "https://www.pinterest.com",
    "twitch": "https://www.twitch.tv",
    "discord": "https://discord.com/app",
    "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    "telegram": "https://web.telegram.org",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "gemini": "https://gemini.google.com",
    "openai": "https://openai.com",
    "notion": "https://www.notion.com",
    "canva": "https://www.canva.com",
    "figma": "https://www.figma.com",
    "outlook": "https://outlook.live.com",
    "bing": "https://www.bing.com",
    "duckduckgo": "https://duckduckgo.com",
    "imdb": "https://www.imdb.com",
    "bbc": "https://www.bbc.com",
    "new york times": "https://www.nytimes.com",
}

# Pages people ask for by name whose address is fixed.
KNOWN_PAGES = {
    "github.com": {
        "issues": "/issues",
        "pull requests": "/pulls",
        "notifications": "/notifications",
        "trending": "/trending",
        "settings": "/settings/profile",
    },
    "youtube.com": {
        "subscriptions": "/feed/subscriptions",
        "history": "/feed/history",
        "watch later": "/playlist?list=WL",
        "liked videos": "/playlist?list=LL",
        "shorts": "/shorts",
    },
}

SEARCH_URLS = {
    "youtube.com": "https://www.youtube.com/results?search_query={}",
    "google.com": "https://www.google.com/search?q={}",
    "wikipedia.org": "https://en.wikipedia.org/w/index.php?search={}",
    "reddit.com": "https://www.reddit.com/search/?q={}",
    "github.com": "https://github.com/search?q={}",
    "ebay.com": "https://www.ebay.com/sch/i.html?_nkw={}",
    "flipkart.com": "https://www.flipkart.com/search?q={}",
    "stackoverflow.com": "https://stackoverflow.com/search?q={}",
    "x.com": "https://x.com/search?q={}",
    "bing.com": "https://www.bing.com/search?q={}",
    "duckduckgo.com": "https://duckduckgo.com/?q={}",
    "imdb.com": "https://www.imdb.com/find/?q={}",
    "netflix.com": "https://www.netflix.com/search?q={}",
    "twitch.tv": "https://www.twitch.tv/search?term={}",
    "pinterest.com": "https://www.pinterest.com/search/pins/?q={}",
    "spotify.com": "https://open.spotify.com/search/{}",
}

# "report.pdf" and "node.js" look like domains but are not websites.
_FILE_ENDINGS = {
    "txt", "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "json",
    "xml", "html", "htm", "js", "ts", "css", "exe", "msi", "bat", "ps1", "png",
    "jpg", "jpeg", "gif", "mp3", "mp4", "wav", "mkv", "rar", "7z", "log", "ini",
}
_DOMAIN = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?P<ending>[a-z]{2,})(?::\d+)?(?:[/?#]\S*)?",
    re.IGNORECASE,
)
_LOCAL = re.compile(
    r"(?:localhost|\d{1,3}(?:\.\d{1,3}){3})(?::\d+)?(?:[/?#]\S*)?", re.IGNORECASE
)
_SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu", "nic"}
_SAME_MEANING = (
    {"career", "job"},
    {"pricing", "price", "plan"},
    {"login", "signin"},
    {"signup", "register", "join"},
    {"doc", "documentation"},
    {"help", "support", "faq"},
    {"cart", "basket", "bag"},
    {"new", "newsroom", "press"},
)
_FILLER = {"the", "a", "an", "of", "for", "to", "my", "our", "and", "us", "page", "section"}


def spoken_address(value: str) -> str:
    """'github dot com slash torvalds' -> 'github.com/torvalds'."""

    value = re.sub(r"\s+dot\s+", ".", value, flags=re.IGNORECASE)
    if "." in value:
        value = re.sub(r"\s+(?:forward\s+)?slash\s+", "/", value, flags=re.IGNORECASE)
    return value


def is_address(value: str) -> bool:
    """True for something that is already a web address, with or without https."""

    value = value.strip()
    if re.match(r"https?://", value, re.IGNORECASE):
        return " " not in value
    if _LOCAL.fullmatch(value):
        return True
    match = _DOMAIN.fullmatch(value)
    return bool(match and match.group("ending").lower() not in _FILE_ENDINGS)


def site_key(value: str) -> str:
    """The plain name used for alias lookup."""

    value = re.sub(r"[^a-z0-9]+", " ", str(value).lower())
    value = re.sub(r"\b(?:the|website|webpage|web site|site|homepage|home page)\b", " ", value)
    return re.sub(r"^my ", "", re.sub(r"\s+", " ", value).strip())


def is_known_site(value: str) -> bool:
    return site_key(value) in WEBSITE_ALIASES


def host_of(url: str) -> str:
    return re.sub(r"^www\.", "", (urlparse(url).hostname or "").lower())


def domain_of(url: str) -> str:
    """'https://en.wikipedia.org/x' -> 'wikipedia.org'."""

    labels = host_of(url).split(".")
    if len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _usable(url: str) -> bool:
    """Search engines sometimes return their own redirect links; skip those."""

    parsed = urlparse(str(url or ""))
    return (
        parsed.scheme in {"http", "https"}
        and "." in (parsed.hostname or "")
        and domain_of(url) not in {"duckduckgo.com", "bing.com"}
    )


def search_web(query: str, max_results: int = 8) -> list[dict]:
    """Search results with real links only. An empty list means nothing was found."""

    try:
        with DDGS() as search:
            results = list(search.text(query, max_results=max_results))
    except Exception as error:
        print(f"[BROWSER] Search failed: {error}")
        return []
    return [item for item in results if _usable(item.get("href"))]


def _site_score(name: str, url: str) -> int:
    compact = name.replace(" ", "")
    host, domain = host_of(url), domain_of(url)
    label = domain.split(".")[0].replace("-", "")
    direct = host == domain
    if label == compact:
        return 5 if direct else 4
    if len(compact) > 2 and label.startswith(compact):
        return 3 if direct else 2
    if all(word in host for word in name.split()):
        return 1
    return 0


def _dot_com(name: str) -> str | None:
    """Last resort for a one-word name: its .com address, if a site answers there."""

    if not re.fullmatch(r"[a-z0-9]{3,}", name):
        return None
    url = f"https://www.{name}.com/"
    try:
        # Any answer will do; many sites refuse requests that aren't from a browser.
        httpx.get(url, timeout=5, follow_redirects=True)
    except httpx.HTTPError:
        return None
    return url


def find_site(name: str) -> str | None:
    """Find the homepage of a site we have no fixed address for."""

    key = site_key(name)
    if not key:
        return None
    official = search_web(f"{key} official website")
    # The search service often returns nothing for a query that worked a moment
    # ago, so an empty or poor answer gets another try.
    for query in (None, key, f"{key} official website"):
        results = search_web(query) if query else official
        if results:
            best = max(results, key=lambda item: _site_score(key, item["href"]))["href"]
            if _site_score(key, best):
                parsed = urlparse(best)
                return f"{parsed.scheme}://{parsed.netloc}/"
        if official and query is None:
            # Names such as "the times of india" need not appear in the address.
            return official[0]["href"]
    return _dot_com(key)


def search_page_url(query: str) -> str:
    return SEARCH_URLS["google.com"].format(quote_plus(query))


def resolve_site(value: str) -> tuple[str, bool]:
    """Return (address, found). When not found, the address is a search page."""

    value = str(value or "").strip()
    # Providers sometimes wrap a URL in Markdown.
    markdown_url = re.search(r"\]\((https?://[^)\s]+)\)", value, re.IGNORECASE)
    if markdown_url:
        value = markdown_url.group(1)
    value = spoken_address(value)
    if not value:
        raise ValueError("Tell me which website to open.")

    # "https://youtube" is a name with a prefix stuck on, not an address.
    bare = re.fullmatch(r"https?://([^/.:\s]+)/?", value, re.IGNORECASE)
    if bare and bare.group(1).lower() != "localhost":
        value = bare.group(1)

    if is_address(value):
        if re.match(r"https?://", value, re.IGNORECASE):
            return value, True
        return ("http://" if _LOCAL.fullmatch(value) else "https://") + value, True

    if re.match(r"[a-z][a-z0-9+.-]*:(?://|\S)", value, re.IGNORECASE):
        raise ValueError("Only HTTP and HTTPS URLs can be opened.")

    key = site_key(value)
    if key in WEBSITE_ALIASES:
        return WEBSITE_ALIASES[key], True

    found = find_site(value)
    return (found, True) if found else (search_page_url(value), False)


def resolve_browser_url(url: str) -> str:
    """Resolve a URL or natural website request to a real HTTP(S) URL."""

    return resolve_site(url)[0]


# ------------------------------------------------------------
# Pages inside a site
# ------------------------------------------------------------

def _words(text: str) -> set[str]:
    text = re.sub(r"\b(log|sign)[\s-]+(in|up)\b", r"\1\2", str(text).lower())
    words = set()
    for word in re.findall(r"[a-z0-9]+", text):
        if word in _FILLER:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.add(word)
    return words


def _has_word(word: str, words: set[str]) -> bool:
    return word in words or any(word in group and group & words for group in _SAME_MEANING)


def match_link(links: list[tuple[str, str]], page: str) -> str | None:
    """Pick the link whose text, or else address, best fits the page asked for."""

    wanted = _words(page)
    if not wanted:
        return None
    best_score, best_url = 0, None
    for text, url in links:
        if not _usable(url):
            continue
        text_words = _words(text)
        path_words = _words(urlparse(url).path)
        if text_words == wanted:
            score = 100
        elif all(_has_word(word, text_words) for word in wanted):
            score = 80 - min(len(text_words), 60)
        elif all(_has_word(word, path_words) for word in wanted):
            score = 50 - min(len(path_words) * 3, 40)
        else:
            continue
        # Long headlines that merely mention the word are poor matches.
        if len(text_words) > len(wanted) + 5:
            score -= 30
        if score > best_score:
            best_score, best_url = score, url
    return best_url


def known_page(site_url: str, page: str) -> str | None:
    """Addresses that need no lookup: fixed pages, subreddits and paths."""

    page = page.strip()
    if re.fullmatch(r"(?:r|u|user)/[\w-]+", page, re.IGNORECASE) and domain_of(site_url) == "reddit.com":
        return urljoin(site_url, "/" + page)
    if re.fullmatch(r"/\S+", page):
        return urljoin(site_url, page)
    path = KNOWN_PAGES.get(domain_of(site_url), {}).get(site_key(page))
    return urljoin(site_url, path) if path else None


def search_site_page(site_url: str, page: str) -> str | None:
    """Find a page with a search limited to one site."""

    domain = domain_of(site_url)
    results = [
        item for item in search_web(f"site:{domain} {page}")
        if domain_of(item["href"]) == domain
    ]
    links = [(item.get("title", ""), item["href"]) for item in results]
    return match_link(links, page) or (links[0][1] if links else None)


def site_search_url(site_url: str, query: str) -> str:
    """Results page for a query on one site."""

    domain = domain_of(site_url)
    if domain.startswith("amazon."):
        return f"https://www.{domain}/s?k={quote_plus(query)}"
    template = SEARCH_URLS.get(domain)
    if template:
        encoded = quote_plus(query)
        return template.format(encoded.replace("+", "%20") if domain == "spotify.com" else encoded)
    return search_page_url(f"site:{domain} {query}")


def open_default_browser(url: str) -> str:
    """Open an address in the everyday browser, which JARVIS cannot control."""

    try:
        value = resolve_browser_url(url)
        webbrowser.open_new_tab(value)
        return f"Opened in your default browser: {value}"
    except Exception as error:
        return f"I could not open the default browser: {error}"
