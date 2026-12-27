"""Understand sentences about YouTube: searching, picking a video and the player."""

from __future__ import annotations

import re

from automation.web_phrases import _ORDINALS, parse_site_search, tidy

_VIDEO = r"(?:videos?(?! games?\b| calls?\b)|clips?|vlogs?|shorts?|livestreams?|trailers?|episodes?)"
_IT = r"(?: (?:the|this|that|my|current))*(?: youtube)?(?: (?:video|clip|short|player|it|this|that|one))?"
_VOLUME = r"(?:(?:the|its|youtube|youtube's|video|video's) )*(?:volume|sound|audio)"
_PERCENT = r"(?: ?%| percent)?"
_HOW = r"(?P<how>a (?:little )?bit|a little|slightly|a lot|much|more|some more)"
_NUMBER = (
    r"(?:\d+(?:\.\d+)?|a|an|one|two|three|four|five|ten|fifteen|twenty|thirty|forty|fifty|sixty|half an?)"
)
_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "half a": 0.5, "half an": 0.5,
}
_ORDINAL = r"(first|second|third|fourth|fifth|last|\d+(?:st|nd|rd|th))"

# Requests that name somewhere else to look or play.
_ELSEWHERE = re.compile(
    r"\bspotify\b|\.(?:mp4|mkv|avi|mov|mp3)\b|"
    r"\b(?:on|in|from|with|using) (?:my |the |this )?(?:desktop|pc|computer|laptop|folder|downloads?|documents?|"
    r"drive|vlc|netflix|prime(?: video)?|amazon|hotstar|disney(?: plus)?|twitch|vimeo|facebook|instagram|tiktok|"
    r"google|bing|web|internet|wikipedia|reddit|gmail|e-?mails?|inbox)$",
    re.IGNORECASE,
)
_NOT_YOUTUBE_SEARCH = re.compile(
    r"(?:(?:my|the|in|through) )*(?:web|internet|google|bing|gmail|e-?mails?|inbox|memory|memories|notes|files?|"
    r"folders?|pc|computer|calendar|reminders?|wikipedia|reddit|amazon)\b.*|.*\bonline",
    re.IGNORECASE,
)
_MUSIC = re.compile(r"\b(?:songs?|music|tracks?|albums?|playlists?)\b", re.IGNORECASE)


def _number(word: str) -> float:
    word = word.lower()
    return _NUMBERS[word] if word in _NUMBERS else float(word)


def _position(word: str) -> int | None:
    word = word.lower()
    digits = re.match(r"\d+", word)
    return int(digits.group()) if digits else _ORDINALS.get(word)


def parse_youtube(text: str, on_youtube: bool = False) -> dict | None:
    """Turn a sentence into a YouTube action, or None if it isn't one.

    ``on_youtube`` means YouTube is the page JARVIS has open. Short commands such
    as "pause" and "search mrbeast" only count then; otherwise the sentence has
    to mention YouTube or a video.
    """

    text = re.sub(
        r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+", "", str(text).strip(), flags=re.IGNORECASE
    )
    text = re.sub(r"^(?:please\s+)?(?:can|could|would|will)\s+you\s+", "", text, flags=re.IGNORECASE)
    text = tidy(text).replace("’", "'")

    whole = text
    text = re.sub(r"^(?:open|go to|on|in)(?: up)? youtube,?(?: and)?(?: then)? "
                  r"(?=(?:play|watch|search|find|pause|mute|put on)\b)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+(?:on|in|from) (?:the )?youtube$", "", text, flags=re.IGNORECASE)
    named = text != whole

    command = _player(text)
    if command:
        mentions = named or re.search(rf"\byoutube\b|\b{_VIDEO}\b", text, re.IGNORECASE)
        return {"action": "youtube", **command} if on_youtube or mentions else None

    command = _search(text, on_youtube, named) or _pick(text, on_youtube, named)
    return {"action": "youtube", **command} if command else None


# ------------------------------------------------------------
# The player
# ------------------------------------------------------------

