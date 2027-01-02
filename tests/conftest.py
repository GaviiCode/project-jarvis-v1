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


@pytest.fixture(autouse=True)
def no_real_weather(tmp_path, monkeypatch):
    """Tests must never use the user's home place or the internet."""

    from automation import weather, weather_commands, weather_window

    def offline(*_, **__):
        raise weather.httpx.ConnectError("no internet in tests")

    monkeypatch.setattr(weather_commands, "settings_path", lambda: tmp_path / "weather.json")
    monkeypatch.setattr(weather.httpx, "get", offline)
    monkeypatch.setattr(weather, "PLACE_GAP_SECONDS", 0)
    monkeypatch.setattr(weather_window, "show", lambda place: None)
    monkeypatch.setattr(weather_window, "_window", None)
    monkeypatch.setattr(weather, "_ask_ai", None)
    weather._cache.clear()
    weather._guesses.clear()
    weather_commands.forget_question()


@pytest.fixture(autouse=True)
def no_real_creations(tmp_path, monkeypatch):
    """Tests must never write to Documents, open a program, or use paid models."""

    from creation import cloudflare, studio

    monkeypatch.setattr(cloudflare, "keys", lambda: ("", ""))
    monkeypatch.setattr(studio, "folder", lambda: tmp_path / "made")
    monkeypatch.setattr(studio, "settings_path", lambda: tmp_path / "media.json")
    monkeypatch.setattr(studio, "_show", lambda path: True)


@pytest.fixture(autouse=True)
def no_real_telegram(tmp_path, monkeypatch):
    """Tests must never sign in to, or change, the user's Telegram setup."""

    from api import telegram

    monkeypatch.setattr(telegram, "settings_path", lambda: tmp_path / "telegram.json")
