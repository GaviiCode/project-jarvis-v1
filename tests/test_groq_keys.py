"""Groq keys: rotation, special keys, and asking April to switch."""

import json
import math
import threading
from pathlib import Path
from types import SimpleNamespace

import groq
import httpx
import pytest

import voice.voice_assistant as va
from brain.intent_parser import IntentParser
from brain.task_router import route
from commands.groq_key_commands import handle_groq_key_action, parse_command
from config.groq_keys import SPECIAL, GroqKeyPool, hide_groq_keys
from providers.groq_provider import GroqProvider
from providers.provider_manager import ProviderManager

EVERYDAY, BEST = "everyday-model", "best-model"
SECRET = "gsk_abcdefghijklmnop123456"


def refused(status, retry_after=None, code=None):
    headers = {"retry-after": str(retry_after)} if retry_after else {}
    request = httpx.Request("POST", "https://groq.test")
    response = httpx.Response(status, headers=headers, request=request)
    kind = {401: groq.AuthenticationError, 429: groq.RateLimitError}.get(status, groq.APIStatusError)
    return kind("refused", response=response, body={"error": {"code": code}})


class FakeGroq:
    """Answers with "<key>/<model>" unless told to refuse."""

    def __init__(self):
        self.refuse, self.asked = {}, []

    def __call__(self, key):
        def create(model, messages, stream=False, **_):
            self.asked.append((key, model))
            error = self.refuse.get((key, model)) or self.refuse.get(key)
            if error:
                raise error
            text = f"{key}/{model}"
            if not stream:
                message = SimpleNamespace(content=text)
                return SimpleNamespace(choices=[SimpleNamespace(message=message)])
            return self.stream(text)

        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    def stream(self, text):
        for part in (text, "!"):
            delta = SimpleNamespace(content=part)
            yield SimpleNamespace(choices=[SimpleNamespace(delta=delta)])


class World:
    def __init__(self, folder):
        self.now = 1000.0
        self.env = folder / ".env"
        self.store = folder / "keys.json"
        self.groq = FakeGroq()
        self.write("GROQ_API_KEY=k1", "GROQ_API_KEY2=k2", "GROQ_API_KEY_3=k3")
        self.pool = GroqKeyPool(self.env, self.store, lambda: self.now)
        self.provider = GroqProvider(EVERYDAY, BEST, self.pool, self.groq)
        self.manager = ProviderManager.__new__(ProviderManager)
        ollama = SimpleNamespace(
            chat=lambda message, system_prompt=None: "ollama",
            stream=lambda message, system_prompt=None: iter(["ollama"]),
            get_name=lambda: "Ollama",
            get_model=lambda: "llama3",
        )
        self.manager.__dict__.update(
            providers={"groq": self.provider, "ollama": ollama},
            primary_provider=self.provider, fallback_provider=ollama,
            active_provider=self.provider, primary_name="groq", fallback_name="ollama",
            manual_mode=False, auto_switch=True, special_tasks=["hard", "coding", "writing"],
            build_system_prompt=lambda memory_context=None: "system",
        )

    def write(self, *lines):
        self.env.write_text("\n".join(lines))

    def say(self, message):
        command = parse_command(message)
        assert command, message
        return handle_groq_key_action(
            command["action"], command["arguments"], self.manager, self.pool
        )


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


# -- rotation -----------------------------------------------------------


def test_keys_are_used_one_after_another_and_then_wrap(world):
    answers = [world.provider.chat("hi")]
    for used_up in ("k1", "k2"):
        world.groq.refuse[used_up] = refused(429, 600)
        answers.append(world.provider.chat("hi"))
    world.now += 601
    world.groq.refuse = {"k3": refused(429, 600)}
    answers.append(world.provider.chat("hi"))
    assert [a.split("/")[0] for a in answers] == ["k1", "k2", "k3", "k1"]


