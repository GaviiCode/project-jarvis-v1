"""Recognizing requests to make a file: a document, picture, sound or video."""

from __future__ import annotations

import re

_I = re.IGNORECASE

# What is made when no format is named.
DEFAULT_FORMATS = {
    "document": "docx", "slides": "pptx", "sheet": "xlsx", "web": "html", "text": "txt", "image": "png",
    "chart": "png", "animation": "gif", "speech": "mp3", "music": "mp3", "video": "mp4",
}

# Words for a format, and the kinds of thing that can be saved in it. The first is the usual one.
_FORMATS = (
    (r"pdfs?", "pdf", ("document",)),
    (r"docx?|(?:ms |microsoft )?word(?: (?:doc(?:ument)?|file|format))?", "docx", ("document",)),
    (r"pptx?|powerpoints?", "pptx", ("slides",)),
    (r"xlsx?|(?:ms |microsoft )?excel", "xlsx", ("sheet",)),
    (r"csvs?", "csv", ("sheet",)),
    (r"html", "html", ("web", "document")),
    (r"markdown|md", "md", ("document",)),
    (r"txt|text file|plain text", "txt", ("text",)),
    (r"json(?= file|$)", "json", ("text",)),
    (r"xml(?= file|$)", "xml", ("text",)),
    (r"png", "png", ("image", "chart")),
    (r"jpe?g", "jpg", ("image", "chart")),
    (r"webp", "webp", ("image", "chart")),
    (r"svg", "svg", ("image", "chart")),
    (r"gifs?", "gif", ("animation",)),
    (r"mp3s?", "mp3", ("speech", "music")),
    (r"wav", "wav", ("speech", "music")),
    (r"flac", "flac", ("speech", "music")),
    (r"ogg", "ogg", ("speech", "music")),
    (r"mp4s?", "mp4", ("video", "animation")),
    (r"webm", "webm", ("video", "animation")),
)
_FORMAT = "(?:" + "|".join(words for words, _, _ in _FORMATS) + ")"

# Said with "make", "create" and so on. Longer names first.
_NOUNS = (
    ("slides", r"presentations?|slide ?(?:show|deck)s?|(?:pitch )?decks?|slides|power ?points?(?: presentations?)?|pptx?"),
    ("sheet", r"spread ?sheets?|excel(?: (?:sheets?|files?|workbooks?|tables?))?|workbooks?|xlsx?|csvs?(?: files?)?"),
    ("web", r"web ?sites?|web ?pages?|landing pages?|html (?:pages?|files?)"),
    ("text", r"(?:text|txt|json|xml) files?"),
    ("document", r"word (?:documents?|docs?|files?)|pdfs?(?: (?:documents?|files?))?|docx(?: files?)?|documents?|docs?|"
                 r"markdown files?|md files?|e-?books?|brochures?|handouts?|worksheets?|resumes?|résumés?|cvs?|"
                 r"cover letters?|invoices?|certificates?|booklets?|white ?papers?"),
    ("chart", r"(?:(?:bar|column|line|pie|donut|doughnut) )(?:charts?|graphs?)|charts?|graphs?"),
    ("animation", r"animated (?:gifs?|pictures?|images?|logos?|stickers?)|gifs?|animations?"),
    ("image", r"pictures?|photos?|photographs?|images?|pics?|drawings?|paintings?|illustrations?|posters?|logos?|"
              r"wallpapers?|icons?|flyers?|banners?|stickers?|sketch(?:es)?|diagrams?|flow ?charts?|infographics?|"
              r"mind ?maps?|artworks?|portraits?|thumbnails?|memes?|cartoons?|greeting cards?|birthday cards?|"
              r"invitation cards?|business cards?|png|jpe?g|svg|graphics?|visuals?|visuali[sz]ations?|"
              # "A graphical line-up", "a visual timeline".
              r"(?:graphical|visual|illustrated|drawn) (?!and\b)[\w-]+(?: ?-?up)?"),
    ("speech", r"voice ?-?overs?|voice (?:notes?|messages?|clips?)|narrations?|podcasts?(?: episodes?)?|audio ?books?|"
               r"audio (?:stories|story|versions?|messages?|files?|clips?)|audio|speech (?:files?|clips?)|mp3s?(?: files?)?"),
    ("music", r"songs?|music(?: (?:tracks?|files?))?|melod(?:y|ies)|tunes?|beats?|instrumentals?|soundtracks?|"
              r"ring ?tones?|jingles?|lullab(?:y|ies)|backing tracks?|lo-?fi(?: tracks?)?"),
    ("video", r"videos?(?: clips?)?|movies?|(?:short )?films?|(?:instagram |youtube )?(?:reels?|shorts)|mp4s?|"
              r"explainers?|trailers?"),
)
# Only a file when someone asks to make one: "write a report" is answered in the chat.
_WEAK = ("document", r"(?:written )?reports?|contracts?|proposals?|newsletters?|menus?|study guides?")
# A chat answer too, unless it is clearly about a file.
_ALSO_WRITTEN = re.compile(
    r"^(?:(?:word )?(?:documents?|docs?|files?)|pdfs?.*|docx.*|.*files?|spread.*|excel.*|csvs?|presentations?|slide.*|"
    r"power.*|e-?books?|web ?(?:sites?|pages?))$", _I,
)

