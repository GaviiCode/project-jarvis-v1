"""Google Calendar API calls on the user's main calendar."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from automation.calendar_auth import CalendarProblem, NotConnected, load_credentials

CALENDAR = "primary"
TIMEOUT_SECONDS = 20
# Marks the entries that only exist so that Google emails a reminder.
REMINDER_MARK = "april_reminder"


def _service():
    import google_auth_httplib2
    import httplib2
    from googleapiclient.discovery import build

    http = google_auth_httplib2.AuthorizedHttp(load_credentials(), http=httplib2.Http(timeout=TIMEOUT_SECONDS))
    return build("calendar", "v3", http=http, cache_discovery=False)


def _problem(error) -> CalendarProblem:
    status = int(error.resp.status)
    try:
        details = json.loads(error.content)["error"]
        reasons = {item.get("reason") for item in details.get("errors", [])}
    except (ValueError, KeyError, TypeError, AttributeError):
        reasons = set()
    print(f"[CALENDAR] Google answered {status} {sorted(filter(None, reasons))}")
    if "accessNotConfigured" in reasons:
        return CalendarProblem(
            "The Google Calendar API is switched off for your Google Cloud project. "
            "Enable it in the Google Cloud console, wait a few minutes and try again."
        )
    if status == 401 or "insufficientPermissions" in reasons:
        return NotConnected("April isn't allowed to use this calendar. Say 'connect my calendar' to sign in again.")
    if status in (404, 410):
        return CalendarProblem("That event isn't on your calendar any more.")
    if status == 412:
        return CalendarProblem("That event changed in the meantime, so I left it alone. Ask me again if you still want to.")
    if status == 429 or reasons & {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"}:
        return CalendarProblem("Google Calendar is getting too many requests. Try again in a minute.")
    if status >= 500:
        return CalendarProblem("Google Calendar is having problems. Try again in a minute.")
    return CalendarProblem("Google Calendar didn't allow that.")


def _run(make_request, changes: bool = False):
    from google.auth.exceptions import RefreshError, TransportError
    from googleapiclient.errors import HttpError
    from httplib2 import HttpLib2Error

    try:
        return make_request(_service().events()).execute()
    except HttpError as error:
        raise _problem(error) from None
    except RefreshError:
        raise NotConnected("The calendar sign-in has expired. Say 'connect my calendar' to sign in again.") from None
    except (TransportError, HttpLib2Error, OSError) as error:
        print(f"[CALENDAR] {type(error).__name__}")
        message = "I couldn't reach Google Calendar."
        if changes:
            message += " The change may or may not have been saved, so check before trying again."
        raise CalendarProblem(message) from None


def aware(moment: datetime) -> str:
    """This PC's local time, written with its UTC offset."""

    return moment.astimezone().isoformat()


def times(event: dict) -> tuple[datetime, datetime, bool]:
    """Start and end in this PC's time, and whether it is an all-day event."""

    start, end = event["start"], event.get("end") or event["start"]
    if "dateTime" in start:
        return tuple(
            datetime.fromisoformat(side["dateTime"]).astimezone().replace(tzinfo=None) for side in (start, end)
        ) + (False,)
    first, last = date.fromisoformat(start["date"]), date.fromisoformat(end["date"])
    return datetime(first.year, first.month, first.day), datetime(last.year, last.month, last.day), True


def _is_reminder(event: dict) -> bool:
    return REMINDER_MARK in event.get("extendedProperties", {}).get("private", {})


def list_events(start: datetime, end: datetime) -> list[dict]:
    """Events overlapping a period, in order, with repeats as single events.

    April's own reminders are left out: she keeps those herself.
    """

    events, page = [], None
    while True:
        def request(api, token=page):
            return api.list(
                calendarId=CALENDAR, timeMin=aware(start), timeMax=aware(end), singleEvents=True,
                orderBy="startTime", maxResults=1000, pageToken=token,
            )
        answer = _run(request)
        events += answer.get("items", [])
        page = answer.get("nextPageToken")
        if not page:
            break
    return [
        event for event in events
        if event.get("start") and event.get("status") != "cancelled" and event.get("eventType") != "workingLocation"
        and not _is_reminder(event)
    ]


def time_zone() -> str:
    now = datetime.now()
    answer = _run(lambda api: api.list(
        calendarId=CALENDAR, timeMin=aware(now), timeMax=aware(now + timedelta(minutes=1)), maxResults=1,
    ))
    return answer.get("timeZone") or "UTC"


def get(event_id: str) -> dict:
    return _run(lambda api: api.get(calendarId=CALENDAR, eventId=event_id))


def insert(body: dict) -> dict:
    return _run(lambda api: api.insert(
        calendarId=CALENDAR, body=body, conferenceDataVersion=1,
        sendUpdates="all" if body.get("attendees") else "none",
    ), changes=True)


def insert_reminder(due: datetime, message: str) -> dict:
    """Have Google email the user at a time, whether or not this PC is on then."""

    return insert({
        "summary": f"Reminder: {message}",
        "start": {"dateTime": aware(due)},
        "end": {"dateTime": aware(due + timedelta(minutes=5))},
        "transparency": "transparent",
        "reminders": {"useDefault": False, "overrides": [{"method": "email", "minutes": 0}]},
        "extendedProperties": {"private": {REMINDER_MARK: "1"}},
    })


def _unchanged(request, event: dict):
    """Google refuses the request if the event was changed since we read it."""

    if event.get("etag"):
        request.headers["If-Match"] = event["etag"]
    return request


def patch(event: dict, body: dict, notify: bool) -> dict:
    return _run(lambda api: _unchanged(api.patch(
        calendarId=CALENDAR, eventId=event["id"], body=body, conferenceDataVersion=1,
        sendUpdates="all" if notify else "none",
    ), event), changes=True)


def delete(event: dict, notify: bool) -> None:
    _run(lambda api: _unchanged(api.delete(
        calendarId=CALENDAR, eventId=event["id"], sendUpdates="all" if notify else "none",
    ), event), changes=True)
