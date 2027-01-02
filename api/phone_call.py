"""Talk to April from a phone's browser, as in a phone call.

The page at /call sends the phone's microphone here and plays April's voice.
Tailscale passes on only /call, and only to the user's own devices. A PIN is
needed as well. Set it with phone_call.bat.

A caller can talk, ask for information and add reminders or events. Anything
that controls the PC, sends, changes or deletes something is refused.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse

from automation import calendar_commands
from automation.updates import is_updates_action
from automation.weather_commands import prepare as prepare_weather
from brain.intent_parser import IntentParser
from memory.conversation import ConversationMemory
from voice.interruption_parser import InterruptionParser
from voice.voice_assistant import VoiceAssistant

PAGE = Path(__file__).with_name("phone_call.html")
PIN_PATH = Path(__file__).resolve().parents[1] / "data" / "phone_call.json"

PIN_LENGTH = 6
PIN_ROUNDS = 300_000
WRONG_PINS = 5
LOCKED_SECONDS = 900
PIN_SECONDS = 20
LONGEST_MESSAGE = 64_000

RATE = 16000
CHUNK = 512
BEFORE_SPEECH = 12  # Chunks kept from before speech was noticed, 0.4 seconds.
SHORTEST_SPEECH = 4
# While April talks, a cough or her own echo must not stop her.
INTERRUPTS_AFTER = 10
LONGEST_SPEECH = 30 * RATE // CHUNK

REFUSED = "I can't do that on a call. Please use the JARVIS app on your PC for that."
NAME_A_PLACE = "Please name a place, like the weather in Paris."
FAILED = "Sorry, something went wrong with that. Please try again."

_INTENTS = {
    "chat", "remember", "recall", "memory_summary",
    "current_model", "list_models", "current_provider", "list_providers",
}
_ACTIONS = {
    "create_reminder", "list_reminders", "get_humor", "list_gmail_accounts", "weather_tell_home",
    *(f"calendar_{name}" for name in (
        "list", "free", "next", "find", "status", "create", "unclear",
        # Answers to April's own questions. Older questions are dropped when a call starts.
        "yes", "no", "title", "time", "pick", "scope", "repeat",
    )),
}
_TOOLS = {("gmail", "search_emails"), ("web", "web_search"), ("web", "get_weather")}
_GOODBYE = re.compile(
    r"(?:(?:ok|okay|thanks|thank you|alright|that's all)[ ,.]*)*"
    r"(?:good ?bye|bye(?:[ ,-]*bye)?|hang up|end (?:the |this )?call)(?:[ ,]+(?:april|jarvis|now))?",
    re.IGNORECASE,
)


# ------------------------------------------------------------
# PIN
# ------------------------------------------------------------

def _hash(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), PIN_ROUNDS).hex()


def set_pin(pin: str) -> None:
    if not re.fullmatch(rf"[0-9]{{{PIN_LENGTH},12}}", pin):
        raise ValueError(f"The PIN must be {PIN_LENGTH} to 12 digits.")
    if len(set(pin)) == 1 or pin in "01234567890123456789" or pin in "98765432109876543210":
        raise ValueError("That PIN is too easy to guess.")
    salt = secrets.token_hex(16)
    PIN_PATH.parent.mkdir(exist_ok=True)
    PIN_PATH.write_text(json.dumps({"salt": salt, "pin": _hash(pin, salt)}), encoding="utf-8")


def _saved_pin() -> dict | None:
    try:
        saved = json.loads(PIN_PATH.read_text(encoding="utf-8"))
        return saved if saved["salt"] and saved["pin"] else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


class PinCheck:
    """Checks one PIN at a time, and stops for a while after several wrong ones."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._wrong = 0
        self._locked_until = 0.0

    def problem(self, pin) -> str | None:
        """Why this PIN isn't accepted, or None if it is right."""

        with self._lock:
            if self._clock() < self._locked_until:
                return "Too many wrong PINs. Try again in 15 minutes."
            saved = _saved_pin()
            if saved is None:
                return "Calls aren't set up. Run phone_call.bat on your PC first."
            if hmac.compare_digest(_hash(str(pin)[:12], saved["salt"]), saved["pin"]):
                self._wrong = 0
                return None
            self._wrong += 1
            if self._wrong >= WRONG_PINS:
                self._wrong = 0
                self._locked_until = self._clock() + LOCKED_SECONDS
            return "That PIN is wrong."


