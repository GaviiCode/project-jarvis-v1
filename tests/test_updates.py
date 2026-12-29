from datetime import datetime, timedelta

import pytest

from automation import calendar_commands, google_calendar, updates
from brain.intent_parser import IntentParser

NOW = datetime(2026, 12, 28, 15, 0)
LOOK_AHEAD = updates._look_ahead  # conftest switches it off


def action(text):
    entities = IntentParser().parse(text).entities
    return entities.get("action") if isinstance(entities, dict) else None


@pytest.mark.parametrize("text", [
    "yes", "Yes.", "Yes, please!", "yeah sure", "sure", "go ahead", "yes sir", "Yes, give me all the updates",
    "April, yes", "of course", "Yes, I would", "okay go ahead", "yes tell me",
])
def test_yes_after_the_greeting_gives_the_updates(text):
    updates.ask()
    assert action(text) == "updates_give"
    assert action("yes") != "updates_give"  # answered only once


@pytest.mark.parametrize("text", ["no", "No, thanks.", "not now", "nope", "maybe later"])
def test_no_skips_them(text):
    updates.ask()
    assert action(text) == "updates_skip"


def test_another_command_drops_the_offer():
    updates.ask()
    assert action("remind me at 5 pm to call mum") == "create_reminder"
    assert action("yes") != "updates_give"


def test_yes_means_nothing_without_the_offer_or_when_it_is_old(monkeypatch):
    assert action("yes") != "updates_give"
    updates.ask()
    later = updates.time.monotonic() + updates.QUESTION_SECONDS + 1
    monkeypatch.setattr(updates.time, "monotonic", lambda: later)
    assert updates.parse_command("yes") is None


def test_updates_can_be_asked_for_at_any_time():
    assert action("give me my updates") == "updates_give"
    assert updates.parse_command("give me all the updates please")
    assert updates.parse_command("check for windows updates") is None


def test_the_offer_replaces_an_older_question():
    calendar_commands._ask("confirm", "Delete it?", do="delete")
    updates.ask()
    assert not calendar_commands.has_pending()


@pytest.mark.parametrize("hour, part", [
    (4, "evening"), (5, "morning"), (11, "morning"), (12, "afternoon"), (16, "afternoon"), (17, "evening"), (23, "evening"),
])
def test_the_greeting_fits_the_time(hour, part):
    assert updates.greeting(NOW.replace(hour=hour)) == f"Good {part}, Sir. {updates.OFFER}"


def test_mail_counts_senders(monkeypatch):
    def got(total, senders):
        monkeypatch.setattr(updates, "_todays_senders", lambda: (total, senders))
        return updates._mail()

    assert got(0, []) == "You got no emails today."
    assert got(1, ["Sam"]) == "You got 1 email today, from Sam."
    assert got(4, ["Shop", "Sam", "Shop"]) == "You got 4 emails today: 2 from Shop, Sam and 1 more."
    assert got(2, []) == "You got 2 emails today, but I couldn't check who sent them."


def test_sender_names():
    assert updates._sender('"Sam  Lee" <sam@example.com>') == "Sam Lee"
    assert updates._sender("noreply@example.com") == "noreply at example.com"
    assert updates._sender("") == "an unknown sender"