def test_it_stays_on_the_new_key_and_asks_a_used_up_one_only_once(world):
    world.groq.refuse["k1"] = refused(429, 60)
    for _ in range(3):
        world.provider.chat("hi")
    world.now += 61
    world.provider.chat("hi")
    assert [key for key, _ in world.groq.asked] == ["k1", "k2", "k2", "k2", "k2"]


def test_many_keys(world):
    world.write(*[f"GROQ_API_KEY_{n}=k{n}" for n in range(1, 31)])
    for n in range(1, 30):
        world.groq.refuse[f"k{n}"] = refused(429, 60)
    assert world.provider.chat("hi") == f"k30/{EVERYDAY}"


def test_a_limit_is_per_model_but_a_rejected_key_is_out_completely(world):
    first, second, _ = world.pool.keys()
    world.pool.report_failure(first, EVERYDAY, refused(429, 30))
    assert world.pool.rest_seconds(first, EVERYDAY) == 30
    assert world.pool.rest_seconds(first, "whisper") == 0
    world.pool.report_failure(second, EVERYDAY, refused(401))
    assert world.pool.rest_seconds(second, "whisper") == math.inf


def test_other_errors_are_not_blamed_on_the_key(world):
    world.groq.refuse["k1"] = Exception("429 401 quota")
    with pytest.raises(Exception, match="quota"):
        world.provider.chat("hi")
    assert len(world.groq.asked) == 1


def test_one_connection_hiccup_is_retried_on_the_same_key(world):
    request = httpx.Request("POST", "https://groq.test")
    world.groq.refuse["k1"] = groq.APIConnectionError(request=request)
    with pytest.raises(groq.APIConnectionError):
        world.provider.chat("hi")
    assert [key for key, _ in world.groq.asked] == ["k1", "k1"]


def test_streaming_rotates_before_but_never_during_an_answer(world):
    world.groq.refuse["k1"] = refused(429, 60)
    assert "".join(c.text for c in world.provider.stream("hi")) == f"k2/{EVERYDAY}!"

    def breaks(text):
        yield from list(FakeGroq.stream(world.groq, text))[:1]
        raise refused(429, 60)

    world.groq.stream = breaks
    said = []
    with pytest.raises(groq.RateLimitError):
        for chunk in world.provider.stream("hi"):
            said.append(chunk.text)
    assert said == [f"k2/{EVERYDAY}"]


def test_ollama_answers_when_every_key_is_used_up(world):
    for key in ("k1", "k2", "k3"):
        world.groq.refuse[key] = refused(429, 60)
    assert world.manager.chat("hi") == "ollama"
    asked = len(world.groq.asked)
    assert list(world.manager.stream("hi")) == ["ollama"]
    assert len(world.groq.asked) == asked  # no pointless requests
    world.groq.refuse, world.now = {}, world.now + 61
    assert world.manager.chat("hi").endswith(EVERYDAY)


# -- special keys -------------------------------------------------------


def test_special_tasks_use_special_keys_then_normal_ones(world):
    world.write("GROQ_API_KEY=k1", "GROQ_SPECIAL_KEY=s1", "GROQ_SPECIAL_KEY2=s2")
    ask = "write an essay about rivers"
    assert world.manager.chat("hi there") == f"k1/{EVERYDAY}"
    assert world.manager.chat(ask) == f"s1/{BEST}"
    world.groq.refuse["s1"] = refused(429, 60)
    assert world.manager.chat(ask) == f"s2/{BEST}"
    world.groq.refuse["s2"] = refused(429, 60)
    assert world.manager.chat(ask) == f"k1/{EVERYDAY}"
    assert world.pool.active().value == "k1"


def test_a_missing_special_model_does_not_stop_the_answer(world):
    world.write("GROQ_API_KEY=k1", "GROQ_SPECIAL_KEY=s1", "GROQ_SPECIAL_KEY2=s2")
    world.groq.refuse["s1"] = world.groq.refuse["s2"] = refused(404)
    assert world.manager.chat("debug this code") == f"k1/{EVERYDAY}"
    assert ("s2", BEST) not in world.groq.asked