_POLITE = (
    r"(?:(?:hey|hi|ok|okay|so|and|then|april|jarvis|please|now|just|can you|could you|would you|will you|"
    r"i want you to|i need you to|i(?:'d| would) like you to|go ahead and|let'?s)[ ,]+)*"
)
_MAKE = r"(?:make|create|generate|design|produce|build|prepare|compose|draw|paint|sketch|illustrate|render|put together)"
_WANT = r"(?:give me|get me|i (?:need|want)|i(?:'d| would) like)"
# "A short funny birthday video", but not "a plan for a video".
_JOINING = (
    r"about|of|for|on|with|from|that|which|in|into|to|and|or|as|by|using|showing|saying|so|if|is|are|at|like|me|"
    r"google|canva|figma|notion"
)
_BETWEEN = rf"(?:(?!(?:{_JOINING})\b)[\w'’:/%.-]+,? ){{0,7}}?"
_A = r"(?:(?:a|an|another|some|one|two|three|\d+)\s+)"

_START = re.compile(rf"^{_POLITE}(?:(?P<make>{_MAKE})|(?P<want>{_WANT})|(?P<write>write|type up|draft))\s+(?:me |us )?", _I)
_HEADS = [
    (kind, re.compile(rf"^(?P<article>{_A})?(?P<between>{_BETWEEN})(?P<noun>{words})(?=$|[\s.,!?:;])", _I))
    for kind, words in _NOUNS
]
_WEAK_HEAD = re.compile(rf"^{_A}?{_BETWEEN}(?P<noun>{_WEAK[1]})(?=$|[\s.,!?:;])", _I)

# "… as a PDF", "… and save it in a Word file".
_AS = re.compile(
    rf"\b(?:(?:as|in|into|to|on)\s+(?:(?:a|an|the)\s+)?|(?:it|this|that)\s+an?\s+)(?:new\s+)?"
    rf"(?P<what>{_FORMAT}|presentation|slide ?show|slides|spreadsheet|(?:text )?document|podcast|voice ?-?over|audio|web ?page|video)"
    rf"(?:\s+(?:files?|format|documents?|docs?|spreadsheets?|sheets?|presentations?|slides|pages?|versions?|pictures?|images?))?"
    rf"(?:\s+(?:for me|please|now|too))*\s*[.!?]*$", _I,
)
_THING_KINDS = (
    (r"presentation|slide", "slides"), (r"spreadsheet", "sheet"), (r"(?:text )?document", "document"),
    (r"podcast|voice|audio", "speech"), (r"web", "web"), (r"video", "video"),
)
# Things that are here in the chat or attached. Not web pages, mail or the calendar.
_THIS = re.compile(
    rf"^{_POLITE}(?:turn|convert|change|transform|save|export|put|make|write|read|record)\s+"
    r"(?P<this>it|this|that|these|those|them|everything|all of (?:it|this|that)|"
    r"(?:(?:this|that|these|those|the|my|our|your|last|attached|uploaded|first|second|third|whole|entire|above)\s+)+"
    r"(?:(?:answers?|repl(?:y|ies)|conversation|chat|discussion|text|story|poem|essay|list|plan|table|recipe|summary|"
    r"notes?|letter|article|script|idea|above)"
    r"|(?P<file>files?|attachments?|documents?|docs?|pdfs?|spreadsheets?|presentations?|slides?|resumes?|cv|reports?|"
    r"invoices?|receipts?|contracts?|pictures?|photos?|images?|pics?|screenshots?|scans?|recordings?|videos?|songs?|audio)))\s+"
    r"(?:(?:down|out|up)\s+)?(?=(?:as|in|into|to|on|an?)\b)", _I,
)
_WRITTEN = re.compile(
    rf"^{_POLITE}(?:{_MAKE}|write|draft|list|summari[sz]e|translate|explain|{_WANT})\b.+", _I | re.S,
)