def test_todays_mail_is_read_from_gmail(monkeypatch):
    pages = {None: {"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "2"}, "2": {"messages": [{"id": "c"}]}}
    queries = []

    class Gmail:
        def users(self):
            return self

        def messages(self):
            return self

        def list(self, q, pageToken, **_):
            queries.append(q)
            self.answer = pages[pageToken]
            return self

        def get(self, id, **_):
            return id

        def new_batch_http_request(self, callback):
            return Batch(callback)

        def execute(self):
            return self.answer

    class Batch:
        def __init__(self, callback):
            self.callback, self.ids = callback, []

        def add(self, message_id):
            self.ids.append(message_id)

        def execute(self):
            for message_id in self.ids:
                failed = Exception("slow down") if message_id == "b" else None
                message = {"payload": {"headers": [{"name": "From", "value": f"{message_id} <x@y.com>"}]}}
                self.callback(message_id, None if failed else message, failed)

    monkeypatch.setattr(updates, "gmail_service", Gmail)
    assert updates._todays_senders() == (3, ["a", "c"])
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    assert queries[0] == f"in:inbox after:{int(midnight.timestamp())}"


def test_events_and_reminders(monkeypatch):
    monkeypatch.setattr(calendar_commands, "_now", lambda: NOW)

    def event(title, start, **extra):
        return {
            "id": title, "summary": title, "start": {"dateTime": google_calendar.aware(start)},
            "end": {"dateTime": google_calendar.aware(start + timedelta(hours=1))}, **extra,
        }

    monkeypatch.setattr(google_calendar, "list_events", lambda *_: [
        event("Lunch", NOW + timedelta(hours=1)),
        event("Gym", NOW + timedelta(days=1), recurringEventId="g"),
        event("Gym", NOW + timedelta(days=2), recurringEventId="g"),
    ])
    assert calendar_commands.upcoming_events() == (
        "You have 2 events in the next 30 days: Lunch, today, Monday, 28 December, 4 pm to 5 pm; "
        "Gym, tomorrow, Tuesday, 29 December, 3 pm to 4 pm, repeating."
    )

    due = [{"due_at": "2026-12-29T09:00:00", "message": "pay rent"}, {"due_at": "2026-12-28T17:30:00", "message": "call mum"}]
    monkeypatch.setattr(updates.ReminderScheduler, "list_pending", lambda self: due)
    assert updates._reminders() == (
        "You have 2 reminders: call mum, today, Monday, 28 December at 5:30 pm; pay rent, tomorrow, Tuesday, 29 December at 9 am."
    )


def test_one_failure_does_not_hide_the_rest(monkeypatch):
    monkeypatch.setattr(updates, "_mail", lambda: 1 / 0)
    monkeypatch.setattr(updates, "upcoming_events", lambda: "Events.")
    monkeypatch.setattr(updates, "_reminders", lambda: "Reminders.")
    assert updates.give_updates() == "I couldn't check your mail.\nEvents.\nReminders."


def test_a_yes_uses_what_was_looked_up_during_the_greeting(monkeypatch):
    calls = []
    monkeypatch.setattr(updates, "_look_ahead", LOOK_AHEAD)
    monkeypatch.setattr(updates, "_mail", lambda: calls.append("mail") or "Mail.")
    monkeypatch.setattr(updates, "upcoming_events", lambda: calls.append("events") or "Events.")
    monkeypatch.setattr(updates, "_reminders", lambda: "Reminders.")
    updates.ask()
    assert updates.give_updates() == "Mail.\nEvents.\nReminders."
    assert sorted(calls) == ["events", "mail"]
    updates.give_updates()  # asked again later: looked up again
    assert len(calls) == 4


def test_a_failed_early_lookup_is_tried_again(monkeypatch):
    answers = [OSError("no internet yet"), "Mail."]

    def mail():
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(updates, "_look_ahead", LOOK_AHEAD)
    monkeypatch.setattr(updates, "_mail", mail)
    monkeypatch.setattr(updates, "upcoming_events", lambda: "Events.")
    monkeypatch.setattr(updates, "_reminders", lambda: "Reminders.")
    updates.ask()
    assert updates.give_updates() == "Mail.\nEvents.\nReminders."


def test_a_calendar_problem_is_explained(monkeypatch):
    monkeypatch.setattr(updates, "_mail", lambda: "Mail.")
    monkeypatch.setattr(updates, "_reminders", lambda: "Reminders.")
    assert "connect my calendar" in updates.give_updates()


def test_the_answer_is_spoken_in_parts():
    from voice.voice_assistant import VoiceAssistant

    text = "You got 14 emails today: " + ", ".join(["Some Sender"] * 14) + ".\nYou have no pending reminders."
    parts = VoiceAssistant._speech_parts(text)
    assert parts[0] == "You got 14 emails today:"
    assert " ".join(parts) == text.replace("\n", " ")
    assert max(map(len, parts)) <= 101
    assert VoiceAssistant._speech_parts("Done.") == ["Done."]