def test_without_special_keys_normal_ones_do_everything(world):
    assert world.manager.chat("write an essay about rivers") == f"k1/{EVERYDAY}"


def test_simultaneous_requests_keep_their_own_key_and_model(world):
    world.write("GROQ_API_KEY=k1", "GROQ_SPECIAL_KEY=s1")
    answers = {True: set(), False: set()}

    def ask(special):
        for _ in range(40):
            answers[special].add(
                "".join(c.text for c in world.provider.stream("hi", special=special))
            )

    threads = [threading.Thread(target=ask, args=(s,)) for s in (True, False) * 3]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert answers == {True: {f"s1/{BEST}!"}, False: {f"k1/{EVERYDAY}!"}}


@pytest.mark.parametrize("message, task", [
    ("write a python script to rename files", "coding"),
    ("fix this bug in my code", "coding"),
    ("ValueError: bad input", "coding"),
    ("write an email to my teacher about being late", "writing"),
    ("summarize this article", "writing"),
    ("explain how black holes form", "hard"),
    ("compare the iPhone and the Pixel", "hard"),
    ("make me a study plan", "hard"),
    ("solve x squared equals nine", "hard"),
    ("hello april", None),
    ("what's the capital of France", None),
    ("tell me a joke", None),
    ("who are you", None),
    ("what is 5 plus 3", None),
    ("how are you today", None),
])
def test_which_questions_are_special(message, task):
    assert route(message) == (message, task)


def test_best_model_can_be_asked_for_and_tasks_switched_off():
    assert route("Use your best model: why is the sky blue") == ("why is the sky blue", "best")
    assert route("use your best model to name my cat") == ("name my cat", "best")
    assert route("write an essay", ["coding"]) == ("write an essay", None)


# -- files --------------------------------------------------------------


def test_edits_to_env_work_without_a_restart(world):
    world.provider.chat("hi")
    world.write("GROQ_API_KEY=new")
    assert world.provider.chat("hi") == f"new/{EVERYDAY}"


def test_blanks_placeholders_and_duplicates_are_ignored(world):
    world.write("GROQ_API_KEY=your_groq_api_key", "GROQ_API_KEY_2=", "GROQ_API_KEY_3=a", "GROQ_API_KEY_4=a")
    assert [key.value for key in world.pool.keys()] == ["a"]


def test_no_keys_still_starts_and_uses_ollama(world):
    world.write("GROQ_API_KEY=")
    assert GroqProvider(pool=world.pool, make_client=world.groq).get_name() == "Groq"
    assert world.manager.chat("hi") == "ollama"


def test_the_active_key_survives_a_restart_and_reordering(world):
    world.say("switch to the second key")
    world.write("GROQ_API_KEY=k9", "GROQ_API_KEY_2=k1", "GROQ_API_KEY_3=k2")
    assert GroqKeyPool(world.env, world.store).active().value == "k2"
    assert "k2" not in world.store.read_text()


def test_the_position_saved_by_older_versions_is_kept(world):
    world.store.write_text(json.dumps({"keys": [], "active_index": 2}))
    assert world.pool.active().value == "k3"
    world.pool.add("s1", SPECIAL)
    world.pool.set_active(world.pool.keys(SPECIAL)[0])
    assert world.pool.active().value == "k3"


def test_only_keys_added_in_the_app_can_be_removed(world):
    assert ".env" in world.say("remove key 2")
    assert world.say(f"add groq key {SECRET}") == "Added as Groq key 4."
    assert world.say("remove groq key 4") == "Groq key 4 was removed."
    assert len(world.pool.keys()) == 3


# -- asking -------------------------------------------------------------


