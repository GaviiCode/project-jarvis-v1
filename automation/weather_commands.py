"""Weather questions, and the home place used when none is named."""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from automation import weather, weather_window
from automation.calendar_phrases import _CLEAR_T, _DAY, _N, tidy
from automation.reminders import _MONTHS
from automation.weather import Place, WeatherProblem
from config.gmail_accounts import _config_root, replace_file

QUESTION_SECONDS = 120
QUESTION = "Which town or area should I use as your home place for the weather?"

_I = re.IGNORECASE
_lock = threading.RLock()
_pending: dict | None = None


# ------------------------------------------------------------
# The home place
# ------------------------------------------------------------

def settings_path() -> Path:
    return _config_root() / "weather.json"


def home() -> Place | None:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))["home"]
        return Place(str(data["name"]), str(data["label"]), float(data["latitude"]), float(data["longitude"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _home_country() -> str:
    place = home()
    return place.label.rsplit(",", 1)[-1].strip() if place else ""


def _save_home(place: Place | None) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    data = {"home": vars(place)} if place else {}
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    replace_file(temporary, path)


def home_update() -> str:
    """Today's weather at home, or nothing when no home is saved."""

    place = home()
    return weather.describe(Place(place.name, place.name, place.latitude, place.longitude)) if place else ""


# ------------------------------------------------------------
# The question that is waiting
# ------------------------------------------------------------

def _ask(question: str, wanted: dict) -> str:
    global _pending
    with _lock:
        _pending = {"until": time.monotonic() + QUESTION_SECONDS, "wanted": wanted}
    return question


def forget_question() -> dict | None:
    """Drop the waiting question. Returns the weather that was asked for."""

    global _pending
    with _lock:
        pending, _pending = _pending, None
    return pending["wanted"] if pending and time.monotonic() < pending["until"] else None


# ------------------------------------------------------------
# Understanding a sentence
# ------------------------------------------------------------

_PART = r"(?:morning|afternoon|evening|night)"
_WHEN = re.compile(
    rf"(?<!\w)(?:(?:for |on |over |during |at )?(?:(?:this|next|the|coming) )+(?:week|weekend|month)(?! ?days?)"
    rf"|(?:for |over |in |during )?(?:the )?next (?:(?:{_N}|few|couple of) )?(?:days?|hours?)"
    rf"|in {_N} (?:hours?|minutes?)|{_DAY}|(?:at |by |around |for )?{_CLEAR_T}"
    rf"|(?:at|by|around) \d{{1,2}}(?=$| (?:in|on|for|today|tomorrow|tonight)\b)"
    rf"|(?:for )?right now|now|currently|at the moment|in the {_PART}|at night)(?!\w)", _I,
)
_UNITS = re.compile(r"(?<!\w)(?:in )?(?:degrees? )?(fahrenheit|celsius|centigrade)(?!\w)", _I)

_LEAD = (
    r"(?:(?:tell|show|give|get) me (?:about )?|check |look up |find out |get |do you know |i want to know |and |so )?"
    r"(?:(?:what|how|when|what time)(?:'s|s|'ll| is| are| will)? (?:be )?)?"
)
_NOUN = (
    r"(?:weather(?: (?:forecast|report|update|conditions?))?|forecast|temperature|temp|humidity|wind speed|"
    r"wind(?= (?:like|speed))|sunrise|sunset|chances? of (?:rain|snow))"
)
_TAIL = r"(?: (?:is|will|it|be|going to|gonna|looking|look|like|time|outside|there))*"
_STATE = (
    r"(?:rain|raining|rainy|snow|snowing|snowy|drizzling|storm|stormy|hot|cold|warm|cool|chilly|freezing|"
    r"sunny|cloudy|windy|humid|foggy|clear|wet|dry)"
)
_CORES = [re.compile(pattern, _I) for pattern in (
    rf"{_LEAD}(?:the |any )?(?:current |latest |local )?{_NOUN}{_TAIL}",
    rf"(?:tell me )?how (?:hot|cold|warm|cool|windy|humid|sunny|cloudy|wet) (?:is it|it is|will it|it will|does it|is it going to|it's)(?: be| get| going to be)?(?: outside)?",
    rf"(?:is it|will it|is it going to|is it gonna|does it look like it will|it's|if it will)(?: be| get)?(?: going to)? {_STATE}(?: outside| there)?",
    r"(?:is there|will there be|are there)(?: going to be)?(?: any| a)? (?:rain|snow|storms?|chance of (?:rain|snow))",
    r"(?:do i need|should i (?:take|bring|carry|pack|wear)|will i need)(?: to (?:take|bring|carry))? (?:an? |my )?(?:umbrella|raincoat|jacket|coat|sweater)(?: outside)?",
)]
_NAMED_FIRST = re.compile(
    rf"(?P<ask>(?:(?:tell|show|give) me |check |what's |what is |how's |how is )?)(?:the )?(?P<place>.+?)(?:'s)? "
    rf"(?P<noun>weather(?: (?:forecast|report))?|temperature|forecast){_TAIL}", _I,
)
_HOME = re.compile(
    r"(?:here|outside|home|at home|(?:my|our|the|this) (?:home|house|place|area|city|town|location|region)|where i (?:am|live)|"
    r"my (?:home )?(?:place|location|city|town))", _I,
)
# Words that show the rest isn't the name of a place.
_NOT_A_PLACE = re.compile(
    rf"\b(?:i|i'm|you|he|she|we|they|it|its|is|was|are|were|be|been|do|does|did|will|would|has|have|had|but|because|if|when|than|"
    rf"that|this|my|your|his|her|our|their|here|under|play|open|launch|start|run|close|search|google|remind|remember|set|"
    rf"love|like|hate|good|nice|bad|great|terrible|sales|revenue|budget|stock|market|cpu|gpu|pc|computer|laptop|phone|body|"
    rf"oven|fridge|room|bedroom|kitchen|car|engine|water|sun|moon|mars|venus|jupiter|space|movie|song|film|game|book|email|"
    rf"what|who|how|why|where|app|application|widget|website|page|channel|general|average|normal|{'|'.join(_MONTHS)}|"
    rf"summer|winter|spring season|autumn|yesterday|last)\b", _I,
)
_COMMAND = re.compile(
    r"(?:what|who|whom|whose|why|when|where|which|how|is|are|am|do|does|did|can|could|will|would|should|tell|explain|"
    r"hello|hi|hey|yes|yeah|ok|okay|sure|thanks|thank)\b.*|.*\?", _I,
)
_NO = re.compile(r"(?:no|nope|nah|cancel|never ?mind|forget it|skip it|not now|none)(?:,? (?:thanks|thank you))?", _I)
_HOME_NOUN = r"(?:home(?: (?:place|location|city|town|area|address))?|weather (?:place|location|city|town))"

_CLOSE = r"(?:close|hide|exit|shut|remove|dismiss|get rid of)(?: down)?"
_CLOSE_WEATHER = (
    rf"{_CLOSE} (?:(?:the|that|this|your|my) )?(?:google(?:'s)? )?(?:weather|forecast)(?: forecast| report)?"
    r"(?: (?:window|page|tab|screen|app))?"
)
_CLOSE_IT = rf"{_CLOSE} (?:it|that|this|(?:the|that|this) (?:window|page|tab))"


def _topic(text: str) -> str:
    for topic, words in (
        ("snow", r"snow"), ("rain", r"rain|umbrella|drizzl|storm|\bwet\b"), ("sunrise", r"sunrise"), ("sunset", r"sunset"),
        ("humidity", r"humid"), ("wind", r"wind"),
    ):
        if re.search(words, text, _I):
            return topic
    return ""


def _is_place(text: str) -> bool:
    return bool(re.search(r"\w", text)) and len(text.split()) <= 8 and not _NOT_A_PLACE.search(text)


def read_question(text: str) -> dict | None:
    """The place, time, units and topic of a weather question, or None."""

    if len(str(text)) > 200:
        return None
    plain = tidy(text)
    units = "celsius"
    found = _UNITS.search(plain)
    if found:
        units = "fahrenheit" if found[1].lower() == "fahrenheit" else "celsius"
        plain = plain[:found.start()] + plain[found.end():]
    times = [match.group().strip() for match in _WHEN.finditer(plain)]
    plain = " ".join(_WHEN.sub(" ", plain).split()).strip(" ,.?!")
    when = " ".join(
        word for word in times if word.lower() not in ("now", "right now", "for right now", "currently", "at the moment")
    )
    plain = re.sub(r"(?:,| and)? (?:please|sir|april|jarvis)$", "", plain, flags=_I)

    # "Weather in the city of Leh" has one place, so the first preposition counts.
    core, place = plain, ""
    split = re.search(r",? \b(?:in|at|for|near|around|of|over)\b (?!rain\b|snow\b)", plain, _I)
    if split:
        core, place = plain[:split.start()], plain[split.end():].strip(" ,")
        place = re.sub(r"^the (?:city|town|village|state|country) of ", "", place, flags=_I)
        if not place:
            return None
    wanted = {"place": place, "when": when, "units": units, "topic": _topic(core)}
    if any(pattern.fullmatch(core) for pattern in _CORES):
        # "Is it hot in here" is about the room.
        if re.fullmatch(r"here|the house", place, _I) and not re.search(r"weather|forecast|temperature", core, _I):
            return None
        if not place or _HOME.fullmatch(place):
            return wanted | {"place": ""}
        return wanted if _is_place(place) else None
    if split:
        return None
    named = _NAMED_FIRST.fullmatch(core)
    if named and (named["ask"] or "weather" in named["noun"].lower()):
        if re.fullmatch(r"(?:my|our) home|home", named["place"], _I):
            return wanted | {"topic": ""}
        if len(named["place"].split()) <= 4 and _is_place(named["place"]):
            return wanted | {"place": named["place"], "topic": ""}
    return None


def parse_command(text: str) -> dict | None:
    """What to do about a weather sentence, or None.

    ``{"tool": ...}`` is for the weather tool. ``{"action": ...}`` is done here,
    because it needs the home place that only this PC knows.
    """

    plain = tidy(text)
    change = re.fullmatch(rf"(?:set|change|make|save|update) my {_HOME_NOUN} (?:to|as|in) (.+)", plain, _I) or re.fullmatch(
        rf"use (.+) (?:as|for) my {_HOME_NOUN}", plain, _I
    )
    if change:
        return {"action": "weather_set_home", "arguments": {"place": change[1]}}
    if re.fullmatch(rf"(?:forget|delete|clear|remove) my {_HOME_NOUN}", plain, _I):
        return {"action": "weather_forget_home", "arguments": {}}
    if re.fullmatch(rf"(?:what's|what is) my {_HOME_NOUN}", plain, _I):
        return {"action": "weather_tell_home", "arguments": {}}

    explicit = re.fullmatch(_CLOSE_WEATHER, plain, _I)
    # "Close it" is about whatever is in front.
    if explicit or (re.fullmatch(_CLOSE_IT, plain, _I) and weather_window.in_front()):
        return {"action": "weather_close_window", "arguments": {}}

    wanted = read_question(text)
    if wanted is None:
        return None
    if wanted["place"]:
        return {"tool": wanted}
    place = home()
    if place is None:
        return {"action": "weather_ask_home", "arguments": wanted}
    return {"tool": wanted | {
        "place": f"{place.latitude}, {place.longitude}", "name": place.name, "_jarvis_home": True,
    }}


def parse_no(text: str) -> dict | None:
    """A "no" to the waiting question."""

    return {"action": "weather_no_home", "arguments": {}} if _NO.fullmatch(tidy(text)) else None


def parse_answer(wanted: dict, text: str) -> dict | None:
    """The home place, when April just asked for it."""

    plain = tidy(text)
    if _COMMAND.fullmatch(plain):
        return None
    plain = re.sub(
        r"^(?:it's|it is|i live in|i'm in|i am in|i'm from|i stay in|use|in|my home is|my home place is|set it to)\s+", "", plain, flags=_I
    )
    if not _is_place(plain):
        return None
    return {"action": "weather_set_home", "arguments": {"place": plain, "wanted": wanted}}


# ------------------------------------------------------------
# Doing it
# ------------------------------------------------------------

def is_weather_action(action) -> bool:
    return isinstance(action, str) and action.startswith("weather_")


def prepare(arguments: dict, show: bool = True) -> dict | str:
    """Find the place and show Google's forecast for it.

    Returns what the weather tool needs, or the problem to tell the user.
    """

    ready = {key: value for key, value in arguments.items() if not key.startswith("_jarvis")}
    if ready.get("name"):
        place = home()
        label = place.label if place else ready["name"]
    else:
        try:
            place = weather.find_place(str(ready.get("place") or ""), _home_country())
        except WeatherProblem as problem:
            return str(problem)
        label = place.label
        ready |= {"place": f"{place.latitude:.6f}, {place.longitude:.6f}", "name": label}
    if show:
        weather_window.show(label)
    return ready


def handle_weather_action(action: str, arguments: dict | None = None) -> str:
    arguments = arguments if isinstance(arguments, dict) else {}
    if action == "weather_ask_home":
        return _ask(QUESTION, arguments)
    if action == "weather_close_window":
        try:
            return "Closed the weather window." if weather_window.close() else "The weather window isn't open."
        except Exception as error:
            print(f"[WEATHER] Could not close the window: {type(error).__name__}: {error}")
            return "I couldn't close the weather window."
    if action == "weather_no_home":
        return "Okay. You can also name a place, like 'weather in Paris'."
    if action == "weather_tell_home":
        place = home()
        return f"Your home place is {place.label}." if place else "You haven't told me your home place yet."
    if action == "weather_forget_home":
        _save_home(None)
        return "I've forgotten your home place."
    if action != "weather_set_home":
        return "I don't know how to do that with the weather."

    wanted = arguments.get("wanted")
    try:
        place = weather.find_place(str(arguments.get("place") or ""))
        _save_home(place)
    except WeatherProblem as problem:
        return _ask(str(problem), wanted) if wanted is not None else str(problem)
    except OSError as error:
        print(f"[WEATHER] Could not save the home place: {type(error).__name__}")
        return "I couldn't save your home place."
    saved = f"I'll use {place.label} as your home place."
    if wanted is None:
        return saved
    weather_window.show(place.label)
    answer = weather.report(
        f"{place.latitude}, {place.longitude}", wanted.get("when", ""), wanted.get("units", ""), wanted.get("topic", ""), place.name
    )
    return f"{saved} {answer}"
