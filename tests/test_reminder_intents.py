from brain.intent_parser import IntentParser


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