@pytest.mark.parametrize("message", [
    "switch key to second", "switch to the second key", "Switch to second Groq key.",
    "use groq key two", "switch to key 2", "use groq key 2", "switch groq key to 2",
    "switch my api key to the second one", "change to key 2", "switch to key number 2",
    "Switch to Groq key to.", "April, please use the 2nd key", "go to the next key",
    "can you switch to my second api key please", "switch groq key",
])
def test_every_way_of_asking_really_switches(world, message):
    assert "key 2" in world.say(message)
    assert world.provider.chat("hi") == f"k2/{EVERYDAY}"


@pytest.mark.parametrize("message", [
    "press key 2", "what is the key to success", "switch to Chrome", "switch to groq",
    "what is an api key", "play the second song", "use the second one", "change the song",
    "go to the second page", "where are my car keys", "remember my key is under the mat",
    "switch to the next tab", "add milk to my list",
])
def test_other_sentences_are_left_alone(message):
    assert parse_command(message) is None


def test_special_keys_are_switched_separately(world):
    world.write("GROQ_API_KEY=k1", "GROQ_SPECIAL_KEY=s1", "GROQ_SPECIAL_KEY_2=s2")
    assert "special key 2" in world.say("use special key 2")
    assert world.provider.chat("hi", special=True) == f"s2/{BEST}"
    assert world.provider.chat("hi") == f"k1/{EVERYDAY}"


def test_answers_about_missing_and_used_up_keys(world):
    assert world.say("switch to key 9") == "There is no Groq key 9. You have 3."
    world.groq.refuse["k1"] = refused(429, 600)
    world.provider.chat("hi")
    assert "run out for about 10 minutes" in world.say("switch to key 1")
    status = world.say("which key are you using?")
    assert "using number 2" in status and "Number 1 has run out" in status
    world.manager.manual_mode, world.manager.active_provider = True, world.manager.fallback_provider
    assert "answer with Ollama" in world.say("switch to key 3")


def test_key_switching_comes_before_pc_control(monkeypatch):
    monkeypatch.setattr("brain.intent_parser.parse_pc_command", lambda *a, **k: {"action": "pc"})
    intent = IntentParser().parse("switch to the second key")
    assert intent.entities["action"] == "select_groq_key"


# -- privacy ------------------------------------------------------------


def test_an_added_key_stays_out_of_history_and_output(world, monkeypatch, capsys):
    monkeypatch.setattr("commands.groq_key_commands.shared_pool", world.pool)
    a = va.VoiceAssistant.__new__(va.VoiceAssistant)
    history = []
    a.__dict__.update(
        interrupt_event=threading.Event(), response_cancelled=threading.Event(),
        intent_parser=IntentParser(), provider_manager=world.manager,
        conversation_memory=SimpleNamespace(
            add_user_message=history.append, add_assistant_message=history.append),
        _start_interrupt_listener=lambda: None, _stop_interrupt_listener=lambda: None,
        _emit_response_chunk=lambda text: None, _queue_speech=lambda text: None,
        _finish_tts_session=lambda: None,
    )
    assert a.process(f"add special groq key {SECRET}") == "Added as Groq special key 1."
    assert history == []

    assert parse_command(f"here is my key {SECRET}")["action"] == "add_groq_key"
    assert SECRET not in capsys.readouterr().out


def test_typed_chat_keeps_key_messages_out_of_history():
    # Read, not imported: importing the server starts April.
    source = (Path(__file__).parents[1] / "api" / "server.py").read_text(encoding="utf-8")
    handler = source.split("def handle_text_local_command", 1)[1].split("\ndef ", 1)[0]
    first = handler.index("is_groq_key_action")
    assert first < handler.index("is_security_action")
    assert "PageReply(" in handler[first:first + 200]


def test_keys_are_hidden_when_printed(world):
    assert hide_groq_keys(f"add {SECRET} please") == "add gsk_<hidden> please"
    assert "k1" not in f"{world.pool.keys()} {world.pool.keys()[0]}"
    assert "k1" not in json.dumps([{**s, "key": ""} for s in world.provider.list_key_status()])
