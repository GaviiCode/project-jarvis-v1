"""Chat with April, send her voice notes and call her from Telegram.

Telegram's bots can't take calls, so April has a Telegram account of her own,
signed in on this PC with telegram.bat. She answers one person only: the one
who sent her the code during that setup. From there she does all she does at
the PC, and asks before anything risky as usual.
"""

from __future__ import annotations

import asyncio
import io
import json
import threading
import time
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from api.phone_call import Call, CallAssistant, _new_vad, is_stop, transcribe
from brain.intent_parser import IntentParser
from config.gmail_accounts import _config_root, replace_file
from control.agent import agent as pc_agent
from memory import personal
from memory.conversation import ConversationMemory
from voice.interruption_parser import InterruptionParser
from voice.voice_assistant import BROWSER_NAVIGATION_PREFIX, VoiceAssistant

HEARD_RATE = 16000
SPOKEN_RATE = 48000
FRAME_SECONDS = 0.01  # The calling library takes sound in pieces of this length.
FRAME_BYTES = SPOKEN_RATE // 100 * 2

LONGEST_VOICE_NOTE = 300
LONGEST_TEXT = 4096
LONGEST_CAPTION = 1024
TOO_OLD_SECONDS = 120
CHECK_SECONDS = 5
RETRY_SECONDS = 30

OLD = "I was away when you sent that, so I didn't do it. Send it again if you still want it."
FORWARDED = "I don't act on forwarded messages, because someone else wrote them. Tell me in your own words."
ONLY_WORDS = "I can read text and voice notes here. Please attach files in the JARVIS app on your PC."
NOT_HEARD = "I couldn't make out any English in that voice note."
TOO_LONG = "That voice note is too long. Please keep it under five minutes."
NO_VOICE = "Voice isn't running on your PC, so please type instead."
NOT_READY = "JARVIS couldn't start properly on your PC, so I can't answer."
STOPPED = "Okay, I stopped."
LISTENING = "I'm here."
FAILED = "Sorry, something went wrong with that. Please try again."


# ------------------------------------------------------------
# Settings
# ------------------------------------------------------------

def settings_path() -> Path:
    """Outside the project, because the session in it is a full sign-in."""

    return _config_root() / "telegram.json"


def load_settings() -> dict | None:
    try:
        saved = json.loads(settings_path().read_text(encoding="utf-8"))
        return {
            "api_id": int(saved["api_id"]), "api_hash": str(saved["api_hash"]), "session": str(saved["session"]),
            "owner": int(saved["owner"]), "owner_hash": int(saved["owner_hash"]),
        }
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_settings(settings: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(settings), encoding="utf-8")
    replace_file(temporary, path)


def forget_settings() -> None:
    settings_path().unlink(missing_ok=True)


def make_client(api_id: int, api_hash: str, session: str = ""):
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    return TelegramClient(StringSession(session), api_id, api_hash, device_model="JARVIS", app_version="1.0")


# ------------------------------------------------------------
# Sound
# ------------------------------------------------------------

def decode(data: bytes, rate: int) -> np.ndarray:
    """Any sound file as 16-bit mono."""

    import av

    parts = []
    with av.open(io.BytesIO(data)) as file:
        change = av.AudioResampler(format="s16", layout="mono", rate=rate)
        for frame in file.decode(audio=0):
            parts += [part.to_ndarray()[0] for part in change.resample(frame)]
        parts += [part.to_ndarray()[0] for part in change.resample(None)]
    return np.concatenate(parts) if parts else np.empty(0, dtype=np.int16)


