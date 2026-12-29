"""Calendar commands shared by voice, text chat and the terminal."""

from __future__ import annotations

import re
import threading
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from difflib import SequenceMatcher

from automation import calendar_alerts, calendar_auth, calendar_phrases
from automation import google_calendar as google
from automation.calendar_auth import CalendarProblem
from automation.calendar_phrases import When, clock_choices, read_reference, read_target, repeat_rule, resolve

CONFIRM_SECONDS = 60
# How long "it" still means the last event mentioned.
RECENT_SECONDS = 300
SEARCH_DAYS = 180
MAX_READ = 10
UPCOMING_DAYS = 30
MAX_CHOICES = 5

_YES = r"(?:yes|yeah|yep|yup|sure|ok|okay|confirm|go ahead|do it)(?:,? (?:please|go ahead|do it|confirm|sure))?"
_NO = r"(?:no|nope|cancel|don'?t|stop|never ?mind|forget it|leave it|none|neither)(?:,? (?:cancel(?: it)?|don'?t|thanks|thank you|leave it|never ?mind))?"
_ONE = r"(?:just|only)?(?: ?(?:this|that|the|for))?(?: ?(?:one|once|first|event|day|time|this|that))(?: (?:one|event|day|time|only))?"
_SERIES = r"(?:(?:the|all|every) ?)*(?:whole|entire|series|all|every|them|of them|all of them|everything|both)(?: (?:the )?(?:series|one|thing|of them|events?))?"
_ORDINALS = ("first", "second", "third", "fourth", "fifth")
_COUNTS = ("one", "two", "three", "four", "five")
_CHAT = re.compile(r"(?:what|who|whom|whose|why|when|where|which|how|is|are|am|do|does|did|can|could|will|would|should|tell|explain)\b.*|.*\?", re.I)

_lock = threading.RLock()
_pending: dict | None = None
_recent: dict | None = None


def _now() -> datetime:
    return datetime.now()


# ------------------------------------------------------------
# The question that is waiting, and the event "it" means
# ------------------------------------------------------------

def _ask(kind: str, question: str, **data) -> str:
    global _pending
    with _lock:
        _pending = {"kind": kind, "question": question, "until": time.monotonic() + CONFIRM_SECONDS, **data}
    return question


def _peek() -> dict | None:
    with _lock:
        return _pending if _pending and time.monotonic() < _pending["until"] else None


def _take(kind: str | None = None) -> dict | None:
    global _pending
    with _lock:
        pending = _peek()
        if kind and (pending is None or pending["kind"] != kind):
            return None
        _pending = None
        return pending


def has_pending() -> bool:
    return _peek() is not None


def forget_question() -> dict | None:
    """Drop the waiting question. Returns the draft event if it only lacked a name."""

    pending = _take()
    return pending["event"] if pending and pending["kind"] == "title" else None


def _remember(event: dict | None) -> None:
    global _recent
    with _lock:
        _recent = {"event": event, "until": time.monotonic() + RECENT_SECONDS} if event else None


def _last_event() -> dict | None:
    with _lock:
        return _recent["event"] if _recent and time.monotonic() < _recent["until"] else None


def account_changed() -> str:
    """Forget the old account's events. Returns a hint when the new one isn't connected."""

    _take()
    _remember(None)
    return "" if calendar_auth.is_connected() else " Its calendar isn't connected. Say 'connect my calendar' if you want it."


# ------------------------------------------------------------
# Understanding a sentence
# ------------------------------------------------------------

def parse_command(text: str) -> dict | None:
    """A calendar action, or None. Answers count only while a question is waiting."""

    plain = calendar_phrases.tidy(text)
    pending = _peek()
    if pending:
        answer = _parse_answer(pending, plain)
        if answer:
            return {"action": f"calendar_{answer[0]}", "arguments": answer[1]}
    return calendar_phrases.parse(text, _now(), recent=_last_event() is not None)


