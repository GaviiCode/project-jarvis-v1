"""The updates April offers when she starts or wakes: today's weather, mail, events and reminders."""

from __future__ import annotations

import re
import threading
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from email.utils import parseaddr

from automation import weather_commands
from automation.calendar_auth import CalendarProblem
from automation.calendar_commands import _and, _clock, _day, upcoming_events
from automation.reminders import ReminderScheduler
from automation.weather import WeatherProblem
from config.gmail_accounts import gmail_service
from memory import checkins

OFFER = "All systems initialized. Would you like me to give you all the updates?"

QUESTION_SECONDS = 120
MAX_SENDERS = 15
# Looking up who sent a message takes one request each.
MAX_LOOKUPS = 100
BATCH = 20

_YES = (
    r"(?:(?:yes|yeah|yep|yup|yah|ya|sure|ok|okay|of course|absolutely|definitely|go ahead|go on|please do|do it|why not)"
    r"(?: (?:yes|sure|please|sir|april|jarvis|go ahead|do it|do|i would|i do|of course))*"
    r"(?: (?:give|tell|read)(?: it)?(?: to)?(?: me)?(?: (?:all )?(?:of )?(?:the |my )?updates?)?)?|please|tell me|i would)"
)
_NO = (
    r"(?:no|nope|nah|not now|not right now|not yet|later|maybe later|skip it|i'?m good)"
    r"(?: (?:no|thanks|thank you|sir|april|jarvis|not now|not right now|later|maybe later|need|i'?m good|it'?s (?:ok|okay|fine)))*"
)
_REQUEST = (
    r"(?:(?:please|can you|could you|would you) )*(?:give|tell|read)(?: me)?(?: all)?(?: of)?(?: the| my)?(?: daily| latest)? updates"
    r"(?: please| again| now)*|(?:what are|what're) (?:all )?(?:the|my)(?: latest)? updates"
)

_lock = threading.Lock()
_asked_until = 0.0
# Mail, events and weather being looked up while April greets, and until when they count.
_ahead: tuple[float, list[Future]] | None = None


# ------------------------------------------------------------
# The question, and its answer
# ------------------------------------------------------------

def greeting(now: datetime) -> str:
    part = "morning" if 5 <= now.hour < 12 else "afternoon" if 12 <= now.hour < 17 else "evening"
    return f"Good {part}, Sir. {OFFER}"


def ask() -> str:
    """The greeting. The next "yes" or "no" answers it."""

    global _asked_until
    from automation import calendar_commands
    from control.agent import agent as pc_agent
    from control.commands import _forget_other_questions

    # A "yes" now must not answer something asked before April slept.
    _forget_other_questions()
    pc_agent.forget_question()
    calendar_commands.forget_question()
    weather_commands.forget_question()
    with _lock:
        _asked_until = time.monotonic() + QUESTION_SECONDS
    _look_ahead()
    return greeting(datetime.now())


def forget_question() -> bool:
    """Drop the waiting question. Returns whether there was one."""

    global _asked_until
    with _lock:
        waiting, _asked_until = time.monotonic() < _asked_until, 0.0
    return waiting


def parse_command(text: str) -> dict | None:
    """An updates action, or None. Any other sentence drops the question."""

    plain = re.sub(r"[^a-z' ]", " ", str(text).lower().replace("’", "'"))
    plain = " ".join(plain.split())
    plain = re.sub(r"^(?:(?:hey|okay|ok) )?(?:april|jarvis) ", "", plain)
    waiting = forget_question()
    if re.fullmatch(_REQUEST, plain) or (waiting and re.fullmatch(_YES, plain)):
        return {"action": "updates_give", "arguments": {}}
    if waiting and re.fullmatch(_NO, plain):
        return {"action": "updates_skip", "arguments": {}}
    return None


def is_updates_action(action) -> bool:
    return isinstance(action, str) and action.startswith("updates_")


def handle_updates_action(action: str) -> str:
    question = checkins.after_updates()
    if action == "updates_give":
        return "\n".join(filter(None, (give_updates(), question)))
    return f"Okay, Sir. {question}" if question else "Okay, Sir. I'm here when you need me."


# ------------------------------------------------------------
# The updates
# ------------------------------------------------------------

