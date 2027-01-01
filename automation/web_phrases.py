"""Understand sentences about websites, pages and the browser window."""

from __future__ import annotations

import re

from automation.browser import is_address, is_known_site, site_key, spoken_address

# Page names that make sense without the word "page" after a site name.
_PAGE_NAMES = (
    r"careers?|jobs|pricing|prices|plans|login|log in|sign in|signup|sign up|contact|contact us|"
    r"about|about us|support|help|docs|documentation|blog|news|faq|downloads?|account|settings|"
    r"cart|orders|issues|pull requests|notifications|trending|subscriptions|history|watch later|"
    r"profile|store|shop|status|privacy policy|terms"
)
_PAGE_WORD = r"(?:web\s?page|page|section|tab|article)"
_ORDINALS = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1,
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
}
_NOT_SITES = re.compile(
    r"(?:sleep|bed|work|hell|standby|stand by|home|school|the next|next|previous|the previous|"
    r"back|forward|mute|silent)\b.*",
    re.IGNORECASE,
)


def tidy(text: str) -> str:
    """Drop politeness and 'in the browser' from the ends of a request."""

    text = re.sub(r"\s+", " ", str(text)).strip().strip("\"'").rstrip(" .,!?;:")
    text = re.sub(r"^(?:please|now|then|and|just)\s+", "", text, flags=re.IGNORECASE)
    ending = re.compile(
        r"[\s,]+(?:please|now|for me|right now|"
        r"(?:in|on|using|with) (?:my |the |a |your )?(?:web )?(?:browser|google chrome|chrome|edge|internet|new tab))$",
        re.IGNORECASE,
    )
    while ending.search(text):
        text = ending.sub("", text)
    return text.rstrip(" .,!?;:")


def _is_site(value: str) -> bool:
    return is_address(value) or is_known_site(value)


def _clean_site(value: str) -> str:
    value = re.sub(r"^(?:the|my)\s+", "", value.strip(), flags=re.IGNORECASE)
    return re.sub(
        r"\s+(?:website|web site|webpage|site|home\s?page|main page)$", "", value, flags=re.IGNORECASE
    ).strip()


def _clean_page(value: str) -> str:
    value = re.sub(r"^(?:the|my|their|its|a)\s+", "", value.strip(), flags=re.IGNORECASE)
    value = re.sub(rf"^{_PAGE_WORD}\s+(?:for|about|on|of|called|named)\s+", "", value, flags=re.IGNORECASE)
    return re.sub(rf"\s+{_PAGE_WORD}$", "", value, flags=re.IGNORECASE).strip()


_READ_PAGE = re.compile(r"^(?:read(?: out)?|extract)\b(?! my\b)", re.IGNORECASE)
_SUMMARIZE_PAGE = re.compile(
    r"^(?:summari[sz]e|sum up|(?:give me |tell me )?(?:a |the )?(?:short |quick |brief )?summary of)\b"
    r"|^what(?:'s| is| does| do)\b.*\b(?:says?|about)$",
    re.IGNORECASE,
)
# These look like web addresses but are far more often files.
_FILE_NAME = re.compile(r"[\w-]+\.(?:md|py|sh|rs)", re.IGNORECASE)


def parse_page_request(text: str) -> dict | None:
    """'summarize example.com/post' -> what to read, and whether to shorten it."""

    text = re.sub(
        r"^(?:(?:can|could|would|will) you\s+)?(?:please\s+)?", "", spoken_address(tidy(text)), flags=re.IGNORECASE
    )
    summarize = bool(_SUMMARIZE_PAGE.match(text))
    if not summarize and not _READ_PAGE.match(text):
        return None
    for word in text.split():
        word = word.strip("\"'<>()[],;:!?").rstrip(".")
        if is_address(word) and not _FILE_NAME.fullmatch(word):
            has_scheme = re.match(r"https?://", word, re.IGNORECASE)
            return {"url": word if has_scheme else "https://" + word, "summarize": summarize}
    return None


