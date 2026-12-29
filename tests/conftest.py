import pytest


@pytest.fixture(autouse=True)
def pc_control_switched_off(tmp_path, monkeypatch):
    """Tests must not depend on, or change, this PC's own setting and log."""

    from control import agent

    monkeypatch.setattr(agent, "STATE_PATH", tmp_path / "pc_control.json")
    monkeypatch.setattr(agent, "LOG_PATH", tmp_path / "pc_control.log")


@pytest.fixture(autouse=True)
def no_real_calendar(tmp_path, monkeypatch):
    """Tests must never read or change the user's own calendar."""

    from automation import calendar_alerts, calendar_auth, calendar_commands

    monkeypatch.setattr(calendar_auth, "token_path", lambda: tmp_path / "calendar-token.json")
    monkeypatch.setattr(calendar_alerts, "settings_path", lambda: tmp_path / "calendar.json")
    calendar_commands.forget_question()
    calendar_commands._remember(None)


@pytest.fixture(autouse=True)
def no_real_memories(tmp_path, monkeypatch):
    """Tests must never read or change what April knows about the user."""

    from memory import long_term, personal

    monkeypatch.setattr(personal, "store_path", lambda: tmp_path / "personal_memory.json")
    monkeypatch.setattr(long_term, "user_file", lambda: tmp_path / "memory.json")


@pytest.fixture(autouse=True)
def no_waiting_updates_offer(monkeypatch):
    """An unanswered offer must not turn the next test's "yes" into updates."""

    from automation import updates

    updates.forget_question()
    # Greeting would otherwise read the user's own mail in the background.
    monkeypatch.setattr(updates, "_look_ahead", lambda: None)
    monkeypatch.setattr(updates, "_ahead", None)
