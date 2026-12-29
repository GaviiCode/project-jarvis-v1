import copy
import json
from datetime import date, datetime, timedelta

import pytest

from automation import calendar_alerts, calendar_auth, calendar_commands, google_calendar
from automation.calendar_phrases import parse, repeat_rule, resolve
from brain.intent_parser import IntentParser

NOW = datetime(2026, 12, 28, 15, 0)  # a Monday afternoon


# ------------------------------------------------------------
# A small Google Calendar
# ------------------------------------------------------------

class Request:
    def __init__(self, run):
        self.run, self.headers = run, {}

    def execute(self):
        return copy.deepcopy(self.run(self.headers))


def refuse(status, reason="x"):
    import httplib2
    from googleapiclient.errors import HttpError

    content = json.dumps({"error": {"errors": [{"reason": reason}], "message": reason}}).encode()
    raise HttpError(httplib2.Response({"status": status}), content)


class FakeGoogle:
    def __init__(self):
        self.items, self.calls, self.fail = {}, [], None

    def events(self):
        return self

    def add(self, title, start, minutes=60, **extra):
        event = {
            "id": f"e{len(self.items) + 1}", "etag": f"tag{len(self.items) + 1}", "status": "confirmed",
            "summary": title, "organizer": {"self": True},
            "start": {"dateTime": google_calendar.aware(start)},
            "end": {"dateTime": google_calendar.aware(start + timedelta(minutes=minutes))}, **extra,
        }
        self.items[event["id"]] = event
        return event

    def _request(self, name, run, **details):
        def go(headers):
            if self.fail:
                refuse(*self.fail)
            self.calls.append((name, details))
            return run(headers)
        return Request(go)

    def _checked(self, event_id, headers):
        if event_id not in self.items:
            refuse(404)
        if headers.get("If-Match") not in (None, self.items[event_id]["etag"]):
            refuse(412)
        return self.items[event_id]

    def list(self, timeMin, timeMax, **_):
        def run(headers):
            first, last = (datetime.fromisoformat(value).replace(tzinfo=None) for value in (timeMin, timeMax))
            found = [
                event for event in self.items.values()
                if not event.get("recurrence") and google_calendar.times(event)[0] < last and google_calendar.times(event)[1] > first
            ]
            return {"items": sorted(found, key=lambda event: google_calendar.times(event)[0]), "timeZone": "Asia/Kolkata"}
        return self._request("list", run)

    def get(self, eventId, **_):
        return self._request("get", lambda headers: self._checked(eventId, headers))

    def insert(self, body, sendUpdates, **_):
        def run(headers):
            event = {**body, "id": f"e{len(self.items) + 1}", "etag": "new", "organizer": {"self": True}}
            self.items[event["id"]] = event
            return event
        return self._request("insert", run, body=body, notify=sendUpdates)

    def patch(self, eventId, body, sendUpdates, **_):
        def run(headers):
            event = self._checked(eventId, headers)
            for key, value in body.items():
                if isinstance(value, dict) and isinstance(event.get(key), dict):
                    event[key] = {name: item for name, item in {**event[key], **value}.items() if item is not None}
                else:
                    event[key] = value
            return event
        return self._request("patch", run, id=eventId, body=body, notify=sendUpdates)

    def delete(self, eventId, sendUpdates, **_):
        def run(headers):
            self._checked(eventId, headers)
            del self.items[eventId]
            return ""
        return self._request("delete", run, id=eventId, notify=sendUpdates)

    def changes(self):
        return [name for name, _ in self.calls if name not in ("list", "get")]


@pytest.fixture
def google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(google_calendar, "_service", lambda: fake)
    monkeypatch.setattr(calendar_commands, "_now", lambda: NOW)
    return fake


def say(text):
    """What April answers, going through the real parser."""

    entities = IntentParser().parse(text).entities
    assert calendar_commands.is_calendar_action(entities.get("action")), f"{text}: {entities}"
    return calendar_commands.handle_calendar_action(entities["action"], entities["arguments"])


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute)


# ------------------------------------------------------------
# Understanding
# ------------------------------------------------------------