# ------------------------------------------------------------
# Answering
# ------------------------------------------------------------

class NotOnCalls(Exception):
    """The caller asked for something that only works at the PC."""


def check_allowed(intent) -> None:
    """Raise NotOnCalls unless this is on the list of things a caller may do."""

    entities = intent.entities if isinstance(intent.entities, dict) else {}
    arguments = entities.get("arguments")
    arguments = arguments if isinstance(arguments, dict) else {}
    if intent.intent == "local_action":
        action = entities.get("action")
        if action == "weather_ask_home":
            raise NotOnCalls(NAME_A_PLACE)
        if action in _ACTIONS or is_updates_action(action):
            return
    elif intent.intent == "mcp_tool":
        tool = (str(entities.get("server", "")).lower(), str(entities.get("tool", "")).lower())
        # Without an address, read_page would read what is open on the PC.
        if tool in _TOOLS or (tool == ("web", "read_page") and arguments.get("url")):
            return
    elif intent.intent in _INTENTS:
        return
    raise NotOnCalls(REFUSED)


class _CallParser:
    def __init__(self, parser, check):
        self._parser = parser
        self._check = check

    def parse(self, message):
        intent = self._parser.parse(message)
        self._check(intent)
        return intent


class CallAssistant(VoiceAssistant):
    """Answers like the real assistant, but gives the words to say to the call.

    Everything not set here comes from the real assistant. Changes stay here,
    so a call never disturbs someone talking to April at the PC.
    """

    check = staticmethod(check_allowed)

    def __init__(self, assistant, say, conversation):
        self._assistant = assistant
        self._say = say
        self.intent_parser = _CallParser(assistant.intent_parser, self.check)
        self.conversation_memory = conversation
        self.interrupt_event = threading.Event()
        self.response_cancelled = threading.Event()
        self.stream_tts_started = False

    def __getattr__(self, name):
        # Only reached for what neither this object nor the class has.
        if name.startswith("__") or name == "_assistant":
            raise AttributeError(name)
        return getattr(self._assistant, name)

    def cancel(self):
        self.interrupt_event.set()
        self.response_cancelled.set()

    def answer(self, message: str) -> str | None:
        self._private_turn = False
        self._chat_turn = False
        try:
            reply = self._process_internal(message)
        except NotOnCalls as refusal:
            self._queue_speech(str(refusal))
            return str(refusal)
        if reply and not self._private_turn:
            self.conversation_memory.add_user_message(message)
            self.conversation_memory.add_assistant_message(reply)
        return reply

    def handle_mcp_tool_request(self, request):
        if request.get("tool") != "get_weather":
            return super().handle_mcp_tool_request(request)
        # Nobody is at the PC to see the forecast window.
        wanted = prepare_weather(request.get("arguments") or {}, show=False)
        if isinstance(wanted, str):
            reply = wanted
        else:
            reply = self.format_mcp_result(self.execute_mcp_tool("web", "get_weather", wanted))
        self._speak_and_finish(reply)
        return reply

    def _answer_about_files(self, message):
        # This could also open or remove them.
        raise NotOnCalls(REFUSED)

    def _queue_speech(self, text):
        if self.interrupt_event.is_set():
            return
        text = self.speech_formatter.format(self._expand_contractions(str(text or "").strip()))
        if text:
            self._say(text)

    def _emit_response_chunk(self, chunk):
        pass

    def _finish_tts_session(self):
        pass

    def _handle_interruption(self):
        pass


def is_stop(text: str) -> bool:
    """Whether an interruption says stop, and isn't just her name."""

    return bool(InterruptionParser.STOP_WORDS & set(InterruptionParser.normalize(text).split()))


