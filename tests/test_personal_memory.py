import json
from datetime import datetime, timedelta

import pytest

from automation import updates
from brain.intent_parser import IntentParser
from commands.memory_commands import MemoryCommands
from memory import checkins, learner, long_term, personal
from memory.conversation import ConversationMemory

NOW = datetime(2026, 12, 28, 15, 0)  # a Monday
FRIDAY = datetime(2027, 1, 1, 15, 0)
EXAM = {
    "text": "The user has a maths exam", "kind": "plan", "date": "2027-01-01",
    "question": "How did your maths exam go?", "ask_on": "2027-01-02", "sensitive": False,
}


def teach(*add, now=NOW, **answer):
    personal.record("I have a maths exam on Friday", "Good luck!", now)
    state = personal.waiting()
    shown = {memory["id"] for memory in state["memories"]}
    assert personal.learn({"add": list(add), **answer}, shown, len(state["turns"]), state["erased"], now)


def memories():
    return personal.waiting()["memories"]


def run(text):
    return MemoryCommands().process(IntentParser().parse(text))


# -- learning --------------------------------------------------------------

def test_a_plan_is_learned_from_conversation_and_survives_a_restart():
    personal.record("I have a maths exam on Friday", "Good luck!", NOW)
    asked = []

    def ask(message, system_prompt):
        asked.append(message)
        return "Sure:\n```json\n" + json.dumps({"add": [EXAM], "summary": "The maths exam."}) + "\n```"

    assert learner.learn_now(ask, NOW)
    assert "Monday 2026-12-28 15:00" in asked[0] and "on Friday [2027-01-01" in asked[0]
    assert memories()[0]["date"] == "2027-01-01"
    assert not personal.waiting()["turns"]
    context = personal.context("hello", NOW)
    assert "maths exam (date: Friday 2027-01-01)" in context and "The maths exam." in context


@pytest.mark.parametrize("text, date", [
    ("exam on Friday", "[2027-01-01, or 2026-12-25 if it is already over]"),
    ("next Monday", "[2027-01-04, or 2026-12-28 if it is already over]"),
    ("last friday was fun", "[2026-12-25]"), ("last Monday", "[2026-12-21]"),
    ("off tomorrow", "[2026-12-29]"), ("tonight", "[2026-12-28]"), ("yesterday", "[2026-12-27]"),
    ("in two weeks", "[2027-01-11]"), ("in 3 days", "[2026-12-31]"),
])
def test_day_words_get_their_date(text, date):
    assert date in learner.with_dates(text, NOW)


def test_a_question_counts_once():
    teach(EXAM)
    later = FRIDAY + timedelta(days=1)
    personal.take_question(later, checkins.GAP)
    personal.record("It went well", "Great!", later)
    learner.learn_now(lambda *_: json.dumps({"asked": [1]}), later)
    assert memories()[0]["times_asked"] == 1


def test_days_are_summarized_apart():
    personal.record("first day", "ok", NOW - timedelta(days=1))
    personal.record("second day", "ok", NOW)
    for text in ("one", "two"):
        learner.learn_now(lambda *_: json.dumps({"summary": text}), NOW)
    assert personal.waiting()["days"] == {"2026-12-27": "one", "2026-12-28": "two"}


def test_unreadable_notes_change_nothing_and_are_given_up_in_the_end():
    personal.record("hi", "hello", NOW)
    assert not learner.learn_now(lambda *_: "Groq returned an empty response.", NOW)
    assert personal.waiting()["turns"]
    learner.learn_now(lambda *_: "[1]", NOW)
    learner.learn_now(lambda *_: "{oops}", NOW)
    assert not personal.waiting()["turns"] and not memories()


def test_strange_notes_are_harmless():
    teach(EXAM)
    teach("text", {"text": ""}, {"text": "The user likes tea", "date": "soon", "kind": "x", "question": 5},
          update=[{"id": 99, "text": "x"}, 3], close=["1", 99, None], asked={}, summary=None)
    assert [memory["text"] for memory in memories()] == [EXAM["text"], "The user likes tea"]
    assert memories()[0]["open"] and memories()[1]["kind"] == "fact"