@pytest.mark.parametrize("text, title, start, end", [
    ("add lunch with Sam tomorrow at 1 pm for 2 hours", "Lunch with Sam", "2026-12-29 13:00", "2026-12-29 15:00"),
    ("Schedule dentist Friday 3 to 4 P.M.", "Dentist", "2027-01-01 15:00", "2027-01-01 16:00"),
    ("Hey April, add a meeting tomorrow at 5 please.", "Meeting", "2026-12-29 17:00", "2026-12-29 18:00"),
    ("create an event tomorrow at 5 called Friday review", "Friday review", "2026-12-29 17:00", "2026-12-29 18:00"),
    ("add a meeting tomorrow from 9 to 10 am and name it Agenda meeting", "Agenda meeting", "2026-12-29 09:00", "2026-12-29 10:00"),
    ("add a meeting and name it Agenda meeting tomorrow at 9 am", "Agenda meeting", "2026-12-29 09:00", "2026-12-29 10:00"),
    ("Add an event tomorrow at 5 pm, and call it Gym with Sam.", "Gym with Sam", "2026-12-29 17:00", "2026-12-29 18:00"),
    ("schedule a meeting tomorrow at 5 pm then title the meeting budget review", "Budget review", "2026-12-29 17:00", "2026-12-29 18:00"),
    ("create an event tomorrow at 5 pm and the name should be Party", "Party", "2026-12-29 17:00", "2026-12-29 18:00"),
    ("add an event on my calendar tomorrow at 5 pm with the name of Party", "Party", "2026-12-29 17:00", "2026-12-29 18:00"),
    ("add lunch tomorrow at 1 pm and call Sam", "Lunch and call Sam", "2026-12-29 13:00", "2026-12-29 14:00"),
    ("create an event called lunch tomorrow at noon", "Lunch", "2026-12-29 12:00", "2026-12-29 13:00"),
    ("add a 30 minute meeting with Raj on friday at 11", "Meeting with Raj", "2027-01-01 11:00", "2027-01-01 11:30"),
    ("add meeting tomorrow 11 to 1 pm", "Meeting", "2026-12-29 11:00", "2026-12-29 13:00"),
    ("add dinner from 10 pm to 1 am tonight", "Dinner", "2026-12-28 22:00", "2026-12-29 01:00"),
    ("schedule a call with mum at 9 am", "Call with mum", "2026-12-29 09:00", "2026-12-29 10:00"),
    ("add a meeting today at 8", "Meeting", "2026-12-28 20:00", "2026-12-28 21:00"),
    ("add review on 2026-12-31 at 18:00", "Review", "2026-12-31 18:00", "2026-12-31 19:00"),
    ("add call bank in 2 hours to my calendar", "Call bank", "2026-12-28 17:00", "2026-12-28 18:00"),
    ("add a holiday on 2 January all day", "Holiday", "2027-01-02 00:00", "2027-01-03 00:00"),
    ("add a meeting next monday at 10", "Meeting", "2027-01-04 10:00", "2027-01-04 11:00"),
    ("make an appointment for 5 pm", "Appointment", "2026-12-28 17:00", "2026-12-28 18:00"),
    ("add a meeting at 3 o'clock tomorrow", "Meeting", "2026-12-29 15:00", "2026-12-29 16:00"),
    ("add a meeting for an hour and a half tomorrow at 2.30 pm", "Meeting", "2026-12-29 14:30", "2026-12-29 16:00"),
])
def test_new_events(text, title, start, end):
    command = parse(text, NOW)
    assert command["action"] == "calendar_create"
    assert command["arguments"]["title"] == title
    assert [f"{side:%Y-%m-%d %H:%M}" for side in resolve(command["arguments"]["when"], NOW)] == [start, end]