def _player(text: str) -> dict | None:
    def match(pattern):
        return re.fullmatch(pattern, text, re.IGNORECASE)

    if match(rf"(?:pause|(?:stop|freeze)(?= .*(?:video|youtube|playing|clip|short))){_IT}(?: playing)?"):
        return {"do": "pause"}
    if match(rf"(?:resume|unpause|continue|play|start)(?: playing| watching)?{_IT}(?: again)?") and not match("start.{0,6}"):
        return {"do": "resume"}

    # "maximise the video", "make it full screen", "exit full screen"
    full = r"full[- ]?screen"
    if match(rf"(?:exit|leave|close|stop|cancel|end|disable|turn off|get out of|minimi[sz]e|come out of)"
             rf"{_IT}(?: from)? {full}(?: mode)?|{full}(?: mode)? off|minimi[sz]e{_IT}(?<=video)"):
        return {"do": "fullscreen", "on": False}
    if match(rf"(?:(?:make|put|go|enter|open|play|set|switch|turn|view|watch|show|enable|use) )?"
             rf"(?:(?:to|the|this|it|that|video|youtube|in|on|into|a|player) )*{full}"
             rf"(?: (?:mode|on|the|this|that|video|it|youtube|player))*|maximi[sz]e{_IT}(?<=video)"):
        return {"do": "fullscreen", "on": True}

    if match(rf"mute{_IT}|mute {_VOLUME}|turn (?:off {_VOLUME}|{_VOLUME} off)"):
        return {"do": "mute", "on": True}
    if match(rf"unmute{_IT}|unmute {_VOLUME}|turn (?:on {_VOLUME}|{_VOLUME} on)"):
        return {"do": "mute", "on": False}

    found = match(rf"(?:(?:set|change|put|turn|make|increase|decrease|raise|lower|reduce|bring) )?"
                  rf"(?:up |down )?{_VOLUME}(?: up| down)?(?: to| at)? (?P<level>\d+|full|max(?:imum)?|half|min(?:imum)?)"
                  rf"{_PERCENT}(?: volume)?|(?P<alone>full|max(?:imum)?|half) volume")
    if found:
        level = (found.group("level") or found.group("alone")).lower()
        named = {"full": 100, "half": 50}
        value = int(level) if level.isdigit() else named.get(level, 100 if level.startswith("max") else 5)
        return {"do": "volume", "level": min(100, value)}

    by = rf"(?: by (?P<by>\d+){_PERCENT})?(?: {_HOW})?"
    for direction, verbs, word, alone in (
        (1, r"increase|raise|turn up|boost|bump up|crank up|bring up", "up", r"louder"),
        (-1, r"decrease|lower|reduce|turn down|drop|bring down", "down", r"quieter|softer"),
    ):
        found = (
            match(rf"(?:{verbs}) {_VOLUME}{by}")
            or match(rf"(?:turn |bring )?(?:{_VOLUME}|it|the video|this) {word}{by}")
            or match(rf"(?:turn |put )?{word} {_VOLUME}{by}")
            or match(rf"(?:make (?:it|the video|this) )?(?:{_HOW} )?(?:{alone})")
        )
        if found:
            groups = found.groupdict()
            how = groups.get("how") or ""
            step = int(groups.get("by") or 0) or (5 if re.search("bit|little|slight", how, re.I)
                                                  else 25 if re.search("lot|much", how, re.I) else 10)
            return {"do": "volume", "change": direction * step}

    if match(r"skip(?: (?:the|this|that|these))? (?:ads?|adverts?|advertisements?|commercials?)"):
        return {"do": "skip_ad"}
    if match("skip"):
        return {"do": "skip"}
    if match(rf"next|(?:(?:play|go to|skip to|watch|open) )?(?:the )?next (?:{_VIDEO}|one)|"
             rf"skip (?:the|this|that|to the next) (?:{_VIDEO}|one)"):
        return {"do": "next"}
    if match(rf"(?:(?:play|go to|go back to|watch|open) )?(?:the )?previous (?:{_VIDEO}|one)|"
             rf"go back to the last {_VIDEO}"):
        return {"do": "previous"}

    if match(rf"(?:restart|replay){_IT}|(?:start|play){_IT} (?:over|from the (?:beginning|start))|start over"):
        return {"do": "seek", "to": 0}
    unit = r"(?P<unit>s|secs?|seconds?|m|mins?|minutes?)"
    found = match(r"(?:go|skip|jump|seek|move)(?: ahead| forward| back)? to (?P<m>\d+):(?P<s>\d\d)")
    if found:
        return {"do": "seek", "to": int(found.group("m")) * 60 + int(found.group("s"))}
    found = match(rf"(?:go|skip|jump|seek|move)(?: ahead| forward| back)? to (?:the )?(?P<n>{_NUMBER}) ?{unit}"
                  rf"(?: (?:and )?(?P<extra>\d+) ?(?:s|secs?|seconds?))?(?: mark)?")
    if found:
        return {"do": "seek", "to": _seconds(found) + int(found.group("extra") or 0)}
    length = rf"(?: by)?(?: (?P<n>{_NUMBER}) ?{unit})"
    found = match(rf"(?:rewind|(?:go|skip|jump|move) back(?:wards?)?|back){_IT}{length}(?: back)?") or match(
        rf"rewind{_IT}") or match(rf"(?:go|skip|jump){length} back")
    if found:
        return {"do": "seek", "by": -_seconds(found)}
    found = match(rf"(?:(?:fast|go|skip|jump|move) )?(?:forward|ahead){_IT}{length}") or match(
        rf"fast[- ]?forward{_IT}(?:{length})?") or match(rf"(?:skip|jump){length}(?: (?:ahead|forward))?")
    if found:
        return {"do": "seek", "by": _seconds(found)}

    found = match(r"(?:(?:set|change|put|play|make) )?(?:(?:the|this|it|video|playback|at|to) )*speed"
                  r"(?: to| at)? (?P<rate>\d(?:\.\d+)?)(?: ?x| times)?") or match(
        r"(?:play|watch|set|put)(?: (?:it|this|the|video|at|to|in))* (?P<rate>\d(?:\.\d+)?) ?(?:x|times)(?: speed)?")
    if found:
        return {"do": "speed", "rate": float(found.group("rate"))}
    found = match(r"(?:(?:play|set|go|back|put|watch|change)\b ?)?(?:(?:it|this|the|video|playback|speed|at|to|in|back) )*"
                  r"(normal|regular|double|half) speed")
    if found:
        return {"do": "speed", "rate": {"double": 2.0, "half": 0.5}.get(found.group(1).lower(), 1.0)}
    if match(rf"speed(?: (?:it|this|the video))? up|speed up{_IT}|(?:play|make)(?: (?:it|this|the video))? faster|faster"):
        return {"do": "speed", "change": 0.25}
    if match(rf"slow(?: (?:it|this|the video))? down|slow down{_IT}|(?:play|make)(?: (?:it|this|the video))? slower|slower"):
        return {"do": "speed", "change": -0.25}

    captions = r"(?:the )?(?:captions?|subtitles?|cc|closed captions?)"
    if match(rf"(?:turn on|enable|show|switch on|put on)(?: me)? {captions}|(?:turn |switch )?{captions} on"):
        return {"do": "captions", "on": True}
    if match(rf"(?:turn off|disable|hide|remove|switch off) {captions}|(?:turn |switch )?{captions} off|no {captions}"):
        return {"do": "captions", "on": False}

    if match(r"what(?:'s| is)? ?(?:video|the name of) .*(?:is this|this video|playing|watching)|"
             r"what(?:'s| is) this video(?: called)?|what am i watching"):
        return {"do": "what"}
    return None