def transcribe(assistant, speech) -> str:
    """The words in 16 kHz sound, or "" when there are none or they aren't English."""

    # Checked here first, so other languages never leave this PC.
    english = assistant._is_english(speech)
    if english is False:
        return ""
    options = {"check_language": True} if english is None else {}
    return str(assistant.command_stt.transcribe(speech, **options) or "").strip()


# ------------------------------------------------------------
# One call
# ------------------------------------------------------------

class Call:
    """Finds sentences in the caller's sound and answers them.

    send(message) gets a dict, or bytes for sound: four bytes with the number
    of the turn, then a WAV file. It may be called from any thread.
    """

    answerer = CallAssistant

    def __init__(self, assistant, send, vad, conversation=None):
        self._assistant = assistant
        self._send = send
        self._vad = vad
        self._conversation = conversation or ConversationMemory(max_messages=12)
        self._lock = threading.Lock()
        self._turn = 0
        self._busy = False
        self._answering = None
        self._ended = False
        self._rest = np.empty(0, dtype=np.float32)
        self._before = deque(maxlen=BEFORE_SPEECH)
        self._speech = None
        self._loud = 0

    def start(self):
        calendar_commands.forget_question()
        self._begin(lambda turn: self._say(turn, "Hello. I'm listening."))

    def end(self):
        self._ended = True
        self._interrupt()

    def played(self, turn):
        """The phone has played everything of this turn."""

        with self._lock:
            if turn == self._turn:
                self._busy = False

    # Listening

    def hear(self, data: bytes) -> None:
        sound = np.frombuffer(data[: len(data) // 2 * 2], dtype="<i2").astype(np.float32) / 32768
        sound = np.concatenate((self._rest, sound))
        whole = len(sound) // CHUNK * CHUNK
        self._rest = sound[whole:]
        for start in range(0, whole, CHUNK):
            self._hear_chunk(sound[start:start + CHUNK])

    def _hear_chunk(self, chunk):
        heard = self._vad.process(chunk)
        if self._speech is None:
            self._before.append(chunk)
            if heard["speech_started"]:
                self._speech, self._loud = list(self._before), 2
                self._before.clear()
            return

        self._speech.append(chunk)
        if heard["probability"] >= 0.5:
            self._loud += 1
        if self._busy and self._loud >= INTERRUPTS_AFTER:
            self._interrupt()
        if heard["speech_ended"] or len(self._speech) >= LONGEST_SPEECH:
            speech, self._speech = np.concatenate(self._speech), None
            if not heard["speech_ended"]:
                self._vad.reset()
            if not self._busy and self._loud >= SHORTEST_SPEECH:
                self._begin(lambda turn: self._answer(turn, speech))

    def _interrupt(self):
        with self._lock:
            self._turn += 1
            self._busy = False
            if self._answering is not None:
                self._answering.cancel()
                self._answering = None
        self._send({"type": "stop", "turn": self._turn})

    # Answering

    def _begin(self, work):
        with self._lock:
            if self._ended:
                return
            self._turn += 1
            self._busy = True
            turn = self._turn
        threading.Thread(target=self._run, args=(turn, work), name="JARVIS-Call", daemon=True).start()

    def _run(self, turn, work):
        self._send({"type": "thinking", "turn": turn})
        try:
            work(turn)
        except Exception as error:
            print(f"[CALL] {type(error).__name__}: {error}")
            try:
                self._say(turn, FAILED)
            except Exception as problem:
                print(f"[CALL] Could not speak: {type(problem).__name__}")
        # The phone answers with "played", and only then is the turn over.
        self._send({"type": "done", "turn": turn})

    def _say(self, turn, text):
        if turn != self._turn:
            return
        file = self._assistant.tts.synthesize(text)
        if not file:
            return
        try:
            sound = Path(file).read_bytes()
        finally:
            self._assistant.tts.cleanup(file)
        if turn == self._turn:
            self._send({"type": "reply", "turn": turn, "text": text})
            self._send(turn.to_bytes(4, "big") + sound)

    def _answer(self, turn, speech):
        text = transcribe(self._assistant, speech)
        if not text or turn != self._turn:
            return
        self._send({"type": "heard", "turn": turn, "text": text})

        plain = text.strip(" .!?,")
        if _GOODBYE.fullmatch(plain):
            self._say(turn, "Goodbye.")
            self._send({"type": "hangup", "turn": turn})
            return
        if InterruptionParser.is_interruption(text) and not IntentParser.is_memory_setting(text):
            # "Stop" already stopped her. Only her name is a call for her.
            if is_stop(text):
                self.stopped()
            else:
                self._say(turn, "I'm listening.")
            return

        answering = self.answerer(self._assistant, lambda words: self._say(turn, words), self._conversation)
        with self._lock:
            if turn != self._turn:
                return
            self._answering = answering
        answering.answer(text)

    def stopped(self):
        """The caller said "stop" while April was quiet."""


# ------------------------------------------------------------
# Web
# ------------------------------------------------------------

router = APIRouter(prefix="/call")
pins = PinCheck()
_find_assistant = lambda: None  # noqa: E731
_current: WebSocket | None = None


def connect(find_assistant) -> None:
    """Say where the assistant is. It returns None while there is no voice."""

    global _find_assistant
    _find_assistant = find_assistant


def _new_vad():
    from voice.vad import VoiceActivityDetector

    return VoiceActivityDetector()


def _known_host(address: str) -> str | None:
    """The host, if it is this PC or a name only the user's own devices can reach."""

    try:
        host = (urlsplit(address).hostname or "").lower()
    except ValueError:
        return None
    return host if host in ("127.0.0.1", "localhost") or host.endswith(".ts.net") else None


@router.get("")
@router.get("/")
def page(request: Request):
    if _known_host("//" + request.headers.get("host", "")) is None:
        raise HTTPException(status_code=403, detail="Open this page through Tailscale.")
    return HTMLResponse(PAGE.read_text(encoding="utf-8"), headers={
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": (
            "default-src 'none'; script-src 'unsafe-inline' blob:; worker-src blob:; "
            "style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'"
        ),
    })


@router.websocket("/ws")
async def talk(socket: WebSocket):
    global _current

    host = _known_host("//" + socket.headers.get("host", ""))
    if host is None or _known_host(socket.headers.get("origin", "")) != host:
        await socket.close(1008)
        return
    await socket.accept()

    async def refuse(problem):
        await socket.send_json({"type": "refused", "message": problem})
        await socket.close()

    try:
        first = json.loads(await asyncio.wait_for(socket.receive_text(), PIN_SECONDS))
        problem = await run_in_threadpool(pins.problem, first["pin"])
    except (WebSocketDisconnect, RuntimeError):
        return
    except (asyncio.TimeoutError, ValueError, KeyError, TypeError):
        await socket.close(1008)
        return
    if problem:
        await refuse(problem)
        return
    assistant = _find_assistant()
    if assistant is None:
        await refuse("The voice system isn't running on your PC.")
        return

    # A call that lost its connection must not block the next one.
    previous, _current = _current, socket
    if previous is not None:
        try:
            await previous.close()
        except RuntimeError:
            pass

    loop = asyncio.get_running_loop()
    waiting: asyncio.Queue = asyncio.Queue()

    def send(message):
        try:
            loop.call_soon_threadsafe(waiting.put_nowait, message)
        except RuntimeError:
            pass  # JARVIS is closing.

    async def deliver():
        while True:
            message = await waiting.get()
            if isinstance(message, bytes):
                await socket.send_bytes(message)
            else:
                await socket.send_json(message)

    call = None
    sender = asyncio.create_task(deliver())
    print("[CALL] Started.")
    try:
        call = Call(assistant, send, await run_in_threadpool(_new_vad))
        send({"type": "connected"})
        call.start()
        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data is not None:
                if len(data) > LONGEST_MESSAGE:
                    break
                await run_in_threadpool(call.hear, data)
                continue
            try:
                report = json.loads(message.get("text") or "")
                if report["type"] == "played":
                    call.played(report["turn"])
            except (ValueError, KeyError, TypeError):
                break
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if call is not None:
            call.end()
        sender.cancel()
        await asyncio.gather(sender, return_exceptions=True)
        if _current is socket:
            _current = None
        try:
            await socket.close()
        except RuntimeError:
            pass
        print("[CALL] Ended.")
