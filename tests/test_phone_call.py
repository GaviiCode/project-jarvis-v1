"""Calls from a phone's browser: the PIN, what a caller may do, and turn-taking."""

import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api import phone_call
from api.phone_call import CHUNK, Call, CallAssistant, NotOnCalls, PinCheck, check_allowed
from brain.intent_parser import IntentParser
from memory.conversation import ConversationMemory
from voice.speech_formatter import SpeechFormatter

PIN = "385024"
HOST = "my-pc.tail1234.ts.net"


@pytest.fixture(autouse=True)
def saved_pin(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_call, "PIN_PATH", tmp_path / "phone_call.json")
    monkeypatch.setattr(phone_call, "PIN_ROUNDS", 10)
    monkeypatch.setattr(phone_call, "pins", PinCheck())
    phone_call.set_pin(PIN)


class FakeVad:
    """Hears loud chunks as speech, and three quiet ones as its end."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.speaking, self.quiet = False, 0

    def process(self, chunk):
        loud = float(np.abs(chunk).max()) > 0.1
        started = loud and not self.speaking
        self.quiet = 0 if loud else self.quiet + 1
        ended = self.speaking and self.quiet >= 3
        self.speaking = (self.speaking or loud) and not ended
        return {"probability": float(loud), "speech_started": started, "speech_ended": ended}


class FakeAssistant:
    """Hears the texts it is given, in order, and answers through the AI."""

    def __init__(self, tmp_path, *heard, answer=("Paris is the capital. ",)):
        self.heard, self.said, self.asked = list(heard), [], []
        self.folder, self.answer = tmp_path, answer
        self.release = threading.Event()
        self.release.set()
        self.tts = SimpleNamespace(synthesize=self._synthesize, cleanup=lambda file: None)
        self.command_stt = SimpleNamespace(transcribe=lambda speech, **_: self.heard.pop(0))
        self.provider_manager = SimpleNamespace(stream=self._stream)
        self.command_router = SimpleNamespace(
            get_memory_context=lambda message: None, process=lambda intent: (False, None)
        )
        self.intent_parser = IntentParser()
        self.speech_formatter = SpeechFormatter()

    def _is_english(self, speech):
        return True

    def _synthesize(self, text):
        self.said.append(text)
        file = self.folder / "speech.wav"
        file.write_bytes(b"RIFF")
        return str(file)

    def _stream(self, message, memory_context=None):
        self.asked.append((message, memory_context))
        for part in self.answer:
            yield part
            self.release.wait(5)


def sound(chunks, loud=True):
    return np.full(chunks * CHUNK, 8000 if loud else 0, dtype="<i2").tobytes()


def wait_for(check):
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.005)


@pytest.fixture
def begin(tmp_path):
    calls = []

    def begin(*heard, **options):
        sent = []
        assistant = FakeAssistant(tmp_path, *heard, **options)
        call = Call(assistant, sent.append, FakeVad())
        calls.append(call)
        call.start()
        finished(sent, 1)
        call.played(1)
        return call, assistant, sent

    yield begin
    for call in calls:
        call.end()


def finished(sent, turn):
    wait_for(lambda: {"type": "done", "turn": turn} in sent)


def speak(call, chunks=8):
    call.hear(sound(chunks) + sound(4, loud=False))


# PIN

def test_only_the_right_pin_is_accepted():
    assert phone_call.pins.problem(PIN) is None
    for wrong in ("385025", "", None, 385, {"a": 1}, PIN + "0"):
        assert PinCheck().problem(wrong) == "That PIN is wrong."
    assert PIN not in phone_call.PIN_PATH.read_text()


def test_guessing_is_stopped_even_for_the_right_pin():
    now = [0.0]
    pins = PinCheck(lambda: now[0])
    for _ in range(phone_call.WRONG_PINS):
        assert pins.problem("999990") == "That PIN is wrong."
    assert "Too many" in pins.problem(PIN)
    now[0] = phone_call.LOCKED_SECONDS + 1
    assert pins.problem(PIN) is None


@pytest.mark.parametrize("pin", ["12345", "123456", "987654", "111111", "abcdef", "", "1234567890123", "３８５０２４"])
def test_weak_pins_are_refused(pin):
    with pytest.raises(ValueError):
        phone_call.set_pin(pin)


def test_no_calls_without_a_pin():
    phone_call.PIN_PATH.unlink()
    assert "aren't set up" in PinCheck().problem("")


# What a caller may do

@pytest.mark.parametrize("text", [
    "what is the capital of France", "tell me a joke", "remind me in 3 hours to call mum", "list my reminders",
    "what's on my calendar tomorrow", "read my latest email", "what's the weather in Paris",
    "search the web for football news", "remember that my favourite colour is teal", "what do you know about me",
])
def test_allowed_on_a_call(text):
    check_allowed(IntentParser().parse(text))


@pytest.mark.parametrize("text", [
    "open notepad", "open youtube", "enable pc control", "take control of my pc and open settings",
    "send an email to bob@example.com saying hello", "delete the meeting tomorrow at 3pm", "disconnect my calendar",
    "switch my gmail account to work", "reauthenticate my gmail", "use groq key 2", "list my groq keys",
    "play the song Hello on spotify", "make a pdf about healthy breakfasts", "erase all my memories",
    "forget my favourite colour", "scroll down", "switch to gemini",
])
def test_refused_on_a_call(text):
    with pytest.raises(NotOnCalls):
        check_allowed(IntentParser().parse(text))


@pytest.mark.parametrize("arguments, allowed", [({}, False), ({"url": "https://example.com"}, True)])
def test_what_is_open_on_the_pc_is_not_read_out(arguments, allowed):
    intent = SimpleNamespace(intent="mcp_tool", entities={"server": "web", "tool": "read_page", "arguments": arguments})
    if allowed:
        check_allowed(intent)
    else:
        with pytest.raises(NotOnCalls):
            check_allowed(intent)


def test_a_refused_command_is_never_run(tmp_path):
    assistant, said = FakeAssistant(tmp_path), []
    conversation = ConversationMemory(max_messages=12)
    CallAssistant(assistant, said.append, conversation).answer("open notepad")
    assert said == [phone_call.REFUSED.replace("can't", "cannot")] or said == [phone_call.REFUSED]
    assert not assistant.asked and not conversation.get_messages()


def test_no_forecast_window_opens_on_the_pc(tmp_path, monkeypatch):
    shown, said = [], []
    monkeypatch.setattr(phone_call, "prepare_weather", lambda arguments, show=True: shown.append(show) or {"latitude": 1})
    assistant = CallAssistant(FakeAssistant(tmp_path), said.append, ConversationMemory(max_messages=12))
    assistant.execute_mcp_tool = lambda *_: "Sunny."
    assistant.handle_mcp_tool_request({"server": "web", "tool": "get_weather", "arguments": {"place": "Paris"}})
    assert shown == [False] and said == ["Sunny."]


# Turn-taking

def test_a_question_is_heard_and_answered(begin):
    call, assistant, sent = begin("What is the capital of France?", "And of Spain?")
    speak(call)
    finished(sent, 2)
    assert assistant.said[-1] == "Paris is the capital."
    assert {"type": "heard", "turn": 2, "text": "What is the capital of France?"} in sent
    assert (2).to_bytes(4, "big") + b"RIFF" in sent
    call.played(2)
    speak(call)
    finished(sent, 3)
    assert "Paris is the capital" in assistant.asked[-1][1]


def test_talking_over_her_stops_the_answer(begin):
    call, assistant, sent = begin("Tell me a story.", "stop", answer=("Once upon a time there lived a very small mouse. ", "It was very brave indeed. "))
    assistant.release.clear()
    speak(call)
    wait_for(lambda: "Once upon a time there lived a very small mouse." in assistant.said)
    speak(call, 20)
    assistant.release.set()
    wait_for(lambda: any(isinstance(m, dict) and m["type"] == "stop" for m in sent))
    finished(sent, 4)
    assert "It was very brave indeed." not in assistant.said
    assert len(assistant.asked) == 1


def test_a_cough_does_not_stop_her(begin):
    call, assistant, sent = begin("Tell me a story.")
    speak(call)
    finished(sent, 2)
    speak(call, 5)  # Not played yet, so she is still talking.
    assert not any(isinstance(m, dict) and m["type"] == "stop" for m in sent)


def test_a_click_is_not_a_question(begin):
    call, assistant, sent = begin()
    speak(call, 1)
    time.sleep(0.05)
    assert not any(isinstance(m, dict) and m["turn"] == 2 for m in sent)


@pytest.mark.parametrize("text, hangs_up", [
    ("Goodbye.", True), ("Okay, thanks, bye!", True), ("Hang up now.", True), ("How do you say goodbye in French?", False),
])
def test_goodbye_ends_the_call(begin, text, hangs_up):
    call, assistant, sent = begin(text)
    speak(call)
    finished(sent, 2)
    assert ({"type": "hangup", "turn": 2} in sent) is hangs_up


def test_a_problem_is_said_aloud(begin):
    call, assistant, sent = begin()  # Nothing to hear, so recognition fails.
    speak(call)
    finished(sent, 2)
    assert "went wrong" in assistant.said[-1]


# Web

@pytest.fixture
def client(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(phone_call.router)
    monkeypatch.setattr(phone_call, "_find_assistant", lambda: FakeAssistant(tmp_path, "Hi there, how are you?"))
    monkeypatch.setattr(phone_call, "_new_vad", FakeVad)
    monkeypatch.setattr(phone_call, "_current", None)
    with TestClient(app, base_url=f"https://{HOST}") as client:
        yield client


def dial(client, host=HOST, origin=f"https://{HOST}"):
    headers = {"host": host, **({"origin": origin} if origin else {})}
    return client.websocket_connect("/call/ws", headers=headers)


def test_the_page_opens_only_at_known_addresses(client):
    for path in ("/call", "/call/"):
        assert client.get(path).status_code == 200
    assert client.get("/call", headers={"host": "evil.example"}).status_code == 403


@pytest.mark.parametrize("host, origin", [
    (HOST, None), (HOST, "https://evil.example"), ("evil.example", "https://evil.example"),
    (HOST, "https://other.tail1234.ts.net"),
])
def test_other_websites_cannot_call(client, host, origin):
    with pytest.raises(WebSocketDisconnect):
        with dial(client, host, origin) as socket:
            socket.receive_json()


def test_a_wrong_pin_gets_no_call(client):
    with dial(client) as socket:
        socket.send_json({"pin": "000001"})
        assert socket.receive_json() == {"type": "refused", "message": "That PIN is wrong."}


@pytest.mark.parametrize("first", ["hello", "[]", "{}"])
def test_a_strange_start_is_closed(client, first):
    with dial(client) as socket:
        socket.send_text(first)
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()


def test_a_whole_call(client):
    with dial(client) as socket:
        socket.send_json({"pin": PIN})
        assert socket.receive_json() == {"type": "connected"}
        assert socket.receive_json() == {"type": "thinking", "turn": 1}
        assert "listening" in socket.receive_json()["text"]
        assert socket.receive_bytes() == (1).to_bytes(4, "big") + b"RIFF"
        assert socket.receive_json() == {"type": "done", "turn": 1}
        socket.send_json({"type": "played", "turn": 1})
        socket.send_bytes(sound(8) + sound(4, loud=False))
        assert socket.receive_json() == {"type": "thinking", "turn": 2}
        assert socket.receive_json() == {"type": "heard", "turn": 2, "text": "Hi there, how are you?"}
        assert socket.receive_json() == {"type": "reply", "turn": 2, "text": "Paris is the capital."}


def test_no_voice_means_no_call(client, monkeypatch):
    monkeypatch.setattr(phone_call, "_find_assistant", lambda: None)
    with dial(client) as socket:
        socket.send_json({"pin": PIN})
        assert "isn't running" in socket.receive_json()["message"]
