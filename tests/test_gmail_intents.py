from brain.intent_parser import IntentParser


def test_email_briefing_intent():
    intent = IntentParser().parse("Read my emails and tell me what I need to know")
    assert intent.intent == "mcp_tool"
    assert intent.entities["server"] == "gmail"
    assert intent.entities["tool"] == "search_emails"
    assert intent.entities["arguments"]["_jarvis_action"] == "summarize_results"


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
