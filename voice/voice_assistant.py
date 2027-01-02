import asyncio
import difflib
import os
import queue
import re
import subprocess
import sys
import threading
import time
import wave
from concurrent.futures import Future

import numpy as np

from config.server_mode import SERVER_MODE

if not SERVER_MODE:
    # These need Windows, sound hardware and the large speech libraries.
    import sounddevice as sd
    import winsound

    from voice.microphone import MicrophoneManager
    from voice.audio import AudioNormalizer
    from voice.devices import find_microphone, microphone_stream
    from voice.vad import VoiceActivityDetector
    from voice.speech_capture import SpeechCapture
    from voice.stt import CommandTranscriber, SpeechToText
    from voice.tts_engine import TextToSpeech

from voice.speech_formatter import SpeechFormatter
from voice.interruption import (
    EchoCanceller,
    InterruptionDetector,
    InterruptionListener,
    Settings as InterruptionSettings,
    read_wav,
)
from voice.interruption_parser import InterruptionParser

from providers.provider_manager import ProviderManager
from brain.intent_parser import IntentParser
from commands.command_router import CommandRouter
from commands.groq_key_commands import (
    handle_groq_key_action,
    is_groq_key_action,
)
from config.groq_keys import hide_groq_keys

# ============================================================
# FIX: VoiceAssistant previously only imported and connected
# to the Spotify MCP server. Gmail and the Tavily/web server
# were never part of this file's MCP lifecycle at all, even
# though this class (not JarvisEngine) is what the FastAPI
# backend (api/server.py) actually uses for every /chat and
# /voice/process request. That is the real reason only Spotify
# ever worked - Gmail and Web were simply never attempted here.
# ============================================================

from automation.mcp.manager import (
    MCPManager,
    SPOTIFY_NOT_SET_UP,
    create_spotify_config,
    create_gmail_config,
    create_local_web_config,
    gmail_is_set_up,
    spotify_is_set_up,
)

from automation.mcp.tool_registry import (
    MCPToolRegistry,
)
from config.gmail_accounts import (
    active_email_address,
    clear_active_credentials,
    switch_account,
)
from attachments import library as attachments
from automation import google_calendar
from automation.calendar_auth import CalendarProblem
from automation.calendar_commands import (
    account_changed as calendar_account_changed,
    handle_calendar_action,
    is_calendar_action,
)
from automation.gmail_auth import start_gmail_auth
from automation.updates import handle_updates_action, is_updates_action
from creation.studio import handle_creation_action, is_creation_action, starting_words
from automation.weather_commands import handle_weather_action, is_weather_action
from automation.weather_commands import prepare as prepare_weather
from memory import checkins, personal
from memory.conversation import ConversationMemory
from automation.reminders import ReminderScheduler
from automation.web_commands import (
    is_web_action,
    open_app_or_site,
    shows_page_text,
)
from automation.web_commands import shutdown as shutdown_browser
from control.agent import agent as pc_agent
from control.commands import handle_pc_action, is_pc_action
from security.commands import handle_security_action, is_security_action
from config.settings import (
    get_humor_level,
    get_interruption_settings,
    get_speech_settings,
    set_humor_level,
)


BROWSER_NAVIGATION_PREFIX = "JARVIS_BROWSER_NAVIGATE:"