def _parse_answer(pending: dict, plain: str) -> tuple[str, dict] | None:
    def match(pattern):
        return re.fullmatch(pattern, plain, re.I)

    kind = pending["kind"]
    if match(_NO):
        return "no", {}
    if kind == "confirm" and match(_YES):
        return "yes", {}
    if kind == "scope":
        if match(_SERIES):
            return "scope", {"series": True}
        if match(_ONE):
            return "scope", {"series": False}
    if kind == "pick":
        chosen = _choose(pending["events"], plain)
        if chosen:
            return "pick", {"events": chosen}
    if kind == "time":
        when = read_target(plain, _now())
        if when:
            return "time", {"when": when}
    if kind != "confirm" and match(_YES):
        return "repeat", {}
    if kind == "title":
        named = match(r"(?:call it|name it|it'?s(?: called)?|title it) (.+)")
        if named:
            return "title", {"title": named.group(1)}
    return None


def parse_title(draft: dict, text: str) -> dict | None:
    """Use an answer that no other command wanted as the new event's name."""

    plain = calendar_phrases.tidy(text)
    if _CHAT.fullmatch(plain) or len(plain) > 100:
        return None
    return {"action": "calendar_create", "arguments": {**draft, "title": calendar_phrases._quoted(plain)}}


def _choose(events: list[dict], plain: str) -> list[dict]:
    found = re.fullmatch(r"(?:the )?(?:number )?(\w+)(?: (?:one|event|meeting))?", plain, re.I)
    if found:
        word = found.group(1).lower()
        if word == "last":
            return [events[-1]]
        for names in (_ORDINALS, _COUNTS, "12345"):
            if word in names:
                index = names.index(word)
                return [events[index]] if index < min(len(events), MAX_CHOICES) else []
    if len(plain.split()) > 8:
        return []
    try:
        reference = read_reference(re.sub(r"\bone\b", "", plain, flags=re.I), _now())
    except CalendarProblem:
        return []
    if reference.get("it") or not (reference["words"] or reference["when"].day or reference["when"].clock):
        return []
    chosen = _matching(events, reference)
    return chosen if len(chosen) < len(events) else []


# ------------------------------------------------------------
# Words for events and times
# ------------------------------------------------------------

def _name(event: dict) -> str:
    title = re.sub(r"\s+", " ", str(event.get("summary") or "")).strip()
    return (title[:97] + "...") if len(title) > 100 else title or "an event without a name"


def _clock(moment: datetime) -> str:
    minutes = f":{moment.minute:02d}" if moment.minute else ""
    return f"{moment.hour % 12 or 12}{minutes} {'am' if moment.hour < 12 else 'pm'}"


def _day(moment: datetime) -> str:
    now = _now()
    text = f"{moment:%A}, {moment.day} {moment:%B}" + (f" {moment.year}" if moment.year != now.year else "")
    days = (moment.date() - now.date()).days
    return {0: "today, ", 1: "tomorrow, "}.get(days, "") + text


def _span(start: datetime, end: datetime, all_day: bool) -> str:
    if all_day:
        last = end - timedelta(days=1)
        return f"{_day(start)}, all day" if last <= start else f"{_day(start)} to {_day(last)}, all day"
    until = _clock(end) if end.date() == start.date() or end - start < timedelta(hours=12) else f"{_clock(end)} {_day(end)}"
    return f"{_day(start)}, {_clock(start)} to {until}"


def _described(event: dict) -> str:
    return f"{_name(event)}, {_span(*google.times(event))}"