@pytest.mark.parametrize("text, first, rule", [
    ("add gym every Monday at 7 am", "2027-01-04 07:00", "FREQ=WEEKLY;BYDAY=MO"),
    ("add gym every Monday at 5 pm", "2026-12-28 17:00", "FREQ=WEEKLY;BYDAY=MO"),
    ("add yoga every tuesday and thursday at 6 pm for 4 weeks", "2026-12-29 18:00", "FREQ=WEEKLY;BYDAY=TU,TH;COUNT=8"),
    ("add standup every weekday at 9 am", "2026-12-29 09:00", "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"),
    ("add a weekly team meeting on wednesday at 10", "2026-12-30 10:00", "FREQ=WEEKLY"),
    ("add gym every other friday at 6 pm", "2027-01-01 18:00", "FREQ=WEEKLY;INTERVAL=2;BYDAY=FR"),
    ("add rent monthly on 1 january all day", "2027-01-01 00:00", "FREQ=MONTHLY"),
    ("add vitamins every day at 8 am 10 times", "2026-12-29 08:00", "FREQ=DAILY;COUNT=10"),
])
def test_repeats(text, first, rule):
    when = parse(text, NOW)["arguments"]["when"]
    start = resolve(when, NOW)[0]
    assert f"{start:%Y-%m-%d %H:%M}" == first
    assert repeat_rule(when, start) == [f"RRULE:{rule}"]


def test_repeat_until_a_day():
    when = parse("add standup every weekday at 9 am until 31 january", NOW)["arguments"]["when"]
    assert when.until == datetime(2027, 1, 31)
    assert ";UNTIL=202701" in repeat_rule(when, NOW)[0]


@pytest.mark.parametrize("text", [
    "play my calendar song", "remind me about my meeting at 5 pm", "open google calendar", "open my calendar",
    "schedule an email to sam tomorrow at 5 pm", "add milk to my shopping list tomorrow at 5 pm", "cancel the scan",
    "move the mouse to the left", "delete the report file from friday", "change the volume to 5", "set volume to 50",
    "when is my birthday", "yes", "no", "delete it", "move it to 6", "remember that my meeting is on friday",
    "email sam about the meeting tomorrow at 5", "add this song to my playlist", "remind me an hour before the meeting to eat",
    "pause", "what time is it", "read my emails", "make it louder", "stop", "add a target", "close the window",
])
def test_other_sentences_are_left_alone(text):
    assert not str(IntentParser().parse(text).entities.get("action", "")).startswith("calendar_")


def test_impossible_times_are_not_guessed(google):
    assert "don't know the date" in say("add party on february 31 at 5 pm")
    assert "isn't a time" in say("add a meeting tomorrow at 25")
    google.add("Dentist", at(29, 15))
    assert "couldn't tell when" in say("move my dentist appointment to someday")
    assert google.changes() == []


# ------------------------------------------------------------
# New events
# ------------------------------------------------------------

def test_new_event_is_added_at_once_and_read_back(google):
    assert say("add lunch with Sam tomorrow at 1 pm") == "Added Lunch with Sam, tomorrow, Tuesday, 29 December, 1 pm to 2 pm."
    name, details = google.calls[-1]
    assert name == "insert" and details["notify"] == "none"
    assert datetime.fromisoformat(details["body"]["start"]["dateTime"]).replace(tzinfo=None) == at(29, 13)


def test_overlap_is_mentioned(google):
    google.add("Standup", at(29, 13, 30))
    google.add("Later", at(29, 14))
    assert say("add lunch tomorrow at 1 pm").endswith("It overlaps Standup.")


def test_missing_time_and_name_are_asked_for(google):
    assert say("add a meeting with Raj tomorrow").startswith("What time should I put Meeting with Raj")
    assert "5 pm to 6 pm" in say("at 5")
    assert say("add an event tomorrow at 3") == "What should I call it?"
    assert "Added Budget review, tomorrow" in say("Budget review")
    assert len(google.items) == 2


def test_question_instead_of_a_name_is_not_used(google):
    say("add an event tomorrow at 3")
    intent = IntentParser().parse("what's the weather like")
    assert not calendar_commands.is_calendar_action(intent.entities.get("action"))
    assert google.items == {}


def test_past_times_are_refused(google):
    assert "already passed" in say("add a meeting today at 9 am")
    assert google.items == {}


