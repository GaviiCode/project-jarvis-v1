from brain.intent_parser import IntentParser


def test_email_briefing_intent():
    intent = IntentParser().parse("Read my emails and tell me what I need to know")
    assert intent.intent == "mcp_tool"
    assert intent.entities["server"] == "gmail"
    assert intent.entities["tool"] == "search_emails"
    assert intent.entities["arguments"]["_jarvis_action"] == "summarize_results"


def test_latest_email_defaults_to_sender_and_subject():
    intent = IntentParser().parse("Read my latest email")
    assert intent.entities["arguments"]["_jarvis_action"] == "subject_first_result"


def test_full_latest_email_requests_body():
    intent = IntentParser().parse("Read the full latest email")
    assert intent.entities["arguments"]["_jarvis_action"] == "read_first_result"


def test_today_email_subjects_are_not_full_bodies():
    intent = IntentParser().parse("Read all emails I received today")
    assert intent.entities["arguments"]["_jarvis_action"] == "subjects_results"


def test_switch_gmail_account_intent():
    intent = IntentParser().parse("Switch my Gmail account to work")
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "switch_gmail_account"
    assert intent.entities["arguments"]["account"] == "work"


def test_list_gmail_accounts_intent():
    intent = IntentParser().parse("Show my Gmail accounts")
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "list_gmail_accounts"


def test_reauthenticate_gmail_intent():
    intent = IntentParser().parse("Reauthenticate my Gmail")
    assert intent.intent == "local_action"
    assert intent.entities["action"] == "reauthenticate_gmail"


def test_authentication_variants_are_local_actions():
    for phrase in (
        "re-authenticate my account",
        "authenticate my G-Mail",
        "authenticate my g-mailed account",
    ):
        intent = IntentParser().parse(phrase)
        assert intent.intent == "local_action"
        assert intent.entities["action"] == "reauthenticate_gmail"