def split_target(target: str) -> dict:
    """Split 'the careers page on Stripe' into a site, a page and a search.

    ``url`` is the site (empty means the site that is already open).
    """

    def result(site="", page="", query=""):
        parts = {"url": _clean_site(site)}
        if page and not re.fullmatch(r"home|home\s?page|main|front|website|site", page, re.IGNORECASE):
            parts["page"] = page
        if query:
            parts["query"] = query
        return parts

    target = spoken_address(tidy(target))
    target = re.sub(r"^(?:up\s+)?(?:this\s+)?(?:(?:the\s+)?(?:website|site|link|url)\s+)?", "", target, flags=re.IGNORECASE)
    # "website of Stripe"
    target = re.sub(r"^(?:(?:of|for|called)\s+)", "", target, flags=re.IGNORECASE)

    if is_address(target):
        return {"url": target}

    match = re.fullmatch(
        r"(.+?),?\s+and\s+(?:then\s+)?(?:search|look)(?:\s+(?:up|for))?\s+(.+)", target, re.IGNORECASE
    )
    if match:
        return result(match.group(1), query=match.group(2))

    match = re.fullmatch(
        r"(.+?),?\s+and\s+(?:then\s+)?(?:open|go to|click(?: on)?|show(?: me)?)\s+(.+)", target, re.IGNORECASE
    )
    if match:
        return result(match.group(1), page=_clean_page(match.group(2)))

    # "the careers page on Stripe". Without the word "page" the site must be one
    # we recognise, or "bank of america" would be split.
    for match in re.finditer(r"\s+(?:on|of|in|from|at|for)\s+", target, re.IGNORECASE):
        page, site = target[:match.start()], target[match.end():]
        named_site = re.search(r"\b(?:website|site)$", site, re.IGNORECASE)
        if re.search(rf"\b{_PAGE_WORD}$", page, re.IGNORECASE) or re.search(r"home\s?page$", page, re.IGNORECASE):
            words = page.split()
            # "wikipedia page for Alan Turing" names the site first.
            first = " ".join(words[:-1])
            if _is_site(_clean_site(first)):
                return result(first, page=site)
            if len(words) == 1 or first.lower() == "the":
                # "the page for X on wikipedia": keep looking for the site.
                continue
            return result(site, page=_clean_page(page))
        if _is_site(_clean_site(site)) and not re.fullmatch(r"(?:the\s+)?(?:website|site)", page, re.IGNORECASE):
            return result(site, page=_clean_page(page))
        if named_site and re.fullmatch(rf"(?:the\s+|my\s+)?(?:{_PAGE_NAMES})", page, re.IGNORECASE):
            return result(site, page=_clean_page(page))

    # "GitHub issues page", "Stripe pricing", "YouTube subscriptions"
    bare = re.sub(r"^the\s+", "", target, flags=re.IGNORECASE)
    has_page_word = re.search(rf"\s+{_PAGE_WORD}$", bare, re.IGNORECASE)
    core = _clean_page(bare) if has_page_word else bare
    words = core.split()
    if _is_site(core) or re.search(r"\bhome\s?page$|\b(?:web)?site$", bare, re.IGNORECASE):
        return result(core)
    for count in range(len(words) - 1, 0, -1):
        site, page = " ".join(words[:count]), " ".join(words[count:])
        named_page = re.fullmatch(_PAGE_NAMES, page, re.IGNORECASE)
        if _is_site(site) and (has_page_word or named_page):
            return result(site, page=page)
        if has_page_word and named_page and not re.fullmatch(_PAGE_NAMES, site, re.IGNORECASE):
            return result(site, page=page)
    if has_page_word:
        # "open the pricing page": a page of the site that is already open.
        return result(page=core)
    return result(core)


def has_web_words(text: str) -> bool:
    return bool(re.search(
        r"\b(?:website|web site|webpage|web page|homepage|home page|browser|internet|url|link|page|site)\b"
        r"|https?://|www\.",
        str(text), re.IGNORECASE,
    ))


def is_web_target(target: str) -> bool:
    """True when a request clearly means a website rather than an app or chat."""

    cleaned = tidy(target)
    if has_web_words(target):
        return True
    parts = split_target(cleaned)
    if parts.get("query") or is_address(parts["url"]):
        return True
    return _is_site(parts["url"]) and bool(parts.get("page") or is_known_site(cleaned))


def is_idiom(target: str) -> bool:
    """'go to sleep' and 'go to the next song' are not websites."""

    return bool(_NOT_SITES.fullmatch(tidy(target)))


def parse_site_search(text: str) -> dict | None:
    """'search YouTube for lofi' or 'search for lofi on YouTube'."""

    text = tidy(text)
    match = re.fullmatch(r"search\s+(.+?)\s+for\s+(.+)", text, re.IGNORECASE)
    site, query = (match.group(1), match.group(2)) if match else ("", "")
    if not match:
        match = re.fullmatch(r"(?:search|look)\s+(?:up\s+|for\s+)?(.+)\s+(?:on|in)\s+(.+)", text, re.IGNORECASE)
        if not match:
            return None
        query, site = match.group(1), match.group(2)
    if re.fullmatch(r"(?:this|the)\s+(?:site|website|page)", site, re.IGNORECASE):
        return {"url": "", "query": query}
    site = _clean_site(spoken_address(site))
    # "search Google for X" is answered by JARVIS itself, not opened.
    if not _is_site(site) or site_key(site) in {"google", "browser", "chrome", "spotify", "gmail"}:
        return None
    return {"url": site, "query": query}