class VoiceAssistant:
    """
    JARVIS Voice Assistant.

    Pipeline:

        Microphone
            ↓
        AudioNormalizer
            ↓
        Silero VAD
            ↓
        SpeechCapture
            ↓
        Whisper STT
            ↓
        IntentParser
            ↓
        CommandRouter / ProviderManager
            ↓
        ┌─────────────────────────────────────────────┐
        │                                             │
        │ MCP command                                 │
        │     ↓                                       │
        │ MCPToolRegistry                             │
        │     ↓                                       │
        │ MCPManager                                  │
        │     ↓                                       │
        │ Spotify / Gmail / Web MCP                   │
        │                                             │
        └─────────────────────────────────────────────┘
            ↓
        LLM STREAM / MCP RESULT
            ↓
        GUI callback
            ↓
        FAST TTS STREAM
            ↓
        Piper
            ↓
        Ordered playback

    INTERRUPTION:

        While JARVIS is speaking, any real words said clearly
        and loudly enough stop her (see voice/interruption.py).
        Noise, quiet talk and her own voice do not.

        While she is only thinking or working, short commands
        like "stop" or "Jarvis" cancel the answer.

    MCP:

        VoiceAssistant owns its own MCPManager and
        MCPToolRegistry, running on a dedicated asyncio
        event-loop thread, exactly like JarvisEngine does.

        This means Spotify, Gmail, and Web (Tavily) are all
        available through the FastAPI text/voice endpoints,
        since they both route through this class.
    """

    # ======================================================
    # FAST TTS
    # ======================================================

    FIRST_TTS_WORDS = 10
    MIN_FIRST_TTS_WORDS = 6

    FOLLOWUP_MIN_WORDS = 24
    FOLLOWUP_TARGET_WORDS = 18

    # ======================================================
    # INTERRUPTION
    # ======================================================

    INTERRUPT_SAMPLE_RATE = 16000
    INTERRUPT_CHANNELS = 1
    INTERRUPT_BLOCK_SIZE = 512

    # Whisper gets a small rolling amount of audio.
    INTERRUPT_TRANSCRIBE_SECONDS = 0.60

    # Give the speaker/microphone a tiny settling period.
    INTERRUPT_START_DELAY = 0.35

    # With an overheard callback: how much audio to keep, and how long to
    # go on listening after playback, so no word is cut in half.
    OVERHEARD_WINDOW_SECONDS = 5
    OVERHEARD_TAIL_SECONDS = 0.8

    # ======================================================
    # SPOTIFY DEVICE / LAUNCH
    # ======================================================

    # Minimum fuzzy-match score (0-1) before we trust a search
    # result actually matches what the user asked for.
    SPOTIFY_MATCH_THRESHOLD = 0.35

    # How many times to poll getAvailableDevices after trying
    # to launch Spotify, and how long to wait between polls.
    SPOTIFY_DEVICE_POLL_ATTEMPTS = 12
    SPOTIFY_DEVICE_POLL_DELAY = 2.0

    # ======================================================
    # CONTRACTION EXPANSION
    #
    # FIX: the Piper TTS engine mispronounces several common
    # contractions when the apostrophe is passed through as-is
    # ("you'd" -> "you dee", "I'll" -> "I L L") - it appears to
    # fall back to spelling out the trailing letters instead of
    # treating them as a word. Expanding contractions to their
    # full form before synthesis sidesteps the issue entirely,
    # since Piper pronounces "you would" and "I will" correctly.
    # ======================================================

    _CONTRACTIONS = {
        "i'm": "i am",
        "i've": "i have",
        "i'll": "i will",
        "i'd": "i would",
        "you're": "you are",
        "you've": "you have",
        "you'll": "you will",
        "you'd": "you would",
        "he's": "he is",
        "he'll": "he will",
        "he'd": "he would",
        "she's": "she is",
        "she'll": "she will",
        "she'd": "she would",
        "it's": "it is",
        "it'll": "it will",
        "it'd": "it would",
        "we're": "we are",
        "we've": "we have",
        "we'll": "we will",
        "we'd": "we would",
        "they're": "they are",
        "they've": "they have",
        "they'll": "they will",
        "they'd": "they would",
        "that's": "that is",
        "that'll": "that will",
        "there's": "there is",
        "there'll": "there will",
        "who's": "who is",
        "who'll": "who will",
        "what's": "what is",
        "what'll": "what will",
        "where's": "where is",
        "when's": "when is",
        "why's": "why is",
        "how's": "how is",
        "let's": "let us",
        "don't": "do not",
        "doesn't": "does not",
        "didn't": "did not",
        "can't": "cannot",
        "couldn't": "could not",
        "shouldn't": "should not",
        "wouldn't": "would not",
        "won't": "will not",
        "isn't": "is not",
        "aren't": "are not",
        "wasn't": "was not",
        "weren't": "were not",
        "haven't": "have not",
        "hasn't": "has not",
        "hadn't": "had not",
        "mustn't": "must not",
        "mightn't": "might not",
    }

    _CONTRACTION_PATTERN = re.compile(
        r"\b("
        + "|".join(
            re.escape(k)
            for k in sorted(
                _CONTRACTIONS,
                key=len,
                reverse=True,
            )
        )
        + r")\b",
        re.IGNORECASE,
    )

    # ======================================================
    # INIT
    # ======================================================

    # The latest recording, and whether the latest answer must stay private.
    last_speech = None
    _private_turn = False

    def __init__(
        self,
        provider_manager=None,
        response_callback=None,
    ):

        print()
        print("=" * 60)
        print("[VOICE] Initializing JARVIS voice assistant...")
        print("=" * 60)

        # ==================================================
        # PROVIDER
        # ==================================================

        if provider_manager is None:

            print(
                "[VOICE] Creating standalone ProviderManager."
            )

            self.provider_manager = ProviderManager()

        else:

            print(
                "[VOICE] Using shared ProviderManager."
            )

            self.provider_manager = provider_manager

        # ==================================================
        # CALLBACK
        # ==================================================

        self.response_callback = response_callback
        self.conversation_memory = ConversationMemory(max_messages=12)
        self.reminder_scheduler = ReminderScheduler(
            email_callback=self._send_reminder_email,
        )
        self.reminder_scheduler.start()

        # Without sound there is still chat, memory, reminders and connectors.
        self.has_audio = not SERVER_MODE

        if self.has_audio:
            self._load_audio()

        self.speech_formatter = SpeechFormatter()

        # ==================================================
        # TTS THREAD CONTROL
        # ==================================================

        self.tts_shutdown = threading.Event()

        self.synthesis_queue = queue.Queue()

        self.playback_condition = (
            threading.Condition()
        )

        self.pending_audio = {}

        # Text of each chunk, so April can recognize her own words.
        self.spoken_texts = {}

        # ==================================================
        # AUDIO ORDER
        # ==================================================

        self.next_speech_id = 0

        self.next_playback_id = 0

        self.playback_finished_id = -1

        # ==================================================
        # RESPONSE STATE
        # ==================================================

        self.running = False

        self.processing = False

        self.shutdown_requested = False

        self.speaking = threading.Event()

        # Set when user says "Jarvis" / "stop".
        self.interrupt_event = threading.Event()

        # Prevent additional generated chunks from entering TTS.
        self.response_cancelled = threading.Event()

        # ==================================================
        # INTERRUPTION LISTENER
        # ==================================================

        self.interrupt_listener_stop = (
            threading.Event()
        )

        self.interrupt_thread = None

        self.interrupt_listener = None

        # Kept between answers: how April sounds through this microphone.
        self.echo_canceller = EchoCanceller()

        self.interrupt_vad = None

        # Optional callback(text) -> bool. While set, it is offered
        # everything overheard during playback; True means it was handled
        # and April should stop talking.
        self.overheard_callback = None

        # ==================================================
        # STREAMING STATE
        # ==================================================

        self.stream_tts_started = False

        self.synthesis_workers = []

        self.playback_thread = None

        if self.has_audio:
            self._start_speech_workers()

        # ==================================================
        # MCP SYSTEM
        # ==================================================

        self.mcp_manager = None
        self.mcp_registry = None

        self._mcp_loop = None
        self._mcp_thread = None

        self._mcp_ready = threading.Event()

        self._mcp_initialized = threading.Event()

        self._mcp_initialization_error = None

        self._mcp_lifecycle_future: Future | None = None

        self._mcp_shutdown_event = None

        print()
        print(
            "[VOICE] Initializing MCP system..."
        )

        try:

            self.initialize_mcp()

        except Exception as error:

            # --------------------------------------------------
            # MCP is treated as optional overall.
            #
            # If the whole MCP subsystem fails to start (event
            # loop failure, etc.) JARVIS still starts up and
            # falls back to normal AI chat. mcp_registry stays
            # None and CommandRouter.process_mcp() reports the
            # tool system as unavailable instead of crashing.
            #
            # Individual server failures (Spotify/Gmail/Web) are
            # handled separately inside _connect_mcp_servers()
            # below, so one bad server doesn't trigger this
            # outer fallback and take down the other two.
            # --------------------------------------------------

            print()
            print(
                "[VOICE] MCP system unavailable: "
                f"{error}"
            )

            self.mcp_manager = None

            self.mcp_registry = None

        # ==================================================
        # COMMAND SYSTEM
        # ==================================================

        print()
        print(
            "[VOICE] Initializing command system..."
        )

        self.intent_parser = IntentParser()

        self.command_router = CommandRouter(
            self.provider_manager,
            mcp_registry=self.mcp_registry,
        )

        # ==================================================
        # READY
        # ==================================================

        print()
        print("=" * 60)
        print(
            "[VOICE] JARVIS voice assistant ready."
        )
        print("=" * 60)
        print()

    # ======================================================
    # SOUND
    # ======================================================

    def _load_audio(self):
        """Open the microphone and load the speech models."""

        # ==================================================
        # MICROPHONE
        # ==================================================

        print()
        print("[VOICE] Initializing microphone...")

        self.microphone = MicrophoneManager()

        active = (
            self.microphone.get_active_microphone()
        )

        if active is None:

            raise RuntimeError(
                "No microphone found."
            )

        self.active_microphone = active

        print(
            f"[MIC] Using: {active['name']}"
        )

        # ==================================================
        # AUDIO
        # ==================================================

        print()
        print("[VOICE] Initializing audio pipeline...")

        self.audio = AudioNormalizer(
            self.microphone
        )

        # ==================================================
        # VAD
        # ==================================================

        print()
        print("[VOICE] Initializing VAD...")

        self.vad = VoiceActivityDetector()

        # ==================================================
        # SPEECH CAPTURE
        # ==================================================

        print()
        print(
            "[VOICE] Initializing speech capture..."
        )

        self.capture = SpeechCapture(
            self.audio,
            self.vad,
        )

        # ==================================================
        # STT
        # ==================================================

        print()
        print(
            "[VOICE] Loading speech recognition..."
        )

        self.stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        # self.stt stays on this PC and serves standby and interruptions.
        self.command_stt = CommandTranscriber(self.stt)

        self.command_stt.load_backup()

        # ==================================================
        # TTS
        # ==================================================

        print()
        print(
            "[VOICE] Loading text-to-speech..."
        )

        self.tts = TextToSpeech(
            provider="offline",
            speed=0.85,
            volume=1.0,
        )

    def _start_speech_workers(self):
        """Start the threads that turn answers into sound."""

        # ==================================================
        # SYNTHESIS WORKERS
        # ==================================================

        for index in range(2):

            worker = threading.Thread(
                target=self._synthesis_worker,
                name=(
                    f"JARVIS-TTS-Synthesis-{index}"
                ),
                daemon=True,
            )

            worker.start()

            self.synthesis_workers.append(
                worker
            )

        # ==================================================
        # PLAYBACK WORKER
        # ==================================================

        self.playback_thread = threading.Thread(
            target=self._playback_worker,
            name="JARVIS-TTS-Playback",
            daemon=True,
        )

        self.playback_thread.start()

        print(
            "[TTS] Streaming TTS pipeline started."
        )

    # ======================================================
    # CALLBACK
    # ======================================================

    def set_response_callback(
        self,
        callback,
    ):

        self.response_callback = callback

    # ======================================================
    # GUI RESPONSE
    # ======================================================

    def _emit_response_chunk(
        self,
        chunk,
    ):

        if not chunk:
            return

        if self.response_callback is None:
            return

        try:

            self.response_callback(
                str(chunk)
            )

        except Exception as error:

            print(
                f"[VOICE CALLBACK ERROR] "
                f"{error}"
            )

    # ======================================================
    # MCP INITIALIZATION
    # ======================================================

    def initialize_mcp(self):
        """
        Initialize the MCP runtime.

        Creates a dedicated asyncio event loop in a background
        thread and starts the persistent MCP lifecycle coroutine.

        Mirrors JarvisEngine.initialize_mcp().
        """

        print()
        print(
            "[MCP] Initializing MCP system..."
        )

        # --------------------------------------------------------
        # Reset state
        # --------------------------------------------------------

        self._mcp_ready.clear()
        self._mcp_initialized.clear()

        self._mcp_initialization_error = None
        self._mcp_shutdown_event = None

        # --------------------------------------------------------
        # Create manager and registry
        # --------------------------------------------------------

        self.mcp_manager = MCPManager()

        self.mcp_registry = MCPToolRegistry(
            self.mcp_manager
        )

        # --------------------------------------------------------
        # Start event-loop thread
        # --------------------------------------------------------

        self._mcp_thread = threading.Thread(
            target=self._run_mcp_loop,
            name="JARVIS-MCP",
            daemon=True,
        )

        self._mcp_thread.start()

        # --------------------------------------------------------
        # Wait for loop
        # --------------------------------------------------------

        if not self._mcp_ready.wait(
            timeout=10
        ):

            raise RuntimeError(
                "MCP event loop failed to start."
            )

        # --------------------------------------------------------
        # Start lifecycle
        # --------------------------------------------------------

        self._mcp_lifecycle_future = (
            asyncio.run_coroutine_threadsafe(
                self._mcp_lifecycle(),
                self._mcp_loop,
            )
        )

        # --------------------------------------------------------
        # Wait for actual MCP initialization
        # --------------------------------------------------------

        if not self._mcp_initialized.wait(
            timeout=30
        ):

            # Connectors that are ready can be used. The rest join later.
            print(
                "[MCP] Some connectors are still starting. "
                "JARVIS continues meanwhile."
            )

            return

        # --------------------------------------------------------
        # Check initialization error
        # --------------------------------------------------------

        if self._mcp_initialization_error is not None:

            error = (
                self._mcp_initialization_error
            )

            print(
                "[MCP] Initialization failed: "
                f"{error}"
            )

            self.shutdown_mcp()

            raise RuntimeError(
                f"MCP initialization failed: {error}"
            )

        print(
            "[MCP] MCP system ready."
        )

    # ======================================================
    # MCP EVENT LOOP
    # ======================================================

    def _run_mcp_loop(self):
        """
        Run the dedicated MCP asyncio event loop.
        """

        loop = asyncio.new_event_loop()

        asyncio.set_event_loop(
            loop
        )

        self._mcp_loop = loop

        print(
            "[MCP] Async event loop started."
        )

        self._mcp_ready.set()

        try:

            loop.run_forever()

        finally:

            try:

                pending = asyncio.all_tasks(
                    loop
                )

                if pending:

                    for task in pending:

                        task.cancel()

                    loop.run_until_complete(
                        asyncio.gather(
                            *pending,
                            return_exceptions=True,
                        )
                    )

            except Exception as error:

                print(
                    "[MCP] Event loop shutdown error: "
                    f"{error}"
                )

            finally:

                try:

                    asyncio.set_event_loop(
                        None
                    )

                except Exception:

                    pass

                loop.close()

    # ======================================================
    # MCP LIFECYCLE
    # ======================================================

    async def _mcp_lifecycle(self):
        """
        Own the complete MCP connection lifecycle.
        """

        shutdown_event = asyncio.Event()

        self._mcp_shutdown_event = (
            shutdown_event
        )

        connected = False

        try:

            # ----------------------------------------------------
            # CONNECT
            # ----------------------------------------------------

            await self._connect_mcp_servers()

            connected = True

            print(
                "[MCP] MCP lifecycle owner active."
            )

            # ----------------------------------------------------
            # Initialization complete
            # ----------------------------------------------------

            self._mcp_initialization_error = None

            self._mcp_initialized.set()

            # ----------------------------------------------------
            # Remain alive
            # ----------------------------------------------------

            await shutdown_event.wait()

        except asyncio.CancelledError:

            print(
                "[MCP] MCP lifecycle task cancelled."
            )

            if not self._mcp_initialized.is_set():

                self._mcp_initialization_error = (
                    RuntimeError(
                        "MCP lifecycle task was cancelled."
                    )
                )

                self._mcp_initialized.set()

            raise

        except Exception as error:

            self._mcp_initialization_error = error

            self._mcp_initialized.set()

            print(
                "[MCP] MCP lifecycle error: "
                f"{error}"
            )

        finally:

            if connected:

                print(
                    "[MCP] MCP lifecycle shutting down..."
                )

                try:

                    await self.mcp_manager.disconnect_all()

                    print(
                        "[MCP] MCP servers disconnected."
                    )

                except Exception as error:

                    print(
                        "[MCP] MCP disconnect error: "
                        f"{error}"
                    )

            self._mcp_shutdown_event = None

    # ======================================================
    # MCP SERVER CONNECTION
    # ======================================================

    async def _connect_mcp_servers(self):
        """
        Connect configured MCP servers and discover tools.

        FIX: this previously only connected Spotify. Gmail and
        the Tavily/web server were never attempted here at all,
        even though this method (via VoiceAssistant) is what the
        live FastAPI backend actually uses. Each server is now
        connected in its own try/except, mirroring
        JarvisEngine._connect_mcp_servers(), so a failure in one
        server (e.g. Gmail OAuth not set up yet) can't prevent
        the others from connecting.
        """

        # --------------------------------------------------------
        # SPOTIFY
        # --------------------------------------------------------

        try:

            if not spotify_is_set_up():

                raise RuntimeError("its keys are not set.")

            print(
                "[MCP] Connecting to Spotify..."
            )

            await self.mcp_manager.connect_server(
                create_spotify_config()
            )

            print(
                "[MCP] Spotify connected."
            )

            print(
                "[MCP] Discovering Spotify tools..."
            )

            tools = await self.mcp_registry.discover_server(
                "spotify"
            )

            print(
                f"[MCP] Registered {len(tools)} Spotify tools."
            )

            for tool in tools:

                print(
                    f"[MCP]   - "
                    f"{tool.server_name}.{tool.name}"
                )

        except Exception as error:

            print()
            print(
                "[MCP] Spotify unavailable: "
                f"{error}"
            )

            print(
                "[MCP] JARVIS will continue without Spotify."
            )

        # --------------------------------------------------------
        # GMAIL
        # --------------------------------------------------------

        try:

            if not gmail_is_set_up():

                raise RuntimeError("it is not signed in.")

            print()
            print(
                "[MCP] Connecting to Gmail..."
            )

            await self.mcp_manager.connect_server(
                create_gmail_config()
            )

            print(
                "[MCP] Gmail connected."
            )

            print(
                "[MCP] Discovering Gmail tools..."
            )

            tools = await self.mcp_registry.discover_server(
                "gmail"
            )

            print(
                f"[MCP] Registered {len(tools)} Gmail tools."
            )

            for tool in tools:

                print(
                    f"[MCP]   - "
                    f"{tool.server_name}.{tool.name}"
                )

        except Exception as error:

            print()
            print(
                "[MCP] Gmail unavailable: "
                f"{error}"
            )

            print(
                "[MCP] JARVIS will continue without Gmail."
            )

        # --------------------------------------------------------
        # WEB (TAVILY)
        # --------------------------------------------------------

        try:

            print()
            print(
                "[MCP] Connecting to Web (Tavily)..."
            )

            await self.mcp_manager.connect_server(
                create_local_web_config()
            )

            print(
                "[MCP] Web connected."
            )

            print(
                "[MCP] Discovering Web tools..."
            )

            tools = await self.mcp_registry.discover_server(
                "web"
            )

            print(
                f"[MCP] Registered {len(tools)} Web tools."
            )

            for tool in tools:

                print(
                    f"[MCP]   - "
                    f"{tool.server_name}.{tool.name}"
                )

        except Exception as error:

            print()
            print(
                "[MCP] Web server unavailable: "
                f"{error}"
            )

            print(
                "[MCP] JARVIS will continue without web access."
            )

        print()

    # ======================================================
    # REMINDERS
    # ======================================================

    def _send_reminder_email(self, reminder):
        configured = os.getenv("JARVIS_REMINDER_EMAILS", "")
        configured = configured or os.getenv("JARVIS_REMINDER_EMAIL", "")
        recipients = [
            item.strip()
            for item in re.split(r"[,;]", configured)
            if item.strip()
        ]
        recipients = list(dict.fromkeys(recipients))
        if reminder.get("online"):
            # Google emails the user, so only other people are left.
            own = (active_email_address() or "").lower() if recipients else ""
            recipients = [item for item in recipients if item.lower() != own]
            if not recipients:
                return
        if not recipients:
            active_email = active_email_address()
            if active_email:
                recipients = [active_email]
        if not recipients or self.mcp_registry is None:
            print("[REMINDER] Email notification skipped: no recipient could be resolved.")
            return
        self.execute_mcp_tool(
            "gmail",
            "send_email",
            {
                "to": recipients,
                "subject": "APRIL reminder",
                "body": reminder["message"],
            },
        )

    def create_reminder(self, due_at, message, email=False):
        from datetime import datetime
        if not due_at:
            return (
                "I haven't set that reminder, because I couldn't tell when. "
                "Say it again with a time, like 'remind me at 5 pm to call mum'."
            )
        due = datetime.fromisoformat(due_at)
        message = message.strip() or "Your reminder"
        online, note = False, ""
        if email:
            # Before answering, because the PC may be shut down right after.
            try:
                google_calendar.insert_reminder(due, message)
                online, note = True, ". Google will email you, even if this PC is off."
            except Exception as error:
                print(f"[REMINDER] Not saved online: {type(error).__name__}")
                reason = f" {error}" if isinstance(error, CalendarProblem) else ""
                note = f". The email can only be sent while I'm running, because I couldn't save it online.{reason}"
        reminder = self.reminder_scheduler.add(due, message, email=email, online=online)
        return f"Reminder set for {due.strftime('%A, %d %B at %H:%M')}: {reminder['message']}{note}"

    # ======================================================
    # MCP TOOL EXECUTION
    # ======================================================

    def execute_mcp_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict | None = None,
    ):
        """
        Execute an MCP tool from synchronous JARVIS code.
        """

        if self.mcp_registry is None:

            raise RuntimeError(
                "MCP registry is not initialized."
            )

        if self._mcp_loop is None:

            raise RuntimeError(
                "MCP event loop is not running."
            )

        if arguments is None:

            arguments = {}

        if (
            str(server_name).lower() == "gmail"
            and self.mcp_manager is not None
            and not self.mcp_manager.is_connected("gmail")
        ):
            async def reconnect_gmail():
                await self.mcp_manager.connect_server(create_gmail_config())
                await self.mcp_registry.discover_server("gmail")

            reconnect_future = asyncio.run_coroutine_threadsafe(
                reconnect_gmail(),
                self._mcp_loop,
            )
            reconnect_future.result(timeout=90)

        # --------------------------------------------------------
        # Execute asynchronously on MCP loop
        # --------------------------------------------------------

        future = (
            asyncio.run_coroutine_threadsafe(
                self.mcp_registry.call_tool(
                    server_name,
                    tool_name,
                    arguments,
                ),
                self._mcp_loop,
            )
        )

        return future.result(
            timeout=60
        )

    def switch_gmail_account(self, account: str) -> str:
        """Switch the active Gmail profile and reconnect its MCP server."""

        selected = switch_account(account)
        calendar_hint = calendar_account_changed()
        if self.mcp_manager is None or self.mcp_registry is None or self._mcp_loop is None:
            return f"Gmail account switched to {selected}. Restart JARVIS to connect it.{calendar_hint}"

        async def reconnect():
            try:
                await self.mcp_manager.disconnect_server("gmail")
            except Exception:
                pass
            await self.mcp_manager.connect_server(create_gmail_config())
            await self.mcp_registry.discover_server("gmail")

        try:
            future = asyncio.run_coroutine_threadsafe(
                reconnect(),
                self._mcp_loop,
            )
            future.result(timeout=90)
            return f"Switched to Gmail account {selected}.{calendar_hint}"
        except Exception as error:
            return f"Gmail account was selected, but reconnection failed: {error}"

    def reauthenticate_gmail(self) -> str:
        """Clear the active refresh token and reconnect to start OAuth again."""

        clear_active_credentials()
        try:
            if self.mcp_manager is not None and self._mcp_loop is not None:
                disconnect = asyncio.run_coroutine_threadsafe(
                    self.mcp_manager.disconnect_server("gmail"),
                    self._mcp_loop,
                )
                disconnect.result(timeout=30)

            auth_process = start_gmail_auth()

            def reconnect_after_auth():
                exit_code = auth_process.wait()
                if exit_code != 0 or self.mcp_manager is None or self.mcp_registry is None or self._mcp_loop is None:
                    return

                async def reconnect():
                    await self.mcp_manager.connect_server(create_gmail_config())
                    await self.mcp_registry.discover_server("gmail")

                future = asyncio.run_coroutine_threadsafe(reconnect(), self._mcp_loop)
                future.result(timeout=90)

            threading.Thread(
                target=reconnect_after_auth,
                name="gmail-auth-monitor",
                daemon=True,
            ).start()
            return "Google sign-in is opening now. Complete it in your browser; Gmail will reconnect automatically."
        except FileNotFoundError as error:
            return f"I could not start Gmail sign-in: {error}"
        except Exception as error:
            return f"Gmail re-authentication could not start: {error}"

    # ======================================================
    # MCP RESULT TEXT
    # ======================================================

    @staticmethod
    def _extract_text_from_content(
        content,
    ) -> str:
        """
        Extract text from MCP content items.
        """

        if not content:

            return ""

        texts = []

        for item in content:

            text = getattr(
                item,
                "text",
                None
            )

            if text:

                texts.append(
                    str(text)
                )

        return "\n".join(
            texts
        )

    # ======================================================
    # MCP RESULT FORMATTER
    # ======================================================

    @classmethod
    def format_mcp_result(
        cls,
        result,
    ) -> str:
        """
        Convert an MCP CallToolResult into readable text.
        """

        if result is None:

            return (
                "The MCP tool returned no result."
            )

        # --------------------------------------------------------
        # Error
        # --------------------------------------------------------

        if getattr(
            result,
            "is_error",
            False
        ):

            content = getattr(
                result,
                "content",
                None
            )

            text = cls._extract_text_from_content(
                content
            )

            if text:

                return text

            return (
                "The MCP tool returned an error."
            )

        # --------------------------------------------------------
        # Normal content
        # --------------------------------------------------------

        content = getattr(
            result,
            "content",
            None
        )

        text = cls._extract_text_from_content(
            content
        )

        if text:

            return text

        # --------------------------------------------------------
        # Structured content
        # --------------------------------------------------------

        structured = getattr(
            result,
            "structured_content",
            None
        )

        if structured:

            return str(
                structured
            )

        return str(
            result
        )

    # ======================================================
    # GMAIL RESULT HELPERS
    #
    # FIX: this entire block was previously missing from
    # VoiceAssistant. engine.py had this Gmail-specific
    # response processing, but engine.py is not the live
    # entry point - api/server.py + VoiceAssistant is. As a
    # result every Gmail action (read latest, count, who
    # emailed, etc.) fell through to the generic "speak the
    # raw MCP result" path, which is why JARVIS spoke raw
    # "ID: ... Subject: ... From: ... Date: ..." text out
    # loud instead of a real answer. Ported from engine.py
    # and adapted to speak through _speak_and_finish()
    # instead of printing via _print_response().
    # ======================================================

    @classmethod
    def _extract_gmail_messages(
        cls,
        result,
    ) -> list[dict]:

        text = cls.format_mcp_result(
            result
        )

        if not text:
            return []

        messages = []

        blocks = re.split(
            r"\n\s*\n",
            text.strip(),
        )

        for block in blocks:

            id_match = re.search(
                r"^\s*ID:\s*(.+)$",
                block,
                re.MULTILINE | re.IGNORECASE,
            )

            if not id_match:
                continue

            subject_match = re.search(
                r"^\s*Subject:\s*(.*)$",
                block,
                re.MULTILINE | re.IGNORECASE,
            )

            sender_match = re.search(
                r"^\s*From:\s*(.*)$",
                block,
                re.MULTILINE | re.IGNORECASE,
            )

            date_match = re.search(
                r"^\s*Date:\s*(.*)$",
                block,
                re.MULTILINE | re.IGNORECASE,
            )

            messages.append(
                {
                    "id": id_match.group(1).strip(),
                    "subject": (
                        subject_match.group(1).strip()
                        if subject_match
                        else ""
                    ),
                    "from": (
                        sender_match.group(1).strip()
                        if sender_match
                        else ""
                    ),
                    "date": (
                        date_match.group(1).strip()
                        if date_match
                        else ""
                    ),
                }
            )

        return messages

    @classmethod
    def _extract_first_gmail_message_id(
        cls,
        result,
    ):

        messages = cls._extract_gmail_messages(
            result
        )

        if not messages:
            return None

        return messages[0]["id"]

    @staticmethod
    def _extract_sender_name(
        sender: str,
    ) -> str:

        if not sender:
            return "Unknown sender"

        match = re.match(
            r'^"?([^"<]+?)"?\s*<[^>]+>$',
            sender.strip(),
        )

        if match:
            return match.group(1).strip()

        return sender.strip()

    @classmethod
    def _extract_unique_senders(
        cls,
        result,
    ):

        messages = cls._extract_gmail_messages(
            result
        )

        senders = []
        seen = set()

        for message in messages:

            sender = cls._extract_sender_name(
                message.get("from", "")
            )

            key = sender.lower()

            if key in seen:
                continue

            seen.add(key)
            senders.append(sender)

        return senders

    @classmethod
    def _summarize_gmail_inbox(
        cls,
        result,
    ):

        messages = cls._extract_gmail_messages(
            result
        )

        if not messages:
            return cls.format_mcp_result(
                result
            )

        if len(messages) == 1:

            message = messages[0]

            sender = cls._extract_sender_name(
                message.get("from", "")
            )

            subject = message.get(
                "subject", ""
            ).strip()

            if subject:

                return (
                    "You have 1 email from "
                    f"{sender}, with the subject "
                    f"'{subject}'."
                )

            return (
                f"You have 1 email from {sender}."
            )

        lines = [
            f"You have {len(messages)} emails."
        ]

        for message in messages[:10]:

            sender = cls._extract_sender_name(
                message.get("from", "")
            )

            subject = message.get(
                "subject", ""
            ).strip()

            if subject:

                lines.append(
                    f"- {sender}: {subject}"
                )

            else:

                lines.append(
                    f"- {sender}"
                )

        if len(messages) > 10:

            lines.append(
                f"- And {len(messages) - 10} more."
            )

        return "\n".join(lines)

    def _handle_gmail_read_first_result(
        self,
        search_result,
    ):

        message_id = (
            self._extract_first_gmail_message_id(
                search_result
            )
        )

        if not message_id:

            response = (
                "I couldn't find an email to read."
            )

            self._speak_and_finish(
                response
            )

            return response

        try:

            result = self.execute_mcp_tool(
                "gmail",
                "read_email",
                {
                    "messageId": message_id
                },
            )

        except Exception as error:

            response = (
                "I found the email, but "
                f"I couldn't read it: {error}"
            )

            self._speak_and_finish(
                response
            )

            return response

        response = self.format_mcp_result(
            result
        )

        self._speak_and_finish(
            response
        )

        return response

    def _handle_gmail_subject_first_result(self, search_result):
        messages = self._extract_gmail_messages(search_result)
        if not messages:
            response = "I couldn't find any emails."
        else:
            message = messages[0]
            sender = self._extract_sender_name(message.get("from", ""))
            subject = message.get("subject", "").strip() or "(no subject)"
            response = f"Your latest email is from {sender}. Subject: {subject}."
        self._speak_and_finish(response)
        return response

    def _handle_gmail_full_results(self, search_result):
        messages = self._extract_gmail_messages(search_result)[:10]
        if not messages:
            response = "I couldn't find any emails."
            self._speak_and_finish(response)
            return response

        bodies = []
        for message in messages:
            try:
                result = self.execute_mcp_tool(
                    "gmail",
                    "read_email",
                    {"messageId": message["id"]},
                )
                bodies.append(self.format_mcp_result(result))
            except Exception as error:
                bodies.append(f"I couldn't read the email from {message.get('from', 'unknown sender')}: {error}")
        response = "\n\n---\n\n".join(bodies)
        self._speak_and_finish(response)
        return response

    def _handle_gmail_count(
        self,
        result,
        label: str | None,
    ):
        """
        Speak a plain count instead of dumping message details -
        e.g. "You have 3 emails unread today." Falls back to a
        generic phrasing when no label was supplied.
        """

        messages = self._extract_gmail_messages(
            result
        )

        count = len(messages)

        label_phrase = (
            f" {label}" if label else ""
        )

        if count == 0:

            response = (
                f"You have no emails{label_phrase}."
            )

        elif count == 1:

            response = (
                f"You have 1 email{label_phrase}."
            )

        else:

            response = (
                f"You have {count} emails{label_phrase}."
            )

        self._speak_and_finish(
            response
        )

        return response

    def _handle_gmail_senders(
        self,
        result,
    ):

        senders = self._extract_unique_senders(
            result
        )

        if senders:

            response = (
                "Your recent emails are from "
                + ", ".join(senders)
                + "."
            )

        else:

            response = (
                "I couldn't find any email senders."
            )

        self._speak_and_finish(
            response
        )

        return response

    # ======================================================
    # MCP SEARCH RESULT HELPERS
    # ======================================================

    # Matches lines like:
    #
    #   1. "Born To Shine" by AP Dhillon (Album Name) - ID: 58f4twRnbZOOVUhMUpplJ4
    #
    # Title and artist are optional/quoted-or-not to tolerate
    # slightly different MCP server formatting.
    _SPOTIFY_RESULT_LINE = re.compile(
        r"""
        ^\s*\d+\.\s*
        "?(?P<title>[^"\n]+?)"?\s*
        (?:by\s+(?P<artist>[^(\n]+?))?\s*
        (?:\([^)]*\))?\s*
        -\s*ID:\s*(?P<id>[A-Za-z0-9]+)
        """,
        re.IGNORECASE | re.VERBOSE,
    )

    @classmethod
    def _extract_spotify_candidates(
        cls,
        result,
    ) -> list[dict]:
        """
        Parse a searchSpotify result into a list of candidate
        tracks, each with title, artist (if present), and id.
        """

        text = cls.format_mcp_result(
            result
        )

        if not text:

            return []

        candidates = []

        for line in text.splitlines():

            match = cls._SPOTIFY_RESULT_LINE.match(
                line
            )

            if not match:

                continue

            candidates.append(
                {
                    "title": (
                        match.group("title") or ""
                    ).strip(),

                    "artist": (
                        match.group("artist") or ""
                    ).strip(),

                    "id": match.group("id"),
                }
            )

        if candidates:

            return candidates

        # ------------------------------------------------------
        # Fallback: no structured lines matched. Grab every
        # "ID: XXXX" occurrence with no title/artist info, so
        # we can still fall back to "first result" behavior.
        # ------------------------------------------------------

        for match in re.finditer(
            r"\bID:\s*([A-Za-z0-9]+)",
            text,
            flags=re.IGNORECASE,
        ):

            candidates.append(
                {
                    "title": "",
                    "artist": "",
                    "id": match.group(1),
                }
            )

        if candidates:

            return candidates

        # ------------------------------------------------------
        # Last resort: bare spotify:track:XXXX URI.
        # ------------------------------------------------------

        uri_match = re.search(
            r"spotify:track:([A-Za-z0-9]+)",
            text,
            flags=re.IGNORECASE,
        )

        if uri_match:

            candidates.append(
                {
                    "title": "",
                    "artist": "",
                    "id": uri_match.group(1),
                }
            )

        return candidates

    @classmethod
    def _score_spotify_candidate(
        cls,
        query: str,
        candidate: dict,
    ) -> float:
        """
        Fuzzy-match a candidate against the spoken query.

        Title and artist are scored SEPARATELY and the higher
        of the two wins. This matters because:

            "play born to shine"
                -> should match on TITLE

            "play drake"
                -> should match on ARTIST (there's rarely a
                   song literally titled "Drake")

        Scoring only the combined "title artist" string (the
        old approach) made artist-only requests score badly
        against everything, which caused the fallback to
        "first result" - i.e. effectively random songs.

        Returns 0.0-1.0.
        """

        query_lower = query.strip().lower()

        title = (
            candidate.get("title", "") or ""
        ).strip().lower()

        artist = (
            candidate.get("artist", "") or ""
        ).strip().lower()

        title_score = (
            difflib.SequenceMatcher(
                None,
                query_lower,
                title,
            ).ratio()
            if title
            else 0.0
        )

        artist_score = (
            difflib.SequenceMatcher(
                None,
                query_lower,
                artist,
            ).ratio()
            if artist
            else 0.0
        )

        # Also check whether the query appears as a whole word
        # inside the artist name (handles "play drake" against
        # an artist field like "Drake" or "Drake, 21 Savage"
        # far more reliably than pure character-diff ratio,
        # since SequenceMatcher penalizes length differences
        # heavily).
        if artist and query_lower in artist:

            artist_score = max(
                artist_score,
                0.9,
            )

        if title and query_lower in title:

            title_score = max(
                title_score,
                0.9,
            )

        return max(
            title_score,
            artist_score,
        )

    @classmethod
    def _select_best_spotify_candidate(
        cls,
        result,
        query: str | None = None,
    ) -> dict | None:
        """
        Pick the search-result track that best matches what the
        user actually asked for, instead of blindly trusting
        Spotify's top-ranked result.

        Returns the full candidate dict (title/artist/id) so
        the caller can build a spoken response like
        "Playing Born To Shine by AP Dhillon" instead of ever
        reading a raw ID/URI out loud.

        Falls back to the first candidate when there's no query
        to compare against, or when none of the candidates score
        above SPOTIFY_MATCH_THRESHOLD (better to play something
        close than nothing).
        """

        candidates = cls._extract_spotify_candidates(
            result
        )

        if not candidates:

            return None

        if not query:

            return candidates[0]

        best_candidate = None

        best_score = -1.0

        for candidate in candidates:

            score = cls._score_spotify_candidate(
                query,
                candidate,
            )

            print(
                "[SPOTIFY] Candidate: "
                f"\"{candidate.get('title')}\" by "
                f"{candidate.get('artist')} "
                f"(score={score:.2f})"
            )

            if score > best_score:

                best_score = score

                best_candidate = candidate

        if (
            best_candidate is not None
            and best_score >= cls.SPOTIFY_MATCH_THRESHOLD
        ):

            print(
                "[SPOTIFY] Best match: "
                f"\"{best_candidate.get('title')}\" by "
                f"{best_candidate.get('artist')} "
                f"(score={best_score:.2f})"
            )

            return best_candidate

        print(
            "[SPOTIFY] No confident match "
            f"(best score={best_score:.2f}). "
            "Falling back to first result."
        )

        return candidates[0]

    # ======================================================
    # SPOTIFY URI
    # ======================================================

    @staticmethod
    def _spotify_track_uri(
        track_id: str,
    ) -> str:

        return (
            f"spotify:track:{track_id}"
        )

    # ======================================================
    # SPOTIFY DEVICE HANDLING
    # ======================================================

    def _get_spotify_devices_text(
        self,
    ) -> str:
        """
        Fetch and format the current Spotify device list.
        Returns an empty string on failure.
        """

        try:

            result = self.execute_mcp_tool(
                "spotify",
                "getAvailableDevices",
                {},
            )

        except Exception as error:

            print(
                "[SPOTIFY] getAvailableDevices failed: "
                f"{error}"
            )

            return ""

        return self.format_mcp_result(
            result
        )

    @staticmethod
    def _devices_text_indicates_none(
        text: str,
    ) -> bool:
        """
        Best-effort check for whether a device list response
        means "nothing is available right now".
        """

        if not text or not text.strip():

            return True

        lowered = text.lower()

        no_device_phrases = (
            "no device",
            "no active device",
            "no devices found",
            "no devices available",
            "0 device",
        )

        return any(
            phrase in lowered
            for phrase in no_device_phrases
        )

    def _launch_spotify_app(
        self,
    ) -> None:
        """
        Attempt to open the Spotify desktop app (or the user's
        default handler for the spotify: URI). Falls back to the
        web player if that isn't possible.

        This never raises - launch failures are logged and the
        caller decides how to proceed (e.g. tell the user to
        open Spotify manually).
        """

        print(
            "[SPOTIFY] No active device found. "
            "Attempting to launch Spotify..."
        )

        try:

            if sys.platform.startswith("win"):

                # Uses the spotify: URI, which the installed
                # desktop app (or Windows Store version)
                # registers as its protocol handler.
                os.startfile(  # noqa: S606 - Windows-only call
                    "spotify:"
                )

                return

            if sys.platform == "darwin":

                subprocess.Popen(
                    [
                        "open",
                        "-a",
                        "Spotify",
                    ]
                )

                return

            subprocess.Popen(
                [
                    "xdg-open",
                    "spotify:",
                ]
            )

        except Exception as error:

            print(
                "[SPOTIFY] Could not launch the Spotify "
                f"app: {error}"
            )

            # Fall back to the web player so playback still
            # has a chance of working.

            try:

                import webbrowser

                webbrowser.open(
                    "https://open.spotify.com"
                )

            except Exception as web_error:

                print(
                    "[SPOTIFY] Could not open the Spotify "
                    f"web player either: {web_error}"
                )

    def _ensure_spotify_active_device(
        self,
    ) -> bool:
        """
        Make sure at least one Spotify device is available
        before attempting playback.

        Returns True once a device appears to be available,
        False if none showed up after launching Spotify and
        polling for it.
        """

        devices_text = (
            self._get_spotify_devices_text()
        )

        if not self._devices_text_indicates_none(
            devices_text
        ):

            return True

        # --------------------------------------------------------
        # No device yet - try to launch Spotify and poll.
        #
        # Let the user know out loud (fire-and-forget, not
        # blocking) since a cold Spotify start plus Connect
        # device registration can take up to ~20+ seconds.
        # --------------------------------------------------------

        self._emit_response_chunk(
            "Opening Spotify for you, one moment..."
        )

        self._queue_speech(
            "Opening Spotify for you, one moment."
        )

        self._launch_spotify_app()

        for attempt in range(
            self.SPOTIFY_DEVICE_POLL_ATTEMPTS
        ):

            time.sleep(
                self.SPOTIFY_DEVICE_POLL_DELAY
            )

            devices_text = (
                self._get_spotify_devices_text()
            )

            if not self._devices_text_indicates_none(
                devices_text
            ):

                print(
                    "[SPOTIFY] Device became available "
                    f"after {attempt + 1} "
                    "poll(s)."
                )

                return True

        print(
            "[SPOTIFY] No device became available after "
            "launching Spotify."
        )

        return False

    # ======================================================
    # MCP COMMAND HANDLER
    # ======================================================

    def handle_mcp_tool_request(
        self,
        request: dict,
    ):
        """
        Execute an MCP request generated by CommandRouter, and
        speak the result through the normal TTS pipeline.

        Supports both:

            Normal one-step MCP calls

        and:

            Spotify multi-step calls
            (searchSpotify -> playMusic / addToQueue).
        """

        server_name = request.get(
            "server"
        )

        tool_name = request.get(
            "tool"
        )

        arguments = request.get(
            "arguments",
            {}
        )

        if arguments is None:

            arguments = {}

        print()
        print(
            "[MCP] Executing tool:"
        )

        print(
            f"[MCP] Server: {server_name}"
        )

        print(
            f"[MCP] Tool: {tool_name}"
        )

        print(
            f"[MCP] Arguments: {arguments}"
        )

        # ==================================================
        # VALIDATION
        # ==================================================

        if not server_name:

            response = (
                "[MCP] No MCP server was specified."
            )

            self._speak_and_finish(
                response
            )

            return response

        if not tool_name:

            response = (
                "[MCP] No MCP tool was specified."
            )

            self._speak_and_finish(
                response
            )

            return response

        if server_name == "spotify" and not spotify_is_set_up():

            self._speak_and_finish(
                SPOTIFY_NOT_SET_UP
            )

            return SPOTIFY_NOT_SET_UP

        # ==================================================
        # SPECIAL JARVIS ACTION
        # ==================================================

        jarvis_action = arguments.get(
            "_jarvis_action"
        )

        jarvis_label = arguments.get(
            "_jarvis_label"
        )

        # IMPORTANT:
        #
        # _jarvis_action / _jarvis_label are JARVIS metadata.
        #
        # They must NEVER be sent to the actual MCP tool
        # (Spotify, Gmail, or otherwise).

        clean_arguments = dict(
            arguments
        )

        clean_arguments.pop(
            "_jarvis_action",
            None,
        )

        clean_arguments.pop(
            "_jarvis_home",
            None,
        )

        clean_arguments.pop(
            "_jarvis_label",
            None,
        )

        if tool_name == "get_weather":
            clean_arguments = prepare_weather(clean_arguments)
            if isinstance(clean_arguments, str):
                self._speak_and_finish(clean_arguments)
                return clean_arguments

        # ==================================================
        # EXECUTE FIRST TOOL
        # ==================================================

        try:

            result = self.execute_mcp_tool(
                server_name,
                tool_name,
                clean_arguments,
            )

            if "invalid_grant" in self.format_mcp_result(result).lower():
                response = (
                    "Gmail authorization has expired or was revoked. "
                    "Say 'reauthenticate my Gmail' to sign in again."
                )
                self._speak_and_finish(response)
                return response

        except Exception as error:

            print()
            print(
                f"[MCP ERROR] {error}"
            )

            if "invalid_grant" in str(error).lower():
                response = (
                    "Gmail authorization has expired or was revoked. "
                    "Say 'reauthenticate my Gmail' to sign in again."
                )
            else:
                response = (
                    f"I couldn't execute "
                    f"{server_name}.{tool_name}: "
                    f"{error}"
                )

            self._speak_and_finish(
                response
            )

            return response

        print()
        print(
            "[MCP] Tool execution successful."
        )

        # ==================================================
        # MULTI-STEP SPOTIFY ACTION
        # ==================================================

        if (
            server_name == "spotify"
            and tool_name == "searchSpotify"
            and jarvis_action in (
                "play_first_result",
                "queue_first_result",
            )
        ):

            return self._handle_spotify_search_action(
                result,
                jarvis_action,
                query=clean_arguments.get(
                    "query"
                ),
            )

        # ==================================================
        # GMAIL ACTIONS
        #
        # FIX: previously missing entirely - every Gmail
        # response fell through to the generic branch below
        # and spoke the raw MCP result text.
        # ==================================================

        if (
            server_name == "gmail"
            and tool_name == "search_emails"
        ):

            if jarvis_action == "read_first_result":

                return self._handle_gmail_read_first_result(
                    result
                )

            if jarvis_action == "subject_first_result":
                return self._handle_gmail_subject_first_result(result)

            if jarvis_action == "read_full_results":
                return self._handle_gmail_full_results(result)

            if jarvis_action in (
                "summarize_results",
                "summarize_inbox",
                "subjects_results",
            ):

                response = self._summarize_gmail_inbox(
                    result
                )

                self._speak_and_finish(
                    response
                )

                return response

            if jarvis_action == "count":

                return self._handle_gmail_count(
                    result,
                    jarvis_label,
                )

            if jarvis_action == "senders":

                return self._handle_gmail_senders(
                    result
                )

        # ==================================================
        # NORMAL MCP RESPONSE
        # ==================================================

        response = self.format_mcp_result(
            result
        )

        self._speak_and_finish(
            response
        )

        return response

    # ======================================================
    # SPOTIFY SEARCH ACTION
    # ======================================================

    def _handle_spotify_search_action(
        self,
        search_result,
        action: str,
        query: str | None = None,
    ):
        """
        Continue a Spotify search into a playback/queue action.

        Supported actions:

            play_first_result
            queue_first_result

        `query` is the original spoken search text (e.g.
        "born to shine" or "drake"), used to pick the
        best-matching candidate out of the search results
        rather than blindly trusting whatever Spotify ranked
        first.
        """

        # --------------------------------------------------------
        # Pick the best-matching candidate
        # --------------------------------------------------------

        candidate = (
            self._select_best_spotify_candidate(
                search_result,
                query,
            )
        )

        if not candidate or not candidate.get("id"):

            print()
            print(
                "[SPOTIFY] No track ID found in search result."
            )

            response = (
                "I couldn't find a matching Spotify track."
            )

            self._speak_and_finish(
                response
            )

            return response

        track_id = candidate["id"]

        track_title = candidate.get("title") or ""

        track_artist = candidate.get("artist") or ""

        # --------------------------------------------------------
        # Build Spotify URI
        # --------------------------------------------------------

        track_uri = (
            self._spotify_track_uri(
                track_id
            )
        )

        print()
        print(
            "[SPOTIFY] Track selected: "
            f"\"{track_title}\" by {track_artist}"
        )

        print(
            f"[SPOTIFY] Track ID: {track_id}"
        )

        print(
            f"[SPOTIFY] URI: {track_uri}"
        )

        # --------------------------------------------------------
        # Human-readable label for spoken responses.
        #
        # We NEVER speak the raw ID/URI - if the search result
        # didn't include a parseable title, we fall back to a
        # generic phrase instead of reading out an ID.
        # --------------------------------------------------------

        if track_title and track_artist:

            track_label = (
                f"{track_title} by {track_artist}"
            )

        elif track_title:

            track_label = track_title

        else:

            track_label = None

        # ==================================================
        # PLAY
        # ==================================================

        if action == "play_first_result":

            next_tool = "playMusic"

            next_arguments = {
                "type": "track",
                "id": track_id,
            }

            print()
            print(
                "[SPOTIFY] Starting playback..."
            )

        # ==================================================
        # QUEUE
        # ==================================================

        elif action == "queue_first_result":

            next_tool = "addToQueue"

            next_arguments = {
                "uri": track_uri
            }

            print()
            print(
                "[SPOTIFY] Adding track to queue..."
            )

        else:

            response = (
                f"Unknown Spotify action: {action}"
            )

            self._speak_and_finish(
                response
            )

            return response

        # ==================================================
        # ENSURE AN ACTIVE DEVICE EXISTS
        #
        # playMusic / addToQueue both require an active
        # Spotify device. Instead of erroring out and asking
        # the user to open Spotify manually, try launching it
        # ourselves and wait for it to register.
        # ==================================================

        device_ready = (
            self._ensure_spotify_active_device()
        )

        if not device_ready:

            response = (
                "I opened Spotify, but it's still starting up. "
                "Give it a few seconds and ask me again."
            )

            self._speak_and_finish(
                response
            )

            return response

        # ==================================================
        # EXECUTE SECOND TOOL
        # ==================================================

        try:

            result = self.execute_mcp_tool(
                "spotify",
                next_tool,
                next_arguments,
            )

        except Exception as error:

            print()
            print(
                f"[SPOTIFY ERROR] {error}"
            )

            label = track_label or "that track"

            if action == "play_first_result":

                response = (
                    f"I found {label}, but I couldn't "
                    f"start playback: {error}"
                )

            else:

                response = (
                    f"I found {label}, but I couldn't "
                    f"add it to the queue: {error}"
                )

            self._speak_and_finish(
                response
            )

            return response

        print()
        print(
            f"[SPOTIFY] {next_tool} successful."
        )

        # ==================================================
        # RESPONSE
        #
        # Always built from the title/artist WE matched, never
        # from the raw MCP tool_response text - some Spotify
        # MCP servers echo the URI/ID back in that text, and
        # speaking that out loud is exactly the bug we're
        # fixing here.
        # ==================================================

        if action == "play_first_result":

            if track_label:

                response = f"Playing {track_label}."

            else:

                response = "Playing it now."

        else:

            if track_label:

                response = f"Added {track_label} to your queue."

            else:

                response = "Added it to your queue."

        self._speak_and_finish(
            response
        )

        return response

    # ======================================================
    # SPEAK + FINISH HELPER
    # ======================================================

    def _speak_and_finish(
        self,
        response,
    ):
        """
        Emit an MCP/command response to the GUI, queue it for
        TTS, and wait for playback to finish - matching how
        normal command responses are handled.
        """

        if self.interrupt_event.is_set():
            self._handle_interruption()
            return

        if not response:

            return

        response = str(response).strip()

        if not response:

            return

        print()
        print(
            f"JARVIS > {response}"
        )

        print()

        self._emit_response_chunk(
            response
        )

        # In parts, so that she starts after the first few words are ready
        # instead of after the whole answer.
        for part in self._speech_parts(response):
            self._queue_speech(part)

        self._finish_tts_session()

    # ======================================================
    # MCP SHUTDOWN
    # ======================================================

    def shutdown_mcp(self):
        """
        Shut down the MCP subsystem.

        Shutdown order:

            1. Signal lifecycle coroutine.
            2. Wait for disconnect.
            3. Wait for lifecycle completion.
            4. Stop event loop.
            5. Wait for thread.
            6. Clear state.
        """

        loop = self._mcp_loop

        if loop is None:

            return

        print(
            "[MCP] Shutting down MCP system..."
        )

        # --------------------------------------------------------
        # Signal shutdown
        # --------------------------------------------------------

        shutdown_event = (
            self._mcp_shutdown_event
        )

        if shutdown_event is not None:

            try:

                loop.call_soon_threadsafe(
                    shutdown_event.set
                )

            except Exception as error:

                print(
                    "[MCP] Shutdown signal error: "
                    f"{error}"
                )

        # --------------------------------------------------------
        # Wait for lifecycle
        # --------------------------------------------------------

        lifecycle_future = (
            self._mcp_lifecycle_future
        )

        if lifecycle_future is not None:

            try:

                lifecycle_future.result(
                    timeout=30
                )

            except Exception as error:

                print(
                    "[MCP] Lifecycle shutdown error: "
                    f"{error}"
                )

        # --------------------------------------------------------
        # Stop event loop
        # --------------------------------------------------------

        try:

            loop.call_soon_threadsafe(
                loop.stop
            )

        except Exception as error:

            print(
                "[MCP] Event loop stop error: "
                f"{error}"
            )

        # --------------------------------------------------------
        # Wait for thread
        # --------------------------------------------------------

        thread = self._mcp_thread

        if (
            thread is not None
            and thread.is_alive()
        ):

            thread.join(
                timeout=10
            )

        # --------------------------------------------------------
        # Clear state
        # --------------------------------------------------------

        self._mcp_loop = None
        self._mcp_thread = None

        self._mcp_ready.clear()
        self._mcp_initialized.clear()

        self._mcp_lifecycle_future = None
        self._mcp_shutdown_event = None
        self._mcp_initialization_error = None

        print(
            "[MCP] Async event loop stopped."
        )

        print(
            "[MCP] MCP system stopped."
        )

    # ======================================================
    # INTERRUPTION COMMAND FILTER
    # ======================================================

    @classmethod
    def _is_interrupt_command(
        cls,
        text,
    ):
        """
        Only accept short interruption commands.

        ACCEPT:

            jarvis
            stop
            jarvis stop
            stop jarvis

        REJECT:

            "hey jarvis can you tell me..."
            "I was talking about Jarvis..."
            long/random conversations
        """

        return InterruptionParser.is_interruption(text)

    # ======================================================
    # MICROPHONE DEVICE
    # ======================================================

    def _get_interrupt_device(self):

        # Looked up each time: its number changes when devices come and go.
        manager = getattr(self, "microphone", None)

        active = (
            find_microphone(manager) if manager else None
        ) or self.active_microphone

        if not isinstance(
            active,
            dict,
        ):

            return None

        if "index" in active:

            return active["index"]

        if "device" in active:

            return active["device"]

        return None

    # ======================================================
    # INTERRUPTION LISTENER
    # ======================================================

    def _create_interrupt_listener(self):

        try:

            settings = InterruptionSettings(
                **get_interruption_settings()
            )

        except Exception as error:

            print(f"[INTERRUPT] Using default settings: {error}")

            settings = InterruptionSettings()

        if self.interrupt_vad is None:

            # Separate from self.vad, which listen() uses.
            self.interrupt_vad = VoiceActivityDetector(
                VoiceActivityDetector.INTERRUPTION_NOISE_FLOOR_RMS
            )

        self.interrupt_vad.model.reset_states()

        return InterruptionListener(
            InterruptionDetector(
                self.interrupt_vad.speech_probability,
                lambda audio: self.stt.recognize_quickly(
                    audio,
                    expected="April, stop. Wait.",
                ),
                self.echo_canceller,
                settings,
            ),
            self._get_interrupt_device(),
        )

    def _barge_in_worker(
        self,
        listener,
    ):
        """Stop April when the user talks over her."""

        def active():

            return (
                self.interrupt_thread
                is threading.current_thread()
                and not self.interrupt_listener_stop.is_set()
                and not self.tts_shutdown.is_set()
                and not self.interrupt_event.is_set()
            )

        try:

            heard = listener.run(active)

        except Exception as error:

            print(f"[INTERRUPT] Listener error: {error}")

            return

        if heard:

            print(f"[INTERRUPT] 🛑 Stopped by: {heard}")

            self.interrupt_event.set()

            self.response_cancelled.set()

            self._stop_audio_now()

    def _interrupt_listener_worker(
        self,
    ):
        """Used while an overheard callback is set, see speak_and_wait()."""

        print(
            "[INTERRUPT] Listener started."
        )

        audio_buffer = []

        started_at = (
            time.monotonic()
        )

        last_transcription = (
            time.monotonic()
        )

        # Fixed for this thread's lifetime, so it still applies to audio
        # transcribed just after playback ends.
        overheard = self.overheard_callback

        def callback(
            indata,
            frames,
            callback_time,
            status,
        ):

            if (
                self.interrupt_listener_stop
                .is_set()
                and not overheard
            ):

                raise sd.CallbackStop

            audio_buffer.append(
                np.asarray(
                    indata[:, 0],
                    dtype=np.float32,
                ).copy()
            )

        try:

            with microphone_stream(lambda: dict(
                samplerate=(
                    self.INTERRUPT_SAMPLE_RATE
                ),
                channels=(
                    self.INTERRUPT_CHANNELS
                ),
                dtype="float32",
                blocksize=(
                    self.INTERRUPT_BLOCK_SIZE
                ),
                device=self._get_interrupt_device(),
                callback=callback,
            )):

                while (
                    not self.interrupt_listener_stop
                    .is_set()
                    and not self.tts_shutdown.is_set()
                    and not self.interrupt_event.is_set()
                ):

                    time.sleep(0.05)

                    # Give audio playback time to begin.
                    if (
                        time.monotonic()
                        - started_at
                        < self.INTERRUPT_START_DELAY
                    ):

                        continue

                    # Don't transcribe constantly.
                    if (
                        time.monotonic()
                        - last_transcription
                        < self.INTERRUPT_TRANSCRIBE_SECONDS
                    ):

                        continue

                    if not audio_buffer:

                        continue

                    samples = np.concatenate(
                        audio_buffer
                    )

                    if overheard:

                        # Keep recent audio, so a word that falls on a
                        # boundary is heard whole the next time.
                        del audio_buffer[
                            :-(
                                self.OVERHEARD_WINDOW_SECONDS
                                * self.INTERRUPT_SAMPLE_RATE
                                // self.INTERRUPT_BLOCK_SIZE
                            )
                        ]

                    else:

                        audio_buffer.clear()

                    last_transcription = (
                        time.monotonic()
                    )

                    # Too little audio.
                    if len(samples) < 2400:

                        continue

                    try:

                        text = (
                            self.stt.transcribe(
                                samples
                            )
                        )

                    except Exception as error:

                        print(
                            "[INTERRUPT STT ERROR] "
                            f"{error}"
                        )

                        continue

                    if not text:

                        continue

                    text = (
                        str(text)
                        .strip()
                    )

                    print(
                        f"[INTERRUPT] Heard: "
                        f"{text}"
                    )

                    handled = bool(
                        overheard
                        and overheard(text)
                    )

                    # Transcription can finish after this playback ended.
                    # A late result must not mute the next response.
                    if (
                        self.interrupt_listener_stop.is_set()
                        or self.interrupt_thread
                        is not threading.current_thread()
                    ):

                        if handled:

                            overheard = None

                        break

                    if handled or self._is_interrupt_command(
                        text
                    ):

                        overheard = None

                        print()
                        print(
                            "=" * 60
                        )
                        print(
                            "[INTERRUPT] "
                            "🛑 INTERRUPTION DETECTED"
                        )
                        print(
                            "=" * 60
                        )

                        self.interrupt_event.set()

                        self.response_cancelled.set()

                        # Immediately kill current Windows audio.
                        self._stop_audio_now()

                        break

                if overheard and not self.tts_shutdown.is_set():

                    time.sleep(self.OVERHEARD_TAIL_SECONDS)

            # Words spoken over the very end are still in the buffer.
            if overheard and audio_buffer:

                samples = np.concatenate(
                    audio_buffer
                )

                if len(samples) >= 2400:

                    text = str(
                        self.stt.transcribe(samples)
                        or ""
                    ).strip()

                    if text:

                        overheard(text)

        except Exception as error:

            print(
                "[INTERRUPT] Listener error: "
                f"{error}"
            )

        finally:

            print(
                "[INTERRUPT] Listener exited."
            )

    # ======================================================
    # START INTERRUPTION LISTENER
    # ======================================================

    def _start_interrupt_listener(
        self,
    ):

        if (
            self.interrupt_thread
            and self.interrupt_thread.is_alive()
        ):

            return

        # interrupt_event is not cleared here: that could undo a stop that
        # arrived at this very moment. process() and speak_and_wait() clear it.
        self.interrupt_listener_stop.clear()

        self.interrupt_listener = None

        target, arguments = self._interrupt_listener_worker, ()

        if self.overheard_callback is None:

            self.interrupt_listener = self._create_interrupt_listener()

            target = self._barge_in_worker

            arguments = (self.interrupt_listener,)

        self.interrupt_thread = (
            threading.Thread(
                target=target,
                args=arguments,
                name="JARVIS-Interrupt-Listener",
                daemon=True,
            )
        )

        self.interrupt_thread.start()

    # ======================================================
    # STOP INTERRUPTION LISTENER
    # ======================================================

    def _stop_interrupt_listener(
        self,
    ):

        self.interrupt_listener_stop.set()

        thread = self.interrupt_thread

        if (
            thread
            and thread.is_alive()
        ):

            thread.join(
                timeout=0.5
            )

        self.interrupt_thread = None

        self.interrupt_listener = None

    # ======================================================
    # IMMEDIATE AUDIO STOP
    # ======================================================

    def _stop_audio_now(
        self,
    ):

        try:

            winsound.PlaySound(
                None,
                winsound.SND_PURGE,
            )

        except Exception as error:

            print(
                "[TTS] Audio stop warning: "
                f"{error}"
            )

        # TextToSpeech.stop() is also called in case a
        # future provider implements its own stop mechanism.

        try:

            self.tts.stop()

        except Exception:

            pass

    # ======================================================
    # CLEAR TTS QUEUES
    # ======================================================

    def _clear_tts_queues(
        self,
    ):

        # --------------------------------------------------
        # SYNTHESIS QUEUE
        # --------------------------------------------------

        while True:

            try:

                self.synthesis_queue.get_nowait()

                self.synthesis_queue.task_done()

            except queue.Empty:

                break

        # --------------------------------------------------
        # PENDING AUDIO
        #
        # FIX: this used to only clear pending_audio without
        # touching next_playback_id/playback_finished_id. The
        # playback worker waits on
        # "while next_playback_id not in pending_audio", so if
        # we wipe pending_audio but leave next_playback_id
        # pointing at a chunk ID that will now NEVER be
        # produced (its synthesis was just discarded), the
        # playback worker hangs forever waiting for it - and
        # since _finish_tts_session() blocks the whole
        # process()/voice_worker loop waiting on playback
        # progress, this froze JARVIS completely after any
        # interruption ("stop jarvis"), requiring a restart.
        #
        # Fast-forwarding both counters to next_speech_id (the
        # next ID that WILL actually be used) keeps them in
        # sync with reality instead of pointing at a chunk that
        # no longer exists.
        # --------------------------------------------------

        with self.playback_condition:

            files = list(
                self.pending_audio.values()
            )

            self.pending_audio.clear()

            self.spoken_texts.clear()

            self.next_playback_id = (
                self.next_speech_id
            )

            self.playback_finished_id = (
                self.next_speech_id - 1
            )

            self.playback_condition.notify_all()

        # --------------------------------------------------
        # CLEANUP
        # --------------------------------------------------

        for audio_file in files:

            if not audio_file:

                continue

            try:

                self.tts.cleanup(
                    audio_file
                )

            except Exception:

                pass

    # ======================================================
    # HANDLE INTERRUPTION
    # ======================================================

    def _handle_interruption(
        self,
    ):

        if not self.interrupt_event.is_set():

            return False

        print()
        print("=" * 60)
        print(
            "[VOICE] JARVIS RESPONSE INTERRUPTED"
        )
        print("=" * 60)

        self.response_cancelled.set()

        # Stop speaker immediately.
        self._stop_audio_now()

        # Stop microphone interruption worker.
        self._stop_interrupt_listener()

        # Throw away future audio.
        self._clear_tts_queues()

        self.speaking.clear()

        try:
            self.capture.reset()
        except Exception:
            pass

        with self.playback_condition:

            self.playback_finished_id = (
                self.next_speech_id - 1
            )

            self.playback_condition.notify_all()

        print(
            "[VOICE] Ready for next command."
        )

        return True

    # ======================================================
    # SYNTHESIS WORKER
    # ======================================================

    def _synthesis_worker(
        self,
    ):

        print(
            "[TTS] Synthesis worker ready: "
            f"{threading.current_thread().name}"
        )

        while not self.tts_shutdown.is_set():

            try:

                item = (
                    self.synthesis_queue.get(
                        timeout=0.1
                    )
                )

            except queue.Empty:

                continue

            if item is None:

                self.synthesis_queue.task_done()

                break

            speech_id, text = item

            self.spoken_texts[speech_id] = text

            audio_file = None

            try:

                if self.interrupt_event.is_set():

                    continue

                print()
                print(
                    f"[TTS] Synthesizing "
                    f"#{speech_id}: "
                    f"{text}"
                )

                audio_file = (
                    self.tts.synthesize(
                        text
                    )
                )

                if (
                    self.interrupt_event.is_set()
                ):

                    if audio_file:

                        try:

                            self.tts.cleanup(
                                audio_file
                            )

                        except Exception:

                            pass

                    continue

                with self.playback_condition:

                    self.pending_audio[
                        speech_id
                    ] = audio_file

                    self.playback_condition.notify_all()

            except Exception as error:

                print()
                print(
                    "[TTS SYNTHESIS ERROR] "
                    f"#{speech_id}: "
                    f"{error}"
                )

                with self.playback_condition:

                    self.pending_audio[
                        speech_id
                    ] = None

                    self.playback_condition.notify_all()

            finally:

                self.synthesis_queue.task_done()

    # ======================================================
    # WAV DURATION
    # ======================================================

    @staticmethod
    def _wav_duration(
        filename,
    ):

        try:

            with wave.open(
                filename,
                "rb",
            ) as wav:

                frames = wav.getnframes()

                rate = wav.getframerate()

                if rate <= 0:

                    return 0.0

                return (
                    frames / float(rate)
                )

        except Exception:

            return 0.0

    def _tell_interrupt_listener(
        self,
        audio_file,
        text,
    ):
        """Announce what is about to play, so April ignores her own voice."""

        listener = self.interrupt_listener

        if listener is None:

            return

        try:

            listener.april_plays(
                read_wav(audio_file),
                text,
            )

        except Exception as error:

            print(f"[INTERRUPT] Could not read April's audio: {error}")

    # ======================================================
    # PLAYBACK WORKER
    # ======================================================

    def _playback_worker(
        self,
    ):

        print(
            "[TTS] Playback worker ready."
        )

        while not self.tts_shutdown.is_set():

            with self.playback_condition:

                while (
                    self.next_playback_id
                    not in self.pending_audio
                    and not self.tts_shutdown.is_set()
                ):

                    self.playback_condition.wait(
                        timeout=0.05
                    )

                if self.tts_shutdown.is_set():

                    break

                current_id = (
                    self.next_playback_id
                )

                audio_file = (
                    self.pending_audio.pop(
                        current_id
                    )
                )

                self.next_playback_id += 1

            text = self.spoken_texts.pop(
                current_id,
                "",
            )

            if (
                self.interrupt_event.is_set()
            ):

                if audio_file:

                    try:

                        self.tts.cleanup(
                            audio_file
                        )

                    except Exception:

                        pass

                with self.playback_condition:

                    self.playback_finished_id = max(
                        self.playback_finished_id,
                        current_id,
                    )

                    self.playback_condition.notify_all()

                continue

            if audio_file:

                self.speaking.set()

                self._start_interrupt_listener()

                duration = (
                    self._wav_duration(
                        audio_file
                    )
                )

                self._tell_interrupt_listener(
                    audio_file,
                    text,
                )

                try:

                    print()
                    print(
                        f"[TTS] ▶ Playing "
                        f"chunk #{current_id}"
                    )

                    # NON-BLOCKING playback.
                    #
                    # This is the critical difference from:
                    #
                    # winsound.PlaySound(filename, SND_FILENAME)
                    #
                    winsound.PlaySound(
                        audio_file,
                        winsound.SND_FILENAME
                        | winsound.SND_ASYNC,
                    )

                    # Wait for the WAV to finish, but remain
                    # interruptible the entire time.

                    deadline = (
                        time.monotonic()
                        + duration
                        + 0.05
                    )

                    while (
                        time.monotonic()
                        < deadline
                    ):

                        if (
                            self.interrupt_event.is_set()
                        ):

                            self._stop_audio_now()

                            break

                        time.sleep(
                            0.01
                        )

                except Exception as error:

                    print(
                        "[TTS PLAYBACK ERROR] "
                        f"#{current_id}: "
                        f"{error}"
                    )

                finally:

                    try:

                        self.tts.cleanup(
                            audio_file
                        )

                    except Exception:

                        pass

            else:

                print(
                    f"[TTS] Chunk #{current_id} "
                    "contained no audio."
                )

            with self.playback_condition:

                self.playback_finished_id = max(
                    self.playback_finished_id,
                    current_id,
                )

                self.playback_condition.notify_all()

        print(
            "[TTS] Playback worker stopped."
        )

    # ======================================================
    # QUEUE SPEECH
    # ======================================================

    @classmethod
    def _expand_contractions(
        cls,
        text: str,
    ) -> str:

        # ----------------------------------------------------
        # FIX: LLMs (Groq/Gemini/Ollama) almost always generate
        # curly/typographic apostrophes ('  U+2019, sometimes
        # '  U+2018) rather than the plain ASCII apostrophe (')
        # used in _CONTRACTIONS/_CONTRACTION_PATTERN above. The
        # previous version of this method never normalized that,
        # so "you'd" as actually written by the model (with a
        # curly apostrophe) silently failed to match the regex
        # at all, and the mispronunciation this was supposed to
        # fix never actually got touched. Normalizing both curly
        # marks to a straight apostrophe before matching is what
        # makes the expansion actually fire on real model output.
        # ----------------------------------------------------

        text = text.replace(
            "\u2019",
            "'",
        )

        text = text.replace(
            "\u2018",
            "'",
        )

        def _replace(match):

            word = match.group(0)

            expansion = cls._CONTRACTIONS.get(
                word.lower()
            )

            if expansion is None:

                return word

            if word[:1].isupper():

                expansion = (
                    expansion[:1].upper()
                    + expansion[1:]
                )

            return expansion

        return cls._CONTRACTION_PATTERN.sub(
            _replace,
            text,
        )

    def _queue_speech(
        self,
        text,
    ):

        if not text:

            return None

        text = str(text).strip()

        if not text:

            return None

        text = self._expand_contractions(
            text
        )

        try:

            formatted = (
                self.speech_formatter.format(
                    text
                )
            )

        except Exception as error:

            print(
                f"[TTS FORMAT ERROR] "
                f"{error}"
            )

            formatted = text

        if not formatted:

            return None

        speech_id = (
            self.next_speech_id
        )

        self.next_speech_id += 1

        print()
        print(
            f"[TTS] Queueing #{speech_id}: "
            f"{formatted}"
        )

        self.synthesis_queue.put(
            (
                speech_id,
                formatted,
            )
        )

        return speech_id

    # ======================================================
    # WORD HELPERS
    # ======================================================

    @staticmethod
    def _word_matches(
        text,
    ):

        return list(
            re.finditer(
                r"\S+",
                text,
            )
        )

    # ======================================================
    # FIRST CHUNK
    # ======================================================

    def _extract_first_tts_chunk(
        self,
        text,
    ):

        matches = (
            self._word_matches(
                text
            )
        )

        if (
            len(matches)
            < self.FIRST_TTS_WORDS
        ):

            return None, text

        end = (
            matches[
                self.FIRST_TTS_WORDS - 1
            ].end()
        )

        return (
            text[:end].strip(),
            text[end:],
        )

    # ======================================================
    # SENTENCE
    # ======================================================

    def _extract_sentence(
        self,
        text,
    ):

        boundaries = (
            ". ",
            "? ",
            "! ",
            ".\n",
            "?\n",
            "!\n",
        )

        sentence_end = -1

        for marker in boundaries:

            position = (
                text.find(
                    marker
                )
            )

            if position == -1:

                continue

            end_position = (
                position
                + len(marker)
            )

            if (
                sentence_end == -1
                or end_position
                < sentence_end
            ):

                sentence_end = (
                    end_position
                )

        if sentence_end == -1:

            return None, text

        return (
            text[
                :sentence_end
            ].strip(),

            text[
                sentence_end:
            ],
        )

    # ======================================================
    # WORD CHUNK
    # ======================================================

    def _extract_word_chunk(
        self,
        text,
    ):

        matches = (
            self._word_matches(
                text
            )
        )

        if (
            len(matches)
            < self.FOLLOWUP_MIN_WORDS
        ):

            return None, text

        if (
            len(matches)
            <= self.FOLLOWUP_TARGET_WORDS - 1
        ):

            return None, text

        end = (
            matches[
                self.FOLLOWUP_TARGET_WORDS - 1
            ].end()
        )

        return (
            text[:end].strip(),
            text[end:],
        )

    # ======================================================
    # STREAMING TTS
    # ======================================================

    def _queue_response_speech(
        self,
        speech_buffer,
    ):

        remaining = speech_buffer

        while True:

            if (
                self.interrupt_event.is_set()
            ):

                return ""

            if not remaining.strip():

                return ""

            # --------------------------------------------------
            # FIRST CHUNK
            # --------------------------------------------------

            if not self.stream_tts_started:

                matches = (
                    self._word_matches(
                        remaining
                    )
                )

                # Prefer a complete sentence so TTS does not pause between
                # arbitrary streaming fragments.
                sentence_piece, sentence_remaining = self._extract_sentence(
                    remaining
                )
                if sentence_piece and len(matches) >= self.MIN_FIRST_TTS_WORDS:
                    self._queue_speech(sentence_piece)
                    self.stream_tts_started = True
                    return self._queue_response_speech(sentence_remaining)

                if (
                    len(matches)
                    < self.MIN_FIRST_TTS_WORDS
                ):

                    return remaining

                if (
                    len(matches)
                    >= self.FIRST_TTS_WORDS
                ):

                    speech_piece, new_remaining = (
                        self._extract_first_tts_chunk(
                            remaining
                        )
                    )

                    if speech_piece:

                        print()
                        print(
                            "[TTS] ⚡ Fast first chunk:"
                        )
                        print(
                            speech_piece
                        )

                        self._queue_speech(
                            speech_piece
                        )

                        self.stream_tts_started = (
                            True
                        )

                        remaining = (
                            new_remaining
                        )

                        continue

                return remaining

            # --------------------------------------------------
            # SENTENCE
            # --------------------------------------------------

            speech_piece, new_remaining = (
                self._extract_sentence(
                    remaining
                )
            )

            if speech_piece:

                self._queue_speech(
                    speech_piece
                )

                remaining = (
                    new_remaining
                )

                continue

            # --------------------------------------------------
            # NATURAL WORD CHUNK
            # --------------------------------------------------

            speech_piece, new_remaining = (
                self._extract_word_chunk(
                    remaining
                )
            )

            if speech_piece:

                self._queue_speech(
                    speech_piece
                )

                remaining = (
                    new_remaining
                )

                continue

            return remaining

    # ======================================================
    # SPEECH PARTS
    # ======================================================

    @staticmethod
    def _speech_parts(text):
        """Split a finished reply at its pauses.

        A part can only be played once all of it is synthesized, so the first
        is short, and each next one is ready before the one before it ends.
        """

        parts, longest, enough = [], 60, 12
        for piece in re.split(r"(?<=[.!?:;,])\s+|\n+", str(text)):
            if not piece.strip():
                continue
            # Only a part that gets too long may end at a comma.
            if not parts or len(parts[-1]) + len(piece) >= longest or (
                len(parts[-1]) >= enough and parts[-1][-1] != ","
            ):
                parts.append(piece)
                if len(parts) > 1:
                    longest = min(100, 25 * len(parts))
                    enough = longest // 2
            else:
                parts[-1] += f" {piece}"
        return parts

    # ======================================================
    # FINISH TTS
    # ======================================================

    def _finish_tts_session(
        self,
    ):

        target_id = (
            self.next_speech_id - 1
        )

        if target_id < 0:

            return

        if (
            self.interrupt_event.is_set()
        ):

            self._handle_interruption()

            return

        print()
        print(
            "[TTS] Waiting for final audio "
            f"#{target_id}..."
        )

        with self.playback_condition:

            while (
                self.playback_finished_id
                < target_id
                and not self.tts_shutdown.is_set()
                and not self.interrupt_event.is_set()
            ):

                # A chunk can be thrown away by an interruption that is
                # already over. Nobody will deliver it, so without this
                # April would wait for it forever.
                if (
                    self.synthesis_queue.unfinished_tasks == 0
                    and self.next_playback_id <= target_id
                    and self.next_playback_id
                    not in self.pending_audio
                ):

                    self.pending_audio[
                        self.next_playback_id
                    ] = None

                    self.playback_condition.notify_all()

                self.playback_condition.wait(
                    timeout=0.05
                )

        if (
            self.interrupt_event.is_set()
        ):

            self._handle_interruption()

        else:

            self._stop_interrupt_listener()

            self.speaking.clear()

            print(
                "[TTS] Complete response audio finished."
            )

    # ======================================================
    # LISTEN
    # ======================================================

    def _is_english(self, speech):
        """True, False, or None when unsure. True if it can't be checked."""

        try:

            if not get_speech_settings()["english_only"]:

                return True

            return self.stt.is_english(speech)

        except Exception as error:

            print(f"[STT] Could not check the language: {error}")

            return True

    def last_speech_was_foreign(self):
        """Whether the latest recording was clearly not English."""

        speech = self.last_speech

        return speech is not None and self._is_english(speech) is False

    def listen(
        self,
        should_abort=None,
        must_abort=None,
        local_only=False,
    ):
        """Wait for speech and return its text.

        local_only keeps the recording on this PC. Use it whenever the
        user may not be talking to April, such as while she sleeps.
        """

        print()
        print("=" * 60)
        print("[VOICE] LISTENING")
        print("=" * 60)

        try:

            speech = (
                self.capture.listen(
                    should_abort,
                    must_abort,
                )
            )

        except Exception as error:

            print(
                "[VOICE ERROR] "
                "Speech capture failed: "
                f"{error}"
            )

            raise

        if speech is None:

            return None

        if len(speech) == 0:

            return None

        print(
            "[VOICE] Captured "
            f"{len(speech)} samples "
            f"({len(speech) / 16000:.2f} seconds)"
        )

        self.last_speech = speech

        options = {}

        if not local_only:

            # Checked here first, so other languages never leave this PC.
            english = self._is_english(speech)

            if english is False:

                print("[STT] Ignored, not English.")

                return None

            if english is None:

                options["check_language"] = True

        print()
        print(
            "[STT] Transcribing..."
        )

        try:

            text = (
                (
                    self.stt
                    if local_only
                    else self.command_stt
                ).transcribe(
                    speech,
                    **options,
                )
            )

        except Exception as error:

            print(
                f"[STT ERROR] {error}"
            )

            raise

        if text is None:

            return None

        text = str(text).strip()

        if not text:

            return None

        print()
        print("=" * 60)
        print("[YOU]")
        print(text)
        print("=" * 60)

        return text

    # ======================================================
    # PROCESS
    # ======================================================

    def process(
        self,
        message,
    ):

        if not message:

            return None

        message = (
            str(message)
            .strip()
        )

        if not message:

            return None

        checkins.touch()

        # "Stop asking me questions" is a setting, not "stop talking".
        if (
            InterruptionParser.is_interruption(message)
            and not IntentParser.is_memory_setting(message)
        ):
            self.interrupt_event.set()
            self.response_cancelled.set()
            pc_agent.stop()
            self._handle_interruption()
            return None

        self.processing = True

        self.interrupt_event.clear()

        self.response_cancelled.clear()

        # Listen during model/tool work too, not only after playback starts.
        self._start_interrupt_listener()

        self._private_turn = False
        self._chat_turn = False

        try:
            result = self._process_internal(
                message
            )
            # Security targets and results stay out of the history, because the
            # history is sent to the AI provider.
            if result and not self._private_turn:
                self.conversation_memory.add_user_message(message)
                self.conversation_memory.add_assistant_message(result)
            # Only ordinary conversation is learned from. An interrupted
            # answer doesn't make what the user said less true.
            if self._chat_turn and not self._private_turn:
                personal.record(message, result)
            return result

        finally:

            self.processing = False
            self._stop_interrupt_listener()
            checkins.touch()

    def _answer_about_files(self, message):

        # What a file says stays out of the AI's chat history.
        self._private_turn = True

        response = attachments.ask(
            message,
            self.provider_manager,
            spoken=True,
        )

        if self.interrupt_event.is_set():
            self._handle_interruption()
            return None

        self._emit_response_chunk(response)
        for part in self._speech_parts(response):
            self._queue_speech(part)
        self._finish_tts_session()
        return response

    # ======================================================
    # INTERNAL PROCESS
    # ======================================================

    def _process_internal(
        self,
        message,
    ):

        print()
        print("=" * 60)
        print("[JARVIS] Processing")
        print(f"[JARVIS] {hide_groq_keys(message)}")
        print("=" * 60)

        # ==================================================
        # EXIT
        # ==================================================

        if message.lower() in (
            "exit",
            "quit",
            "goodbye jarvis",
            "shutdown jarvis",
        ):

            response = (
                "Goodbye, sir."
            )

            self._emit_response_chunk(
                response
            )

            self._queue_speech(
                response
            )

            self._finish_tts_session()

            self.running = False

            return response

        # ==================================================
        # ATTACHED FILES
        # ==================================================

        if attachments.is_about_files(message):
            return self._answer_about_files(message)

        # ==================================================
        # INTENT
        # ==================================================

        intent = (
            self.intent_parser.parse(
                message
            )
        )

        print(
            f"[INTENT] {intent.intent}"
        )

        # Local account actions must be handled before the command router or
        # language model; otherwise the model explains OAuth instead of doing
        # the re-authentication itself.
        if intent.intent == "local_action":
            entities = intent.entities or {}
            action = entities.get("action")
            arguments = entities.get("arguments", {})
            if not isinstance(arguments, dict):
                arguments = {}

            if is_groq_key_action(action):
                # The message may contain a key.
                self._private_turn = True
                response = handle_groq_key_action(
                    action, arguments, self.provider_manager
                )
            elif is_security_action(action):
                self._private_turn = True
                response = handle_security_action(action, arguments)
            elif is_calendar_action(action):
                # Private, and invitations hold text other people wrote.
                self._private_turn = True
                response = handle_calendar_action(action, arguments)
            elif is_weather_action(action):
                # Where the user lives is private.
                self._private_turn = True
                response = handle_weather_action(action, arguments)
            elif is_updates_action(action):
                # Private too, and senders choose their own names.
                self._private_turn = True
                response = handle_updates_action(action)
            elif is_creation_action(action):
                # It may be made from an attached file.
                self._private_turn = bool(arguments.get("source"))
                waiting = starting_words(arguments) if action == "create_media" else ""
                if waiting:
                    self._emit_response_chunk(waiting + "\n\n")
                    self._queue_speech(waiting)
                response = handle_creation_action(
                    action, arguments, self.provider_manager,
                    self.conversation_memory.get_messages(), self.interrupt_event.is_set,
                )
                if self.interrupt_event.is_set():
                    self._handle_interruption()
                    return None
            elif is_pc_action(action):
                # What was on the screen stays out of the AI's chat history.
                self._private_turn = True
                response = handle_pc_action(
                    action, arguments, self.interrupt_event.is_set
                )
            elif action == "switch_gmail_account":
                response = self.switch_gmail_account(
                    str(arguments.get("account", ""))
                )
            elif action == "reauthenticate_gmail":
                response = self.reauthenticate_gmail()
            elif action == "launch_application":
                response = open_app_or_site(
                    str(arguments.get("name", "")),
                    str(arguments.get("kind", "any")),
                )
            elif action == "list_gmail_accounts":
                from config.gmail_accounts import account_names, active_account
                response = (
                    f"Gmail accounts: {', '.join(account_names())}. "
                    f"Active account: {active_account()}."
                )
            elif action == "create_reminder":
                response = self.create_reminder(
                    str(arguments.get("due_at", "")),
                    str(arguments.get("message", "Your reminder")),
                    bool(arguments.get("email", False)),
                )
            elif action == "list_reminders":
                pending = self.reminder_scheduler.list_pending()
                if not pending:
                    response = "You have no pending reminders."
                else:
                    response = "Pending reminders: " + "; ".join(
                        f"{item['id']} at {item['due_at']}: {item['message']}"
                        for item in pending
                    )
            elif action == "get_humor":
                response = f"My humor level is {get_humor_level()} percent."
            elif action == "set_humor":
                level = arguments.get("level")
                if level is None:
                    current = get_humor_level()
                    level = max(0, min(100, current + (10 if arguments.get("direction") == "increase" else -10)))
                level = set_humor_level(level)
                response = f"My humor level is now {level} percent."
            else:
                response = None

            if response is not None:
                self._emit_response_chunk(response)
                for part in self._speech_parts(response):
                    self._queue_speech(part)
                self._finish_tts_session()
                return response

        # Replies that quote a web page stay out of the AI's chat history.
        if intent.intent == "mcp_tool":
            entities = intent.entities or {}
            if is_web_action(
                entities.get("server"), entities.get("tool")
            ) and shows_page_text(
                entities.get("tool"), entities.get("arguments")
            ):
                self._private_turn = True
            # So does weather that shows where the user lives.
            if (entities.get("arguments") or {}).get("_jarvis_home"):
                self._private_turn = True

        # ==================================================
        # COMMAND ROUTER
        # ==================================================

        try:

            handled, command_response = (
                self.command_router.process(
                    intent
                )
            )

        except Exception as error:

            print(
                f"[COMMAND ERROR] "
                f"{error}"
            )

            handled = False

            command_response = None

        # ==================================================
        # MCP TOOL CALL
        # ==================================================

        if (
            handled
            and isinstance(
                command_response,
                dict,
            )
            and command_response.get(
                "type"
            ) == "mcp_tool_call"
        ):

            return self.handle_mcp_tool_request(
                command_response
            )

        # ==================================================
        # INTERNAL COMMAND
        # ==================================================

        if handled:

            if command_response:

                if self.interrupt_event.is_set():
                    self._handle_interruption()
                    return None

                response = (
                    str(
                        command_response
                    ).strip()
                )

                if response.startswith(
                    BROWSER_NAVIGATION_PREFIX
                ):
                    # Keep the URL marker available to the GUI so it can
                    # navigate its own browser tab, but never send that
                    # internal protocol text to speech.
                    self._emit_response_chunk(response)
                    spoken_response = (
                        "Opening the webpage."
                    )
                    self._queue_speech(
                        spoken_response
                    )
                    self._finish_tts_session()
                    return response

                self._emit_response_chunk(
                    response
                )

                self._queue_speech(
                    response
                )

                self._finish_tts_session()

                return response

            return None

        # ==================================================
        # FOLLOW-UP ABOUT A FILE
        # ==================================================

        if attachments.is_follow_up(message):
            return self._answer_about_files(message)

        # ==================================================
        # AI STREAM
        # ==================================================

        print()
        print(
            "[BRAIN] Streaming response..."
        )

        self._chat_turn = True

        # --------------------------------------------------------
        # MEMORY CONTEXT
        #
        # This was previously never fetched in the voice path -
        # provider_manager.stream() was called with no memory
        # context at all, so Gemini/Ollama never saw stored
        # memories. CommandRouter.get_memory_context() already
        # does the retrieval; it just wasn't being called here.
        # --------------------------------------------------------

        try:

            long_term_context = (
                self.command_router.get_memory_context(
                    message
                )
            )

            recent_context = self.conversation_memory.get_context()
            memory_context = "\n\n".join(
                part
                for part in (
                    long_term_context,
                    personal.context(message),
                    recent_context,
                )
                if part
            )

            if memory_context:

                print(
                    "[MEMORY] Memory context attached."
                )

            else:

                print(
                    "[MEMORY] No memory context available."
                )

        except Exception as error:

            print(
                f"[MEMORY] Context lookup failed: {error}"
            )

            memory_context = None

        complete_response = ""

        speech_buffer = ""

        self.stream_tts_started = False

        try:

            for chunk in (
                self.provider_manager.stream(
                    message,
                    memory_context=memory_context,
                )
            ):

                # User interrupted.
                if (
                    self.response_cancelled.is_set()
                ):

                    print()
                    print(
                        "[BRAIN] "
                        "Generation ignored after interruption."
                    )

                    break

                if chunk is None:

                    continue

                # --------------------------------------------------
                # EXTRACT TEXT
                # --------------------------------------------------

                if isinstance(
                    chunk,
                    str,
                ):

                    text = chunk

                else:

                    text = getattr(
                        chunk,
                        "text",
                        None,
                    )

                if not text:

                    continue

                text = str(text)

                # --------------------------------------------------
                # GUI
                # --------------------------------------------------

                complete_response += text

                self._emit_response_chunk(
                    text
                )

                # --------------------------------------------------
                # CONSOLE
                # --------------------------------------------------

                print(
                    text,
                    end="",
                    flush=True,
                )

                # --------------------------------------------------
                # TTS
                # --------------------------------------------------

                speech_buffer += text

                speech_buffer = (
                    self._queue_response_speech(
                        speech_buffer
                    )
                )

            print()

        except Exception as error:

            print()
            print(
                "[BRAIN ERROR]"
            )

            print(
                str(error)
            )

            if (
                self.interrupt_event.is_set()
            ):

                self._handle_interruption()

                return None

            error_response = (
                "I'm sorry, sir. "
                "I was unable to process "
                "that request."
            )

            self._emit_response_chunk(
                error_response
            )

            self._queue_speech(
                error_response
            )

            self._finish_tts_session()

            return error_response

        # ==================================================
        # INTERRUPTION
        # ==================================================

        if (
            self.interrupt_event.is_set()
        ):

            self._handle_interruption()

            return None

        # ==================================================
        # FINAL TTS TEXT
        # ==================================================

        remaining = (
            speech_buffer.strip()
        )

        if remaining:

            self._queue_speech(
                remaining
            )

        # ==================================================
        # FINAL RESPONSE
        # ==================================================

        response = (
            complete_response
            .strip()
        )

        if not response:

            print(
                "[BRAIN] Empty response."
            )

            return None

        print()
        print("=" * 60)
        print(
            "[JARVIS] Complete response:"
        )
        print(
            response
        )
        print("=" * 60)

        # ==================================================
        # WAIT FOR AUDIO
        # ==================================================

        self._finish_tts_session()

        return response

    # ======================================================
    # SPEAK
    # ======================================================

    def speak(
        self,
        text,
    ):

        self._queue_speech(
            text
        )

    # ======================================================
    # SPEAK AND WAIT
    #
    # FIX: this is what api/server.py's wake greeting should
    # use instead of speak(). speak() only queues text for
    # synthesis and returns immediately - it never waits for
    # the audio to actually finish playing. The wake-word
    # worker was calling speak() for the greeting, then
    # immediately calling listen() for the user's next
    # command while the greeting audio was often still mid-
    # playback, so the microphone picked up JARVIS's own
    # greeting (or its tail end) instead of - or on top of -
    # the user's actual first command, causing it to be
    # missed/garbled and requiring the user to repeat it.
    # ======================================================

    def speak_and_wait(
        self,
        text,
        overheard=None,
    ):

        # An earlier interruption must not mute this message.
        self.interrupt_event.clear()

        self.response_cancelled.clear()

        self.overheard_callback = overheard

        try:

            self._queue_speech(
                text
            )

            self._finish_tts_session()

        finally:

            self.overheard_callback = None

    # ======================================================
    # RUN
    # ======================================================

    def run(
        self,
    ):

        self.running = True

        print()
        print("=" * 60)
        print(
            "              JARVIS VOICE ONLINE"
        )
        print("=" * 60)
        print()

        try:

            while self.running:

                message = (
                    self.listen()
                )

                if not message:

                    continue

                self.process(
                    message
                )

        except KeyboardInterrupt:

            print()
            print(
                "[VOICE] Interrupted."
            )

        finally:

            self.shutdown()

    # ======================================================
    # STOP
    # ======================================================

    def stop(
        self,
    ):

        self.running = False

        print()
        print(
            "[VOICE] Stopping microphone..."
        )

        self.interrupt_event.set()

        self.response_cancelled.set()

        self._stop_interrupt_listener()

        self._stop_audio_now()

        self._clear_tts_queues()

        try:

            self.capture.reset()

        except Exception:

            pass

        self.speaking.clear()

        print(
            "[VOICE] Microphone stopped."
        )

    def _shutdown_audio(self):

        self.interrupt_event.set()

        self.response_cancelled.set()

        self._stop_interrupt_listener()

        self._stop_audio_now()

        try:

            self.capture.reset()

        except Exception:

            pass

        self.tts_shutdown.set()

        with self.playback_condition:

            self.playback_condition.notify_all()

        for _ in self.synthesis_workers:

            try:

                self.synthesis_queue.put_nowait(
                    None
                )

            except Exception:

                pass

        for worker in self.synthesis_workers:

            if worker.is_alive():

                worker.join(
                    timeout=1.0
                )

        if (
            self.playback_thread.is_alive()
        ):

            self.playback_thread.join(
                timeout=1.0
            )

        self._clear_tts_queues()

        try:

            self.tts.stop()

        except Exception:

            pass

    # ======================================================
    # SHUTDOWN
    # ======================================================

    def shutdown(
        self,
    ):

        if self.shutdown_requested:

            return

        self.shutdown_requested = True

        self.running = False

        print()
        print(
            "[VOICE] Fully shutting down..."
        )

        if self.has_audio:
            self._shutdown_audio()

        try:

            shutdown_browser()

        except Exception:

            pass

        # ==================================================
        # MCP
        # ==================================================

        try:

            self.shutdown_mcp()

        except Exception as error:

            print(
                "[VOICE] MCP shutdown error: "
                f"{error}"
            )

        print(
            "[VOICE] Voice system fully stopped."
        )
