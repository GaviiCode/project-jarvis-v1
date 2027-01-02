import os
import queue
import tempfile
import threading
import time
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from providers.provider_manager import ProviderManager
from brain.intent_parser import IntentParser

from voice.voice_assistant import VoiceAssistant
from attachments import library as attachments
from attachments.reader import FileProblem
from commands.groq_key_commands import (
    handle_groq_key_action,
    is_groq_key_action,
)
from config.groq_keys import hide_groq_keys
from voice.attention import Attention
from voice.clap_detector import ClapWatcher
from voice.wake_word import WakeWordDetector
from automation.web_commands import (
    handle_web_action,
    is_web_action,
    open_app_or_site,
    shows_page_text,
)
from automation.web_commands import shutdown as shutdown_browser
from automation import calendar_alerts, page_reader, updates, weather
from automation.calendar_commands import (
    account_changed as calendar_account_changed,
    handle_calendar_action,
    is_calendar_action,
)
from automation.updates import handle_updates_action, is_updates_action
from automation.weather_commands import handle_weather_action, is_weather_action
from automation.weather_commands import prepare as prepare_weather
from api import phone_call, telegram
from api.security_routes import router as security_router
from control.commands import handle_pc_action, is_pc_action
from creation.phrases import parse_command as parse_creation_command
from creation.studio import handle_creation_action, is_creation_action, starting_words
from security.commands import (
    handle_security_action,
    is_private_command,
    is_security_action,
)
from config.gmail_accounts import account_names, active_account, switch_account
from memory import checkins, learner, personal
from memory.conversation import ConversationMemory

from config.settings import (
    get_humor_level,
    get_wake_phrase,
    set_humor_level,
    set_wake_phrase,
)
from config.server_mode import SERVER_MODE

if not SERVER_MODE:
    from voice import devices
    from voice.audio import AudioNormalizer


# ============================================================
# JARVIS API
# ============================================================

app = FastAPI(
    title="JARVIS API",
    version="1.0.0",
)


# ============================================================
# CORS
# ============================================================