def _seconds(found: re.Match) -> float:
    groups = found.groupdict()
    if not groups.get("n"):
        return 10
    return _number(groups["n"]) * (60 if groups["unit"].lower().startswith("m") else 1)


# ------------------------------------------------------------
# Searching
# ------------------------------------------------------------

def _search(text: str, on_youtube: bool, named: bool) -> dict | None:
    found = re.fullmatch(
        r"(search|find|look)(?: up)?(?: (?:on )?(youtube))?(?: up)?(?: for)?(?: me)? (.+)", text, re.IGNORECASE
    )
    if not found:
        return None
    verb, query = found.group(1).lower(), found.group(3)
    named = named or bool(found.group(2))
    if verb == "search":
        # From elsewhere, "search YouTube for X" is opened as a website search.
        if not on_youtube:
            return None
    # "find" and "look up" are web searches unless they are about videos.
    elif not named and not (on_youtube and re.search(rf"\b{_VIDEO}\b", query, re.IGNORECASE)):
        return None
    if not named and (
        _NOT_YOUTUBE_SEARCH.fullmatch(query) or _ELSEWHERE.search(query) or parse_site_search(text)
    ):
        return None

    result = {"do": "search"}
    then = re.fullmatch(
        rf"(.+?),? and (?:then )?(?:play|open|click|watch)(?: on)? (?:the )?{_ORDINAL}(?: {_VIDEO}| one| result)?",
        query, re.IGNORECASE,
    )
    if then:
        query, result["position"] = then.group(1), _position(then.group(2))
    query = re.sub(
        rf"^(?:(?:a|an|the|some|this|that) )?{_VIDEO} (?:about|by|called|named|titled|of|from|on) ", "", query,
        flags=re.IGNORECASE,
    )
    return {**result, "query": query.strip("\"' ")}


