"""Telegram: who April answers, chat, voice notes, calls and the setup."""

import asyncio
import io
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from pytgcalls.types import ChatUpdate, Device, Direction, Frame, StreamFrames
from telethon.tl.types import InputPeerUser, MessageMediaWebPage, WebPageEmpty

from api import telegram
from api.phone_call import CallAssistant
from scripts import telegram_setup
from tests.test_phone_call import FakeAssistant, FakeVad

OWNER, STRANGER = 111, 333
SETTINGS = {"api_id": 1, "api_hash": "0" * 32, "session": "s", "owner": OWNER, "owner_hash": 7}


def tone(seconds, rate=telegram.SPOKEN_RATE):
    return (np.sin(np.arange(int(seconds * rate)) * 2 * np.pi * 440 / rate) * 9000).astype(np.int16)


class FakeClient:
    def __init__(self):
        self.sent, self.files, self.voice_notes_allowed = [], [], True

    async def send_message(self, to, text, **options):
        assert to.user_id == OWNER and options["parse_mode"] is None and options["link_preview"] is False
        self.sent.append(text)

    async def send_file(self, to, file, caption, **options):
        if not self.voice_notes_allowed:
            raise ValueError("VOICE_MESSAGES_FORBIDDEN")
        assert to.user_id == OWNER and options["voice_note"]
        self.files.append((file.read(), caption))

    def action(self, to, kind):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None


class FakeLine:
    def __init__(self):
        self.picked_up, self.left, self.frames = [], [], []

    async def pick_up(self, chat_id):
        self.picked_up.append(chat_id)

    async def leave_call(self, chat_id):
        self.left.append(chat_id)

    async def send_sound(self, frame):
        self.frames.append(frame)


def message(text="", sender=OWNER, private=True, out=False, age=0, **extra):
    made = SimpleNamespace(**{
        "message": text, "out": out, "fwd_from": None, "via_bot_id": None, "media": None, "voice": None, "file": None,
        "date": datetime.now(timezone.utc) - timedelta(seconds=age), **extra,
    })
    return SimpleNamespace(message=made, is_private=private, sender_id=sender)


def note(seconds=1):
    sound = telegram.voice_note(tone(seconds))

    async def download(kind):
        return sound

    return message(media=object(), voice=object(), file=SimpleNamespace(duration=seconds), download_media=download)


@pytest.fixture
def assistant(tmp_path):
    made = FakeAssistant(tmp_path)
    made.has_audio = True
    made.tts.synthesize = lambda text: made.said.append(text) or str(wav(tmp_path))
    return made