_EDIT = re.compile(
    rf"^{_POLITE}(?:edit|retouch|restyle|colou?ri[sz]e|redraw|repaint|turn|transform|convert|make|change|improve|enhance)\s+"
    r"(?:the background (?:of|in) )?(?:this|that|the|my)\s+(?:(?:attached|uploaded|first|second|third|last)\s+)?"
    r"(?:picture|photo|image|pic|drawing|selfie)\b.*|"
    rf"^{_POLITE}(?:remove|replace|change|blur)\s+(?:the\s+)?[\w ]{{1,40}}\s+(?:from|in|of)\s+(?:this|that|the|my)\s+"
    r"(?:(?:attached|uploaded)\s+)?(?:picture|photo|image|pic|selfie)\b.*", _I | re.S,
)

_NOT = re.compile(
    r"\b(?:video calls?|phone calls?|play ?lists?|new folder|reminders?|calendar|google (?:docs?|sheets?|slides)|"
    r"conclusions?|attention to|screen ?shots?)\b|"
    r"\bdraw\b.*\bin (?:ms |microsoft )?paint\b|\b(?:louder|quieter|full ?screen|bigger|smaller)\s*[.!?]*$", _I,
)
# "Draw a cat" needs no word for a picture.
_DRAW = re.compile(rf"^{_POLITE}(?:draw|paint|sketch|illustrate)\s+(?:me\s+)?(?P<topic>\S.*)", _I | re.S)

_OPEN = re.compile(
    rf"^{_POLITE}(?:open(?: up)?|show(?: me)?|play|view)\s+(?:the\s+|that\s+|my\s+)?(?:last\s+|latest\s+)?"
    r"(?P<thing>[\w ]{2,40}?)\s+(?:that\s+|which\s+)?you(?:'ve| have)?\s+(?:just\s+)?(?:made|created|generated|drew|wrote|composed|saved)"
    r"(?:\s+(?:for me|me|earlier|before|last|just now))*\s*[.!?]*$", _I,
)
_FOLDER = re.compile(
    rf"^{_POLITE}(?:open(?: up)?|show(?: me)?)\s+(?:the\s+|my\s+|your\s+)?(?:folder (?:with|of) )?(?:the\s+|my\s+|your\s+)?"
    r"(?:creations?|created files|generated files|files you(?:'ve| have)? (?:made|created|generated))(?:\s+folder)?\s*[.!?]*$", _I,
)
_PAID = re.compile(
    rf"^{_POLITE}(?:(?P<on>turn on|switch on|enable|allow|start using|use)|(?P<off>turn off|switch off|disable|stop using|don'?t use))\s+"
    r"(?:the\s+|google'?s\s+|your\s+)*paid\s+(?:media|models?|pictures?|images?|videos?|music|creation|generation|(?:media|image|video|music) models?)"
    r"(?:\s+(?P<after>on|off))?\s*[.!?]*$", _I,
)


# Where another request may begin in a longer message.
_NEXT = re.compile(r"(?:[.!?;,]|\b(?:and|then|so|also|build|pick|choose)\b)\s+", _I)
_QUESTION = re.compile(r"^(?:how (?:do|can|would|should|to)|why|when|where|did|does|do you|is|are|was|were)\b", _I)