def parse_browser_control(
    text: str, is_open: bool = False, recent: bool = False, pending: bool = False
) -> dict | None:
    """Turn a sentence into a browser action, or None if it isn't one.

    Everyday phrases such as "refresh" only count while the browser is open, and
    "yes" only while JARVIS is waiting for an answer.
    """

    text = re.sub(
        r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+", "", str(text).strip(), flags=re.IGNORECASE
    )
    text = re.sub(r"^(?:please\s+)?(?:can|could|would)\s+you\s+", "", text, flags=re.IGNORECASE)
    text = tidy(text)

    def match(pattern):
        return re.fullmatch(pattern, text, re.IGNORECASE)

    def action(name, **arguments):
        return {"action": name, **arguments}

    if pending:
        if match(r"(?:yes|yeah|yep|confirm|go ahead|do it)(?:,? (?:please|go ahead|do it|confirm))?"):
            return action("confirm")
        if match(r"(?:no|nope|cancel|don'?t|stop)(?:,? (?:cancel|don'?t|thanks|thank you))?"):
            return action("decline")

    if match(r"(?:open|make|start)(?: up)? (?:a |another )?new (?:browser )?tab|new tab"):
        return action("tab", tab="new")

    # Clicking and scrolling have no other meaning, so they always count.
    found = match(r"(?:click|press|tap|select)(?: on)?(?: the)? (?:number|option)\s+(\w+)|"
                  r"(?:click|press|tap|select)(?: on)? the (\w+) one")
    if found:
        word = (found.group(1) or found.group(2)).lower()
        number = int(word) if word.isdigit() else _ORDINALS.get(word)
        if number:
            return action("click", target="", position=number)
    if match(r"(?:press|hit)(?: the)? (?:enter|return)(?: key)?"):
        return action("press", key="Enter")
    if is_open and match(r"(?:press|hit)(?: the)? escape(?: key)?"):
        return action("press", key="Escape")
    found = match(r"(?:click|tap)(?: on)?\s+(?:the\s+)?(.+)") or (
        is_open and match(r"(?:press|select)(?: on)?\s+(?:the\s+)?(.+?)\s+(?:button|link|tab|option)")
    )
    if found:
        target = re.sub(r"\s+(?:button|link|icon|menu item)$", "", found.group(1), flags=re.IGNORECASE)
        position = None
        ordinal = re.match(r"(first|second|third|fourth|fifth|last)\s+(.+)", target, re.IGNORECASE)
        if ordinal:
            position, target = _ORDINALS[ordinal.group(1).lower()], ordinal.group(2)
        return action("click", target=target.strip("\"'"), position=position)
    found = match(r"scroll(?: the page)?(?: (?:all the way|back))?(?: to(?: the)?)?(?: (up|down|top|bottom))?(?: (?:of )?(?:the |this )?page)?(?: a (?:bit|little))?")
    if found:
        return action("scroll", where=(found.group(1) or "down").lower())

    if not is_open:
        return None

    submit = r"(?P<submit>\s+and\s+(?:then\s+)?(?:press|hit)\s+(?:enter|return))?"
    found = (
        match(rf"(?:type|enter|write)\s+(?P<text>.+?)\s+(?:in|into)\s+(?:the\s+)?(?P<field>.+?(?:field|box|bar|input)|search|email|username|name|message|subject){submit}")
        or match(rf"type\s+(?P<text>.+?){submit}")
    )
    if found:
        values = found.groupdict()
        return action("type", text=values["text"].strip("\"'"), target=values.get("field") or "",
                      submit=bool(values["submit"]))
    found = match(r"fill(?: in)? (?:the )?(.+?) (?:with|as) (.+)")
    if found:
        return action("type", text=found.group(2), target=found.group(1), submit=False)

    if match(r"(?:go )?back (?:a|one|to the (?:previous|last)) page|(?:go to the )?previous page") or (
        recent and match(r"go back")
    ):
        return action("navigate", move="back")
    if match(r"(?:go )?forward(?: (?:a|one) page)?|(?:go to the )?next page in history"):
        return action("navigate", move="forward")
    if match(r"(?:refresh|reload)(?: (?:the|this) (?:page|site|website|tab))?"):
        return action("navigate", move="refresh")

    if match(r"close (?:the|this|that|current|the current) (?:browser )?(?:tab|page|website|site)|close tab"):
        return action("tab", tab="close")
    if match(r"close (?:the |your )?(?:browser|browser window)"):
        return action("close")
    found = match(r"(?:go to|switch to)?\s*(?:the )?(next|previous) tab")
    if found:
        return action("tab", tab=found.group(1).lower())
    found = match(r"(?:go to|switch to|show(?: me)?) tab(?: number)? (\w+)") or match(
        r"(?:go to|switch to|show(?: me)?) (?:the )?(.+?) tab"
    )
    if found:
        word = found.group(1)
        number = _ORDINALS.get(word.lower())
        return action("tab", tab="switch", target=str(number) if number and number > 0 else word)

    if match(r"(?:what'?s|what is) (?:on|in) (?:this|the|that) (?:web)?(?:page|site|website|tab)|"
             r"(?:describe|read out) (?:this|the) (?:web)?page|what page (?:is this|am i on|are we on)|"
             r"what can i click(?: on)?(?: here)?"):
        return action("describe")
    return None