def _length(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    parts = [f"{hours} hour{'s' * (hours != 1)}"] if hours else []
    if rest or not parts:
        parts.append(f"{rest} minute{'s' * (rest != 1)}")
    return " ".join(parts)


def _repeats(when: When) -> str:
    unit = {"DAILY": "day", "WEEKLY": "week", "MONTHLY": "month", "YEARLY": "year"}[when.freq]
    text = f"every {unit}" if when.interval == 1 else f"every {when.interval} {unit}s"
    if when.weekdays == [0, 1, 2, 3, 4] and when.interval == 1:
        text = "every weekday"
    elif when.weekdays:
        names = [calendar_phrases._WEEKDAYS[number].capitalize() for number in when.weekdays]
        text = f"every {_and(names)}" if when.interval == 1 else f"{text} on {_and(names)}"
    if when.count:
        text += f", {when.count} times"
    elif when.until:
        text += f", until {_day(when.until)}"
    return text


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


# ------------------------------------------------------------
# Finding events
# ------------------------------------------------------------

_GENERIC = {"event", "events", "meeting", "meetings", "appointment", "appointments", "session", "booking"}


def _is_declined(event: dict) -> bool:
    return any(guest.get("self") and guest.get("responseStatus") == "declined" for guest in event.get("attendees", []))


def _has_word(word: str, event: dict) -> bool:
    text = " ".join(
        [str(event.get("summary") or ""), str(event.get("location") or "")]
        + [f"{guest.get('displayName', '')} {guest.get('email', '').split('@')[0]}" for guest in event.get("attendees", [])]
    ).lower()
    squeezed = word.replace("-", "").replace("'", "")
    if len(word) > 2 and squeezed in re.sub(r"[-' ]", "", text):
        return True
    return any(
        part == word or (len(word) > 3 and SequenceMatcher(None, word, part).ratio() >= 0.8)
        for part in re.findall(r"[\w'&+-]+", text)
    )


def _matching(events: list[dict], reference: dict) -> list[dict]:
    """Events fitting the words, day and time that were said."""

    when, words = reference["when"], reference["words"]
    if when.day:
        after = when.day + timedelta(days=1)
        events = [event for event in events if google.times(event)[0] < after and google.times(event)[1] > when.day]
    if when.clock:
        choices = clock_choices(when.clock)
        events = [
            event for event in events
            if not google.times(event)[2] and (google.times(event)[0].hour, google.times(event)[0].minute) in choices
        ]
    names = [word for word in words if word not in _GENERIC]
    events = [event for event in events if all(_has_word(word, event) for word in names)]
    # "my meeting" prefers events with that word in the name.
    kinds = [word.rstrip("s") for word in words if word in _GENERIC and not word.startswith("event")]
    exact = [event for event in events if kinds and all(_has_word(word, event) for word in kinds)]
    return exact or events


def _find(reference: dict) -> list[dict]:
    """Upcoming events that fit, with only the next one of each series."""

    now, when = _now(), reference["when"]
    if when.day:
        events = google.list_events(when.day, when.day + timedelta(days=1))
    else:
        events = google.list_events(now, now + timedelta(days=SEARCH_DAYS))
    found, seen = [], set()
    for event in _matching(events, reference):
        series = event.get("recurringEventId")
        if series and series in seen and not when.day:
            continue
        seen.add(series)
        found.append(event)
    if reference.get("next"):
        found = [event for event in found if google.times(event)[0] > now][:1]
    return found


def _what(reference: dict) -> str:
    names = [word for word in reference["words"] if word not in _GENERIC]
    text = f"anything called {' '.join(names)}" if names else "an event like that"
    return text + (f" on {_day(reference['when'].day)}" if reference["when"].day else "")


def _with_event(reference: dict, action: str, change: dict | None = None) -> str:
    """Find the one event that is meant, asking when several fit, then go on."""

    if reference.get("it"):
        event = _last_event()
        if event is None:
            return "Which event do you mean?"
        return _go_on(google.get(event["id"]), action, change, False)
    if reference.get("several"):
        return "I only change one event at a time. Tell me which one."
    if not reference["words"] and not reference["when"].day and not reference["when"].clock and not reference["next"]:
        return "Which event do you mean?"
    events = _find(reference)
    if not events:
        return f"I couldn't find {_what(reference)} on your calendar."
    return _one_of(events, action, change, reference["series"])


def _one_of(events: list[dict], action: str, change: dict | None, series: bool) -> str:
    if len(events) == 1:
        return _go_on(events[0], action, change, series)
    shown = "; ".join(f"{number}, {_described(event)}" for number, event in enumerate(events[:MAX_CHOICES], 1))
    more = f"; and {len(events) - MAX_CHOICES} more" if len(events) > MAX_CHOICES else ""
    return _ask(
        "pick", f"I found {len(events)} events: {shown}{more}. Which one?",
        events=events, action=action, change=change, series=series,
    )


# ------------------------------------------------------------
# Changing and deleting
# ------------------------------------------------------------

def _go_on(event: dict, action: str, change: dict | None, series: bool | None) -> str:
    if event.get("status") == "cancelled" or not event.get("start"):
        raise CalendarProblem("That event isn't on your calendar any more.")
    _remember(event)
    if action == "edit":
        organizer = event.get("organizer", {})
        if organizer and not organizer.get("self") and not event.get("guestsCanModify"):
            who = organizer.get("displayName") or organizer.get("email") or "someone else"
            return f"{_name(event)} was organized by {who}, so I can't change it."
        if change.get("move", False) is None:
            return _ask("time", f"When should {_described(event)} move to?", event=event, change=change, series=series)
    if event.get("recurringEventId") and series is not True:
        verb = "Delete" if action == "delete" else "Change"
        return _ask(
            "scope", f"{_described(event)} is a repeating event. {verb} just this one, or the whole series?",
            event=event, action=action, change=change,
        )
    return _question(event, action, change, bool(series and event.get("recurringEventId")))


def _others(event: dict) -> list[dict]:
    return [guest for guest in event.get("attendees", []) if not guest.get("self") and not guest.get("resource")]


def _question(event: dict, action: str, change: dict | None, series: bool) -> str:
    """Say exactly what will happen, and wait for a yes."""

    target = google.get(event["recurringEventId"]) if series else event
    # Google leaves "self" out when someone else is the organizer.
    mine = not event.get("organizer") or bool(event["organizer"].get("self"))
    if action == "delete":
        notify = bool(_others(target)) and mine
        what = f"the whole series {_name(event)}, including past ones" if series else _described(event)
        text = f"Delete {what}?"
        if notify:
            text += " Google will email the guests that it's cancelled."
        elif not mine:
            text += " That only removes it from your calendar."
        return _ask("confirm", f"{text} Say yes or no.", do="delete", event=target, notify=notify, name=_name(event))

    body, text = _change(event, target, change, series)
    guests = body.get("attendees", target.get("attendees", []))
    notify = any(not guest.get("self") for guest in guests) or bool(change.get("remove_guests"))
    where = f"every {_name(event)} in the series" if series else _described(event)
    text = f"{text[0].upper()}{text[1:]} for {where}?" if not text.startswith("move") else f"Move {where}{text[4:]}?"
    if notify:
        text += " Google will email the guests."
    return _ask("confirm", f"{text} Say yes or no.", do="edit", event=target, body=body, notify=notify, series=series)


def _change(event: dict, target: dict, change: dict, series: bool) -> tuple[dict, str]:
    """What to send to Google for a change, and how to describe it."""

    if "title" in change:
        return {"summary": change["title"]}, f"change the name to {change['title']}"
    if "location" in change:
        return {"location": change["location"]}, f"change the location to {change['location']}"
    if "description" in change:
        return {"description": change["description"]}, f"replace the notes with '{change['description']}'"
    if "meet" in change:
        if change["meet"]:
            if target.get("hangoutLink"):
                raise CalendarProblem(f"{_name(event)} already has a Google Meet link.")
            return {"conferenceData": _meet_link()}, "add a Google Meet link"
        if not target.get("conferenceData") and not target.get("hangoutLink"):
            raise CalendarProblem(f"{_name(event)} has no Google Meet link.")
        return {"conferenceData": None}, "remove the Google Meet link"
    guests = target.get("attendees", [])
    known = {guest.get("email", "").lower() for guest in guests}
    if "add_guests" in change:
        new = [address for address in change["add_guests"] if address not in known]
        if not new:
            raise CalendarProblem(f"{_and(change['add_guests'])} is already invited to {_name(event)}.")
        return {"attendees": guests + [{"email": address} for address in new]}, f"invite {_and(new)}"
    if "remove_guests" in change:
        gone = [address for address in change["remove_guests"] if address in known]
        if not gone:
            raise CalendarProblem(f"{_and(change['remove_guests'])} isn't invited to {_name(event)}.")
        return {"attendees": [guest for guest in guests if guest.get("email", "").lower() not in gone]}, f"remove {_and(gone)}"
    return _new_times(event, target, change, series)


def _new_times(event: dict, target: dict, change: dict, series: bool) -> tuple[dict, str]:
    start, end, all_day = google.times(event)
    length = round((end - start).total_seconds() / 60)
    new_start, new_end, new_all_day = start, end, all_day
    if "move" in change:
        when = change["move"]
        if all_day and not (when.clock or when.exact):
            new_start = resolve(replace(when, all_day=True), _now(), near=start)[0]
            new_end = new_start + (end - start)
        else:
            new_start, new_end = resolve(when, _now(), near=start, length=60 if all_day else length)
            new_all_day = when.all_day
    elif all_day:
        raise CalendarProblem(f"{_name(event)} is an all-day event, so it has no time to change. Say 'move it to 5 pm' to give it one.")
    elif "shift" in change:
        new_start, new_end = (side + timedelta(minutes=change["shift"]) for side in (start, end))
    else:
        minutes = change["minutes"] if "minutes" in change else length + change["longer"]
        if minutes <= 0:
            raise CalendarProblem(f"{_name(event)} is only {_length(length)} long.")
        new_end = start + timedelta(minutes=minutes)
    if (new_start, new_end, new_all_day) == (start, end, all_day):
        raise CalendarProblem(f"{_name(event)} is already at that time.")
    if new_start != start and (new_start < _now() if not new_all_day else new_start.date() < _now().date()):
        raise CalendarProblem(f"{_span(new_start, new_end, new_all_day)} has already passed.")

    if new_start == start and not new_all_day:
        text = f"change the length to {_length(round((new_end - new_start).total_seconds() / 60))}"
    elif series:
        text = f"move to {_clock(new_start)} to {_clock(new_end)}"
    else:
        text = f"move to {_span(new_start, new_end, new_all_day)}"

    if series:
        if new_start.date() != start.date() or new_all_day != all_day or all_day:
            raise CalendarProblem(
                "I can only move a whole series to another time of the day. "
                "To change its days, use Google Calendar, or delete it and add it again."
            )
        # The first event's own clock time, so daylight saving stays right.
        first = datetime.fromisoformat(target["start"]["dateTime"]) + (new_start - start)
        last = first + (new_end - new_start)
        zone = target["start"].get("timeZone") or google.time_zone()
        return {
            side: {"dateTime": moment.replace(tzinfo=None).isoformat(), "timeZone": zone}
            for side, moment in (("start", first), ("end", last))
        }, text
    return {"start": _side(new_start, new_all_day), "end": _side(new_end, new_all_day)}, text


def _side(moment: datetime, all_day: bool) -> dict:
    # The empty one clears what was there when an event becomes all-day or stops being so.
    if all_day:
        return {"date": moment.date().isoformat(), "dateTime": None, "timeZone": None}
    return {"dateTime": google.aware(moment), "date": None}


def _meet_link() -> dict:
    return {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}


def _confirmed() -> str:
    pending = _take("confirm")
    if pending is None:
        return "There is nothing waiting for a yes."
    if pending["do"] == "create":
        return _insert(pending["body"], pending["event"])
    if pending["do"] == "delete":
        google.delete(pending["event"], pending["notify"])
        _remember(None)
        return f"Deleted {pending['name']}."
    changed = google.patch(pending["event"], pending["body"], pending["notify"])
    if pending["series"]:
        _remember(None)
        return f"Done. I changed the whole series {_name(changed)}."
    _remember(changed)
    return f"Done. {_described(changed)}."


# ------------------------------------------------------------
# New events
# ------------------------------------------------------------

def _create(event: dict) -> str:
    when: When = event["when"]
    if not when.has_time:
        name = event["title"] or "it"
        day = f" on {_day(when.day)}" if when.day else ""
        return _ask("time", f"What time should I put {name}{day}? You can also say all day.", new=event)
    if not event["title"]:
        _remember(None)
        return _ask("title", "What should I call it?", event=event)

    start, end = resolve(when, _now())
    if (start.date() < _now().date()) if when.all_day else start <= _now():
        raise CalendarProblem(f"{_span(start, end, when.all_day)} has already passed, so I didn't add it.")
    body = {"summary": event["title"]}
    if when.all_day:
        body["start"], body["end"] = ({"date": side.date().isoformat()} for side in (start, end))
    else:
        body["start"], body["end"] = ({"dateTime": google.aware(side)} for side in (start, end))
    if when.freq:
        body["recurrence"] = repeat_rule(when, start)
        if not when.all_day:
            zone = google.time_zone()
            body["start"]["timeZone"] = body["end"]["timeZone"] = zone
    if event["meet"]:
        body["conferenceData"] = _meet_link()
    if event["guests"]:
        body["attendees"] = [{"email": address} for address in event["guests"]]
        _remember(None)
        return _ask(
            "confirm",
            f"Add {_new_text(event, start, end)} and invite {_and(event['guests'])}? Google will email them. Say yes or no.",
            do="create", body=body, event=event,
        )
    return _insert(body, event)


def _new_text(event: dict, start: datetime, end: datetime) -> str:
    when = event["when"]
    text = f"{event['title']}, {_span(start, end, when.all_day)}"
    if when.freq:
        text += f", {_repeats(when)}"
    return text + (", with a Google Meet link" if event["meet"] else "")


def _insert(body: dict, event: dict) -> str:
    start, end, all_day = google.times(body)
    clashes = [] if all_day else _clashes(start, end)
    created = google.insert(body)
    # A series is only changed through one of its events, so "it" would be unclear.
    _remember(None if body.get("recurrence") else created)
    text = f"Added {_new_text(event, start, end)}."
    if event["guests"]:
        text += f" I invited {_and(event['guests'])}."
    if clashes:
        text += f" It overlaps {_and([_name(clash) for clash in clashes[:3]])}."
    return text


def _clashes(start: datetime, end: datetime) -> list[dict]:
    return [
        event for event in google.list_events(start, end)
        if not google.times(event)[2] and event.get("transparency") != "transparent" and not _is_declined(event)
    ]


# ------------------------------------------------------------
# Reading
# ------------------------------------------------------------

def _list(start: datetime, end: datetime, label: str, free: bool = False) -> str:
    events = [event for event in google.list_events(start, end) if not _is_declined(event)]
    period = label or f"{'' if start.date() in (_now().date(), _now().date() + timedelta(days=1)) else 'on '}{_day(start)}"
    if not events:
        return f"You're free {period}." if free else f"You have nothing {period}."
    _remember(events[0] if len(events) == 1 else None)
    parts, last_day = [], None
    several_days = end - start > timedelta(days=1)
    for event in events[:MAX_READ]:
        begins, ends, all_day = google.times(event)
        day = max(begins, start).date()
        text = f"{_name(event)}, all day" if all_day else f"{_name(event)}, {_clock(begins)} to {_clock(ends)}"
        if several_days and day != last_day:
            text = f"{_day(max(begins, start))}: {text}"
            last_day = day
        parts.append(text)
    more = f"; and {len(events) - MAX_READ} more" if len(events) > MAX_READ else ""
    return f"You have {len(events)} event{'s' * (len(events) != 1)} {period}. {'; '.join(parts)}{more}."


def _free(when: When) -> str:
    start, end = resolve(when, _now())
    clashes = _clashes(start, end)
    if not clashes:
        return f"You're free {_span(start, end, when.all_day)}."
    return f"You're busy then: {'; '.join(_described(event) for event in clashes[:3])}."


def _next() -> str:
    now = _now()
    for event in google.list_events(now, now + timedelta(days=SEARCH_DAYS)):
        start, _, all_day = google.times(event)
        if start > now and not all_day and not _is_declined(event):
            _remember(event)
            return f"Next is {_described(event)}."
    return "You have nothing coming up in the next six months."


def upcoming_events() -> str:
    """The events of the coming weeks, with only the next one of each series."""

    now = _now()
    events, seen = [], set()
    for event in google.list_events(now, now + timedelta(days=UPCOMING_DAYS)):
        series = event.get("recurringEventId")
        if _is_declined(event) or (series and series in seen):
            continue
        seen.add(series)
        events.append(event)
    if not events:
        return f"You have no events in the next {UPCOMING_DAYS} days."
    listed = "; ".join(_described(event) + (", repeating" if event.get("recurringEventId") else "") for event in events[:MAX_READ])
    more = f"; and {len(events) - MAX_READ} more" if len(events) > MAX_READ else ""
    return f"You have {len(events)} event{'s' * (len(events) != 1)} in the next {UPCOMING_DAYS} days: {listed}{more}."


def _look_up(reference: dict) -> str:
    if reference.get("it"):
        event = _last_event()
        return f"{_described(event)}." if event else "Which event do you mean?"
    events = _find(reference)
    if not events:
        return f"I couldn't find {_what(reference)} on your calendar."
    _remember(events[0] if len(events) == 1 else None)
    more = f"; and {len(events) - MAX_CHOICES} more" if len(events) > MAX_CHOICES else ""
    return "; ".join(_described(event) for event in events[:MAX_CHOICES]) + more + "."


# ------------------------------------------------------------
# Running an action
# ------------------------------------------------------------

def is_calendar_action(action) -> bool:
    return isinstance(action, str) and action.startswith("calendar_")


def _alerts(on: bool, minutes: int | None = None) -> str:
    if minutes is not None and not 1 <= minutes <= 120:
        return "Alerts can come 1 to 120 minutes before an event."
    settings = calendar_alerts.change_settings(on, minutes)
    if not on:
        return "Calendar alerts are off."
    return f"Calendar alerts are on. I'll tell you {_length(settings['minutes'])} before an event."


def _answer_time(when: When) -> str:
    pending = _take("time")
    if pending is None:
        return "There is no question waiting."
    if "new" in pending:
        event, asked = pending["new"], pending["new"]["when"]
        merged = replace(
            asked, day=when.day or asked.day, part=when.part or asked.part, exact=when.exact, clock=when.clock,
            end_clock=when.end_clock, minutes=when.minutes or asked.minutes, all_day=when.all_day,
        )
        return _create({**event, "when": merged})
    return _go_on(pending["event"], "edit", {"move": when}, pending["series"])


def _run(name: str, arguments: dict) -> str:
    if name == "no":
        return "Okay, I left your calendar alone." if _take() else "There is nothing to cancel."
    if name == "repeat":
        pending = _peek()
        return pending["question"] if pending else "There is no question waiting."
    if name == "yes":
        return _confirmed()
    if name == "scope":
        pending = _take("scope")
        if pending is None:
            return "There is no question waiting."
        return _question(pending["event"], pending["action"], pending["change"], arguments["series"])
    if name == "pick":
        pending = _take("pick")
        if pending is None:
            return "There is no question waiting."
        return _one_of(arguments["events"], pending["action"], pending["change"], pending["series"])
    if name == "time":
        return _answer_time(arguments["when"])
    if name == "title":
        pending = _take("title")
        if pending is None:
            return "There is no question waiting."
        return _create({**pending["event"], "title": calendar_phrases._quoted(arguments["title"])})

    _take()
    if name == "connect":
        return calendar_auth.connect(calendar_alerts.say)
    if name == "disconnect":
        _remember(None)
        done = calendar_auth.disconnect()
        return "Your calendar is disconnected from April." if done else "Your calendar wasn't connected."
    if name == "status":
        google.time_zone()
        return "Your calendar is connected."
    if name == "alerts":
        return _alerts(**arguments)
    if name == "unclear":
        return arguments["reason"]
    if name == "create":
        return _create(arguments)
    if name in ("edit", "delete"):
        return _with_event(arguments["reference"], name, arguments.get("change"))
    if name == "list":
        return _list(**arguments)
    if name == "free":
        return _free(arguments["when"])
    if name == "next":
        return _next()
    if name == "find":
        return _look_up(arguments["reference"])
    return "I don't know that calendar command."


def handle_calendar_action(action: str, arguments: dict | None = None) -> str:
    """Run a calendar command and return the sentence to say."""

    from control.agent import agent as pc_agent
    from control.commands import _forget_other_questions

    # A "yes" after this must only answer the calendar.
    _forget_other_questions()
    pc_agent.forget_question()
    try:
        return _run(action.removeprefix("calendar_"), arguments if isinstance(arguments, dict) else {})
    except CalendarProblem as problem:
        return str(problem)
    except Exception as error:
        print(f"[CALENDAR] {type(error).__name__}: {error}")
        return "Something went wrong with the calendar. Please check it before trying again."