GUI_ORIGINS = [
    "http://localhost:8080",
    "http://localhost:8081",
    "http://127.0.0.1:8080",
    "http://127.0.0.1:8081",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=GUI_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(security_router)
app.include_router(phone_call.router)


# ============================================================
# PROVIDER MANAGER
# ============================================================

provider_manager = ProviderManager()
text_conversation = ConversationMemory(max_messages=12)


# ============================================================
# WAKE WORD
# ============================================================

try:
    configured_wake_phrase = get_wake_phrase()

    wake_detector = WakeWordDetector(
        configured_wake_phrase
    )

except Exception as error:
    print()
    print("=" * 60)
    print("[WAKE ERROR] Could not load wake configuration")
    print(error)
    print("=" * 60)

    raise


# ============================================================
# VOICE STATE
#
# sleeping:
#     True  -> normal command processing disabled
#     False -> normal command processing enabled
#
# awake:
#     True  -> JARVIS is actively available
#     False -> JARVIS is asleep
#
# wake_listening:
#     True -> microphone worker remains alive and listens
#             only for wake intent
#     False -> normal voice interaction is active
# ============================================================

voice_state = {
    "state": "sleeping",

    "message": None,

    "response": None,

    "response_stream": "",

    "error": None,

    "sleeping": True,

    "awake": False,

    "wake_listening": True,

    "wake_phrase": configured_wake_phrase,

    "sequence": 0,
}


voice_lock = threading.Lock()

voice_thread = None

voice_stop_event = threading.Event()

# ============================================================
# PENDING WAKE
#
# FIX: /voice/wake previously called wake_jarvis() directly on
# the FastAPI request-handling thread, while ALSO (when no
# worker was running yet) starting a brand-new voice_worker
# background thread. That worker thread immediately resets
# voice_state and starts calling voice_assistant.listen() on
# its own - completely independently of, and concurrently
# with, wake_jarvis()'s greeting/state changes happening on
# the request thread. Two threads racing to use the same
# microphone and mutate the same voice_state is what was
# actually eating the first real command after an automated
# "wake on startup" call - not a TTS-timing issue.
#
# The fix: /voice/wake never touches voice_assistant or
# voice_state directly for the "wake" action itself. It only
# sets this flag. The ONLY thread that ever calls
# wake_jarvis()/voice_assistant.listen() is voice_worker()
# itself, which checks this flag and wakes itself when set.
# ============================================================

pending_wake_event = threading.Event()

# Set by the API when the GUI or chat asks for sleep. As with waking, only
# voice_worker() acts on it, so two threads never share the microphone.
pending_sleep_event = threading.Event()


# Set together with pending_wake_event when a clap asked for the wake.
clap_wake_event = threading.Event()


def wake_by_clap(kind):
    clap_wake_event.set()
    pending_wake_event.set()

    # A clap over the goodbye also ends the goodbye.
    if voice_assistant.speaking.is_set():
        voice_assistant.interrupt_event.set()


# Runs for as long as April is asleep, including while she says goodbye.
clap_watcher = ClapWatcher(
    lambda: AudioNormalizer(voice_assistant.microphone),
    wake_by_clap,
)


def voice_request_pending():
    return (
        voice_stop_event.is_set()
        or pending_wake_event.is_set()
        or pending_sleep_event.is_set()
        or not announcements.empty()
        or checkin_event.is_set()
    )


# Tells speech meant for April from the user talking to someone else.
attention = Attention()


# Things to say that nobody asked for, such as calendar alerts. Only the voice
# worker says them, so April never listens to her own voice.
announcements = queue.Queue()
ANNOUNCEMENT_SECONDS = 300


# Set when April may ask about something the user told her. As with waking, only
# the voice worker acts on it.
checkin_event = threading.Event()
CHECKIN_SECONDS = 30


def watch_for_checkins():
    while True:
        time.sleep(CHECKIN_SECONDS)
        try:
            with voice_lock:
                free = voice_state["awake"] and voice_state["state"] == "listening"
            if free and checkins.may_speak_up() and checkins.has_question():
                checkin_event.set()
        except Exception as error:
            print(f"[MEMORY] Could not look for a question: {type(error).__name__}")


def speak_checkin():
    """Ask about something the user told April, if she is still awake and it is still quiet."""

    if not checkin_event.is_set():
        return
    checkin_event.clear()
    with voice_lock:
        if not voice_state["awake"] or voice_state["sleeping"]:
            return
    try:
        question = checkins.speak_up()
        if not question:
            return
        with voice_lock:
            voice_state["state"] = "speaking"
            voice_state["message"] = None
            voice_state["response"] = question
            voice_state["response_stream"] = question
            voice_state["sequence"] += 1
        voice_assistant.speak_and_wait(question)
        attention.spoke(question)
    except Exception as error:
        print(f"[MEMORY] Could not ask a question: {error}")
    finally:
        checkins.touch()
        with voice_lock:
            if voice_state["state"] == "speaking":
                voice_state["state"] = "listening"


def announce(text):
    if voice_thread is not None and voice_thread.is_alive():
        announcements.put((time.monotonic(), text))


def speak_announcements():
    """Say what is waiting. April stays asleep if she was."""

    while not voice_stop_event.is_set():
        try:
            queued, text = announcements.get_nowait()
        except queue.Empty:
            return
        if time.monotonic() - queued > ANNOUNCEMENT_SECONDS:
            continue
        with voice_lock:
            before = voice_state["state"]
            voice_state["state"] = "speaking"
        try:
            voice_assistant.speak_and_wait(text)
            attention.spoke(text)
        except Exception as error:
            print(f"[CALENDAR] Could not say an alert: {error}")
        finally:
            with voice_lock:
                voice_state["state"] = before


# ============================================================
# VOICE RESPONSE CALLBACK
# ============================================================

def handle_voice_response_chunk(chunk):
    """
    Receives streamed response chunks from VoiceAssistant
    and makes them immediately available to the GUI.
    """

    if chunk is None:
        return

    text = str(chunk)

    if not text:
        return

    with voice_lock:

        voice_state["response_stream"] += text

        voice_state["response"] = (
            voice_state["response_stream"]
        )

        voice_state["state"] = "speaking"

        voice_state["error"] = None


# ============================================================
# VOICE ASSISTANT
# ============================================================

print()
print("=" * 60)
print("[VOICE] Initializing JARVIS voice system...")
print("=" * 60)

try:

    voice_assistant = VoiceAssistant(
        provider_manager=provider_manager,
        response_callback=handle_voice_response_chunk,
    )

    voice_available = voice_assistant.has_audio

    if voice_available:
        print("[VOICE] Voice system ready.")
    else:
        print("[VOICE] Server mode: chat works, without microphone or speakers.")

except Exception as error:

    voice_assistant = None

    voice_available = False

    print("[VOICE] Voice system unavailable.")
    print(error)


phone_call.connect(lambda: voice_assistant if voice_available else None)


@app.on_event("startup")
def _start_telegram():

    telegram.start(lambda: voice_assistant)


if SERVER_MODE:
    # Nobody can call her by voice, so April is always awake for chat.
    voice_state.update(state="idle", sleeping=False, awake=True, wake_listening=False)


# ============================================================
# AUTO-START VOICE WORKER
#
# FIX (new): JARVIS should already be listening and should have
# already spoken its opening greeting the moment the backend
# finishes starting - it should not depend on an external
# POST /voice/wake call (like the one start_jarvis.bat sends)
# to become active. Setting pending_wake_event before the worker
# thread starts means voice_worker() wakes itself and speaks the
# greeting immediately as its very first action, with zero
# manual/API/curl trigger required.
#
# This is registered as a FastAPI startup event (rather than run
# directly here) because voice_worker() itself isn't defined
# until later in this file - a startup event only fires after
# the ENTIRE module, including voice_worker(), has finished
# loading, so the function is guaranteed to exist by the time
# this runs. Calling it directly at this point in the file would
# fail with a NameError.
#
# This makes start_jarvis.bat's POST /voice/wake step redundant,
# though harmless to leave in place - by the time it fires,
# JARVIS will already be awake, and the endpoint already handles
# that case cleanly (it just reports the current state).
# ============================================================

@app.on_event("shutdown")
def _close_browser():

    shutdown_browser()


@app.on_event("startup")
def _start_calendar_alerts():

    calendar_alerts.start(announce)


@app.on_event("startup")
def _keep_backup_ai_loaded():

    # On a PC the model only takes memory while it is used.
    if SERVER_MODE:
        threading.Thread(
            target=provider_manager.providers["ollama"].keep_loaded,
            name="ollama-keeper",
            daemon=True,
        ).start()


@app.on_event("startup")
def _start_memory():

    learner.start(provider_manager.ask_quietly)
    weather.use_ai(provider_manager.ask_quietly)
    page_reader.use_ai(provider_manager.ask_quietly)
    if voice_available:
        threading.Thread(target=watch_for_checkins, name="memory-checkins", daemon=True).start()


@app.on_event("startup")
def _auto_start_voice_worker():

    global voice_thread

    if not voice_available:

        print(
            "[VOICE] Skipping auto-start - "
            "voice system is unavailable."
        )

        return

    with voice_lock:

        already_running = (
            voice_thread is not None
            and voice_thread.is_alive()
        )

    if already_running:

        return

    # Set by scripts/keep_running.py after a crash while April was asleep.
    if not os.environ.get("JARVIS_START_ASLEEP"):
        pending_wake_event.set()

    voice_thread = threading.Thread(
        target=run_voice,
        daemon=True,
        name="JARVIS-Voice-Worker",
    )

    voice_thread.start()

    print()
    print("=" * 60)
    print(
        "[VOICE] Voice worker auto-started - "
        "JARVIS will wake and greet immediately."
    )
    print("=" * 60)


# ============================================================
# MEMORY CONTEXT HELPER
#
# The /chat endpoint below is a completely separate code path
# from the voice pipeline - it talks to provider_manager
# directly rather than going through VoiceAssistant.process().
#
# It was calling provider_manager.stream(message) with NO
# memory context at all, so text chat never saw stored
# memories even though the voice path (once fixed) does.
#
# VoiceAssistant already owns a CommandRouter with a working
# get_memory_context() method, so this reuses that instead of
# building a second, separate memory pipeline just for text
# chat. If voice is unavailable, memory_context degrades to
# None rather than failing the request.
# ============================================================

def get_text_chat_memory_context(message: str, local: bool = False):

    # What April knows about the user is only for the app on this PC.
    if not local:
        return text_conversation.get_context()

    if voice_assistant is None:
        return "\n\n".join(
            part
            for part in (
                personal.context(message),
                text_conversation.get_context(),
            )
            if part
        )

    try:

        long_term = (
            voice_assistant.command_router
            .get_memory_context(
                message
            )
        )
        recent = text_conversation.get_context()
        return "\n\n".join(part for part in (long_term, personal.context(message), recent) if part)

    except Exception as error:

        print(
            f"[MEMORY] Context lookup failed: {error}"
        )

        return None


MEMORY_INTENTS = ("remember", "forget", "recall")


def handle_text_memory_command(message: str, local: bool = False) -> str | None:
    """"Remember that ...", "forget ..." and the memory settings, typed in the app."""

    if not local or voice_assistant is None:
        return None
    try:
        intent = voice_assistant.intent_parser.parse(message)
        if intent.intent not in MEMORY_INTENTS and not intent.intent.startswith("memory_"):
            return None
        result = voice_assistant.command_router.process_memory(intent)
        return result[1] if result else None
    except Exception as error:
        print(f"[MEMORY] Command failed: {error}")
        return "I couldn't do that with my memory just now."


class PageReply(str):
    """A reply that quotes a page or the screen, or is about keys, and must stay out of the AI's history."""


class Creation(str):
    """A file to be made, which takes a while. Made while the reply is being sent."""

    def __new__(cls, action, arguments):
        made = super().__new__(cls, action)
        made.action, made.arguments = action, arguments or {}
        return made


NAME_A_PLACE = "Please name a place, like 'weather in Paris'. Only the JARVIS app on this PC can use a home place."


def handle_text_web_command(message: str, local: bool = False) -> str | None:
    """Execute web intents from GUI text chat before invoking the LLM."""

    try:
        parser = (
            voice_assistant.intent_parser
            if voice_assistant is not None
            else IntentParser()
        )
        intent = parser.parse(message)
        entities = getattr(intent, "entities", {})

        if (
            intent.intent != "mcp_tool"
            or not isinstance(entities, dict)
            or str(entities.get("server", "")).lower() != "web"
        ):
            return None

        tool = str(entities.get("tool", "")).strip().lower()
        arguments = entities.get("arguments", {})
        if not isinstance(arguments, dict):
            arguments = {}

        # The home place is only for the app on this PC, and not for the AI.
        arguments = dict(arguments)
        at_home = arguments.pop("_jarvis_home", False)
        if at_home and not local:
            return PageReply(NAME_A_PLACE)

        if is_web_action("web", tool):
            reply = handle_web_action(tool, arguments)
            return PageReply(reply) if shows_page_text(tool, arguments) else reply

        if voice_assistant is None:
            return None

        if voice_assistant.mcp_registry is None:
            return "Web access is not ready yet. Please try again in a moment."

        if tool == "get_weather":
            # Only the app on this PC may open a window here.
            arguments = prepare_weather(arguments, show=local)
            if isinstance(arguments, str):
                return arguments

        registered = voice_assistant.mcp_registry.get_tool(
            "web",
            entities.get("tool", ""),
        )
        result = voice_assistant.execute_mcp_tool(
            "web",
            registered.name,
            arguments,
        )
        reply = VoiceAssistant.format_mcp_result(result)
        return PageReply(reply) if at_home else reply

    except Exception as error:
        print(f"[WEB CHAT ERROR] {error}")
        return f"I could not complete that web request: {error}"


def is_local_gui(request: Request) -> bool:
    """False for other websites and other computers, which must not control the PC."""

    host = request.headers.get("host", "").rsplit(":", 1)[0].lower()
    origin = request.headers.get("origin")
    return host in ("127.0.0.1", "localhost") and (origin is None or origin in GUI_ORIGINS)


def handle_text_local_command(message: str, local: bool = False) -> str | None:
    """Execute explicit local application intents from GUI text chat."""

    try:
        parser = (
            voice_assistant.intent_parser
            if voice_assistant is not None
            else IntentParser()
        )
        intent = parser.parse(message)
        entities = getattr(intent, "entities", {})
        if intent.intent != "local_action" or not isinstance(entities, dict):
            return None

        if is_groq_key_action(entities.get("action")):
            # Kept out of the AI's history: the message may contain a key.
            return PageReply(
                handle_groq_key_action(
                    entities["action"],
                    entities.get("arguments"),
                    provider_manager,
                )
            )

        if is_security_action(entities.get("action")):
            return handle_security_action(
                entities["action"], entities.get("arguments")
            )

        if is_calendar_action(entities.get("action")):
            if not local:
                return PageReply("Only the JARVIS app on this PC can use your calendar.")
            # Kept out of the AI's history: it is private, and invitations
            # hold text other people wrote.
            return PageReply(
                handle_calendar_action(
                    entities["action"], entities.get("arguments")
                )
            )

        if is_weather_action(entities.get("action")):
            if not local and entities["action"] == "weather_close_window":
                return PageReply("Only the JARVIS app on this PC can do that.")
            if not local:
                return PageReply(NAME_A_PLACE)
            # Where the user lives stays out of the AI's history.
            return PageReply(
                handle_weather_action(
                    entities["action"], entities.get("arguments")
                )
            )

        if is_updates_action(entities.get("action")):
            if not local:
                return PageReply("Only the JARVIS app on this PC can give you your updates.")
            # Private too, and senders choose their own names.
            return PageReply(handle_updates_action(entities["action"]))

        if is_creation_action(entities.get("action")):
            if not local:
                return PageReply("Only the JARVIS app on this PC can make files.")
            return Creation(entities["action"], entities.get("arguments"))

        if SERVER_MODE and is_pc_action(entities.get("action")):
            if entities.get("fallback"):
                return None
            return PageReply("I'm running on a server, so I can't control a PC from here.")

        if is_pc_action(entities.get("action")):
            if not local and entities.get("fallback"):
                return None  # Control mode is only for the local app; elsewhere this is chat.
            if not local:
                return PageReply("Only the JARVIS app on this PC can do that.")
            return PageReply(
                handle_pc_action(entities["action"], entities.get("arguments"))
            )

        if entities.get("action") != "launch_application":
            if entities.get("action") == "get_humor":
                return f"April's humor level is {get_humor_level()}%."

            if entities.get("action") == "set_humor":
                arguments = entities.get("arguments", {})
                if not isinstance(arguments, dict):
                    arguments = {}
                level = arguments.get("level")
                if level is None:
                    current = get_humor_level()
                    level = max(0, min(100, current + (10 if arguments.get("direction") == "increase" else -10)))
                level = set_humor_level(level)
                return f"April's humor level is now {level}%."

            if entities.get("action") == "list_gmail_accounts":
                names = account_names()
                return (
                    f"Gmail accounts: {', '.join(names)}. "
                    f"Active account: {active_account()}."
                )

            if entities.get("action") == "switch_gmail_account":
                arguments = entities.get("arguments", {})
                if not isinstance(arguments, dict):
                    arguments = {}
                requested = str(arguments.get("account", ""))
                selected = switch_account(requested)
                if voice_assistant is not None:
                    return voice_assistant.switch_gmail_account(selected)
                return f"Gmail account switched to {selected}. Restart JARVIS to connect it.{calendar_account_changed()}"

            if entities.get("action") == "reauthenticate_gmail":
                if voice_assistant is not None:
                    return voice_assistant.reauthenticate_gmail()
                return "The Gmail token was cleared. Restart JARVIS to sign in again."

            if entities.get("action") == "create_reminder":
                if voice_assistant is not None:
                    arguments = entities.get("arguments", {})
                    return voice_assistant.create_reminder(
                        str(arguments.get("due_at", "")),
                        str(arguments.get("message", "Your reminder")),
                        bool(arguments.get("email", False)),
                    )
                return "Reminder service is not ready yet."

            if entities.get("action") == "list_reminders":
                if voice_assistant is not None:
                    pending = voice_assistant.reminder_scheduler.list_pending()
                    if not pending:
                        return "You have no pending reminders."
                    return "Pending reminders: " + "; ".join(
                        f"{item['id']} at {item['due_at']}: {item['message']}"
                        for item in pending
                    )
                return "Reminder service is not ready yet."

            return None

        arguments = entities.get("arguments", {})
        if not isinstance(arguments, dict):
            arguments = {}
        return open_app_or_site(
            str(arguments.get("name", "")),
            str(arguments.get("kind", "any")),
        )
    except Exception as error:
        print(f"[LOCAL APP ERROR] {error}")
        return f"I could not open that application: {error}"


# ============================================================
# REQUEST MODELS
# ============================================================

class ChatRequest(BaseModel):
    message: str
    # Ids of attached files the question may be about.
    files: list[str] = []


class VoiceProcessRequest(BaseModel):
    message: str


class ProviderRequest(BaseModel):
    provider: str


class GroqKeyRequest(BaseModel):
    key: str
    group: Literal["normal", "special"] = "normal"


class GroqKeyIndexRequest(BaseModel):
    index: int


class WakePhraseRequest(BaseModel):
    wake_phrase: str


class HumorRequest(BaseModel):
    humor: int


# ============================================================
# HEALTH
# ============================================================

DRIVER_STUCK_SECONDS = 60


@app.get("/health")
def health():

    # The sound driver can hang for good. scripts/keep_running.py then starts
    # the backend again.
    if not SERVER_MODE and devices.busy_seconds() > DRIVER_STUCK_SECONDS:

        raise HTTPException(
            status_code=503,
            detail="The sound driver is not responding.",
        )

    status = provider_manager.get_status()

    with voice_lock:

        return {
            "status": "online",

            "provider": status["provider"],

            "model": status["model"],

            "mode": status["mode"],

            "primary": status["primary"],

            "fallback": status["fallback"],

            "providers": status["available_providers"],

            "voice": voice_available,

            "wake_phrase":
                voice_state["wake_phrase"],

            "humor": get_humor_level(),

            "sleeping":
                voice_state["sleeping"],

            "awake":
                voice_state["awake"],

            "wake_listening":
                voice_state["wake_listening"],
        }


# ============================================================
# PROVIDER STATUS
# ============================================================

@app.get("/provider")
def get_provider():

    status = provider_manager.get_status()

    return {
        "provider": status["provider"],

        "model": status["model"],

        "mode": status["mode"],

        "primary": status["primary"],

        "fallback": status["fallback"],

        "providers":
            status["available_providers"],
    }


# ============================================================
# MANUAL PROVIDER SWITCH
# ============================================================

@app.post("/provider")
def set_provider(request: ProviderRequest):

    try:

        provider = provider_manager.set_provider(
            request.provider
        )

        return {
            "success": True,

            "provider":
                provider.get_name(),

            "model":
                provider.get_model(),

            "mode": "manual",
        }

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    except Exception as error:

        print(
            f"[API] Provider switch error: {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# GROQ API KEY POOL
# ============================================================

@app.get("/groq/keys")
def get_groq_keys():
    try:
        return {
            "success": True,
            "keys": provider_manager.get_groq_keys(),
        }
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@app.post("/groq/keys")
def add_groq_key(request: GroqKeyRequest):
    try:
        index = provider_manager.add_groq_key(request.key, request.group)
        return {
            "success": True,
            "index": index,
            "keys": provider_manager.get_groq_keys(),
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@app.post("/groq/keys/active")
def select_groq_key(request: GroqKeyIndexRequest):
    try:
        index = provider_manager.select_groq_key(request.index)
        return {
            "success": True,
            "active_index": index,
            "model": provider_manager.get_model(),
            "keys": provider_manager.get_groq_keys(),
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


@app.delete("/groq/keys/{index}")
def remove_groq_key(index: int):
    try:
        provider_manager.remove_groq_key(index)
        return {
            "success": True,
            "keys": provider_manager.get_groq_keys(),
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error))


# ============================================================
# AUTO MODE
# ============================================================

@app.post("/provider/auto")
def enable_auto_mode():

    try:

        provider = (
            provider_manager.enable_auto_mode()
        )

        return {
            "success": True,

            "provider":
                provider.get_name(),

            "model":
                provider.get_model(),

            "mode": "auto",

            "primary":
                provider_manager.primary_name,

            "fallback":
                provider_manager.fallback_name,
        }

    except Exception as error:

        print(
            f"[API] Auto mode error: {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# TEXT CHAT
# ============================================================

# ============================================================
# ATTACHED FILES
# ============================================================

# Shrinking several videos at once would slow the whole PC down.
_reading_files = threading.Semaphore(2)


def only_local_gui(request: Request) -> None:

    if not is_local_gui(request):
        raise HTTPException(
            status_code=403,
            detail="Only the local JARVIS app can do this.",
        )


def _read_attachment(path, name):

    with _reading_files:
        return attachments.add(path, name)


@app.post("/files")
async def attach_file(request: Request):
    """Keep one file. The body is the file, and X-File-Name its encoded name."""

    only_local_gui(request)
    name = unquote(request.headers.get("x-file-name", "")) or "file"
    handle, temporary = tempfile.mkstemp(prefix="jarvis-file-")
    path = Path(temporary)
    try:
        size = 0
        with os.fdopen(handle, "wb") as file:
            async for part in request.stream():
                size += len(part)
                if size > attachments.MAX_FILE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="That file is larger than 1 GB.",
                    )
                await run_in_threadpool(file.write, part)
        attached = await run_in_threadpool(_read_attachment, path, name)
        return attached.describe()
    except FileProblem as problem:
        raise HTTPException(status_code=422, detail=str(problem)) from None
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            print(f"[FILES] Could not delete a temporary copy: {error}")


@app.get("/files")
def list_files(http_request: Request):

    only_local_gui(http_request)
    return {"files": [item.describe() for item in attachments.attached()]}


@app.delete("/files/{file_id}")
def remove_file(file_id: str, http_request: Request):

    only_local_gui(http_request)
    return {"removed": attachments.remove(file_id)}


def create_file(message, creation):
    """A reply that says it has started, and ends once the file is made."""

    def generate():
        waiting = starting_words(creation.arguments) if creation.action == "create_media" else ""
        if waiting:
            yield waiting + "\n\n"
        reply = handle_creation_action(
            creation.action, creation.arguments, provider_manager, text_conversation.get_messages()
        )
        # What was made from an attached file stays out of the AI's history.
        if not creation.arguments.get("source"):
            text_conversation.add_user_message(message)
            text_conversation.add_assistant_message(reply)
        yield reply

    return StreamingResponse(
        generate(),
        media_type="text/plain; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


def answer_about_files(message, files):
    """A reply that arrives once the files have been looked at."""

    def generate():
        yield attachments.ask(message, provider_manager, files)

    return StreamingResponse(
        generate(),
        media_type="text/plain; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/chat")
def chat(request: ChatRequest, http_request: Request):

    message = request.message.strip()

    files = []
    if request.files and is_local_gui(http_request):
        files = attachments.chosen(request.files)
        if not files:
            return answer_about_files(message, files)
        if not message:
            message = attachments.NO_QUESTION

    if not message:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    # Checked first: a "yes" is only recognized while a question is waiting.
    private = is_private_command(message)
    local = is_local_gui(http_request)
    if local:
        checkins.touch()

    # A question sent with new files is about them, whatever its words. Later
    # ones may also be ordinary commands, unless they clearly mean the files.
    if local and not private and hide_groq_keys(message) == message and (
        any(not item.asked for item in files) and not parse_creation_command(message)
        or attachments.is_about_files(message)
    ):
        return answer_about_files(message, files or None)

    local_response = handle_text_local_command(
        message, local=local
    )
    if isinstance(local_response, Creation):
        return create_file(message, local_response)
    if local_response is not None:
        # Security targets and results stay out of the history, because the
        # history is sent to the AI provider.
        if not private and not isinstance(local_response, PageReply):
            text_conversation.add_user_message(message)
            text_conversation.add_assistant_message(local_response)
        return StreamingResponse(
            iter([local_response]),
            media_type="text/plain; charset=utf-8",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    web_response = handle_text_memory_command(
        message, local=local
    ) or handle_text_web_command(message, local=local)
    if web_response is not None:
        if not isinstance(web_response, PageReply):
            text_conversation.add_user_message(message)
            text_conversation.add_assistant_message(web_response)
        return StreamingResponse(
            iter([web_response]),
            media_type="text/plain; charset=utf-8",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            },
        )

    if files:
        return answer_about_files(message, files)

    def generate():

        try:

            print()
            print("=" * 60)
            print("[JARVIS] New text request")
            print(
                f"[JARVIS] Message: {message}"
            )
            print("=" * 60)

            # ----------------------------------------------------
            # MEMORY CONTEXT
            #
            # Previously missing entirely on this endpoint - see
            # get_text_chat_memory_context() above for why.
            # ----------------------------------------------------

            memory_context = (
                get_text_chat_memory_context(
                    message,
                    local=local,
                )
            )

            if memory_context:

                print(
                    "[MEMORY] Memory context attached."
                )

            else:

                print(
                    "[MEMORY] No memory context available."
                )

            response_text = ""
            for chunk in provider_manager.stream(
                message,
                memory_context=memory_context,
            ):

                if chunk is None:
                    continue

                if isinstance(chunk, str):

                    text = chunk

                else:

                    text = getattr(
                        chunk,
                        "text",
                        None,
                    )

                if not text:
                    continue

                print(
                    repr(text),
                    end="",
                    flush=True,
                )

                yield text
                response_text += text

            print()

            text_conversation.add_user_message(message)
            text_conversation.add_assistant_message(response_text)
            if local:
                personal.record(message, response_text)

            print(
                "[JARVIS] Text response completed."
            )

        except Exception as error:

            print(
                f"[API ERROR] {error}"
            )

            yield (
                f"\n[JARVIS ERROR: {error}]"
            )

    return StreamingResponse(
        generate(),

        media_type=(
            "text/plain; charset=utf-8"
        ),

        headers={
            "Cache-Control":
                "no-cache, no-transform",

            "X-Accel-Buffering":
                "no",

            "Connection":
                "keep-alive",
        },
    )


# ============================================================
# VOICE STATUS
# ============================================================

@app.get("/voice/status")
def voice_status():

    with voice_lock:

        return {
            "available":
                voice_available,

            "state":
                voice_state["state"],

            "message":
                voice_state["message"],

            "response":
                voice_state["response"],

            "response_stream":
                voice_state["response_stream"],

            "error":
                voice_state["error"],

            "sleeping":
                voice_state["sleeping"],

            "awake":
                voice_state["awake"],

            "wake_listening":
                voice_state["wake_listening"],

            "wake_phrase":
                voice_state["wake_phrase"],

            "sequence":
                voice_state["sequence"],

            "stt":
                "faster-whisper",

            "tts":
                "piper",

            "provider":
                provider_manager.get_provider_name(),

            "model":
                provider_manager.get_model(),

            "mode":
                provider_manager.get_mode(),
        }


# ============================================================
# GET WAKE PHRASE
# ============================================================

@app.get("/voice/wake-phrase")
def get_current_wake_phrase():

    with voice_lock:

        return {
            "success": True,

            "wake_phrase":
                voice_state["wake_phrase"],
        }


# ============================================================
# UPDATE WAKE PHRASE
# ============================================================

@app.post("/voice/wake-phrase")
def update_wake_phrase(
    request: WakePhraseRequest,
):

    phrase = request.wake_phrase.strip()

    if not phrase:

        raise HTTPException(
            status_code=400,
            detail="Wake phrase cannot be empty.",
        )

    try:

        saved_phrase = set_wake_phrase(
            phrase
        )

        wake_detector.set_wake_phrase(
            saved_phrase
        )

        with voice_lock:

            voice_state[
                "wake_phrase"
            ] = saved_phrase

        print()
        print("=" * 60)
        print("[WAKE] Wake configuration updated")
        print(
            f"[WAKE] New phrase: '{saved_phrase}'"
        )
        print("=" * 60)

        return {
            "success": True,

            "wake_phrase":
                saved_phrase,

            "message":
                "Wake configuration updated successfully.",
        }

    except Exception as error:

        print(
            f"[WAKE ERROR] {error}"
        )

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# HUMOR SETTING
# ============================================================

@app.get("/assistant/humor")
def get_current_humor():
    return {"success": True, "humor": get_humor_level()}


@app.post("/assistant/humor")
def update_humor(request: HumorRequest):
    try:
        level = set_humor_level(request.humor)
        return {
            "success": True,
            "humor": level,
            "message": f"Humor setting updated to {level}%.",
        }
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        print(f"[HUMOR ERROR] {error}")
        raise HTTPException(status_code=500, detail=str(error))


# ============================================================
# SLEEP COMMAND DETECTION
# ============================================================

def is_sleep_command(message):
    """
    Returns True when the user explicitly asks JARVIS
    to enter sleep mode.
    """

    if not message:
        return False

    text = message.lower().strip()

    commands = (
        "jarvis sleep",
        "jarvis, sleep",
        "sleep",
        "Jarvis, sleep",
        "Jarvis, Sleep",
        "hey jarvis sleep",
        "okay jarvis sleep",
        "ok jarvis sleep",
        "go to sleep jarvis",
        "go sleep jarvis",
        "sleep jarvis",
    )

    return any(
        command in text
        for command in commands
    )


# ============================================================
# ENTER SLEEP / WAKE STANDBY MODE
# ============================================================

SLEEP_RESPONSE = "Going to sleep, Sir. Say April whenever you need me."

# Spoken version. It must not contain the wake phrase: April hears her own
# speakers and would wake herself.
SLEEP_SPEECH = "Going to sleep, Sir. Call me whenever you need me."


def put_jarvis_to_sleep():
    """
    Puts JARVIS into sleep/standby.

    IMPORTANT:
    The continuous voice worker is NOT stopped.

    The microphone worker remains alive so it can continue
    listening for the configured wake phrase.
    """

    sleep_response = SLEEP_RESPONSE

    # Requests made before now are out of date.
    pending_sleep_event.clear()
    pending_wake_event.clear()
    clap_wake_event.clear()

    if voice_available and voice_assistant is not None:
        clap_watcher.start()

    def wake_if_called(text):
        """Saying the wake phrase over the goodbye still wakes April."""

        if not wake_detector.detect(text):
            return False

        print(f"[WAKE] Called while going to sleep: {text}")
        pending_wake_event.set()
        return True

    # Speak the confirmation before changing the state to sleeping. The
    # previous implementation only updated voice_state, so the GUI showed a
    # message but April stayed silent.
    if voice_available and voice_assistant is not None:
        try:
            voice_assistant._emit_response_chunk(sleep_response)
            voice_assistant.speak_and_wait(
                SLEEP_SPEECH,
                overheard=wake_if_called,
            )
        except Exception as error:
            print(f"[SLEEP] Could not speak confirmation: {error}")

    with voice_lock:

        voice_state["state"] = "sleeping"

        voice_state["sleeping"] = True

        voice_state["awake"] = False

        voice_state["wake_listening"] = True

        voice_state["response"] = (
            sleep_response
        )

        voice_state["response_stream"] = (
            sleep_response
        )

        voice_state["error"] = None

        voice_state["sequence"] += 1

    print()
    print("=" * 60)
    print("[JARVIS] ENTERED SLEEP / STANDBY MODE")
    print(
        "[WAKE] Wake-word monitoring remains active."
    )
    print("=" * 60)


def request_sleep():
    """Ask the voice worker to sleep, and wait briefly until it has."""

    worker = voice_thread

    if worker is None or not worker.is_alive():

        put_jarvis_to_sleep()

        return

    with voice_lock:

        if voice_state["sleeping"]:

            return

    pending_sleep_event.set()

    for _ in range(100):

        if not pending_sleep_event.is_set() and voice_state["sleeping"]:

            break

        time.sleep(0.1)


# ============================================================
# SPEAK WAKE GREETING
# ============================================================

def speak_wake_greeting(greeting):
    """
    Speak the wake greeting and BLOCK until it finishes.

    FIX: this previously called voice_assistant.speak(), which
    only queues text for synthesis and returns immediately -
    it does not wait for playback to complete. wake_jarvis()
    would then return right away, and the voice worker's main
    loop would immediately start listening for the user's next
    command while the greeting audio was often still playing.
    The microphone would pick up the tail end of JARVIS's own
    greeting instead of (or mixed in with) the user's actual
    command, so the first command after waking was frequently
    missed or garbled and had to be repeated.

    voice_assistant.speak_and_wait() queues the same way but
    blocks until the audio has actually finished playing, so
    by the time this function returns, the microphone is clear
    to pick up the user's command.
    """

    if not greeting:
        return

    if not voice_assistant:
        return

    print()
    print("[WAKE] JARVIS greeting:")
    print(f"[WAKE] {greeting}")

    try:

        # ----------------------------------------------------
        # Preferred interface - blocks until playback finishes.
        # ----------------------------------------------------

        if hasattr(
            voice_assistant,
            "speak_and_wait"
        ):

            voice_assistant.speak_and_wait(
                greeting
            )

            return

        # ----------------------------------------------------
        # Older interface - does not block. Kept only for
        # compatibility with a VoiceAssistant that predates
        # speak_and_wait().
        # ----------------------------------------------------

        if hasattr(
            voice_assistant,
            "speak"
        ):

            voice_assistant.speak(
                greeting
            )

            return

        # ----------------------------------------------------
        # Compatibility fallback.
        # ----------------------------------------------------

        if hasattr(
            voice_assistant,
            "tts"
        ):

            tts = voice_assistant.tts

            if hasattr(
                tts,
                "speak"
            ):

                tts.speak(
                    greeting
                )

                return

        raise AttributeError(
            "VoiceAssistant does not expose "
            "a compatible TTS speak() method."
        )

    except Exception as error:

        print()
        print("[WAKE TTS ERROR]")
        print(error)

        with voice_lock:

            voice_state["error"] = str(error)


# ============================================================
# WAKE JARVIS
# ============================================================

def wake_jarvis(message):

    clap_watcher.stop()
    clap_wake_event.clear()

    # --------------------------------------------------------
    # Immediately mark JARVIS as awake.
    # --------------------------------------------------------

    with voice_lock:

        voice_state["sleeping"] = False

        voice_state["awake"] = True

        voice_state["wake_listening"] = False

        voice_state["state"] = "speaking"

        voice_state["message"] = message

        voice_state["response"] = None

        voice_state["response_stream"] = ""

        voice_state["error"] = None

        voice_state["sequence"] += 1

    print()
    print("=" * 60)
    print("[WAKE] JARVIS IS NOW AWAKE")
    print("=" * 60)

    # --------------------------------------------------------
    # Generate greeting.
    # --------------------------------------------------------

    greeting = updates.ask()

    # --------------------------------------------------------
    # Publish greeting to GUI.
    # --------------------------------------------------------

    with voice_lock:

        voice_state["response"] = greeting

        voice_state["response_stream"] = greeting

        voice_state["state"] = "speaking"

    # --------------------------------------------------------
    # Speak greeting.
    #
    # This now BLOCKS until the greeting audio has fully
    # finished playing - see speak_wake_greeting() above for
    # why that matters.
    # --------------------------------------------------------

    speak_wake_greeting(
        greeting
    )
    attention.spoke(greeting)
    checkins.touch()

    # --------------------------------------------------------
    # Return to active listening.
    # --------------------------------------------------------

    with voice_lock:

        voice_state["state"] = "listening"

        voice_state["sleeping"] = False

        voice_state["awake"] = True

        voice_state["wake_listening"] = False

    print(
        "[WAKE] Greeting completed."
    )

    print(
        "[VOICE] JARVIS is listening for your command."
    )


# ============================================================
# VOICE PROCESS
# ============================================================

@app.post("/voice/process")
def voice_process(
    request: VoiceProcessRequest,
    http_request: Request,
):

    # A spoken-style message can also control the PC.
    if not is_local_gui(http_request):

        raise HTTPException(
            status_code=403,
            detail="Only the local JARVIS app can do this.",
        )

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    message = request.message.strip()

    if not message:

        raise HTTPException(
            status_code=400,
            detail="Message cannot be empty.",
        )

    try:

        # ----------------------------------------------------
        # Sleep command.
        # ----------------------------------------------------

        if is_sleep_command(message):

            request_sleep()

            with voice_lock:

                sequence = (
                    voice_state["sequence"]
                )

            return {
                "success": True,

                "message": message,

                "response":
                    SLEEP_RESPONSE,

                "sleeping": True,

                "awake": False,

                "wake_listening": True,

                "sequence":
                    sequence,
            }

        # ----------------------------------------------------
        # Normal processing.
        #
        # VoiceAssistant.process() already handles memory
        # context and system_prompt internally (see
        # voice_assistant.py / provider_manager.py) - this
        # endpoint just forwards to it, same as before.
        # ----------------------------------------------------

        with voice_lock:

            voice_state["state"] = "thinking"

            voice_state["message"] = message

            voice_state["response"] = ""

            voice_state["response_stream"] = ""

            voice_state["error"] = None

            voice_state["sleeping"] = False

            voice_state["awake"] = True

            voice_state["wake_listening"] = False

        print()
        print("=" * 60)
        print("[VOICE API] Processing")
        print(hide_groq_keys(message))
        print("=" * 60)

        response = voice_assistant.process(
            message
        )

        with voice_lock:

            voice_state["state"] = "listening"

            voice_state["response"] = response

            voice_state["response_stream"] = (
                response or ""
            )

            voice_state["error"] = None

            voice_state["sleeping"] = False

            voice_state["awake"] = True

            voice_state["wake_listening"] = False

            voice_state["sequence"] += 1

        return {

            "success": True,

            "message": message,

            "response": response,

            "provider":
                provider_manager.get_provider_name(),

            "model":
                provider_manager.get_model(),

            "sleeping": False,

            "awake": True,

            "wake_listening": False,

            "sequence":
                voice_state["sequence"],
        }

    except Exception as error:

        print(
            f"[VOICE API ERROR] {error}"
        )

        with voice_lock:

            voice_state["state"] = "error"

            voice_state["error"] = str(error)

            voice_state["sleeping"] = False

            voice_state["awake"] = True

            voice_state["wake_listening"] = False

        raise HTTPException(
            status_code=500,
            detail=str(error),
        )


# ============================================================
# CONTINUOUS VOICE WORKER
# ============================================================

VOICE_RESTART_SECONDS = 2


def run_voice():
    """Keep the voice worker going. A problem must not leave April deaf."""

    global voice_thread

    try:

        while True:

            voice_worker()

            if voice_stop_event.wait(VOICE_RESTART_SECONDS):
                break

            print("[VOICE] Starting the voice worker again.")

    finally:

        voice_thread = None


def voice_worker():

    print()
    print("=" * 60)
    print("[VOICE] Continuous microphone listener started")
    print("=" * 60)

    try:

        # ----------------------------------------------------
        # Start in wake-word standby.
        # ----------------------------------------------------

        with voice_lock:

            voice_state["state"] = "sleeping"

            voice_state["sleeping"] = True

            voice_state["awake"] = False

            voice_state["wake_listening"] = True

            voice_state["error"] = None

        print(
            "[WAKE] Waiting for wake phrase..."
        )

        # ====================================================
        # PENDING WAKE (checked once at startup)
        #
        # Handles an automated "wake on startup" call that hit
        # /voice/wake before this thread even began running.
        # This is the ONLY code path that acts on
        # pending_wake_event, and it runs on THIS thread, so
        # there is no concurrent second thread touching
        # voice_assistant/voice_state at the same time.
        # ====================================================

        if pending_wake_event.is_set():

            pending_wake_event.clear()

            print(
                "[WAKE] Pending automated wake detected "
                "at startup."
            )

            wake_jarvis(
                "(automated startup wake)"
            )

        # ====================================================
        # MAIN LOOP
        # ====================================================

        while not voice_stop_event.is_set():

            # ------------------------------------------------
            # Always start every iteration without an old
            # command left over from the previous interaction.
            # ------------------------------------------------

            message = None

            # True for a command that came together with the wake phrase.
            addressed = False

            speak_announcements()
            speak_checkin()

            with voice_lock:

                sleeping = voice_state["sleeping"]

            # =================================================
            # SLEEP REQUESTED BY THE GUI OR CHAT
            # =================================================

            if pending_sleep_event.is_set():

                pending_sleep_event.clear()

                if not sleeping:

                    put_jarvis_to_sleep()

                continue

            if not sleeping:

                # Already awake, so there is nothing left to wake.
                pending_wake_event.clear()

            # =================================================
            # SLEEPING / WAKE STANDBY
            # =================================================

            if sleeping:

                # ---------------------------------------------
                # Pick up a wake request that arrived while
                # this thread was busy with a previous listen()
                # call (e.g. an automated wake triggered a
                # moment after startup, or after some unrelated
                # ambient sound completed a capture cycle).
                # Still runs entirely on THIS thread - no race.
                # ---------------------------------------------

                if pending_wake_event.is_set():

                    pending_wake_event.clear()

                    print(
                        "[WAKE] Pending automated wake "
                        "detected."
                    )

                    wake_jarvis(
                        "(automated wake)"
                    )

                    with voice_lock:

                        sleeping = (
                            voice_state["sleeping"]
                        )

                    continue

                with voice_lock:

                    voice_state["state"] = "sleeping"

                    voice_state["wake_listening"] = True

                clap_watcher.start()

                print()
                print(
                    "[WAKE] Listening for:"
                )

                with voice_lock:

                    print(
                        f"[WAKE] "
                        f"'{voice_state['wake_phrase']}'"
                    )

                try:

                    heard = (
                        voice_assistant.listen(
                            should_abort=voice_request_pending,
                            must_abort=clap_wake_event.is_set,
                            local_only=True,
                        )
                    )

                except Exception as error:

                    print(
                        "[WAKE ERROR] "
                        f"Listen failed: {error}"
                    )

                    with voice_lock:

                        voice_state["state"] = "error"

                        voice_state["error"] = str(error)

                    time.sleep(1)

                    continue

                if voice_stop_event.is_set():
                    break

                if not heard:
                    continue

                heard = heard.strip()

                if not heard:
                    continue

                print(
                    f"[WAKE] Heard: {heard}"
                )

                # ------------------------------------------------
                # FIX: close the remaining race window. The check
                # above only catches a pending wake that arrived
                # BEFORE this listen() call started. If the
                # automated/API wake instead lands WHILE this
                # listen() call was already blocked waiting for
                # audio (the exact timing that used to silently
                # eat the user's first real command), we land
                # here with pending_wake_event now set and
                # "heard" being the user's actual command rather
                # than a spoken wake phrase. Treat it as the
                # command instead of discarding it.
                # ------------------------------------------------

                if clap_wake_event.is_set():

                    # The "speech" was the clap itself, not a command.
                    continue

                if pending_wake_event.is_set():

                    pending_wake_event.clear()

                    print(
                        "[WAKE] Pending wake arrived while "
                        "listening - treating heard speech as "
                        "the command."
                    )

                    wake_jarvis(
                        "(automated wake)"
                    )

                    message = heard

                    with voice_lock:

                        sleeping = (
                            voice_state["sleeping"]
                        )

                    # Fall through to AWAKE MODE below with
                    # message already populated - do NOT
                    # continue, and do NOT run the normal
                    # wake-phrase-detection branch for this
                    # iteration.

                # ------------------------------------------------
                # Detect wake phrase.
                # ------------------------------------------------

                elif not wake_detector.detect(
                    heard
                ):

                    print(
                        "[WAKE] No wake phrase detected."
                    )

                    continue

                else:

                    print()
                    print("=" * 60)
                    print("[WAKE] WAKE PHRASE DETECTED")
                    print("=" * 60)

                    # ------------------------------------------------
                    # Remove wake phrase.
                    # ------------------------------------------------

                    command = (
                        wake_detector.remove_wake_phrase(
                            heard
                        )
                    )

                    command = (
                        command.strip()
                        if command
                        else ""
                    )

                    print(
                        "[WAKE] Remaining command: "
                        f"'{command}'"
                    )

                    if command and voice_assistant.last_speech_was_foreign():

                        print("[WAKE] Ignored, not English.")

                        continue

                    # ------------------------------------------------
                    # Wake JARVIS.
                    #
                    # This now blocks until the greeting has fully
                    # finished playing (see speak_wake_greeting()),
                    # so by the time this returns the microphone is
                    # clear for the user's actual command.
                    # ------------------------------------------------

                    wake_jarvis(
                        heard
                    )

                    # ------------------------------------------------
                    # Wake phrase only.
                    # ------------------------------------------------

                    if not command:

                        print(
                            "[WAKE] Wake phrase only."
                        )

                        continue

                    # ------------------------------------------------
                    # Wake phrase + command.
                    #
                    # Example:
                    #
                    # "Jarvis wake up open Chrome"
                    # ------------------------------------------------

                    message = command

                    addressed = True

                    # ------------------------------------------------
                    # Re-read current sleeping state.
                    # ------------------------------------------------

                    with voice_lock:

                        sleeping = (
                            voice_state["sleeping"]
                        )

            # =================================================
            # AWAKE MODE
            # =================================================

            if voice_stop_event.is_set():
                break

            # ------------------------------------------------
            # Listen for a fresh command if one wasn't already
            # produced together with the wake phrase.
            # ------------------------------------------------

            if not sleeping and not message:

                print(
                    "[VOICE] Waiting for command..."
                )

                with voice_lock:

                    if voice_state["state"] == "error":

                        voice_state["state"] = "listening"

                try:

                    message = (
                        voice_assistant.listen(
                            should_abort=voice_request_pending
                        )
                    )

                except Exception as error:

                    print(
                        "[VOICE ERROR] "
                        "Command listen failed: "
                        f"{error}"
                    )

                    with voice_lock:

                        voice_state["state"] = "error"

                        voice_state["error"] = str(error)

                    message = None

                    time.sleep(1)

                    continue

                if not message:
                    continue

                message = message.strip()

                if not message:
                    continue

            if not message:
                continue

            # =================================================
            # WAS IT SAID TO APRIL?
            #
            # Before the wake phrase is removed, because being
            # called by name settles it.
            # =================================================

            if not addressed:

                for_april, reason = attention.is_for_me(
                    message,
                    voice_assistant.conversation_memory.get_messages(),
                )

                print(
                    f"[ATTENTION] {'Answering' if for_april else 'Ignored'}: "
                    f"{reason}"
                )

                if not for_april:

                    # The room isn't quiet, so don't start a check-in.
                    checkins.touch()

                    continue

            # =================================================
            # WAKE PHRASE WHILE ALREADY AWAKE
            # =================================================

            if wake_detector.detect(
                message
            ):

                print(
                    "[WAKE] Wake phrase detected "
                    "while JARVIS was already awake."
                )

                command = (
                    wake_detector.remove_wake_phrase(
                        message
                    )
                )

                command = (
                    command.strip()
                    if command
                    else ""
                )

                # ------------------------------------------------
                # Wake phrase only.
                #
                # Don't send it to the LLM.
                # ------------------------------------------------

                if not command:

                    with voice_lock:

                        voice_state["state"] = "listening"

                        voice_state["sleeping"] = False

                        voice_state["awake"] = True

                        voice_state["wake_listening"] = False

                    print(
                        "[WAKE] JARVIS already awake."
                    )

                    message = None

                    continue

                # ------------------------------------------------
                # Wake phrase + command.
                # ------------------------------------------------

                message = command

            # =================================================
            # SLEEP COMMAND
            # =================================================

            if is_sleep_command(message):

                print(
                    "[VOICE] Sleep command detected."
                )

                put_jarvis_to_sleep()

                message = None

                continue

            # =================================================
            # PROCESS COMMAND
            # =================================================

            with voice_lock:

                voice_state["state"] = "thinking"

                voice_state["message"] = message

                voice_state["response"] = ""

                voice_state["response_stream"] = ""

                voice_state["error"] = None

                voice_state["sleeping"] = False

                voice_state["awake"] = True

                voice_state["wake_listening"] = False

            print()
            print(
                "[VOICE] Processing command:"
            )
            print(hide_groq_keys(message))

            try:

                response = voice_assistant.process(
                    message
                )

            except Exception as error:

                print(
                    "[VOICE ERROR] "
                    f"Processing failed: {error}"
                )

                with voice_lock:

                    voice_state["state"] = "error"

                    voice_state["error"] = str(error)

                message = None

                continue

            attention.spoke(
                response,
                private=voice_assistant._private_turn,
            )

            # =================================================
            # RESPONSE COMPLETE
            # =================================================

            with voice_lock:

                voice_state["state"] = "listening"

                voice_state["response"] = response

                voice_state["response_stream"] = (
                    response or ""
                )

                voice_state["error"] = None

                voice_state["sleeping"] = False

                voice_state["awake"] = True

                voice_state["wake_listening"] = False

                voice_state["sequence"] += 1

            print(
                "[VOICE] Response completed."
            )

            # ------------------------------------------------
            # Reset message.
            # ------------------------------------------------

            message = None

            # ------------------------------------------------
            # Small cooldown.
            # ------------------------------------------------

            time.sleep(0.10)

    except Exception as error:

        print()
        print("=" * 60)
        print("[VOICE FATAL ERROR]")
        print(error)
        print("=" * 60)

        with voice_lock:

            voice_state["state"] = "error"

            voice_state["error"] = str(error)

            voice_state["sleeping"] = True

            voice_state["awake"] = False

            voice_state["wake_listening"] = False

    finally:

        clap_watcher.stop()

        # ----------------------------------------------------
        # Only actually stop VoiceAssistant when the entire
        # worker is being terminated.
        # ----------------------------------------------------

        try:

            if voice_assistant:

                voice_assistant.stop()

        except Exception:
            pass

        with voice_lock:

            if voice_state["state"] != "error":

                voice_state["state"] = "idle"

            voice_state["sleeping"] = True

            voice_state["awake"] = False

            voice_state["wake_listening"] = False

        print(
            "[VOICE] Continuous voice worker stopped."
        )


# ============================================================
# START VOICE
# ============================================================

@app.post("/voice/start")
def start_voice():

    global voice_thread

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    with voice_lock:

        if (
            voice_thread is not None
            and voice_thread.is_alive()
        ):

            return {

                "success": True,

                "state":
                    voice_state["state"],

                "sleeping":
                    voice_state["sleeping"],

                "awake":
                    voice_state["awake"],

                "wake_listening":
                    voice_state["wake_listening"],

                "wake_phrase":
                    voice_state["wake_phrase"],

                "message":
                    "Voice system is already running.",
            }

        # ----------------------------------------------------
        # Clear actual worker stop event.
        # ----------------------------------------------------

        voice_stop_event.clear()

        # ----------------------------------------------------
        # Start in wake-word standby.
        # ----------------------------------------------------

        voice_state["state"] = "starting"

        voice_state["message"] = None

        voice_state["response"] = None

        voice_state["response_stream"] = ""

        voice_state["error"] = None

        voice_state["sleeping"] = True

        voice_state["awake"] = False

        voice_state["wake_listening"] = True

    voice_thread = threading.Thread(
        target=run_voice,
        daemon=True,
        name="JARVIS-Voice-Worker",
    )

    voice_thread.start()

    print(
        "[VOICE API] Voice worker launched."
    )

    return {

        "success": True,

        "state": "starting",

        "sleeping": True,

        "awake": False,

        "wake_listening": True,

        "wake_phrase":
            voice_state["wake_phrase"],

        "message":
            "JARVIS is listening for a wake phrase.",

        "provider":
            provider_manager.get_provider_name(),

        "model":
            provider_manager.get_model(),
    }


# ============================================================
# STOP VOICE / ENTER WAKE STANDBY
# ============================================================

@app.post("/voice/stop")
def stop_voice():

    global voice_thread

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    print()
    print("=" * 60)
    print("[VOICE API] Microphone stop requested")
    print("[VOICE API] Entering wake-word standby")
    print("=" * 60)

    # --------------------------------------------------------
    # IMPORTANT:
    #
    # DO NOT:
    #
    # voice_stop_event.set()
    #
    # DO NOT:
    #
    # voice_assistant.stop()
    #
    # The worker must remain alive so wake detection can work.
    # --------------------------------------------------------

    with voice_lock:

        worker_running = (
            voice_thread is not None
            and voice_thread.is_alive()
        )

    if not worker_running:

        # If the worker is somehow not running, start it.
        with voice_lock:

            voice_stop_event.clear()

        voice_thread = threading.Thread(
            target=run_voice,
            daemon=True,
            name="JARVIS-Voice-Worker",
        )

        voice_thread.start()

        # A new worker starts out asleep.

    else:

        request_sleep()

    return {

        "success": True,

        "state": "sleeping",

        "sleeping": True,

        "awake": False,

        "wake_listening": True,

        "wake_phrase":
            voice_state["wake_phrase"],

        "message":
            "Normal microphone listening stopped. "
            "Wake-word monitoring remains active.",
    }


# ============================================================
# WAKE ENDPOINT
#
# Manual/API wake:
# Instead of creating another worker, wake the existing worker
# state directly when possible.
# ============================================================

@app.post("/voice/wake")
def wake_voice():

    if not voice_available:

        raise HTTPException(
            status_code=503,
            detail="Voice system is unavailable.",
        )

    # --------------------------------------------------------
    # Make sure the continuous worker exists.
    # --------------------------------------------------------

    global voice_thread

    with voice_lock:

        worker_running = (
            voice_thread is not None
            and voice_thread.is_alive()
        )

    if not worker_running:

        voice_stop_event.clear()

        with voice_lock:

            voice_state["state"] = "starting"

            voice_state["sleeping"] = True

            voice_state["awake"] = False

            voice_state["wake_listening"] = True

        voice_thread = threading.Thread(
            target=run_voice,
            daemon=True,
            name="JARVIS-Voice-Worker",
        )

        voice_thread.start()

        # Give the worker a moment to initialize.
        time.sleep(0.05)

    # --------------------------------------------------------
    # Already awake?
    # --------------------------------------------------------

    with voice_lock:

        already_awake = (
            voice_state["awake"]
        )

    if already_awake:

        return {

            "success": True,

            "state": "listening",

            "sleeping": False,

            "awake": True,

            "wake_listening": False,

            "message":
                "JARVIS is already awake.",
        }

    # --------------------------------------------------------
    # FIX: this used to call wake_jarvis() directly, right here,
    # on the FastAPI request-handling thread - racing against
    # the voice_worker thread's own concurrent listen() call
    # (see the PENDING WAKE comment near pending_wake_event's
    # declaration for the full explanation). Setting this event
    # and letting voice_worker() act on it - on its own thread,
    # with no concurrent thread touching voice_assistant/
    # voice_state at the same time - is what actually fixes the
    # "first command after wake gets ignored" bug.
    # --------------------------------------------------------

    pending_wake_event.set()

    # --------------------------------------------------------
    # Wait briefly for voice_worker() to actually pick up the
    # pending wake and start speaking, so this HTTP response
    # reflects real state instead of returning before anything
    # has actually happened. Not required for correctness (the
    # worker will process it regardless) - purely so callers
    # like start_jarvis.bat's /voice/status check right after
    # this see accurate state.
    # --------------------------------------------------------

    for _ in range(50):

        with voice_lock:

            if voice_state["awake"]:

                break

        time.sleep(0.1)

    with voice_lock:

        return {

            "success": True,

            "state": voice_state["state"],

            "sleeping": voice_state["sleeping"],

            "awake": voice_state["awake"],

            "wake_listening":
                voice_state["wake_listening"],

            "wake_phrase":
                voice_state["wake_phrase"],

            "message":
                "JARVIS wake requested.",
        }


# ============================================================
# ROOT
# ============================================================

@app.get("/")
def root():

    return {

        "name": "PROJECT JARVIS",

        "status": "online",

        "api": "1.0.0",

        "endpoints": [

            "/health",

            "/provider",

            "/provider/auto",

            "/chat",

            "/voice/status",

            "/voice/process",

            "/voice/start",

            "/voice/stop",

            "/voice/wake",

            "/voice/wake-phrase",
        ],
    }