def parse_later(message: str) -> dict | None:
    """A request in the middle of a message: "Which team would you build? Generate an image of it."

    Only for messages that are nothing else. The whole message says what to make.
    """

    message = " ".join(str(message or "").split())
    if len(message) > 4_000 or _QUESTION.match(message) or _NOT.search(message):
        return None
    for found in _NEXT.finditer(message):
        rest = message[found.end():]
        # Needs "make" itself: "and I want a picture" may be about anything.
        if not (start := _START.match(rest)) or not start["make"]:
            continue
        command = parse_command(rest)
        if command and command["action"] == "create_media" and not command["arguments"].get("source"):
            made = command["arguments"]
            return _make(made["kind"], message, made["format"])
    return None


def _format_in(message: str, kind: str) -> str:
    """A format named for this kind of thing, such as "as a PDF"."""

    for words, ending, kinds in _FORMATS:
        if kind in kinds and re.search(rf"(?<![\w.])\.?(?:{words})(?!\w)", message, _I):
            return ending
    return ""


def _make(kind: str, request: str, ending: str = "", **more) -> dict:
    ending = ending or _format_in(request, kind) or DEFAULT_FORMATS[kind]
    return {"action": "create_media", "arguments": {"kind": kind, "format": ending, "request": request, **more}}


def _said_as(message: str) -> tuple[str, str] | None:
    found = _AS.search(message)
    if not found:
        return None
    what = found["what"]
    for words, kind in _THING_KINDS:
        if re.match(words, what, _I):
            return kind, ""
    for words, ending, kinds in _FORMATS:
        if re.fullmatch(words.replace("(?= file|$)", ""), what, _I):
            return kinds[0], ending
    return None


def parse_command(message: str) -> dict | None:
    """Return {"action", "arguments"}, or None if nothing is to be made."""

    message = " ".join(str(message or "").split())
    if not message or len(message) > 20_000:
        return None

    found = _PAID.match(message)
    if found:
        on = (found["after"] or ("on" if found["on"] else "off")).lower() == "on"
        return {"action": "set_paid_media", "arguments": {"on": on}}
    if _FOLDER.match(message):
        return {"action": "open_creation", "arguments": {"folder": True}}
    found = _OPEN.match(message)
    if found:
        thing = found["thing"].lower()
        kind = next((kind for kind, words in _NOUNS if re.fullmatch(words, thing, _I)), "")
        return {"action": "open_creation", "arguments": {"kind": kind}}

    # Only the command itself is checked: a long text may mention anything.
    if _NOT.search(message[:200]):
        return None

    named = _said_as(message)
    this = _THIS.match(message)
    if this and named:
        # The words "this document" mean a file, and "that answer" the chat.
        return _make(named[0], message, named[1], source="file" if this["file"] else "any")
    if _EDIT.match(message):
        return _make("image", message, source="picture")

    start = _START.match(message)
    if start:
        rest = message[start.end():]
        best = None
        for kind, head in _HEADS:
            found = head.match(rest)
            if not found or start["write"] and not _ALSO_WRITTEN.match(found["noun"]):
                continue
            # "I want music" is for playing it.
            if start["want"] and (not found["article"] or kind == "music"):
                continue
            if best is None or (found.start("noun"), -found.end()) < (best[1].start("noun"), -best[1].end()):
                best = kind, found
        if best is None and start["make"]:
            found = _WEAK_HEAD.match(rest)
            best = (_WEAK[0], found) if found else None
        if best:
            kind, found = best
            # "An MP3 of a song", "a PDF presentation".
            if named and kind not in ("slides", "animation"):
                wanted = next(kinds for _, ending, kinds in _FORMATS if ending == named[1]) if named[1] else (named[0],)
                if kind not in wanted:
                    return _make(named[0], message, named[1])
            if kind == "speech" and re.search(r"\b(?:songs?|music|melody|beat|lullaby|tune|instrumental)\b", rest, _I):
                kind = "music"
            bare = not rest[found.end():].strip(" .!?") and not rest[:found.start("noun")].strip(" .!?0123456789").lower() \
                .removeprefix("another").removeprefix("some").removeprefix("one").removeprefix("an").removeprefix("a").strip()
            return _make(kind, message, **({"topic_missing": True} if bare else {}))

    if named and _WRITTEN.match(message):
        return _make(named[0], message, named[1])

    found = _DRAW.match(message)
    if found and re.match(r"(?:a|an|the|some|two|three|four|five|\d+|my|your|yourself|me)\b", found["topic"], _I):
        return _make("image", message)
    return None