def test_without_internet_the_turns_wait():
    personal.record("hi", "hello", NOW)
    with pytest.raises(OSError):
        learner.learn_now(lambda *_: (_ for _ in ()).throw(OSError()), NOW)
    assert personal.waiting()["turns"]


def test_the_learner_waits_for_quiet_or_enough_turns():
    personal.record("hi", "hello", NOW)
    assert not learner.is_ready(personal.waiting()["turns"], NOW + timedelta(seconds=30))
    assert learner.is_ready(personal.waiting()["turns"], NOW + timedelta(seconds=60))
    for _ in range(5):
        personal.record("hi", "hello", NOW)
    assert learner.is_ready(personal.waiting()["turns"], NOW)


def test_updating_and_closing():
    teach(EXAM)
    teach(EXAM)
    assert len(memories()) == 1
    teach(update=[{"id": 1, "date": "2027-01-05"}])
    assert memories()[0]["date"] == "2027-01-05" and memories()[0]["ask_on"] == "2027-01-06"
    teach(close=[1])
    assert not memories()[0]["open"]
    assert not personal.due_questions(personal.waiting(), datetime(2027, 1, 7, 15))


@pytest.mark.parametrize("text", [
    "my password is hunter2", "the wifi passcode is 1234", "my card is 4111 1111 1111 1111", "use sk-abcdefghijkl",
])
def test_secrets_are_never_kept(text):
    personal.record(text, "ok", NOW)
    assert not personal.waiting()["turns"]
    teach({"text": f"The user said {text}"})
    assert not memories()


def test_a_damaged_file_is_set_aside():
    personal.store_path().write_text("{broken", encoding="utf-8")
    assert personal.settings() == {"learning": True, "asking": True}
    assert personal.store_path().with_suffix(".damaged").read_text(encoding="utf-8") == "{broken"


# -- asking ----------------------------------------------------------------

def test_a_plan_is_asked_about_only_after_it_happened():
    teach({**EXAM, "ask_on": "2026-12-29"})
    assert personal.take_question(FRIDAY, checkins.GAP) == "Are you ready for your maths exam today?"
    later = FRIDAY + timedelta(days=1)
    assert personal.take_question(later, checkins.GAP) == "How did your maths exam go?"
    assert "YOU JUST ASKED THE USER: How did your maths exam go?" in personal.context("well", later)
    assert "YOU JUST ASKED" not in personal.context("well", later + timedelta(hours=1))
    personal.record("It went well", "Great!", later)
    assert personal.waiting()["turns"][-1]["asked"]["id"] == 1


def test_a_plan_is_also_brought_up_beforehand():
    teach({**EXAM, "before": "Are you ready for your maths exam?"})
    assert personal.take_question(NOW, checkins.GAP) is None  # four days ahead
    thursday = FRIDAY - timedelta(days=1)
    assert personal.take_question(thursday, checkins.GAP) == "Are you ready for your maths exam tomorrow?"
    assert "maths exam tomorrow?" in personal.context("yes", thursday)
    assert personal.take_question(FRIDAY, checkins.GAP) is None  # once is enough
    assert personal.take_question(FRIDAY + timedelta(days=1), checkins.GAP) == EXAM["question"]


@pytest.mark.parametrize("days, when", [(0, "today"), (1, "tomorrow"), (2, "on Friday")])
def test_the_day_is_named_from_now(days, when):
    teach({**EXAM, "before": "Are you ready for your maths exam?"})
    asked = personal.take_question(FRIDAY - timedelta(days=days), checkins.GAP)
    assert asked == f"Are you ready for your maths exam {when}?"


@pytest.mark.parametrize("before", [None, "", "Are you ready for tomorrow?", "Good luck!"])
def test_a_missing_question_beforehand_is_made_up(before):
    teach({**EXAM, "before": before})
    assert memories()[0]["before"] == "Are you ready for your maths exam?"


def test_a_plan_without_any_questions_still_gets_them():
    teach({"text": "The user has a team meeting tomorrow at work", "kind": "plan", "date": "2026-12-29", "sensitive": False})
    memory = memories()[0]
    assert memory["text"] == "The user has a team meeting on 2026-12-29 at work"
    assert (memory["before"], memory["question"]) == ("Are you ready for your team meeting?", "How did your team meeting go?")
    assert personal.take_question(NOW, checkins.GAP) == "Are you ready for your team meeting tomorrow?"