def test_repeating_event_carries_the_time_zone(google):
    assert "every Monday" in say("add gym every monday at 7 am")
    body = google.calls[-1][1]["body"]
    assert body["recurrence"] == ["RRULE:FREQ=WEEKLY;BYDAY=MO"]
    assert body["start"]["timeZone"] == "Asia/Kolkata"


def test_guests_are_only_invited_after_a_yes(google):
    asked = say("set up a meeting with sam at example dot com tomorrow at 4 pm with a google meet link")
    assert "invite sam@example.com" in asked and "Google will email them" in asked
    assert google.changes() == []
    assert "I invited sam@example.com" in say("yes")
    details = google.calls[-1][1]
    assert details["notify"] == "all"
    assert details["body"]["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet"


# ------------------------------------------------------------
# Edits and deletes
# ------------------------------------------------------------

def test_move_waits_for_a_yes(google):
    event = google.add("Dentist", at(30, 15), 30)
    asked = say("move my dentist appointment to 4 pm")
    assert asked == (
        "Move Dentist, Wednesday, 30 December, 3 pm to 3:30 pm to Wednesday, 30 December, 4 pm to 4:30 pm? Say yes or no."
    )
    assert google.changes() == []
    assert say("yes").startswith("Done. Dentist")
    assert google_calendar.times(google.items[event["id"]]) == (at(30, 16), at(30, 16, 30), False)


def test_no_and_other_sentences_drop_the_question(google):
    google.add("Dentist", at(30, 15))
    say("cancel my dentist appointment")
    assert "left your calendar alone" in say("no")
    say("cancel my dentist appointment")
    IntentParser().parse("play some jazz")
    assert IntentParser().parse("yes").intent == "chat"
    assert google.changes() == []


def test_old_question_expires(google, monkeypatch):
    google.add("Dentist", at(30, 15))
    say("cancel my dentist appointment")
    later = calendar_commands.time.monotonic() + 61
    monkeypatch.setattr(calendar_commands.time, "monotonic", lambda: later)
    assert not calendar_commands.has_pending()
    assert calendar_commands.handle_calendar_action("calendar_yes") == "There is nothing waiting for a yes."
    assert google.changes() == []


def test_event_changed_since_the_question_is_left_alone(google):
    event = google.add("Dentist", at(30, 15))
    say("cancel my dentist appointment")
    google.items[event["id"]]["etag"] = "other"
    assert "changed in the meantime" in say("yes")
    assert event["id"] in google.items


def test_delete(google):
    google.add("Dentist", at(30, 15))
    assert say("delete my dentist appointment").startswith("Delete Dentist, Wednesday, 30 December")
    assert say("yes") == "Deleted Dentist."
    assert google.items == {}


@pytest.mark.parametrize("answer, kept", [("the second one", "Team meeting"), ("the 5 pm one", "Team meeting"), ("budget", "Team meeting")])
def test_which_one(google, answer, kept):
    google.add("Team meeting", at(29, 10))
    google.add("Budget meeting", at(29, 17))
    google.add("Lunch", at(29, 13))
    assert say("cancel my meeting tomorrow").startswith("I found 2 events: 1, Team meeting")
    assert say("yes").startswith("I found 2 events")  # a yes picks nothing
    assert "Budget meeting" in say(answer)
    say("yes")
    assert [event["summary"] for event in google.items.values()] == [kept, "Lunch"]


@pytest.mark.parametrize("text, start, end", [
    ("move it to 6", at(29, 18), at(29, 19)),
    ("move it to friday", datetime(2027, 1, 1, 17), datetime(2027, 1, 1, 18)),
    ("move it to 2 january at 11 am", datetime(2027, 1, 2, 11), datetime(2027, 1, 2, 12)),
    ("push it back 30 minutes", at(29, 17, 30), at(29, 18, 30)),
    ("make it an hour earlier", at(29, 16), at(29, 17)),
    ("make it 30 minutes", at(29, 17), at(29, 17, 30)),
    ("make it 30 minutes longer", at(29, 17), at(29, 18, 30)),
    ("move it to tomorrow 3 to 5 pm", at(29, 15), at(29, 17)),
])
def test_it_means_the_last_event(google, text, start, end):
    say("add review tomorrow at 5 pm")
    say(text)
    say("yes")
    assert google_calendar.times(google.items["e1"])[:2] == (start, end)


def test_move_without_a_time_asks(google):
    google.add("Dentist", at(30, 15))
    assert say("reschedule my dentist appointment").startswith("When should Dentist")
    assert "to Friday, 1 January 2027, 3 pm" in say("friday")
    say("yes")
    assert google_calendar.times(google.items["e1"])[0] == datetime(2027, 1, 1, 15)


def test_all_day_event_gets_a_time_and_back(google):
    google.add("Trip", at(30, 0))
    google.items["e1"].update(start={"date": "2026-12-30"}, end={"date": "2026-12-31"})
    say("move the trip event to 5 pm")
    say("yes")
    assert google_calendar.times(google.items["e1"]) == (at(30, 17), at(30, 18), False)
    say("move the trip event to tomorrow all day")
    say("yes")
    assert google.items["e1"]["start"] == {"date": "2026-12-29"}


def test_name_place_guests_and_meet(google):
    google.add("Gym", at(29, 7), attendees=[{"email": "me@example.com", "self": True}])
    for text in ("rename the gym event to Workout", "change the location of my workout event to Main Street",
                 "invite sam@example.com to the workout event", "add a meet link to the workout event"):
        say(text)
        say("yes")
    event = google.items["e1"]
    assert (event["summary"], event["location"]) == ("Workout", "Main Street")
    assert [guest["email"] for guest in event["attendees"]] == ["me@example.com", "sam@example.com"]
    assert "createRequest" in event["conferenceData"]
    assert [details["notify"] for name, details in google.calls if name == "patch"] == ["none", "none", "all", "all"]


def test_guest_without_an_address_is_not_guessed(google):
    assert "full email address" in say("invite sam to the meeting")


def test_events_of_others(google):
    google.add("All hands", at(29, 11), organizer={"displayName": "Raj"}, attendees=[{"email": "me@x.com", "self": True}, {"email": "r@x.com"}])
    assert "organized by Raj" in say("move the all hands meeting to 5 pm")
    assert "only removes it from your calendar" in say("cancel the all hands meeting")
    say("yes")
    assert google.calls[-1][1]["notify"] == "none"


def series(google):
    master = google.add("Gym", at(21, 7), recurrence=["RRULE:FREQ=WEEKLY;BYDAY=MO"])
    master["start"]["timeZone"] = "Asia/Kolkata"
    for day in (4, 11):
        google.add("Gym", datetime(2027, 1, day, 7), recurringEventId=master["id"])
    return master["id"]


def test_one_of_a_series(google):
    series(google)
    assert say("cancel my gym session").endswith("Delete just this one, or the whole series?")
    assert "Monday, 4 January 2027" in say("just this one")
    say("yes")
    assert list(google.items) == ["e1", "e3"]


def test_whole_series(google):
    master = series(google)
    say("move my gym session to 8 am")
    assert "every Gym in the series" in say("the whole series")
    say("yes")
    name, details = google.calls[-1]
    assert (name, details["id"]) == ("patch", master)
    assert details["body"]["start"] == {"dateTime": "2026-12-21T08:00:00", "timeZone": "Asia/Kolkata"}
    say("move my gym session to friday")
    assert "only move a whole series to another time" in say("the whole series")
    assert "including past ones" in say("delete the whole gym series")


def test_several_events_are_never_deleted_together(google):
    google.add("Dentist", at(29, 15))
    assert "one event at a time" in say("cancel all my meetings tomorrow")
    assert "one event at a time" in say("clear my calendar")
    assert google.changes() == []


# ------------------------------------------------------------
# Reading
# ------------------------------------------------------------

def test_reading(google):
    google.add("Standup", at(29, 10), 15)
    google.add("Dentist", at(30, 15))
    assert say("what's on my calendar tomorrow") == "You have 1 event tomorrow, Tuesday, 29 December. Standup, 10 am to 10:15 am."
    assert say("what do i have today") == "You have nothing today, Monday, 28 December."
    assert "Standup" in say("do I have any meetings this week") and "2 events" in say("show my calendar this week")
    assert say("when is my dentist appointment") == "Dentist, Wednesday, 30 December, 3 pm to 4 pm."
    assert say("what's my next meeting").startswith("Next is Standup")
    assert "busy" in say("am I free tomorrow at 10 am") and "You're free" in say("am I free tomorrow at 5")
    assert "couldn't find" in say("search my calendar for wedding")


def test_misheard_name_still_finds_the_event(google):
    google.add("Dentist", at(30, 15))
    assert "Dentist" in say("when is my dentists appointment")


# ------------------------------------------------------------
# Sign-in
# ------------------------------------------------------------

def test_not_connected_and_expired(monkeypatch):
    monkeypatch.setattr(calendar_commands, "_now", lambda: NOW)
    assert "isn't connected yet" in say("what's on my calendar")
    calendar_auth.token_path().write_text(json.dumps({
        "token": "x", "refresh_token": "x", "client_id": "x", "client_secret": "x", "expiry": "2020-01-01T00:00:00Z",
    }))
    from google.auth.exceptions import RefreshError
    from google.oauth2.credentials import Credentials

    def expired(self, request):
        raise RefreshError("invalid_grant")
    monkeypatch.setattr(Credentials, "refresh", expired)
    assert "sign-in has expired" in say("what's on my calendar")


@pytest.mark.parametrize("fail, words", [
    ((403, "accessNotConfigured"), "Enable it"), ((401, "authError"), "connect my calendar"),
    ((503, "backendError"), "having problems"), ((429, "rateLimitExceeded"), "too many"),
])
def test_google_errors_are_explained(google, fail, words):
    google.fail = fail
    assert words in say("what's on my calendar")


def test_switching_account_forgets_the_old_events(google):
    google.add("Dentist", at(30, 15))
    say("cancel my dentist appointment")
    assert "isn't connected" in calendar_commands.account_changed()
    assert not calendar_commands.has_pending()
    assert calendar_commands._last_event() is None


# ------------------------------------------------------------
# Alerts
# ------------------------------------------------------------

def test_alert_comes_once(google):
    google.add("Dentist", NOW + timedelta(minutes=9))
    google.add("Declined", NOW + timedelta(minutes=5), attendees=[{"self": True, "responseStatus": "declined"}])
    google.add("Running", NOW - timedelta(minutes=20))
    google.add("Trip", NOW)
    google.items["e4"].update(start={"date": "2026-12-28"}, end={"date": "2026-12-29"})
    assert calendar_alerts.due(NOW) == ["Dentist starts in 9 minutes."]
    assert calendar_alerts.due(NOW + timedelta(minutes=1)) == []
    # A moved event is announced again.
    google.items["e1"]["start"]["dateTime"] = google_calendar.aware(NOW + timedelta(minutes=30))
    google.items["e1"]["end"]["dateTime"] = google_calendar.aware(NOW + timedelta(minutes=60))
    assert calendar_alerts.due(NOW + timedelta(minutes=20)) == ["Dentist starts in 10 minutes."]


def test_alert_settings(google):
    google.add("Dentist", NOW + timedelta(minutes=14))
    assert calendar_alerts.due(NOW) == []
    assert "15 minutes" in say("alert me 15 minutes before events")
    say("turn calendar alerts off")
    assert calendar_alerts.due(NOW) == []
    say("turn calendar alerts on")
    assert calendar_alerts.due(NOW) == ["Dentist starts in 14 minutes."]
    assert "1 to 120" in say("alert me 5 hours before events")


# ------------------------------------------------------------
# Where commands come from
# ------------------------------------------------------------

def test_text_chat_is_private_and_local_only(google):
    from api import server

    google.add("Dentist", at(28, 17))
    reply = server.handle_text_local_command("what's on my calendar today", local=True)
    assert isinstance(reply, server.PageReply) and "Dentist" in reply
    assert "Dentist" not in server.handle_text_local_command("what's on my calendar today", local=False)


def test_worker_speaks_alerts_and_stays_asleep(monkeypatch):
    from api import server

    spoken = []

    class Assistant:
        def speak_and_wait(self, text):
            spoken.append(text)

    class Alive:
        def is_alive(self):
            return True

    monkeypatch.setattr(server, "voice_assistant", Assistant())
    monkeypatch.setattr(server, "voice_thread", None)
    server.announce("Lost")
    monkeypatch.setattr(server, "voice_thread", Alive())
    monkeypatch.setitem(server.voice_state, "state", "sleeping")
    monkeypatch.setitem(server.voice_state, "sleeping", True)
    server.voice_stop_event.clear()
    server.announce("Dentist starts in 10 minutes.")
    assert server.voice_request_pending()
    server.speak_announcements()
    assert spoken == ["Dentist starts in 10 minutes."]
    assert server.voice_state["state"] == "sleeping" and server.voice_state["sleeping"]


# ------------------------------------------------------------
# Reminders that Google emails
# ------------------------------------------------------------

@pytest.fixture
def april(tmp_path, monkeypatch):
    from automation import reminders
    from voice import voice_assistant

    monkeypatch.setattr(reminders, "_store_path", lambda: tmp_path / "reminders.json")
    monkeypatch.setattr(voice_assistant, "active_email_address", lambda: "me@example.com")
    monkeypatch.delenv("JARVIS_REMINDER_EMAILS", raising=False)
    monkeypatch.delenv("JARVIS_REMINDER_EMAIL", raising=False)
    april = voice_assistant.VoiceAssistant.__new__(voice_assistant.VoiceAssistant)
    april.reminder_scheduler = reminders.ReminderScheduler()
    april.mcp_registry, april.sent = object(), []
    april.execute_mcp_tool = lambda server, tool, arguments: april.sent.append(arguments["to"])
    return april


def remind(april, text):
    arguments = IntentParser().parse(text).entities["arguments"]
    answer = april.create_reminder(arguments["due_at"], arguments["message"], arguments["email"])
    return answer, april.reminder_scheduler.list_pending()


def test_google_emails_a_reminder(google, april):
    answer, [saved] = remind(april, "remind me in 3 minutes to check the oven")
    assert "even if this PC is off" in answer and saved["online"]
    [event] = google.items.values()
    assert event["summary"] == "Reminder: check the oven"
    assert event["reminders"] == {"useDefault": False, "overrides": [{"method": "email", "minutes": 0}]}
    start = google_calendar.times(event)[0]
    assert start == datetime.fromisoformat(saved["due_at"])
    # April keeps her own reminders, so they aren't listed or announced as events too.
    assert google_calendar.list_events(start - timedelta(hours=1), start + timedelta(hours=1)) == []


def test_a_reminder_only_for_the_pc_stays_there(google, april):
    answer, [saved] = remind(april, "remind me in 3 minutes to check the oven just on my pc")
    assert not saved["online"] and not saved["email"] and "email" not in answer
    assert not google.items


def test_a_reminder_is_kept_when_google_refuses(google, april):
    google.fail = (503,)
    answer, [saved] = remind(april, "remind me in 3 minutes to check the oven")
    assert "only be sent while I'm running" in answer and "having problems" in answer
    assert saved["email"] and not saved["online"]


def test_a_reminder_is_kept_without_a_connected_calendar(april):
    answer, [saved] = remind(april, "remind me in 3 minutes to check the oven")
    assert "connect my calendar" in answer and not saved["online"]


def test_nobody_gets_a_reminder_twice(april, monkeypatch):
    april._send_reminder_email({"message": "x", "online": True})
    assert april.sent == []
    april._send_reminder_email({"message": "x"})  # one saved before, or while offline
    assert april.sent == [["me@example.com"]]
    monkeypatch.setenv("JARVIS_REMINDER_EMAILS", "Me@example.com, partner@example.com")
    april._send_reminder_email({"message": "x", "online": True})
    assert april.sent[1:] == [["partner@example.com"]]