# ------------------------------------------------------------
# Picking a video
# ------------------------------------------------------------

def _pick(text: str, on_youtube: bool, named: bool) -> dict | None:
    found = re.fullmatch(
        r"(play|watch|put on|start|click|tap|open|select|choose|pick|press)(?: on)?(?: me)? (.+)", text, re.IGNORECASE
    )
    if not found:
        return None
    verb, rest = found.group(1).lower(), found.group(2).strip()
    says_video = bool(re.search(rf"\b{_VIDEO}\b", rest, re.IGNORECASE))
    says_place = bool(re.fullmatch(rf"(?:the )?{_ORDINAL} (?:one|result)", rest, re.IGNORECASE))
    if not named and _ELSEWHERE.search(rest):
        return None

    if verb in ("play", "watch", "put on"):
        # Music goes to Spotify unless YouTube is named.
        if not named and not says_video and (not on_youtube or _MUSIC.search(rest)):
            return None
        action = "play"
    elif verb in ("click", "tap"):
        if not on_youtube:
            return None
        action = "click"
    else:
        # "open notepad" and "press enter" mean something else.
        if not says_video and not (on_youtube and says_place):
            return None
        if not on_youtube and not (named and verb == "open"):
            return None
        action = "click" if on_youtube else "play"

    return {"do": action, **_which(rest, says_video)}


def _which(rest: str, says_video: bool) -> dict:
    """Work out the title, channel, place in the list or 'latest'."""

    result: dict = {"video": says_video}

    found = (
        re.fullmatch(rf"(?:the )?{_ORDINAL}(?: {_VIDEO}| one| result)?(?: (?:by|from) (?P<by>.+))?", rest, re.IGNORECASE)
        or re.fullmatch(rf"(?:the )?(?:(?:{_VIDEO}|result) )?number (\w+)", rest, re.IGNORECASE)
    )
    position = _position(found.group(1)) if found else None
    if position:
        result.update(video=True, position=position)
        if found.groupdict().get("by"):
            result["channel"] = found.group("by")
        return result

    latest = re.search(rf"\b(?:latest|newest|most recent)\b(?=.*\b(?:{_VIDEO}|uploads?)\b)", rest, re.IGNORECASE)
    if latest:
        result.update(latest=True, video=True)
        rest = re.sub(r"\s+", " ", rest[:latest.start()] + rest[latest.end():]).strip()
        rest = re.sub(r"\buploads?\b", "video", rest, flags=re.IGNORECASE)

    title = re.sub(
        rf"^(?:(?:the|this|that|a|an|any|some|one of the) )?(?:youtube )?{_VIDEO}\b[ :,]*"
        r"(?:(?:called|named|titled|about|with (?:the )?(?:title|name)|that says|which says)\b ?)?",
        "", rest, flags=re.IGNORECASE,
    ).strip("\"' ")

    channel = ""
    by = re.fullmatch(r"(?:(.*) )?(?:by|from) (.+)", title, re.IGNORECASE)
    if by and (says_video or re.search(r"\bby\b", title, re.IGNORECASE)):
        title, channel = by.group(1) or "", by.group(2)
    if not latest or not channel:
        # "the squid game video" is about "squid game".
        title = re.sub(rf"^(?:the )?(.*?)\s*\b{_VIDEO}$", r"\1", title, flags=re.IGNORECASE).strip()
    owner = re.fullmatch(r"(?:the )?(.+?)(?:'s|s')", title, re.IGNORECASE)
    if says_video and not channel and owner:
        title, channel = "", owner.group(1)
    if latest and not channel:
        title, channel = "", re.sub(r"^the ", "", title, flags=re.IGNORECASE)
    if re.fullmatch(r"(?:the|this|that|it|one|a|an|some|any| )*", title, re.IGNORECASE):
        title = ""
    channel = re.sub(rf"\s+(?:{_VIDEO}|channel)$", "", channel, flags=re.IGNORECASE)

    for name, value in (("title", title), ("channel", channel)):
        value = value.strip("\"' ")
        if value:
            result[name] = value
    return result