def test_small_talk_respects_the_setting():
    personal.set_asking(False)
    assert personal.take_small_talk(NOW, checkins.GAP) is None


def test_saving_works_where_windows_keeps_the_folder_elsewhere(tmp_path, monkeypatch):
    """Python from the Microsoft Store: only the real name can be renamed."""

    import os

    from config.gmail_accounts import replace_file

    real = tmp_path / "real"
    real.mkdir()
    (real / "a.tmp").write_text("new")
    monkeypatch.setattr(os.path, "realpath", lambda path: str(real / os.path.basename(path)))
    replace_file(tmp_path / "shown" / "a.tmp", tmp_path / "shown" / "a.json")
    assert (real / "a.json").read_text() == "new"


def test_a_topic_comes_up_at_most_twice_and_days_apart():
    teach(EXAM)
    day = FRIDAY + timedelta(days=1)
    asked = [offset for offset in range(30) if personal.take_question(day + timedelta(days=offset), checkins.GAP)]
    assert asked == [0, 3]


def test_old_and_sensitive_topics_are_left_alone():
    teach(EXAM, {**EXAM, "text": "The user sees a doctor", "sensitive": True})
    assert personal.take_question(FRIDAY + timedelta(days=30), checkins.GAP) is None
    data = personal.waiting()
    assert [memory["id"] for memory in personal.due_questions(data, FRIDAY + timedelta(days=1))] == [1]


def test_april_asks_after_the_updates_offer_is_answered(monkeypatch):
    learned = datetime.now() - timedelta(days=5)
    day = learned.date().isoformat()
    teach({**EXAM, "date": day, "ask_on": day}, now=learned)
    updates.ask()
    action = IntentParser().parse("no thanks").entities["action"]
    assert updates.handle_updates_action(action) == "Okay, Sir. By the way, how did your maths exam go?"
    # Nothing special left, so she makes small talk, but not every time.
    monkeypatch.setattr(updates, "give_updates", lambda: "No mail.")
    talk = updates.handle_updates_action("updates_give")
    assert talk.startswith("No mail.\n") and talk.endswith("?")
    assert updates.handle_updates_action("updates_skip") == "Okay, Sir. I'm here when you need me."


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(checkins, "_last_talk", checkins.time.monotonic() - checkins.QUIET_SECONDS - 1)
    monkeypatch.setattr(checkins, "_user_is_free", lambda: True)
    monkeypatch.setattr(checkins, "_in_control", lambda: False)


def test_speaking_up_when_all_is_quiet(quiet):
    teach(EXAM, {**EXAM, "text": "The user learns guitar", "date": None, "question": "How is the guitar going?"},
          {**EXAM, "text": "The user paints", "date": None, "question": "How is the painting going?"})
    day = FRIDAY + timedelta(days=1)
    assert checkins.speak_up(day.replace(hour=9)) is None
    assert checkins.speak_up(day.replace(hour=21)) is None
    assert checkins.speak_up(day.replace(hour=10)) == "Sir, I was wondering: how did your maths exam go?"
    assert not checkins.has_question(day.replace(hour=12))
    assert checkins.speak_up(day.replace(hour=13))
    assert checkins.speak_up(day.replace(hour=20)) is None  # twice a day is enough


@pytest.mark.parametrize("name, value", [("_user_is_free", lambda: False), ("_in_control", lambda: True)])
def test_not_when_busy(quiet, monkeypatch, name, value):
    assert checkins.may_speak_up(NOW)
    monkeypatch.setattr(checkins, name, value)
    assert not checkins.may_speak_up(NOW)


def test_not_right_after_talking(quiet):
    checkins.touch()
    assert not checkins.may_speak_up(NOW)


def test_the_windows_checks_work():
    assert checkins._seconds_since_input() >= 0
    assert checkins._screen_is_free() in (True, False)


# -- commands --------------------------------------------------------------