def wav(folder):
    import wave

    with wave.open(str(folder / "speech.wav"), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(22050)
        file.writeframes(tone(0.2, 22050).tobytes())
    return folder / "speech.wav"


async def until(check):
    async with asyncio.timeout(5):
        while not check():
            await asyncio.sleep(0.005)


def chat(assistant, *events, until_done=None, client=None):
    """Send these to April and return what the owner gets."""

    client = client or FakeClient()

    async def run():
        link = telegram.Link(client, FakeLine(), InputPeerUser(OWNER, 7), lambda: assistant)
        worker = asyncio.create_task(link.answer_messages())
        for event in events:
            await link.on_message(event)
        if until_done:
            await until(lambda: until_done(client))
        else:
            await asyncio.sleep(0.05)
        worker.cancel()

    asyncio.run(run())
    return client


# Who and what

def test_the_owner_gets_an_answer(assistant):
    client = chat(assistant, message("What is the capital of France?"), until_done=lambda c: c.sent)
    assert client.sent == ["Paris is the capital."]


@pytest.mark.parametrize("event", [
    message("open notepad", sender=STRANGER), message("open notepad", private=False), message("hello", out=True),
])
def test_nobody_else_gets_even_a_reply(assistant, event):
    assert chat(assistant, event).sent == []
    assert not assistant.asked


@pytest.mark.parametrize("event, reply", [
    (message("delete my files", fwd_from=object()), telegram.FORWARDED),
    (message("delete my files", via_bot_id=5), telegram.FORWARDED),
    (message("open notepad", age=600), telegram.OLD),
    (message("what is this", media=object(), file=object()), telegram.ONLY_WORDS),
])
def test_what_is_not_done(assistant, event, reply):
    assert chat(assistant, event, until_done=lambda c: c.sent).sent == [reply]
    assert not assistant.asked


def test_a_link_is_not_an_attachment(assistant):
    event = message("tell me about example.com today", media=MessageMediaWebPage(WebPageEmpty(1)), file=object())
    assert chat(assistant, event, until_done=lambda c: c.sent).sent == ["Paris is the capital."]


def test_the_owner_may_control_the_pc_and_a_phone_call_may_not(assistant, monkeypatch):
    opened = []
    monkeypatch.setattr("voice.voice_assistant.open_app_or_site", lambda name, kind: opened.append(name) or f"Opening {name}.")
    client = chat(assistant, message("open notepad"), until_done=lambda c: c.sent)
    assert opened == ["notepad"] and client.sent == ["Opening notepad."]
    CallAssistant(assistant, lambda words: None, telegram.ConversationMemory()).answer("open notepad")
    assert opened == ["notepad"]


def test_a_new_gmail_connection_goes_to_the_real_assistant(assistant):
    assistant.switch_gmail_account = lambda account: f"real {account}"
    owner = telegram.OwnerAssistant(assistant, lambda words: None, telegram.ConversationMemory())
    assert owner.switch_gmail_account("work") == "real work"


def test_no_assistant(assistant):
    assert chat(None, message("hello"), until_done=lambda c: c.sent).sent == [telegram.NOT_READY]


def test_a_problem_is_told_and_the_next_message_works(assistant, monkeypatch):
    answer, problems = telegram.OwnerAssistant.answer, [RuntimeError("no")]

    def once(self, text):
        if problems:
            raise problems.pop()
        return answer(self, text)

    monkeypatch.setattr(telegram.OwnerAssistant, "answer", once)
    client = chat(assistant, message("one"), message("What is the capital of France?"), until_done=lambda c: len(c.sent) == 2)
    assert client.sent == [telegram.FAILED, "Paris is the capital."]


def test_stop_ends_the_answer_and_what_waits(assistant, monkeypatch):
    stopped = []
    monkeypatch.setattr(telegram.pc_agent, "stop", lambda: stopped.append(True))
    assistant.release.clear()
    client = FakeClient()

    async def run():
        link = telegram.Link(client, FakeLine(), InputPeerUser(OWNER, 7), lambda: assistant)
        worker = asyncio.create_task(link.answer_messages())
        await link.on_message(message("Tell me a story."))
        await link.on_message(message("And another one."))
        await until(lambda: assistant.asked)
        await link.on_message(message("stop"))
        assistant.release.set()
        await until(lambda: link._answering is None)
        await asyncio.sleep(0.05)
        worker.cancel()

    asyncio.run(run())
    assert client.sent == [telegram.STOPPED] and stopped and len(assistant.asked) == 1


def test_long_and_marked_up_replies():
    text = "word " * 3000
    pieces = telegram._pieces(text)
    assert all(len(piece) <= telegram.LONGEST_TEXT for piece in pieces)
    assert " ".join(pieces).split() == text.split()
    assert telegram._pieces("x" * 5000) == ["x" * 4096, "x" * 904] and telegram._pieces("") == []
    assert telegram._written("**Bold** reply") == "Bold reply"
    assert "http" not in telegram._written("JARVIS_BROWSER_NAVIGATE:http://a")


# Voice notes

def test_a_voice_note_is_answered_with_one(assistant):
    assistant.heard = ["What is the capital of France?"]
    client = chat(assistant, note(), until_done=lambda c: c.files)
    sound, caption = client.files[0]
    assert sound[:4] == b"OggS" and b"OpusHead" in sound[:200]
    assert caption == "You: What is the capital of France?\n\nParis is the capital."
    assert not client.sent


def test_the_text_comes_when_voice_notes_are_switched_off(assistant):
    assistant.heard = ["What is the capital of France?"]
    client = FakeClient()
    client.voice_notes_allowed = False
    chat(assistant, note(), until_done=lambda c: c.sent, client=client)
    assert client.sent[0].endswith("Paris is the capital.")


def test_voice_notes_that_cannot_be_used(assistant):
    assistant.heard = [""]
    long = note()
    long.message.file.duration = 301
    client = chat(assistant, note(), long, until_done=lambda c: len(c.sent) == 2)
    assert client.sent == [telegram.NOT_HEARD, telegram.TOO_LONG]
    assistant.has_audio = False
    assert chat(assistant, note(), until_done=lambda c: c.sent).sent == [telegram.NO_VOICE]


def test_sound_survives_the_voice_note():
    sound = telegram.decode(telegram.voice_note(tone(1)), telegram.HEARD_RATE)
    assert abs(len(sound) - telegram.HEARD_RATE) < 800
    middle = sound[4000:12000]
    assert np.abs(np.fft.rfft(middle)).argmax() * telegram.HEARD_RATE / len(middle) == pytest.approx(440, abs=3)


# Calls

def incoming(chat_id):
    return ChatUpdate(chat_id, ChatUpdate.Status.INCOMING_CALL)


def heard(chunks, loud):
    sound = np.full(chunks * 512, 8000 if loud else 0, dtype="<i2").tobytes()
    return StreamFrames(OWNER, Direction.INCOMING, Device.MICROPHONE, [Frame(1, sound, Frame.Info())])


def on_line(assistant, monkeypatch, work):
    monkeypatch.setattr(telegram, "_new_vad", FakeVad)

    async def run():
        link = telegram.Link(FakeClient(), FakeLine(), InputPeerUser(OWNER, 7), lambda: assistant)
        await work(link, link._line)

    asyncio.run(run())


def test_a_stranger_cannot_call(assistant, monkeypatch):
    async def work(link, line):
        await link.on_call(None, incoming(STRANGER))
        assert set(line.left) == {STRANGER} and not line.picked_up and link._call is None

    on_line(assistant, monkeypatch, work)


def test_a_call_until_goodbye(assistant, monkeypatch):
    async def work(link, line):
        assistant.heard = ["What is the capital of France?", "Goodbye."]
        await link.on_call(None, incoming(OWNER))
        for number, words in enumerate(("listening", "capital", "Goodbye")):
            await until(lambda: words in "".join(assistant.said))
            if number < 2:
                await asyncio.sleep(0.5)  # Until she has finished speaking.
                await link.on_call(None, heard(8, True))
                await link.on_call(None, heard(4, False))
        await until(lambda: link._call is None and line.left)
        assert line.picked_up == [OWNER] and set(line.left) == {OWNER}
        assert {len(frame) for frame in line.frames} == {telegram.FRAME_BYTES}
        assert any(any(frame) for frame in line.frames)

    on_line(assistant, monkeypatch, work)


@pytest.mark.parametrize("status, hangs_up", [
    (ChatUpdate.Status.DISCARDED_CALL, False),
    (ChatUpdate.Status.MIGRATE_TO_CONFERENCE_CALL, True),  # Others could join it.
])
def test_the_call_ends(assistant, monkeypatch, status, hangs_up):
    async def work(link, line):
        await link.on_call(None, incoming(OWNER))
        await until(lambda: line.frames)
        await link.on_call(None, ChatUpdate(STRANGER, ChatUpdate.Status.DISCARDED_CALL))
        assert link._call is not None
        await link.on_call(None, ChatUpdate(OWNER, status))
        assert link._call is None and bool(line.left) is hangs_up
        # And she can be called again.
        await link.on_call(None, incoming(OWNER))
        await until(lambda: len(line.picked_up) == 2)
        await link.end_call()

    on_line(assistant, monkeypatch, work)


def test_no_call_without_voice(assistant, monkeypatch):
    async def work(link, line):
        assistant.has_audio = False
        await link.on_call(None, incoming(OWNER))
        await until(lambda: link._client.sent)
        assert link._client.sent == [telegram.NO_VOICE] and line.left and not line.picked_up

    on_line(assistant, monkeypatch, work)


def test_talking_over_her_silences_the_line():
    async def run():
        played = []
        speaker = telegram.Speaker(None, played.append)
        for note_ in ({"type": "thinking", "turn": 2}, {"type": "stop", "turn": 1}):
            speaker._take(note_)
        speaker._take((1, b"old"))
        speaker._take((2, b"new"))
        assert speaker._sound == b"new" and speaker._turn == 2
        speaker._take({"type": "stop", "turn": 3})
        speaker._take((2, b"late"))
        assert not speaker._sound

    asyncio.run(run())


# Settings and setup

def test_settings_are_kept_and_forgotten():
    assert telegram.load_settings() is None
    telegram.save_settings(SETTINGS)
    assert telegram.load_settings() == SETTINGS
    telegram.settings_path().write_text('{"api_id": "x"}')
    assert telegram.load_settings() is None
    telegram.forget_settings()
    telegram.forget_settings()
    assert not telegram.settings_path().exists()


def test_only_the_code_chooses_the_owner():
    handlers = []
    client = SimpleNamespace(add_event_handler=lambda handler, _: handlers.append(handler))

    def says(text, name, bot=False, **extra):
        async def get_sender():
            return SimpleNamespace(id=name, bot=bot)

        return SimpleNamespace(**{"is_private": True, "out": False, "raw_text": text, "get_sender": get_sender,
                                  "message": SimpleNamespace(fwd_from=None), **extra})

    async def run():
        waiting = asyncio.create_task(telegram_setup.pair(client, "12345678", 5))
        await until(lambda: handlers)
        for event in (says("hello", "a"), says("1234", "b"), says("12345678", "bot", bot=True),
                      says("12345678", "group", is_private=False),
                      says("12345678", "forwarder", message=SimpleNamespace(fwd_from=object())), says("12345678 ", "owner"),
                      says("12345678", "late")):
            await handlers[0](event)
        assert (await waiting).id == "owner"
        with pytest.raises(asyncio.TimeoutError):
            await telegram_setup.pair(client, "1", 0.01)

    asyncio.run(run())


def test_setup_never_replaces_an_owner(capsys):
    telegram.save_settings(SETTINGS)
    assert telegram_setup.main([]) == 0
    assert "already on" in capsys.readouterr().out
    assert telegram.load_settings() == SETTINGS
