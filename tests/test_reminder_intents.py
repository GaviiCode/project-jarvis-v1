from datetime import datetime

import pytest

from automation.reminders import parse_due_time
from brain.intent_parser import IntentParser

NOW = datetime(2026, 12, 23, 14, 30)  # a Wednesday afternoon


def test_relative_reminder_intent():
    intent = IntentParser().parse("Jarvis, remind me in an hour to call Mum")
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "create_reminder"
    assert intent.entities["arguments"]["message"] == "call mum"
    assert intent.entities["arguments"]["email"] is True


def test_dated_reminder_with_email_notification():
    intent = IntentParser().parse(
        "remind me tomorrow at 9 am to send the report and email me"
    )
    assert intent.intent == "local_action"
    assert intent.entities["arguments"]["email"] is True


def test_list_reminders_intent():
    intent = IntentParser().parse("Show my reminders")
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "list_reminders"


def test_number_word_reminder_with_that_phrase():
    intent = IntentParser().parse(
        "Remind me in one minute that I have to do my homework"
    )
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "create_reminder"
    assert "homework" in intent.entities["arguments"]["message"]


@pytest.mark.parametrize("said, due", [
    ("in 10 minutes", "2026-12-23 14:40"), ("in half an hour", "2026-12-23 15:00"),
    ("at 5pm", "2026-12-23 17:00"), ("at 5 P.M.", "2026-12-23 17:00"), ("at 5", "2026-12-23 17:00"),
    ("at 2", "2026-12-24 14:00"), ("at 9 am", "2026-12-24 09:00"), ("at 05:00", "2026-12-24 05:00"),
    ("at 18:00", "2026-12-23 18:00"), ("at noon", "2026-12-24 12:00"), ("at midnight", "2026-12-24 00:00"),
    ("at 6 o'clock", "2026-12-23 18:00"), ("tomorrow", "2026-12-24 14:30"),
    ("tomorrow at 9 am", "2026-12-24 09:00"), ("5pm tomorrow", "2026-12-24 17:00"),
    ("tomorrow morning", "2026-12-24 09:00"), ("tomorrow evening at 7", "2026-12-24 19:00"),
    ("tonight at 8", "2026-12-23 20:00"), ("on friday at 5pm", "2026-12-25 17:00"),
    ("friday morning", "2026-12-25 09:00"), ("wednesday at 9 am", "2026-12-30 09:00"),
    ("on 2026-12-31 at 18:00", "2026-12-31 18:00"), ("on 31-12-2026 at 18:00", "2026-12-31 18:00"),
    ("on december 31st at 6 pm", "2026-12-31 18:00"), ("on 2 january at 6 pm", "2027-01-02 18:00"),
    ("on 1st of may 2027 at 10 am", "2027-05-01 10:00"),
])
def test_due_times(said, due):
    assert parse_due_time(said, NOW) == datetime.fromisoformat(due)


def test_bare_hour_late_at_night():
    late = datetime(2026, 12, 23, 23, 0)
    assert parse_due_time("at 7", late) == datetime(2026, 12, 24, 7, 0)
    assert parse_due_time("at 2", late) == datetime(2026, 12, 24, 14, 0)


@pytest.mark.parametrize("said", [
    "at 25", "at 13 pm", "at 5:75 pm", "someday", "on my way at 5 pm", "on 2020-01-01 at 10:00",
    "on february 31 at 10 am", "in 99999999999 weeks",
])
def test_unclear_times_are_not_guessed(said):
    assert parse_due_time(said, NOW) is None


@pytest.mark.parametrize("text, when, message", [
    ("remind me to call mum at 5pm", "at 5pm", "call mum"),
    ("Remind me to call Mum at 5 p.m.", "at 5pm", "call mum"),
    ("remind me at 5pm to call mum", "at 5pm", "call mum"),
    ("set a reminder for 5pm to call mum", "at 5pm", "call mum"),
    ("set a reminder to call mum at 5pm please", "at 5pm", "call mum"),
    ("can you remind me to call mum tomorrow at 9 am", "tomorrow at 9 am", "call mum"),
    ("remind me to call mum at 9 am tomorrow", "tomorrow at 9 am", "call mum"),
    ("remind me tomorrow to call mum at 5pm", "tomorrow at 5pm", "call mum"),
    ("remind me to work on the report on friday at 5pm", "friday at 5pm", "work on the report"),
    ("remind me to buy milk at the shop at 6 pm and email me", "at 6 pm", "buy milk at the shop"),
])
def test_time_first_or_last(text, when, message):
    arguments = IntentParser().parse(text).entities["arguments"]
    assert arguments["message"] == message
    assert arguments["due_at"][:16] == parse_due_time(when).isoformat()[:16]


def test_relative_time_last():
    arguments = IntentParser().parse("remind me to stretch in 10 minutes").entities["arguments"]
    wait = datetime.fromisoformat(arguments["due_at"]) - datetime.now()
    assert arguments["message"] == "stretch" and 590 < wait.total_seconds() <= 600


def test_desktop_only():
    arguments = IntentParser().parse("remind me to stretch at 5pm only on my pc").entities["arguments"]
    assert arguments["message"] == "stretch" and arguments["email"] is False


@pytest.mark.parametrize("text", ["remind me to call mum", "set a reminder", "remind me to pay rent next month"])
def test_missing_time_is_asked_for(text):
    from voice.voice_assistant import VoiceAssistant

    arguments = IntentParser().parse(text).entities["arguments"]
    assert arguments["due_at"] == ""
    assert "couldn't tell when" in VoiceAssistant.create_reminder(None, **arguments)


def test_a_question_is_not_a_reminder():
    assert IntentParser().parse("remind me what we talked about").intent == "chat"