@pytest.mark.parametrize("text, name", [
    ("Forget about my exam", "forget"), ("April, please forget my maths exam.", "forget"),
    ("forget everything about me", "memory_erase_ask"), ("Forget everything you know about me", "memory_erase_ask"),
    ("Erase all my memories.", "memory_erase"),
    ("stop remembering", "memory_learning_off"), ("Stop remembering things about me", "memory_learning_off"),
    ("start remembering again", "memory_learning_on"),
    ("Stop asking me questions", "memory_asking_off"), ("don't ask me any more questions", "memory_asking_off"),
    ("start asking me questions", "memory_asking_on"),
    ("What do you remember about me?", "memory_summary"),
    ("forget it", "chat"), ("forget that", "chat"), ("forget about it", "chat"),
    ("I forgot my keys", "chat"), ("I have a maths exam on Friday", "chat"), ("It went well", "chat"),
])
def test_phrases(text, name):
    assert IntentParser().parse(text).intent == name


def test_settings_are_not_taken_for_stop_talking():
    assert IntentParser.is_memory_setting("Stop asking me questions")
    assert not IntentParser.is_memory_setting("stop talking")


def test_forgetting_reaches_everything():
    teach(EXAM, {"text": "The user likes tea"}, summary="They talked about the maths exam.")
    talk = ConversationMemory()
    talk.add_user_message("I have a maths exam")
    personal.record("my maths exam worries me", "oh", NOW)
    stale = personal.waiting()["erased"]
    assert run("forget about my maths exam") == (True, "I've forgotten that.")
    assert "exam" not in personal.store_path().read_text(encoding="utf-8")
    assert [memory["text"] for memory in memories()] == ["The user likes tea"]
    assert not talk.get_context()
    # Notes that were already being written don't bring it back.
    assert not personal.learn({"add": [EXAM]}, set(), 0, stale, NOW)
    assert run("forget about my dog")[1].startswith("I don't have a memory")


def test_erasing_needs_the_exact_words():
    run("remember that my name is Gavi")
    teach(EXAM)
    assert "erase all my memories" in run("forget everything about me")[1]
    assert memories()
    run("erase all my memories")
    assert not memories() and not personal.waiting()["turns"]
    assert MemoryCommands().memory.get_memories() == {}


def test_switching_learning_and_asking_off():
    teach(EXAM)
    run("stop remembering")
    personal.record("hi", "hello", NOW)
    assert not personal.waiting()["turns"]
    run("start remembering")
    run("stop asking me questions")
    assert personal.take_question(FRIDAY + timedelta(days=1), checkins.GAP) is None
    assert "Don't ask any" in personal.context("hi", NOW)
    run("start asking me questions")
    assert personal.take_question(FRIDAY + timedelta(days=1), checkins.GAP)


def test_remember_that_stays_out_of_the_project():
    before = long_term.STARTING_FILE.read_bytes()
    run("remember that my favourite colour is blue")
    assert long_term.STARTING_FILE.read_bytes() == before
    assert long_term.LongTermMemory().recall("favourite colour") == "blue"
    assert personal.waiting()["turns"]  # the learner may find a date in it


def test_context_stays_small():
    teach(*({"text": f"The user knows person number {number} " + "x" * 250} for number in range(10)))
    assert len(personal.context("person", NOW)) <= personal.CONTEXT_CHARS


# -- providers and the app -------------------------------------------------

def test_quiet_requests_leave_the_conversation_alone():
    from providers.provider_manager import ProviderManager

    class Fake:
        def __init__(self, reply):
            self.reply = reply

        def chat(self, message, system_prompt=None):
            if self.reply is None:
                raise RuntimeError("no key left")
            return self.reply

    manager = ProviderManager.__new__(ProviderManager)
    manager.manual_mode, manager.auto_switch = False, True
    manager.primary_provider = manager.active_provider = Fake(None)
    manager.fallback_provider = Fake("local")
    assert manager.ask_quietly("x", "y") == "local"
    assert manager.active_provider is manager.primary_provider
    manager.manual_mode = True
    with pytest.raises(RuntimeError):
        manager.ask_quietly("x", "y")


@pytest.fixture
def server(monkeypatch):
    server = pytest.importorskip("api.server")
    seen = []

    def stream(message, memory_context=None):
        seen.append(memory_context or "")
        yield "Nice."

    monkeypatch.setattr(server.provider_manager, "stream", stream)
    monkeypatch.setattr(server, "text_conversation", ConversationMemory())
    server.seen = seen
    return server