def _look_up() -> list[Future]:
    pool = ThreadPoolExecutor(3, thread_name_prefix="updates")
    running = [pool.submit(_mail), pool.submit(upcoming_events), pool.submit(weather_commands.home_update)]
    pool.shutdown(wait=False)
    return running


def _look_ahead() -> None:
    """Start looking now, so that a "yes" is answered without waiting for Google."""

    global _ahead
    with _lock:
        _ahead = (time.monotonic() + QUESTION_SECONDS, _look_up())


def give_updates() -> str:
    """Weather at home, mail, events, then reminders. A part that fails doesn't stop the others."""

    global _ahead
    with _lock:
        ahead, _ahead = _ahead, None
    early = ahead is not None and time.monotonic() < ahead[0]
    mail, events, outside = ahead[1] if early else _look_up()
    return "\n".join(filter(None, (
        _outcome(outside.result, "I couldn't check the weather.", weather_commands.home_update if early else None),
        # The internet may not have been back yet when the PC had just woken.
        _outcome(mail.result, "I couldn't check your mail.", _mail if early else None),
        _outcome(events.result, "I couldn't check your calendar.", upcoming_events if early else None),
        _outcome(_reminders, "I couldn't check your reminders."),
    )))


def _outcome(get, failed: str, again=None) -> str:
    try:
        return get()
    except Exception as error:
        if again is not None:
            return _outcome(again, failed)
        if isinstance(error, (CalendarProblem, WeatherProblem)):
            return str(error)
        print(f"[UPDATES] {failed} {type(error).__name__}")
        return failed


def _sender(header: str) -> str:
    name, address = parseaddr(header)
    # The voice leaves out email addresses, so those are written in words.
    text = " ".join((name or address).replace("@", " at ").split())
    return text[:60] or "an unknown sender"


def _mail() -> str:
    from google.auth.exceptions import RefreshError

    try:
        total, senders = _todays_senders()
    except FileNotFoundError:
        return "Your Gmail isn't connected, so I couldn't check your mail."
    except RefreshError:
        return "The Gmail sign-in has expired, so I couldn't check your mail. Say 'reauthenticate Gmail' to sign in again."
    if not total:
        return "You got no emails today."
    text = f"You got {total} email{'s' * (total != 1)} today"
    counts = Counter(senders).most_common()
    if not counts:
        return f"{text}, but I couldn't check who sent them."
    if len(counts) == 1 and len(senders) == total:
        return f"{text}, from {counts[0][0]}."
    shown = [name if count == 1 else f"{count} from {name}" for name, count in counts[:MAX_SENDERS]]
    rest = total - sum(count for _, count in counts[:MAX_SENDERS])
    if rest:
        shown.append(f"{rest} more")
    return f"{text}: {_and(shown)}."


def _todays_senders() -> tuple[int, list[str]]:
    """How many messages reached the inbox since midnight, and who sent them."""

    service = gmail_service()
    messages = service.users().messages()
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    ids, page = [], None
    while True:
        answer = messages.list(
            userId="me", q=f"in:inbox after:{int(midnight.timestamp())}", maxResults=500, pageToken=page,
        ).execute()
        ids += [item["id"] for item in answer.get("messages", [])]
        page = answer.get("nextPageToken")
        if not page:
            break

    senders = []

    def add(_, message, error):
        if error is None:
            headers = message.get("payload", {}).get("headers", [])
            senders.append(_sender(headers[0]["value"] if headers else ""))

    for first in range(0, min(len(ids), MAX_LOOKUPS), BATCH):
        batch = service.new_batch_http_request(callback=add)
        for message_id in ids[first:min(first + BATCH, MAX_LOOKUPS)]:
            batch.add(messages.get(userId="me", id=message_id, format="metadata", metadataHeaders=["From"]))
        batch.execute()
    return len(ids), senders


def _reminders() -> str:
    pending = sorted(
        ((datetime.fromisoformat(item["due_at"]), item["message"]) for item in ReminderScheduler().list_pending()),
        key=lambda item: item[0],
    )
    if not pending:
        return "You have no pending reminders."
    listed = "; ".join(f"{message}, {_day(due)} at {_clock(due)}" for due, message in pending)
    return f"You have {len(pending)} reminder{'s' * (len(pending) != 1)}: {listed}."
