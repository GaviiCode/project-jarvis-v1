"""Turning sentences into calendar actions, without sending them to the AI."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from automation.calendar_auth import CalendarProblem
from automation.reminders import _AMOUNTS, _DATE, _MONTH, _WEEKDAYS, _find_date

_I = re.IGNORECASE

_NUMBERS = _AMOUNTS | {
    "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty five": 45, "forty-five": 45, "ninety": 90,
}
_N = rf"(?:\d+(?:\.\d+)?|{'|'.join(sorted(_NUMBERS, key=len, reverse=True))})"
_WEEKDAY = rf"(?:{'|'.join(_WEEKDAYS)})"
_PART = r"(?:morning|afternoon|evening|night)"

# ------------------------------------------------------------
# Days
# ------------------------------------------------------------

_DAY = (
    rf"(?:(?:on |for |from |starting |beginning )*(?:"
    rf"(?:the )?day after tomorrow|(?:today|tomorrow|yesterday)(?: {_PART})?|tonight|this (?:morning|afternoon|evening)|"
    rf"(?:this |next |coming |last )?{_WEEKDAY}(?: {_PART})?|(?:the )?{_DATE})"
    r"|(?:on|from|starting) the \d{1,2}(?:st|nd|rd|th)"
    rf"|in {_N} (?:day|week)s?(?: time)?)(?![\w-])"
)

# ------------------------------------------------------------
# Times
# ------------------------------------------------------------

_T = r"\d{1,2}(?::\d{2})?(?: ?[ap]m)?"
_CLEAR_T = r"\d{1,2}(?::\d{2}(?: ?[ap]m)?| ?[ap]m)"
_TO = r" ?(?:-|–|to|until|till) ?"
_END = r"(?![\w:]|\.\d)"
_RANGE = (
    rf"(?<![\w:.-])(?:between (?P<b1>{_T}) and (?P<b2>{_T})|(?:from |at )(?P<f1>{_T}){_TO}(?P<f2>{_T})"
    rf"|(?P<c1>{_CLEAR_T}){_TO}(?P<c2>{_T})|(?P<d1>{_T}){_TO}(?P<d2>{_CLEAR_T})){_END}"
)
_POINT = rf"(?<![\w:.-])(?:(?:at|by|@|from|for|around) )?(?P<t>{_CLEAR_T}){_END}|(?<!\w)(?:at |by |@ ?)(?P<u>\d{{1,2}}){_END}"
_LENGTH = (
    rf"(?:half an hour|{_N} and a half hours?|(?:{_N}[ -](?:hours?|hrs?)(?: and a half)?)(?: (?:and )?{_N} (?:minutes?|mins?))?"
    rf"|{_N}[ -](?:minutes?|mins?))"
)

# ------------------------------------------------------------
# Repeats
# ------------------------------------------------------------

_DAY_LIST = rf"{_WEEKDAY}s?(?:(?:, and |, | and |, ?& | & )(?:every )?{_WEEKDAY}s?)*"
_REPEAT = (
    rf"(?<!\w)(?:(?:repeating|recurring|repeat|repeats) )?(?:"
    rf"every (?:(?P<step>other|second|{_N}) )?(?P<unit>days?|weeks?|months?|years?|week ?days?|{_PART}|{_DAY_LIST})(?P<part>(?<=y) {_PART})?"
    rf"|(?P<word>daily|weekly|monthly|yearly|annually|annual)"
    rf"|on (?P<plural>weekdays|{_WEEKDAY}s(?:(?:, and |, | and ){_WEEKDAY}s)*))(?!\w)"
)
_CODES = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


@dataclass
class When:
    """What a phrase says about time. Nothing here is guessed."""

    day: datetime | None = None
    part: str | None = None
    exact: datetime | None = None  # "in 2 hours"
    clock: str | None = None
    end_clock: str | None = None
    minutes: int | None = None
    all_day: bool = False
    freq: str | None = None
    interval: int = 1
    weekdays: list[int] = field(default_factory=list)
    until: datetime | None = None
    count: int | None = None

    @property
    def has_time(self) -> bool:
        return bool(self.exact or self.clock or self.all_day)

    @property
    def empty(self) -> bool:
        return self == When()


def tidy(text: str) -> str:
    """One way of writing times and spaces, keeping capitals."""

    text = re.sub(r"\s+", " ", str(text)).strip().replace("’", "'")
    text = re.sub(r"^(?:(?:hey|okay|ok) )?(?:jarvis|april)\b ?[,\-:]? ?(?=\S)", "", text, flags=_I)
    text = re.sub(r"^(?:(?:can|could|would|will) you|please|i want you to|i want to|i need to|let's) (?:please )?", "", text, flags=_I)
    text = re.sub(r"[ ,]+(?:please|for me|thanks|thank you)$", "", text.rstrip(" .!?"), flags=_I)
    text = re.sub(r"(?<=\d)\.(?=\d\d ?[ap]\.? ?m\b)", ":", text, flags=_I)
    text = re.sub(r"(?<=\d)( ?)([ap])\.? ?m\b\.?", lambda m: f"{m[1]}{m[2].lower()}m", text, flags=_I)
    text = re.sub(r"\b(at|by|for|to|from|until|till|and|-) (?:12 )?(?:noon|midday)\b", r"\1 12 pm", text, flags=_I)
    text = re.sub(r"\b(at|by|for|to|from|until|till|and|-) (?:12 )?midnight\b", r"\1 12 am", text, flags=_I)
    text = re.sub(r"\b(\d{1,2}) o'?clock\b", r"\1:00", text, flags=_I)
    return re.sub(rf"\b(today|tomorrow|tonight|yesterday|{_WEEKDAY})'s\b", r"\1", text, flags=_I)


def _number(text: str) -> float:
    text = text.lower()
    return _NUMBERS.get(text) or float(text)


def read_length(text: str) -> int:
    """Minutes in "2 hours", "an hour and a half" or "90 minutes"."""

    text = text.lower().replace("-", " ") if not text.lower().startswith("forty-") else text.lower()
    if text == "half an hour":
        return 30
    total = 30.0 if "and a half" in text else 0.0
    found = re.match(rf"({_N})(?: and a half)? (?:hours?|hrs?)\b", text)
    if found:
        total += 60 * _number(found.group(1))
    found = re.search(rf"\b({_N}) (?:minutes?|mins?)$", text)
    if found:
        total += _number(found.group(1))
    return round(total)


def _read_day(phrase: str, now: datetime) -> tuple[datetime, str | None]:
    text = re.sub(r"^(?:(?:on|for|from|starting|beginning) )+", "", phrase.lower())
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    part = next((name for name in ("morning", "afternoon", "evening", "night") if name in text), None)
    found = re.match(rf"in ({_N}) (day|week)", text)
    try:
        if "day after tomorrow" in text:
            return today + timedelta(days=2), part
        if text.startswith("yesterday"):
            return today - timedelta(days=1), part
        if found:
            return today + timedelta(days=round(_number(found.group(1)) * (7 if found.group(2) == "week" else 1))), part
        if text.startswith(("today", "tonight", "this morning", "this afternoon", "this evening")):
            return today, part
        found = re.fullmatch(r"the (\d{1,2})(?:st|nd|rd|th)", text)
        if found:
            month = today.replace(day=1)
            for _ in range(12):
                try:
                    day = month.replace(day=int(found.group(1)))
                    if day >= today:
                        return day, part
                except ValueError:
                    pass
                month = (month + timedelta(days=32)).replace(day=1)
            raise ValueError
        day, named = _find_date(text if re.search(rf"tomorrow|{_WEEKDAY}", text) else f"on {text}", now)
    except (ValueError, OverflowError):
        day, named = None, True
    if day is None or not named:
        raise CalendarProblem(f"I don't know the date '{phrase.strip()}'.")
    if text.startswith("last "):
        day -= timedelta(days=7)
    elif text.startswith("next ") and day == today:
        day += timedelta(days=7)
    return day, part


def _cut(text: str, found) -> str:
    return re.sub(r"\s+", " ", f"{text[:found.start()]} {text[found.end():]}").strip()


def _last(pattern: str, text: str):
    found = None
    for found in re.finditer(pattern, text, _I):
        pass
    return found


def take_when(text: str, now: datetime) -> tuple[When, str]:
    """Split a phrase into what it says about time and the words left over."""

    when = When()
    found = re.search(_REPEAT, text, _I)
    if found:
        word = (found["word"] or "").lower()
        unit = (found["unit"] or found["plural"] or "").lower()
        names = [number for number, name in enumerate(_WEEKDAYS) if name in unit]
        if found["step"]:
            step = found["step"].lower()
            when.interval = 2 if step in ("other", "second") else max(1, round(_number(step)))
        if names:
            when.freq, when.weekdays = "WEEKLY", names
        elif unit.replace(" ", "").startswith("weekday"):
            when.freq, when.weekdays = "WEEKLY", [0, 1, 2, 3, 4]
        else:
            start = (word or unit)[:2]
            when.freq = {"we": "WEEKLY", "mo": "MONTHLY", "ye": "YEARLY", "an": "YEARLY"}.get(start, "DAILY")
        if unit in ("morning", "afternoon", "evening", "night"):
            when.freq, when.part = "DAILY", unit
        elif found["part"]:
            when.part = found["part"].strip().lower()
        text = _cut(text, found)

        found = re.search(rf"(?<!\w)(?:until|till|ending)(?: on)? ({_DAY})", text, _I)
        if found:
            when.until = _read_day(found.group(1), now)[0]
            text = _cut(text, found)
        found = re.search(rf"(?<!\w)(?:for )?({_N}) times(?!\w)", text, _I) or re.search(
            rf"(?<!\w)for (?:the next )?({_N}) (days?|weeks?|months?|years?)(?!\w)", text, _I
        )
        if found:
            amount = max(1, round(_number(found.group(1))))
            unit = (found.group(2) if found.re.groups > 1 else "").lower()[:1]
            if not unit:
                when.count = amount
            else:
                days = {"d": 1, "w": 7, "m": 30, "y": 365}[unit] * amount
                own = {"DAILY": "d", "WEEKLY": "w", "MONTHLY": "m", "YEARLY": "y"}[when.freq]
                if own == unit:
                    when.count = max(1, -(-amount // when.interval)) * max(1, len(when.weekdays))
                else:
                    when.until = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=days)
            text = _cut(text, found)

    found = _last(rf"(?<!\w)in (?:{_LENGTH})(?: time)?(?!\w)", text)
    if found:
        length = re.sub(r"^in | time$", "", found.group(), flags=_I)
        when.exact = (now + timedelta(minutes=read_length(length))).replace(second=0, microsecond=0)
        text = _cut(text, found)

    found = _last(rf"(?<!\w){_DAY}", text)
    if found:
        when.day, part = _read_day(found.group(), now)
        when.part = part or when.part
        text = _cut(text, found)

    found = _last(r"(?<!\w)(?:(?:for )?(?:the )?(?:all|whole|entire|full)[ -]day(?: long)?)(?!\w)", text)
    if found:
        when.all_day = True
        text = _cut(text, found)

    found = _last(rf"(?<!\w)(?:for|lasting) (?:about )?({_LENGTH})(?: long)?(?!\w)", text) or _last(
        rf"(?<!\w)((?:\d+|one|two|three|fifteen|thirty|forty[ -]five|half an)[ -](?:minutes?|mins?|hours?|hrs?))(?: long)?(?!\w)", text
    )
    if found:
        when.minutes = read_length(found.group(1))
        text = _cut(text, found)

    found = _last(_RANGE, text)
    if found:
        when.clock, when.end_clock = [value.lower() for value in found.groups() if value]
        text = _cut(text, found)
    else:
        found = _last(_POINT, text)
        if found:
            when.clock = (found["t"] or found["u"]).lower()
            text = _cut(text, found)
    if when.clock and when.part is None:
        found = _last(rf"(?<!\w)(?:in the {_PART}|at night)(?!\w)", text)
        if found:
            when.part = found.group().split()[-1].lower()
            text = _cut(text, found)
    for clock in filter(None, (when.clock, when.end_clock)):
        clock_choices(clock)
    return when, text.strip(" ,")


def clock_choices(clock: str) -> list[tuple[int, int]]:
    """The hours and minutes a clock can mean: two of them for a bare "5"."""

    found = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?: ?([ap])m)?", clock)
    hour, minute, half = int(found[1]), int(found[2] or 0), found[3]
    if hour > 23 or minute > 59 or (half and not 1 <= hour <= 12):
        raise CalendarProblem(f"{clock} isn't a time I know.")
    if half:
        return [(hour % 12 + (12 if half == "p" else 0), minute)]
    if hour == 0 or hour > 12 or found[1].startswith("0"):
        return [(hour, minute)]
    return [(hour % 12, minute), (hour % 12 + 12, minute)]


def _at(day: datetime, choice: tuple[int, int]) -> datetime:
    return day.replace(hour=choice[0], minute=choice[1], second=0, microsecond=0)


def _start_on(day: datetime, when: When, near: datetime | None) -> datetime:
    options = [_at(day, choice) for choice in clock_choices(when.clock)]
    if len(options) == 1:
        return options[0]
    if when.end_clock:
        # "3 to 4 pm" and "11 to 1 pm": the last start before a clear end.
        ends = clock_choices(when.end_clock)
        if len(ends) == 1:
            before = [option for option in options if option < _at(day, ends[0])]
            if before:
                return before[-1]
    if when.part:
        if when.part == "night" and options[0].hour in (0, 1, 2, 3, 4):
            return options[0] + timedelta(days=1)
        return options[0 if when.part == "morning" else 1]
    if near:
        same_day = near.replace(year=day.year, month=day.month, day=day.day)
        return min(options, key=lambda option: abs(option - same_day))
    # Nobody means 1 to 6 in the night without saying so.
    return options[0] if 7 <= options[0].hour <= 11 else options[1]


def resolve(when: When, now: datetime, near: datetime | None = None, length: int = 60) -> tuple[datetime, datetime]:
    """Start and end of an event. ``near`` is where the event is now, when moving it."""

    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day = when.day or (near.replace(hour=0, minute=0) if near else today)
    if when.weekdays:
        while day.weekday() not in when.weekdays:
            day += timedelta(days=1)
    if when.all_day:
        return day, day + timedelta(days=1)
    if when.exact:
        start = when.exact
    elif when.clock:
        start = _start_on(day, when, near)
        if start <= now and near is None and (when.day is None or day == today):
            later = [option for option in (_at(day, choice) for choice in clock_choices(when.clock)) if option > now]
            if later and not when.part:
                start = later[0]
            elif when.freq:
                day += timedelta(days=1)
                while when.weekdays and day.weekday() not in when.weekdays:
                    day += timedelta(days=1)
                start = _start_on(day, when, near)
            elif when.day is None:
                start = _start_on(day + timedelta(days=1), when, near)
    elif near:
        start = day.replace(hour=near.hour, minute=near.minute)
    else:
        raise ValueError("no time given")
    if when.end_clock:
        ends = [_at(start, choice) for choice in clock_choices(when.end_clock)]
        ends = [end if end > start else end + timedelta(days=1) for end in ends]
        return start, min(ends)
    return start, start + timedelta(minutes=when.minutes or length)


def repeat_rule(when: When, start: datetime) -> list[str]:
    if not when.freq:
        return []
    rule = f"RRULE:FREQ={when.freq}"
    if when.interval > 1:
        rule += f";INTERVAL={when.interval}"
    if when.weekdays:
        rule += ";BYDAY=" + ",".join(_CODES[number] for number in when.weekdays)
    if when.count:
        rule += f";COUNT={when.count}"
    elif when.until:
        if when.all_day:
            rule += f";UNTIL={when.until:%Y%m%d}"
        else:
            from datetime import timezone

            last = when.until.replace(hour=23, minute=59, second=59).astimezone(timezone.utc)
            rule += f";UNTIL={last:%Y%m%dT%H%M%SZ}"
    return [rule]


# ------------------------------------------------------------
# Guests, Meet links and event names
# ------------------------------------------------------------

_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
_EMAILS = rf"{_EMAIL}(?:(?:, and |, | and | ){_EMAIL})*"
_MEET = r"(?:an? |the )?(?:google meet(?: (?:link|call))?|(?:google )?(?:meet|video|meeting|video call|video meeting) link|video (?:call|conference))"
_NOUN = r"(?:events?|meetings?|appointments?|calls?|interviews?|stand-?ups?|sessions?|class|classes|lessons?|bookings?)"
_CALENDAR = r"(?:my |the |our )?(?:google )?calendar"
_ON_CALENDAR = rf"(?:to|on|in|into|onto|from|off|at) {_CALENDAR}"
# Things that are changed, moved or deleted but never live on a calendar.
_NOT_EVENTS = re.compile(
    r"\b(?:files?|folders?|e-?mails?|mails?|messages?|reminders?|remind|memory|memories|notes?|songs?|tracks?|playlists?|queue|"
    r"tabs?|windows?|photos?|pictures?|targets?|keys?|alarms?|timers?|accounts?|downloads?|scans?|volume|mouse|cursor|"
    r"shopping|shut ?down|restart|reboot|lists?|cart|videos?|brightness|pc|computer|laptop)\b", _I
)


def _spoken_emails(text: str) -> str:
    """Write "sam at example dot com" as an address."""

    def join(found):
        return re.sub(r" dot ", ".", f"{found[1]}@{found[2]}", flags=_I)

    return re.sub(r"\b([\w.+-]+(?: dot [\w+-]+)*) at ([\w-]+(?: dot [\w-]+)*(?: dot |\.)(?:com|org|net|in|co|io|edu|uk|me|dev|ai))\b", join, text, flags=_I)


def _emails(text: str) -> list[str]:
    return list(dict.fromkeys(address.lower() for address in re.findall(_EMAIL, text)))


def _title(text: str) -> str:
    text = re.sub(rf"(?<!\w){_ON_CALENDAR}(?!\w)", " ", text, flags=_I)
    text = re.sub(r"\s+", " ", text).strip(" ,.;:-\"'“”")
    text = re.sub(r"^(?:(?:an?|the|my|new|calendar) )+(?=\S)", "", text, flags=_I)
    text = re.sub(r"^(?:event|entry) (?:for|to|about|of) ", "", text, flags=_I)
    while True:
        shorter = re.sub(r"[ ,]+(?:at|on|for|from|with|and|to|by|in|the|starting|lasting)$", "", text, flags=_I)
        if shorter == text:
            break
        text = shorter
    if re.fullmatch(r"(?:an? |the |my |new |calendar )*(?:events?|entry|something|at|on|for|from|with|and|to|by|in|the|an?|my|new|calendar)?", text, _I):
        return ""
    return text[:1].upper() + text[1:]


def read_new_event(text: str, now: datetime) -> dict:
    """The parts of a new event from everything after "add"."""

    text = _spoken_emails(text)
    text = re.sub(r",? and remind me$", "", text, flags=_I)
    guests = _emails(text)
    if guests:
        text = re.sub(rf",? ?(?:(?:and )?(?:invite|inviting|with|and) )?{_EMAILS}", " ", text, flags=_I)
        text = re.sub(r"\s+", " ", text).strip()
    text, meet = re.subn(rf",? ?(?:(?:and )?(?:add|with|include|including|on) ){_MEET}(?!\w)", "", text, flags=_I)
    named = re.search(r"(?<!\w)(?:called|titled|named|with the (?:title|name)) (.+)$", text, _I)
    if named:
        when, _ = take_when(text[:named.start()], now)
        rest = named.group(1)
        if when.empty or not when.has_time:
            extra, rest = take_when(rest, now)
            when = extra if when.empty else replace(
                when, day=when.day or extra.day, part=when.part or extra.part, exact=extra.exact, clock=extra.clock,
                end_clock=extra.end_clock, minutes=when.minutes or extra.minutes, all_day=extra.all_day,
            )
    else:
        when, rest = take_when(text, now)
    return {"title": _title(rest), "when": when, "guests": guests, "meet": bool(meet)}


def read_reference(text: str, now: datetime) -> dict:
    """Which event is meant: "my 3 pm meeting tomorrow" or "it"."""

    text = text.strip(" ,")
    if re.fullmatch(r"(?:it|that|this|this one|that one|(?:that|this|the same|the last) (?:event|meeting|appointment|one))", text, _I):
        return {"it": True}
    text = re.sub(rf"(?<!\w){_ON_CALENDAR}(?!\w)", " ", text, flags=_I)
    text, several = re.subn(r"^(?:all|both|every one)(?: of)?(?: the| my)?\b|^everything\b", " ", text, flags=_I)
    text, series = re.subn(r"\b(?:the )?(?:whole|entire|every|series|recurring|repeating)\b(?: of)?", " ", text, flags=_I)
    text, upcoming = re.subn(r"\b(?:next|upcoming)\b(?! " + _WEEKDAY + ")", " ", text, flags=_I)
    when, rest = take_when(re.sub(r"\s+", " ", text).strip(), now)
    words = [
        word for word in re.findall(r"[\w'&+-]+", rest.lower())
        if word not in ("my", "the", "a", "an", "with", "on", "at", "for", "of", "called", "named", "titled", "about", "and", "to", "from", "in")
    ]
    return {"words": words, "when": when, "series": bool(series), "next": bool(upcoming), "several": bool(several)}


def read_target(text: str, now: datetime) -> When | None:
    """A phrase that is only a time to move to, or None."""

    text = text.strip(" ,")
    if re.fullmatch(r"\d{1,2}", text):
        text = f"at {text}"
    try:
        when, rest = take_when(text, now)
    except CalendarProblem:
        return When(clock="unknown") if re.fullmatch(_T, text, _I) else None
    if rest or when.freq or not (when.has_time or when.day):
        return None
    return when


# ------------------------------------------------------------
# Whole sentences
# ------------------------------------------------------------

_PERIOD = rf"(?:(?:for |on |in |over |during )?(?:this|next|the|the coming) (?:week|weekend|month)|(?:in |for |over )?(?:the )?next {_N} days|{_DAY})"
_MOVE = r"(?:move|reschedule|shift|postpone|push|bring|change|delay|pull)"


def _action(name: str, **arguments) -> dict:
    return {"action": f"calendar_{name}", "arguments": arguments}


def _period(text: str | None, now: datetime) -> tuple[datetime, datetime, str]:
    """Start, end and name of the days to read out."""

    text = re.sub(r"^(?:for|on|in|over|during) (?=this|next|the)", "", (text or "today").strip().lower())
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    found = re.fullmatch(rf"(?:the )?next ({_N}) days", text)
    if found:
        days = max(1, min(60, round(_number(found.group(1)))))
        return today, today + timedelta(days=days), f"in the next {days} days"
    if text.endswith("weekend"):
        saturday = today + timedelta(days=5 - today.weekday()) + timedelta(days=7 * text.startswith("next"))
        return max(today, saturday), saturday + timedelta(days=2), f"{'next' if text.startswith('next') else 'this'} weekend"
    if text.endswith("week"):
        monday = today - timedelta(days=today.weekday())
        if text.startswith("next"):
            return monday + timedelta(days=7), monday + timedelta(days=14), "next week"
        return today, monday + timedelta(days=7), "this week"
    if text.endswith("month"):
        first = today.replace(day=1)
        following = (first + timedelta(days=32)).replace(day=1)
        if text.startswith("next"):
            return following, (following + timedelta(days=32)).replace(day=1), "next month"
        return today, following, "this month"
    day, part = _read_day(text, now)
    hours = {"morning": (0, 12), "afternoon": (12, 17), "evening": (17, 24), "night": (18, 24)}.get(part, (0, 24))
    return day + timedelta(hours=hours[0]), day + timedelta(hours=hours[1]), ""


def _is_event(reference: str, recent: bool, now: datetime) -> dict | None:
    """The event a phrase refers to, or None when it is about something else."""

    if re.fullmatch(r"(?:my |the )?(?:google )?calendar", reference, _I):
        return None
    try:
        found = read_reference(reference, now)
    except CalendarProblem:
        return None
    if found.get("it"):
        named = re.search(rf"\b{_NOUN}\b", reference, _I)
        return found if recent or named else None
    if re.search(rf"(?<!\w){_ON_CALENDAR}(?!\w)", reference, _I):
        return found
    if _NOT_EVENTS.search(reference):
        return None
    if found["series"] and "series" in reference.lower():
        return found
    if re.search(rf"\b{_NOUN}\b", reference, _I) or found["when"].day or found["when"].has_time:
        return found
    return None


def parse(text: str, now: datetime, recent: bool = False) -> dict | None:
    """Turn a sentence into a calendar action, or None if it isn't one.

    ``recent`` means an event was just mentioned, so "move it to 6" is about it.
    """

    try:
        return _parse(tidy(text), now, recent)
    except CalendarProblem as problem:
        return _action("unclear", reason=str(problem))


def _parse(plain: str, now: datetime, recent: bool) -> dict | None:
    def match(pattern):
        return re.fullmatch(pattern, plain, _I)

    # Settings
    if match(rf"(?:connect|reconnect|link|sign ?in(?: to)?|log ?in(?: to)?|set ?up|authorize|re-?authenticate)(?: to)? {_CALENDAR}(?: account)?"):
        return _action("connect")
    if match(rf"(?:disconnect|unlink|sign out(?: of)?|log out(?: of)?)(?: from)? {_CALENDAR}(?: account)?"):
        return _action("disconnect")
    if match(rf"is {_CALENDAR} (?:connected|linked|working)"):
        return _action("status")
    alerts = r"(?:my |the )?(?:calendar|event|meeting) (?:alerts?|notifications?)"
    found = match(rf"(?:turn|switch) (on|off) {alerts}|(?:turn|switch) {alerts} (on|off)|(enable|disable|stop|start) {alerts}")
    if found:
        word = next(filter(None, found.groups())).lower()
        return _action("alerts", on=word in ("on", "enable", "start"))
    found = match(rf"(?:alert|notify|warn|tell|remind) me ({_LENGTH}) before (?:(?:(?:my|all|all my) )?(?:calendar )?(?:events|meetings|appointments)|(?:every|each|any) (?:calendar )?(?:event|meeting|appointment))(?: starts?)?")
    if found:
        return _action("alerts", on=True, minutes=read_length(found.group(1)))

    return (
        _parse_read(plain, match, now)
        or _parse_edit(_spoken_emails(plain), now, recent)
        or _parse_create(plain, now)
    )


def _parse_read(plain: str, match, now: datetime) -> dict | None:
    look = r"(?:(?:what'?s|what is|what are|show|read|list|check|tell me|give me|view|see|what does)(?: me)?(?: (?:what'?s|what is))?(?: (?:all|out))?(?: (?:on|in))?)"
    things = r"(?:(?:(?:my|our) (?:upcoming )?(?:schedule|agenda|plans|events|meetings|appointments|day))|(?:(?:my|the|our) )?(?:google )?calendar(?: events)?|(?:the |all )?(?:upcoming )?(?:events|meetings|appointments))"
    found = match(rf"{look} {things}(?: look(?:s|ing)? like| like| looking)?(?: (?P<period>{_PERIOD}))?")
    if found and (found["period"] or re.search(r"\b(?:my|our|calendar)\b", plain, _I)):
        return _list(found["period"], plain, now)
    found = match(rf"{look} (?:my |the )?(?P<period>today|tomorrow|{_WEEKDAY}) (?:schedule|agenda|events|meetings|appointments|calendar)")
    if found:
        return _list(found["period"], plain, now)
    things = r"(?:(?:anything|something|any (?:events|meetings|appointments|plans|calls)|events|meetings|appointments|plans)(?: (?:on|planned|scheduled|booked|(?:on|in) (?:my )?calendar))?)"
    found = (
        match(rf"what (?:do|did|have) i (?:have|got)(?: (?:on|planned|scheduled|coming up|on my calendar|going on))?(?: (?P<period>{_PERIOD}))")
        or match(rf"(?:do i have|have i got|is there|are there|did i have) {things}(?: (?P<period>{_PERIOD}))")
        or match(r"(?:do i have|have i got) (?:any (?:events|meetings|appointments)|(?:anything|something) on my calendar)(?P<period>)")
        or match(rf"any (?:events|meetings|appointments)(?: (?P<period>{_PERIOD}))")
    )
    if found:
        return _list(found["period"], plain, now)
    if match(r"(?:what'?s|what is|when'?s|when is|show(?: me)?|tell me) (?:my |the )?(?:next|upcoming) (?:event|meeting|appointment)|what'?s next on my calendar"):
        return _action("next")

    found = match(r"(?:am i|will i be|are we) (?:free|available|busy)(?P<rest> .+)?")
    if found:
        rest = (found["rest"] or "").strip()
        whole = re.fullmatch(_PERIOD, rest, _I)
        if whole or not rest:
            start, end, label = _period(rest or None, now)
            return _action("list", start=start, end=end, label=label, free=True)
        when = read_target(rest, now)
        return _action("free", when=when) if when and when.has_time else None

    found = (
        match(rf"(?:search|check|look (?:in|through|on)) {_CALENDAR} for (?P<ref>.+)")
        or match(rf"(?:find|search(?: for)?|look for) (?P<ref>.+) {_ON_CALENDAR}")
        or match(rf"(?:when'?s|when is|when are|what time is|what time'?s|find) (?P<ref>(?:my|the|our) .*\b{_NOUN}\b.*)")
    )
    if found:
        return _action("find", reference=read_reference(found["ref"], now))
    return None


def _list(period: str | None, plain: str, now: datetime) -> dict:
    start, end, label = _period(period, now)
    return _action("list", start=start, end=end, label=label)


def _parse_edit(plain: str, now: datetime, recent: bool) -> dict | None:
    def match(pattern):
        return re.fullmatch(pattern, plain, _I)

    def edit(reference, **change):
        event = _is_event(reference, recent, now)
        return _action("edit", reference=event, change=change) if event else None

    # Guests
    found = match(rf"(?:invite|add) (?P<who>{_EMAILS}) (?:to|on) (?P<ref>.+)")
    if found:
        return edit(found["ref"], add_guests=_emails(found["who"]))
    found = match(rf"(?:uninvite|remove|disinvite) (?P<who>{_EMAILS}) from (?P<ref>.+)")
    if found:
        return edit(found["ref"], remove_guests=_emails(found["who"]))
    found = match(rf"invite (?P<who>.+?) to (?P<ref>.+)")
    if found and _is_event(found["ref"], recent, now):
        return _action("unclear", reason=(
            f"I need a full email address to invite {found['who']}. "
            "Say or type it like 'invite sam@example.com to the meeting'."
        ))

    # Meet links
    found = match(rf"(?P<do>add|put|create|include|remove|delete) {_MEET} (?:to|on|in|for|from) (?P<ref>.+)")
    if found:
        return edit(found["ref"], meet=found["do"].lower() not in ("remove", "delete"))

    # Names, places and notes
    found = match(r"rename (?P<ref>.+?) (?:to|as) (?P<to>.+)") or match(
        r"(?:change|set|update) the (?:name|title) (?:of|for|on) (?P<ref>.+?) to (?P<to>.+)"
    )
    if found:
        return edit(found["ref"], title=_quoted(found["to"]))
    found = match(r"(?:change|set|update) the (?P<field>location|place|venue|description|notes) (?:of|for|on) (?P<ref>.+?) (?:to|as) (?P<to>.+)") or match(
        r"(?:change|set|update) (?P<ref>its|.+?'s) (?P<field>location|place|venue|description|notes) to (?P<to>.+)"
    )
    if found:
        field_name = "description" if found["field"].lower() in ("description", "notes") else "location"
        reference = "it" if found["ref"].lower() == "its" else re.sub(r"'s$", "", found["ref"])
        return edit(reference, **{field_name: _quoted(found["to"])})

    # Length
    found = match(rf"(?:make|extend|shorten|lengthen) (?P<ref>.+?) (?:by )?(?P<length>{_LENGTH}) (?P<way>longer|shorter)") or match(
        rf"(?P<way>extend|shorten|lengthen) (?P<ref>.+?) by (?P<length>{_LENGTH})"
    )
    if found:
        sign = -1 if found["way"].lower() in ("shorter", "shorten") else 1
        return edit(found["ref"], longer=sign * read_length(found["length"]))
    found = match(rf"(?:make|extend|shorten|set) (?P<ref>.+?) (?:to |last |for )?(?P<length>{_LENGTH})(?: long)?")
    if found:
        return edit(found["ref"], minutes=read_length(found["length"]))

    # Moving
    found = (
        match(rf"{_MOVE} (?P<ref>.+?)(?: (?P<way>back|forward|up|earlier|later))? by (?P<length>{_LENGTH})(?: (?P<way2>earlier|later))?")
        or match(rf"{_MOVE} (?P<ref>.+?) (?P<way>back|forward|up|earlier|later) (?P<length>{_LENGTH})(?P<way2>)")
        or match(rf"(?:{_MOVE}|make|start) (?P<ref>.+?) (?P<length>{_LENGTH}) (?P<way>earlier|later)(?P<way2>)")
    )
    if found:
        way = (found["way2"] or found["way"] or "").lower()
        earlier = way in ("earlier", "forward", "up") or (not way and plain.lower().startswith(("bring", "pull")))
        return edit(found["ref"], shift=(-1 if earlier else 1) * read_length(found["length"]))
    found = match(rf"(?:{_MOVE}|make) (?:the (?:time|date|day) (?:of|for) )?(?P<rest>.+)")
    if found:
        rest = found["rest"]
        for split in re.finditer(r" (?:back to|forward to|to|until|till|for) ", rest, _I):
            target = read_target(rest[split.end():], now)
            if target and not re.match(r"make an? ", plain, _I):
                clear = target.day or target.exact or target.all_day or re.search(r"[:apm]", target.clock or "")
                reference = _is_event(rest[:split.start()], recent, now)
                if reference is None or (_NOT_EVENTS.search(rest[:split.start()]) and not clear):
                    return None
                if target.clock == "unknown":
                    return _action("unclear", reason=f"{rest[split.end():]} isn't a time I know.")
                return _action("edit", reference=reference, change={"move": target})
        if re.match(r"make (?:it|that)\b", plain, _I) and recent:
            target = read_target(re.sub(r"^(?:it|that) ", "", rest, flags=_I), now)
            if target:
                return _action("edit", reference={"it": True}, change={"move": target})
        if re.match(r"(?:reschedule|postpone|move)\b", plain, _I) and not re.search(r"\bto\b", rest, _I):
            reference = _is_event(rest, recent, now)
            if reference:
                return _action("edit", reference=reference, change={"move": None})
        if not re.match(r"make\b", plain, _I):
            named, _, target = rest.partition(" to ")
            if target and re.search(rf"\b{_NOUN}$", named, _I) and _is_event(named, recent, now):
                return _action("unclear", reason=f"I couldn't tell when '{target}' is. Say it like 'move my meeting to friday at 5 pm'.")
            return None

    # Deleting
    if match(rf"(?:clear|empty|wipe|delete|erase) (?:everything (?:on|from|in) )?{_CALENDAR}(?: {_PERIOD})?"):
        return _action("unclear", reason="I only delete one event at a time. Tell me which one to delete.")
    found = match(r"(?:cancel|delete|remove|call off|drop|clear|erase) (?P<ref>.+)")
    if found:
        reference = _is_event(found["ref"], recent, now)
        return _action("delete", reference=reference) if reference else None
    return None


def _quoted(text: str) -> str:
    text = text.strip(" \"'“”")
    return text[:1].upper() + text[1:]


# "and name it X" says the same as "called X". Without "to", so that "a reminder
# to call it" isn't one.
_NAME_IT = (
    r"(?<! to)(?:,| and| then)*[ ,]+(?:"
    r"call it|(?:name|title) (?:it|this|that|(?:the|this|that) (?:event|meeting|appointment))"
    r"|(?:give it|with) the (?:name|title)(?: of)?|(?:the|its) (?:name|title) (?:is|should be|will be)"
    r")(?: as)? (?=\S)"
)


def _parse_create(plain: str, now: datetime) -> dict | None:
    found = re.match(r"(?P<verb>add|create|schedule|set up|set|make|put|plan|book|arrange|new)(?: me| us)? (?P<rest>.+)$", plain, _I)
    if not found:
        return None
    verb, rest = found["verb"].lower(), re.sub(_NAME_IT, " called ", found["rest"], count=1, flags=_I)
    calendar = re.search(rf"(?<!\w)(?:to|on|in|into|onto) {_CALENDAR}(?!\w)", rest, _I)
    before_name = re.split(r" (?:called|titled|named|about|with|for|to|at|on) ", rest, maxsplit=1, flags=_I)[0]
    first = re.match(rf"(?:(?:an?|the|my|new|another|calendar|quick|recurring|repeating|daily|weekly|monthly|yearly|{_LENGTH}) )*(?:[\w'-]+ ){{0,3}}(?:event|meeting|appointment)\b", rest, _I)
    if not calendar:
        if _NOT_EVENTS.search(re.sub(r",? and remind me$", "", before_name if first else rest, flags=_I)):
            return None
        if not first and verb not in ("add", "schedule", "plan", "arrange"):
            return None
        if first and verb == "new" and not before_name:
            return None
    event = read_new_event(rest, now)
    when = event["when"]
    if not calendar and not first:
        clear = when.has_time and (when.day or when.freq or when.exact or when.clock)
        if not clear and not (verb == "schedule" and (when.day or when.freq)):
            return None
    return _action("create", **event)