def chat(server, text, origin="http://127.0.0.1:8080"):
    from fastapi.testclient import TestClient

    # Not used as a context manager, so the voice worker doesn't start.
    client = TestClient(server.app, base_url="http://127.0.0.1:8000")
    return client.post("/chat", json={"message": text}, headers={"origin": origin}).text


def test_text_chat_remembers_only_for_the_local_app(server):
    teach(EXAM)
    assert chat(server, "I feel good about it") == "Nice."
    assert "maths exam" in server.seen[-1]
    assert [turn["user"] for turn in personal.waiting()["turns"]] == ["I feel good about it"]
    chat(server, "what do you know", origin="https://evil.example")
    assert "maths exam" not in server.seen[-1]
    assert len(personal.waiting()["turns"]) == 1


def test_private_replies_are_not_learned(server, monkeypatch):
    monkeypatch.setattr(server, "handle_updates_action", lambda action: "You got mail from Sam.")
    assert "Sam" in chat(server, "give me my updates")
    assert not personal.waiting()["turns"]


def test_memory_commands_work_in_text_chat(server):
    if server.voice_assistant is None:
        pytest.skip("no microphone")
    assert "remember" in chat(server, "remember that my favourite colour is green")
    assert chat(server, "stop remembering").startswith("Okay")
    assert not personal.settings()["learning"]


@pytest.fixture
def assistant(monkeypatch):
    from voice.voice_assistant import VoiceAssistant

    class Provider:
        def stream(self, message, memory_context=None):
            self.context = memory_context
            yield "Nice."

    made = VoiceAssistant.__new__(VoiceAssistant)
    made.interrupt_event, made.response_cancelled = new_event(), new_event()
    made.conversation_memory, made.intent_parser = ConversationMemory(), IntentParser()
    made.provider_manager = Provider()
    made.command_router = type("Router", (), {
        "process": lambda self, intent: MemoryCommands().process(intent),
        "get_memory_context": lambda self, message: "",
    })()
    for name in ("_start_interrupt_listener", "_stop_interrupt_listener", "_emit_response_chunk", "_queue_speech",
                 "_finish_tts_session", "_handle_interruption"):
        monkeypatch.setattr(made, name, lambda *_: None, raising=False)
    monkeypatch.setattr(made, "_queue_response_speech", lambda text: text, raising=False)
    return made


def new_event():
    import threading

    return threading.Event()


def test_voice_remembers_and_learns(assistant):
    teach(EXAM)
    assert assistant.process("I feel good about it") == "Nice."
    assert "maths exam" in assistant.provider_manager.context
    assert [turn["user"] for turn in personal.waiting()["turns"]] == ["I feel good about it"]


def test_voice_does_not_learn_private_turns(assistant, monkeypatch):
    monkeypatch.setattr("voice.voice_assistant.handle_updates_action", lambda action: "You got mail from Sam.")
    assert "Sam" in assistant.process("give me my updates")
    assert not personal.waiting()["turns"]


def test_voice_can_switch_questions_off(assistant):
    assert assistant.process("Stop asking me questions").startswith("Okay")
    assert not personal.settings()["asking"]
    assert assistant.process("stop talking") is None


def test_the_voice_worker_asks_only_while_awake(server, quiet, monkeypatch):
    spoken = []
    monkeypatch.setattr(server, "voice_assistant", type("Voice", (), {
        "speak_and_wait": lambda self, text: spoken.append(text),
    })())
    monkeypatch.setattr(server.checkins, "speak_up", lambda: "How did it go?")
    monkeypatch.setitem(server.voice_state, "awake", False)
    server.checkin_event.set()
    assert server.voice_request_pending()
    server.speak_checkin()
    assert not spoken and not server.checkin_event.is_set()
    monkeypatch.setitem(server.voice_state, "awake", True)
    monkeypatch.setitem(server.voice_state, "sleeping", False)
    monkeypatch.setitem(server.voice_state, "state", "listening")
    for name in ("message", "response", "response_stream", "sequence"):
        monkeypatch.setitem(server.voice_state, name, server.voice_state[name])
    server.checkin_event.set()
    server.speak_checkin()
    assert spoken == ["How did it go?"]
    assert server.voice_state["state"] == "listening" and server.voice_state["response"] == "How did it go?"
    server.speak_checkin()
    assert len(spoken) == 1