def voice_note(sound: np.ndarray) -> bytes:
    """16-bit mono sound as the Opus file Telegram shows as a voice note."""

    import av

    out = io.BytesIO()
    with av.open(out, "w", format="ogg") as file:
        stream = file.add_stream("libopus", rate=SPOKEN_RATE, layout="mono", bit_rate=32000)
        size = SPOKEN_RATE // 50
        for start in range(0, len(sound), size):
            part = sound[start:start + size]
            part = np.pad(part, (0, size - len(part)))
            frame = av.AudioFrame.from_ndarray(part.reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = SPOKEN_RATE
            frame.pts = start
            file.mux(stream.encode(frame))
        file.mux(stream.encode(None))
    return out.getvalue()


def speak(assistant, parts: list[str]) -> np.ndarray:
    sounds = []
    for part in parts:
        file = assistant.tts.synthesize(part)
        if not file:
            continue
        try:
            sounds.append(decode(Path(file).read_bytes(), SPOKEN_RATE))
        finally:
            assistant.tts.cleanup(file)
    return np.concatenate(sounds) if sounds else np.empty(0, dtype=np.int16)


# ------------------------------------------------------------
# Answering
# ------------------------------------------------------------

class OwnerAssistant(CallAssistant):
    """Answers the owner, who may do everything that works at the PC."""

    check = staticmethod(lambda intent: None)
    _answer_about_files = VoiceAssistant._answer_about_files

    def __init__(self, assistant, say, conversation):
        super().__init__(assistant, say, conversation)
        self._shown = []

    def answer(self, message: str) -> str:
        reply = super().answer(message)
        if self.interrupt_event.is_set():
            return ""
        if reply and self._chat_turn and not self._private_turn:
            personal.record(message, reply)
        return reply or "".join(self._shown).strip()

    def _emit_response_chunk(self, chunk):
        self._shown.append(str(chunk or ""))

    # These replace connections that belong to the real assistant.

    def switch_gmail_account(self, account):
        return self._assistant.switch_gmail_account(account)

    def reauthenticate_gmail(self):
        return self._assistant.reauthenticate_gmail()


class TelegramCall(Call):
    answerer = OwnerAssistant

    def stopped(self):
        pc_agent.stop()


def _written(reply: str) -> str:
    """The reply as plain text: Markdown could hide where a link leads."""

    if reply.startswith(BROWSER_NAVIGATION_PREFIX):
        return "Opening the webpage."
    return reply.replace("**", "").strip()


def _pieces(text: str) -> list[str]:
    pieces = []
    while len(text) > LONGEST_TEXT:
        end = max(text.rfind("\n", 1, LONGEST_TEXT), text.rfind(" ", 1, LONGEST_TEXT))
        end = end if end > 0 else LONGEST_TEXT
        pieces.append(text[:end].rstrip())
        text = text[end:].lstrip()
    return pieces + [text] if text else pieces


# ------------------------------------------------------------
# Speaking on a call
# ------------------------------------------------------------

class Speaker:
    """Plays what a Call sends, in real time, and says when a turn was played."""

    def __init__(self, send_frame, played):
        self._loop = asyncio.get_running_loop()
        self._send_frame = send_frame
        self._played = played
        self._turn = 0
        self._done = None
        self._hangup = False
        self._sound = bytearray()

    def send(self, message) -> None:
        """May be called from any thread."""

        if isinstance(message, bytes):
            message = (int.from_bytes(message[:4], "big"), decode(message[4:], SPOKEN_RATE).tobytes())
        with suppress(RuntimeError):  # JARVIS is closing.
            self._loop.call_soon_threadsafe(self._take, message)

    def _take(self, message):
        if isinstance(message, tuple):
            turn, sound = message
            if turn == self._turn:
                self._sound += sound
            return
        if message["turn"] < self._turn:
            return
        if message["turn"] > self._turn:
            self._turn, self._done, self._hangup = message["turn"], None, False
            self._sound.clear()
        if message["type"] == "hangup":
            self._hangup = True
        elif message["type"] == "done":
            self._done = message["turn"]

    async def run(self) -> None:
        """Returns when April has said goodbye."""

        next_frame = time.monotonic()
        while True:
            now = time.monotonic()
            if now - next_frame > 0.5:
                next_frame = now  # The PC was busy or asleep. Don't rush to catch up.
            # Windows wakes up later than asked, so several may be due.
            while next_frame <= now:
                frame = bytes(self._sound[:FRAME_BYTES])
                del self._sound[:FRAME_BYTES]
                await self._send_frame(frame.ljust(FRAME_BYTES, b"\0"))
                next_frame += FRAME_SECONDS
            if not self._sound and self._done == self._turn:
                self._done = None
                if self._hangup:
                    await asyncio.sleep(0.5)  # The last words are still on their way.
                    return
                self._played(self._turn)
            await asyncio.sleep(FRAME_SECONDS)


# ------------------------------------------------------------
# One connection to Telegram
# ------------------------------------------------------------

class Link:
    def __init__(self, client, line, owner, find_assistant):
        self._client = client
        self._line = line
        self._owner = owner
        self._id = owner.user_id
        self._find_assistant = find_assistant
        self._conversation = ConversationMemory(max_messages=12)
        self._waiting = asyncio.Queue()
        self._answering = None
        self._call = None

    # Messages

    async def on_message(self, event) -> None:
        message = event.message
        if message.out or not event.is_private or event.sender_id != self._id:
            return
        text = (message.message or "").strip()
        if (datetime.now(timezone.utc) - message.date).total_seconds() > TOO_OLD_SECONDS:
            await self._write(OLD)
        elif message.fwd_from or message.via_bot_id:
            await self._write(FORWARDED)
        elif not message.media and InterruptionParser.is_interruption(text) and not IntentParser.is_memory_setting(text):
            await self._interrupt(text)
        else:
            self._waiting.put_nowait(message)

    async def _interrupt(self, text):
        """Handled at once, not after the answer it should stop."""

        words = set(InterruptionParser.normalize(text).split())
        if self._answering is None and not is_stop(text) and words & InterruptionParser.WAKE_NAMES:
            await self._write(LISTENING)
            return
        while not self._waiting.empty():
            self._waiting.get_nowait()
        if self._answering is not None:
            self._answering.cancel()
        await asyncio.to_thread(pc_agent.stop)
        await self._write(STOPPED)

    async def answer_messages(self) -> None:
        while True:
            message = await self._waiting.get()
            try:
                await self._answer(message)
            except Exception as error:
                print(f"[TELEGRAM] {type(error).__name__}: {error}")
                with suppress(Exception):
                    await self._write(FAILED)

    async def _answer(self, message):
        from telethon.tl.types import MessageMediaWebPage

        # A message with a link in it has a preview, which is no attachment.
        attached = message.media and not isinstance(message.media, MessageMediaWebPage)
        assistant = self._find_assistant()
        if assistant is None:
            await self._write(NOT_READY)
        elif attached and message.voice:
            await self._answer_voice_note(assistant, message)
        elif attached or not (message.message or "").strip():
            await self._write(ONLY_WORDS)
        else:
            async with self._client.action(self._owner, "typing"):
                reply, _ = await self._ask(assistant, message.message.strip())
            await self._write(reply)

    async def _answer_voice_note(self, assistant, message):
        if not assistant.has_audio:
            await self._write(NO_VOICE)
            return
        if (message.file.duration or 0) > LONGEST_VOICE_NOTE:
            await self._write(TOO_LONG)
            return
        async with self._client.action(self._owner, "record-audio"):
            data = await message.download_media(bytes)
            heard = await asyncio.to_thread(self._hear, assistant, data)
            if not heard:
                await self._write(NOT_HEARD)
                return
            if InterruptionParser.is_interruption(heard) and not IntentParser.is_memory_setting(heard):
                await self._interrupt(heard)
                return
            reply, said = await self._ask(assistant, heard)
            if not reply:
                return
            text = f"You: {heard}\n\n{reply}"
            sound = await asyncio.to_thread(self._voice_note, assistant, said)
        if sound is None:
            await self._write(text)
            return
        file, seconds = sound
        fits = len(text) <= LONGEST_CAPTION
        try:
            await self._send_voice_note(file, seconds, text if fits else "")
        except Exception as error:
            # The owner may have switched voice notes off in Telegram.
            print(f"[TELEGRAM] Could not send a voice note: {type(error).__name__}")
            fits = False
        if not fits:
            await self._write(text)

    async def _send_voice_note(self, file, seconds, caption):
        from telethon.tl.types import DocumentAttributeAudio

        await self._client.send_file(
            self._owner, file, caption=caption, parse_mode=None, voice_note=True,
            attributes=[DocumentAttributeAudio(duration=seconds, voice=True)],
        )

    @staticmethod
    def _hear(assistant, data):
        return transcribe(assistant, decode(data, HEARD_RATE).astype(np.float32) / 32768)

    @staticmethod
    def _voice_note(assistant, said):
        try:
            sound = speak(assistant, said)
            if not len(sound):
                return None
            file = io.BytesIO(voice_note(sound))
            file.name = "april.ogg"
            return file, max(1, round(len(sound) / SPOKEN_RATE))
        except Exception as error:
            print(f"[TELEGRAM] Could not speak: {type(error).__name__}: {error}")
            return None

    async def _ask(self, assistant, text):
        """The reply, and the parts of it to say aloud."""

        said = []
        answering = self._answering = OwnerAssistant(assistant, said.append, self._conversation)
        try:
            return _written(await asyncio.to_thread(answering.answer, text)), said
        finally:
            self._answering = None

    async def _write(self, text):
        for piece in _pieces(text):
            await self._client.send_message(self._owner, piece, parse_mode=None, link_preview=False)

    # Calls

    async def on_call(self, _, update) -> None:
        from pytgcalls.types import ChatUpdate, Direction, StreamFrames

        if isinstance(update, StreamFrames):
            if update.chat_id == self._id and self._call and update.direction == Direction.INCOMING:
                for frame in update.frames:
                    self._call.heard.put_nowait(frame.frame)
            return
        if not isinstance(update, ChatUpdate) or update.chat_id < 0:
            return
        status = ChatUpdate.Status
        if update.status & status.INCOMING_CALL:
            if update.chat_id != self._id:
                await self._hang_up(update.chat_id)
                return
            if self._call is not None:
                # The old call broke without a word. Both end, and the next one works.
                await self.end_call()
                return
            self._call = _Ongoing()
            self._call.task = asyncio.create_task(self._talk(self._call))
        elif update.chat_id == self._id and update.status & (
            # Turned into a group call, others could give orders too.
            status.LEFT_CALL | status.MIGRATE_TO_CONFERENCE_CALL
        ):
            await self.end_call(gone=bool(update.status & status.LEFT_CALL))

    async def end_call(self, gone=False) -> None:
        """gone: the owner hung up, so there is nothing left to hang up here."""

        ongoing = self._call
        if ongoing is None:
            return
        ongoing.gone = ongoing.gone or gone
        ongoing.task.cancel()
        await asyncio.gather(ongoing.task, return_exceptions=True)

    async def _hang_up(self, chat_id):
        # Twice, because a new call that still rings hides a broken old one.
        # It raises when there is nothing left to end.
        with suppress(Exception):
            await self._line.leave_call(chat_id)
            await self._line.leave_call(chat_id)

    async def _talk(self, ongoing):
        from pytgcalls.exceptions import NotInCallError

        call, listening = None, None
        try:
            assistant = self._find_assistant()
            if assistant is None or not assistant.has_audio:
                await self._hang_up(self._id)
                await self._write(NO_VOICE)
                return
            vad = await asyncio.to_thread(_new_vad)
            speaker = Speaker(self._line.send_sound, lambda turn: call.played(turn))
            call = TelegramCall(assistant, speaker.send, vad, self._conversation)
            await self._line.pick_up(self._id)
            print("[TELEGRAM] Call started.")
            listening = asyncio.create_task(self._listen(call, ongoing.heard))
            call.start()
            await speaker.run()
        except NotInCallError:
            pass  # The owner hung up.
        except Exception as error:
            print(f"[TELEGRAM] The call failed: {type(error).__name__}: {error}")
        finally:
            if self._call is ongoing:
                self._call = None
            if listening is not None:
                listening.cancel()
            if call is not None:
                call.end()
            if not ongoing.gone:
                await self._hang_up(self._id)
            print("[TELEGRAM] Call ended.")

    @staticmethod
    async def _listen(call, heard):
        while True:
            sound = await heard.get()
            while not heard.empty():
                sound += heard.get_nowait()
            try:
                await asyncio.to_thread(call.hear, sound)
            except Exception as error:
                print(f"[TELEGRAM] Could not listen: {type(error).__name__}: {error}")


class _Ongoing:
    def __init__(self):
        self.heard = asyncio.Queue()
        self.task = None
        self.gone = False


def _make_line(client, owner_id):
    from ntgcalls import ConnectionState
    from pytgcalls import PyTgCalls
    from pytgcalls.pytgcalls_session import PyTgCallsSession
    from pytgcalls.types import CallConfig, Device, ExternalMedia, MediaStream, RecordStream
    from pytgcalls.types.raw import AudioParameters

    # Otherwise it looks for updates on GitHub at every start.
    PyTgCallsSession.notice_displayed = True

    class Line(PyTgCalls):
        lost = None

        async def pick_up(self, chat_id):
            await self.play(chat_id, MediaStream(
                ExternalMedia.AUDIO, AudioParameters(SPOKEN_RATE, 1),
            ), CallConfig(timeout=20))
            await self.record(chat_id, RecordStream(True, AudioParameters(HEARD_RATE, 1)))

        async def send_sound(self, frame):
            await self.send_frame(owner_id, Device.MICROPHONE, frame)

        async def _handle_connection_changed(self, chat_id, net_state):
            # py-tgcalls 3.0.1 fails here when a private call loses its connection.
            if (
                chat_id not in self._wait_connect
                and net_state.state not in (ConnectionState.CONNECTING, ConnectionState.CONNECTED)
            ):
                await self.lost()
                return
            await super()._handle_connection_changed(chat_id, net_state)

    return Line(client)


# ------------------------------------------------------------
# Staying connected
# ------------------------------------------------------------

async def _serve(settings, find_assistant) -> bool:
    """Runs until the connection ends. False when the sign-in no longer works."""

    from telethon import events
    from telethon.tl.types import InputPeerUser

    client = make_client(settings["api_id"], settings["api_hash"], settings["session"])
    tasks, link = [], None
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return False
        line = _make_line(client, settings["owner"])
        link = Link(client, line, InputPeerUser(settings["owner"], settings["owner_hash"]), find_assistant)
        line.lost = link.end_call
        line.add_handler(link.on_call)
        client.add_event_handler(link.on_message, events.NewMessage(incoming=True))
        await line.start()

        async def watch_settings():
            while load_settings() == settings:
                await asyncio.sleep(CHECK_SECONDS)
            await client.disconnect()

        tasks = [asyncio.create_task(link.answer_messages()), asyncio.create_task(watch_settings())]
        print("[TELEGRAM] Connected.")
        await client.run_until_disconnected()
        return True
    finally:
        if link is not None:
            await link.end_call()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.disconnect()


def _run(find_assistant) -> None:
    refused = None
    while True:
        settings = load_settings()
        if settings is None or settings == refused:
            time.sleep(CHECK_SECONDS)
            continue
        try:
            if not asyncio.run(_serve(settings, find_assistant)):
                refused = settings
                print("[TELEGRAM] Signed out. Run 'telegram.bat off', then telegram.bat to sign in again.")
        except ImportError as error:
            print(f"[TELEGRAM] Part of it isn't installed. Run setup.bat. ({error})")
            return
        except Exception as error:
            print(f"[TELEGRAM] Not connected, trying again soon: {type(error).__name__}")
            time.sleep(RETRY_SECONDS)


def start(find_assistant) -> None:
    """Connect in the background, as soon as telegram.bat has been used."""

    threading.Thread(target=_run, args=(find_assistant,), name="JARVIS-Telegram", daemon=True).start()
