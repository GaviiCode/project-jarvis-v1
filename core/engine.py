from __future__ import annotations

import asyncio
import threading
from concurrent.futures import Future

from brain.intent_parser import IntentParser
from providers.provider_manager import ProviderManager
from commands.command_router import CommandRouter
from core.config import Config
from core.logger import Logger

from automation.mcp.manager import (
    MCPManager,
    create_spotify_config,
)

from automation.mcp.tool_registry import (
    MCPToolRegistry,
)

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.voice_engine import VoiceEngine


class JarvisEngine:
    """
    Central engine of Project JARVIS.

    Input flow:

        Microphone
            ↓
        AudioNormalizer
            ↓
        VoiceActivityDetector
            ↓
        SpeechCapture
            ↓
        Whisper STT
            ↓
        IntentParser
            ↓
        CommandRouter
            ↓
        ┌──────────────────────────────┐
        │                              │
        │ MCP Tool                    │ Normal command
        │      ↓                       │      ↓
        │ MCPToolRegistry              │ Memory / Provider / Model
        │      ↓                       │
        │ MCPManager                  │
        │      ↓                       │
        │ Spotify MCP                 │
        │      ↓                       │
        │ Spotify                     │
        │                              │
        └──────────────────────────────┘
                    │
                    ↓
              ProviderManager
                    ↓
              Gemini / Ollama

    MCP uses a dedicated asyncio event-loop thread.

    MCP lifecycle is owned by one persistent asyncio task.

    IMPORTANT:

    The MCP lifecycle task must remain alive while JARVIS is
    running. Therefore initialization and lifecycle completion
    are tracked separately.

    Initialization:

        connect
            ↓
        discover tools
            ↓
        signal "MCP READY"
            ↓
        return from initialize_mcp()

    Runtime:

        lifecycle task remains alive

    Shutdown:

        signal shutdown
            ↓
        disconnect
            ↓
        lifecycle task finishes
            ↓
        stop event loop
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        self.config = None
        self.logger = None

        self.provider_manager = None
        self.command_router = None
        self.intent_parser = IntentParser()

        self.voice_engine = None

        self.running = False

        # --------------------------------------------------------
        # MCP
        # --------------------------------------------------------

        self.mcp_manager = None
        self.mcp_registry = None

        self._mcp_loop = None
        self._mcp_thread = None

        # Event used to indicate that the asyncio loop itself
        # exists and is ready.
        self._mcp_ready = threading.Event()

        # Event used to indicate that MCP servers have connected
        # and their tools have been discovered.
        self._mcp_initialized = threading.Event()

        # Any initialization exception is stored here so the
        # synchronous initialize_mcp() method can report it.
        self._mcp_initialization_error = None

        # Persistent lifecycle task.
        #
        # This future completes ONLY when MCP is shutting down.
        self._mcp_lifecycle_future: Future | None = None

        # Async event owned by the MCP lifecycle coroutine.
        self._mcp_shutdown_event = None

    # ============================================================
    # START
    # ============================================================

    def start(self):

        print()
        print("================================")
        print("       PROJECT JARVIS")
        print("================================")
        print()

        self.load_config()
        self.start_logger()

        self.load_provider()

        self.initialize_mcp()

        self.load_commands()

        self.initialize_voice()
        self.initialize_modules()

        self.system_check()
        self.ready()

        self.voice_loop()

    # ============================================================
    # CONFIG
    # ============================================================

    def load_config(self):

        print(
            "[ENGINE] Loading configuration..."
        )

        self.config = Config()

        print(
            "[ENGINE] Configuration loaded."
        )

    # ============================================================
    # LOGGER
    # ============================================================

    def start_logger(self):

        print(
            "[ENGINE] Starting logger..."
        )

        self.logger = Logger()

        print(
            "[ENGINE] Logger ready."
        )

    # ============================================================
    # PROVIDER
    # ============================================================

    def load_provider(self):

        print(
            "[ENGINE] Loading AI providers..."
        )

        self.provider_manager = (
            ProviderManager()
        )

        print(
            f"[PROVIDER] Loaded: "
            f"{self.provider_manager.get_provider_name()}"
        )

    # ============================================================
    # MCP SYSTEM
    # ============================================================

    def initialize_mcp(self):
        """
        Initialize the MCP runtime.

        A dedicated asyncio event loop is created in a background
        thread.

        A persistent lifecycle coroutine is then started.

        IMPORTANT:

        We DO NOT wait for the lifecycle future itself.

        That future represents the entire MCP lifetime and should
        only finish when JARVIS shuts down.

        Instead, initialization waits for the separate
        _mcp_initialized event.
        """

        print()
        print(
            "[MCP] Initializing MCP system..."
        )

        # --------------------------------------------------------
        # Reset MCP state.
        # --------------------------------------------------------

        self._mcp_ready.clear()
        self._mcp_initialized.clear()
        self._mcp_initialization_error = None
        self._mcp_shutdown_event = None

        # --------------------------------------------------------
        # Create MCP manager and registry.
        # --------------------------------------------------------

        self.mcp_manager = MCPManager()

        self.mcp_registry = (
            MCPToolRegistry(
                self.mcp_manager
            )
        )

        # --------------------------------------------------------
        # Start dedicated MCP event loop thread.
        # --------------------------------------------------------

        self._mcp_thread = threading.Thread(
            target=self._run_mcp_loop,
            name="JARVIS-MCP",
            daemon=True,
        )

        self._mcp_thread.start()

        # --------------------------------------------------------
        # Wait for event loop.
        # --------------------------------------------------------

        if not self._mcp_ready.wait(
            timeout=10
        ):

            raise RuntimeError(
                "MCP event loop failed to start."
            )

        # --------------------------------------------------------
        # Start persistent lifecycle coroutine.
        # --------------------------------------------------------

        self._mcp_lifecycle_future = (
            asyncio.run_coroutine_threadsafe(
                self._mcp_lifecycle(),
                self._mcp_loop,
            )
        )

        # --------------------------------------------------------
        # IMPORTANT:
        #
        # Do NOT call:
        #
        #     self._mcp_lifecycle_future.result()
        #
        # because the lifecycle task intentionally stays alive.
        #
        # Wait for the separate initialization event instead.
        # --------------------------------------------------------

        if not self._mcp_initialized.wait(
            timeout=30
        ):

            print(
                "[MCP] MCP initialization timed out."
            )

            self.shutdown_mcp()

            raise RuntimeError(
                "MCP initialization timed out."
            )

        # --------------------------------------------------------
        # Check whether initialization failed.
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

    # ============================================================
    # MCP EVENT LOOP
    # ============================================================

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

    # ============================================================
    # MCP LIFECYCLE OWNER
    # ============================================================

    async def _mcp_lifecycle(self):
        """
        Own the entire MCP connection lifecycle.

        This coroutine:

            1. Creates the shutdown event.
            2. Connects MCP servers.
            3. Discovers their tools.
            4. Signals initialization completion.
            5. Remains alive.
            6. Waits for shutdown.
            7. Disconnects MCP servers.
            8. Finishes.

        MCPClient.connect() and MCPClient.disconnect() therefore
        execute under the same persistent asyncio lifecycle.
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
            # Signal that MCP initialization has completed.
            #
            # This is the critical difference from the previous
            # implementation.
            # ----------------------------------------------------

            self._mcp_initialization_error = None

            self._mcp_initialized.set()

            # ----------------------------------------------------
            # Keep lifecycle alive.
            # ----------------------------------------------------

            await shutdown_event.wait()

        except asyncio.CancelledError:

            print(
                "[MCP] MCP lifecycle task cancelled."
            )

            # If cancellation happened before initialization
            # completed, make sure initialize_mcp() does not wait
            # forever.
            if not self._mcp_initialized.is_set():

                self._mcp_initialization_error = (
                    RuntimeError(
                        "MCP lifecycle task was cancelled."
                    )
                )

                self._mcp_initialized.set()

            raise

        except Exception as error:

            # ----------------------------------------------------
            # Store initialization/runtime error.
            # ----------------------------------------------------

            self._mcp_initialization_error = error

            # ----------------------------------------------------
            # Wake initialize_mcp() if it is waiting.
            # ----------------------------------------------------

            self._mcp_initialized.set()

            print(
                "[MCP] MCP lifecycle error: "
                f"{error}"
            )

        finally:

            # ----------------------------------------------------
            # DISCONNECT
            #
            # This occurs inside the same lifecycle coroutine that
            # performed the connection.
            # ----------------------------------------------------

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

    # ============================================================
    # MCP SERVER CONNECTION
    # ============================================================

    async def _connect_mcp_servers(self):
        """
        Connect configured MCP servers and discover their tools.
        """

        # --------------------------------------------------------
        # Spotify
        # --------------------------------------------------------

        print(
            "[MCP] Connecting to Spotify..."
        )

        await self.mcp_manager.connect_server(
            create_spotify_config()
        )

        print(
            "[MCP] Spotify connected."
        )

        # --------------------------------------------------------
        # Discover Spotify tools.
        # --------------------------------------------------------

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

        print()

    # ============================================================
    # MCP TOOL EXECUTION
    # ============================================================

    def execute_mcp_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict | None = None,
    ):
        """
        Execute an MCP tool from synchronous JARVIS code.

        The actual async operation runs on the dedicated MCP
        event-loop thread.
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

        # --------------------------------------------------------
        # Verify that MCP is still active.
        # --------------------------------------------------------

        lifecycle_future = (
            self._mcp_lifecycle_future
        )

        if (
            lifecycle_future is not None
            and lifecycle_future.done()
        ):

            raise RuntimeError(
                "MCP lifecycle is no longer running."
            )

        # --------------------------------------------------------
        # Execute on MCP event loop.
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

    # ============================================================
    # MCP RESULT FORMATTER
    # ============================================================

    @staticmethod
    def format_mcp_result(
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
        # Error result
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

            if content:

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

                if texts:

                    return "\n".join(
                        texts
                    )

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

        if content:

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

            if texts:

                return "\n".join(
                    texts
                )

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

    # ============================================================
    # COMMAND SYSTEM
    # ============================================================

    def load_commands(self):

        print(
            "[ENGINE] Loading command router..."
        )

        self.command_router = (
            CommandRouter(
                self.provider_manager,
                mcp_registry=self.mcp_registry,
            )
        )

        print(
            "[COMMANDS] Command router loaded."
        )

    # ============================================================
    # VOICE SYSTEM
    # ============================================================

    def initialize_voice(self):

        print()
        print(
            "[VOICE] Initializing voice system..."
        )
        print()

        # --------------------------------------------------------
        # MICROPHONE
        # --------------------------------------------------------

        microphone = (
            MicrophoneManager()
        )

        active = (
            microphone.get_active_microphone()
        )

        if active is None:

            raise RuntimeError(
                "No microphone was found."
            )

        print(
            f"[MIC] Using: {active['name']}"
        )

        # --------------------------------------------------------
        # AUDIO
        # --------------------------------------------------------

        audio = AudioNormalizer(
            microphone
        )

        print(
            "[AUDIO] Audio pipeline ready."
        )

        # --------------------------------------------------------
        # VAD
        # --------------------------------------------------------

        vad = (
            VoiceActivityDetector()
        )

        # --------------------------------------------------------
        # SPEECH CAPTURE
        # --------------------------------------------------------

        capture = SpeechCapture(
            audio,
            vad,
        )

        # --------------------------------------------------------
        # SPEECH TO TEXT
        # --------------------------------------------------------

        stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        # --------------------------------------------------------
        # VOICE ENGINE
        # --------------------------------------------------------

        self.voice_engine = VoiceEngine(
            microphone=microphone,
            audio=audio,
            vad=vad,
            capture=capture,
            stt=stt,
        )

        print()
        print(
            "[VOICE] Voice system ready."
        )

    # ============================================================
    # OTHER MODULES
    # ============================================================

    def initialize_modules(self):

        print()
        print(
            "[ENGINE] Initializing modules..."
        )

        print(
            "[ENGINE] Modules initialized."
        )

    # ============================================================
    # SYSTEM CHECK
    # ============================================================

    def system_check(self):

        print()
        print(
            "[ENGINE] Running system checks..."
        )

        if self.provider_manager is None:

            raise RuntimeError(
                "ProviderManager is not initialized."
            )

        if self.command_router is None:

            raise RuntimeError(
                "CommandRouter is not initialized."
            )

        if self.voice_engine is None:

            raise RuntimeError(
                "VoiceEngine is not initialized."
            )

        if self.mcp_manager is None:

            raise RuntimeError(
                "MCPManager is not initialized."
            )

        if self.mcp_registry is None:

            raise RuntimeError(
                "MCPToolRegistry is not initialized."
            )

        print(
            "[ENGINE] Provider system: OK"
        )

        print(
            "[ENGINE] Command system: OK"
        )

        print(
            "[ENGINE] MCP system: OK"
        )

        print(
            "[ENGINE] Voice system: OK"
        )

    # ============================================================
    # READY
    # ============================================================

    def ready(self):

        print()
        print(
            "================================"
        )

        print(
            "       JARVIS IS ONLINE"
        )

        print(
            "================================"
        )

        print()

        print(
            f"[PROVIDER] Active: "
            f"{self.provider_manager.get_provider_name()}"
        )

        print(
            f"[PROVIDER] Model: "
            f"{self.provider_manager.get_model()}"
        )

        print(
            f"[PROVIDER] Mode: "
            f"{self.provider_manager.get_mode()}"
        )

        print()

        print(
            "[MEMORY] Long-term memory: READY"
        )

        print(
            "[MCP] MCP automation: READY"
        )

        print(
            "[MCP] Spotify: READY"
        )

        print(
            "[VOICE] Voice input: READY"
        )

        print(
            "[VAD] Voice detection: READY"
        )

        print(
            "[STT] Speech recognition: READY"
        )

        print()

    # ============================================================
    # TEXT PROCESSING
    # ============================================================

    def process_message(
        self,
        message,
    ):

        if message is None:

            return

        message = str(
            message
        ).strip()

        if not message:

            return

        print()
        print(
            "=" * 60
        )

        print(
            f"[JARVIS] Processing: {message}"
        )

        print(
            "=" * 60
        )

        # ========================================================
        # EXIT COMMAND
        # ========================================================

        if message.lower() in (
            "exit",
            "quit",
            "shutdown jarvis",
        ):

            print(
                "[JARVIS] Shutdown command received."
            )

            self.running = False

            return

        # ========================================================
        # INTENT PARSER
        # ========================================================

        intent = (
            self.intent_parser.parse(
                message
            )
        )

        print(
            f"[INTENT] {intent.intent}"
        )

        # ========================================================
        # COMMAND ROUTER
        # ========================================================

        handled, response = (
            self.command_router.process(
                intent
            )
        )

        # ========================================================
        # MCP TOOL REQUEST
        # ========================================================

        if (
            handled
            and isinstance(
                response,
                dict
            )
            and response.get(
                "type"
            ) == "mcp_tool_call"
        ):

            return self.handle_mcp_tool_request(
                response
            )

        # ========================================================
        # NORMAL COMMAND RESPONSE
        # ========================================================

        if handled:

            print()
            print(
                f"[JARVIS] {response}"
            )

            print()

            return response

        # ========================================================
        # MEMORY-AWARE AI CHAT
        # ========================================================

        try:

            print(
                "[MEMORY] Building memory context..."
            )

            memory_context = (
                self.command_router.get_memory_context(
                    message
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

            print(
                f"[PROVIDER] Processing with "
                f"{self.provider_manager.get_provider_name()}..."
            )

            reply = (
                self.provider_manager.chat(
                    message,
                    memory_context=memory_context,
                )
            )

            print()
            print(
                "JARVIS >"
            )

            print(
                reply
            )

            print()

            return reply

        except Exception as error:

            print()
            print(
                f"[ENGINE ERROR] {error}"
            )

            print()

            return None

    # ============================================================
    # MCP COMMAND HANDLER
    # ============================================================

    def handle_mcp_tool_request(
        self,
        request: dict,
    ):
        """
        Execute an MCP request generated by CommandRouter.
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

        try:

            result = self.execute_mcp_tool(
                server_name,
                tool_name,
                arguments,
            )

            response = (
                self.format_mcp_result(
                    result
                )
            )

            print()
            print(
                "[MCP] Tool execution successful."
            )

            print()
            print(
                "JARVIS >"
            )

            print(
                response
            )

            print()

            return response

        except Exception as error:

            print()
            print(
                f"[MCP ERROR] {error}"
            )

            print()

            response = (
                f"I couldn't execute "
                f"{server_name}.{tool_name}: "
                f"{error}"
            )

            print(
                f"JARVIS > {response}"
            )

            print()

            return response

    # ============================================================
    # VOICE CALLBACK
    # ============================================================

    def handle_voice_command(
        self,
        text,
    ):

        if not text:

            return

        print()
        print(
            "================================"
        )

        print(
            "       JARVIS VOICE COMMAND"
        )

        print(
            "================================"
        )

        print(
            text
        )

        print(
            "================================"
        )

        self.process_message(
            text
        )

    # ============================================================
    # VOICE LOOP
    # ============================================================

    def voice_loop(self):

        print()
        print(
            "================================"
        )

        print(
            "       VOICE MODE ACTIVE"
        )

        print(
            "================================"
        )

        print()

        print(
            "Speak to JARVIS."
        )

        print(
            "Say 'exit' or 'quit' to stop."
        )

        print(
            "Press Ctrl+C to stop."
        )

        print()

        self.running = True

        try:

            while self.running:

                text = (
                    self.voice_engine.listen()
                )

                if not text:

                    continue

                self.handle_voice_command(
                    text
                )

        except KeyboardInterrupt:

            print()
            print(
                "[ENGINE] Keyboard interrupt received."
            )

        finally:

            self.running = False

            if self.voice_engine:

                self.voice_engine.stop()

            self.shutdown_mcp()

            print()
            print(
                "[JARVIS] System shutting down."
            )

            print(
                "[JARVIS] Goodbye."
            )

    # ============================================================
    # MCP SHUTDOWN
    # ============================================================

    def shutdown_mcp(self):
        """
        Shut down the MCP subsystem.

        Shutdown order:

            1. Signal the persistent lifecycle coroutine.
            2. Wait for disconnect_all() to finish.
            3. Wait for the lifecycle task to finish.
            4. Stop the asyncio event loop.
            5. Wait for the MCP thread.
            6. Clear state.

        This keeps MCPClient's AsyncExitStack lifecycle on the
        same asyncio task that originally entered it.
        """

        loop = self._mcp_loop

        if loop is None:

            return

        print(
            "[MCP] Shutting down MCP system..."
        )

        # --------------------------------------------------------
        # Signal lifecycle coroutine.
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
        # Wait for lifecycle coroutine.
        #
        # The lifecycle coroutine performs disconnect_all()
        # before completing.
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
        # Only now stop the event loop.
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
        # Wait for MCP thread.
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
        # Clear state.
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

    # ============================================================
    # LEGACY TEXT LOOP
    # ============================================================

    def chat_loop(self):

        """
        Legacy terminal text mode.

        Kept for debugging and development.
        """

        print()
        print(
            "[ENGINE] Text mode active."
        )

        print()

        self.running = True

        try:

            while self.running:

                try:

                    message = input(
                        "You > "
                    ).strip()

                except KeyboardInterrupt:

                    print()

                    break

                if not message:

                    continue

                self.process_message(
                    message
                )

        finally:

            self.running = False

            self.shutdown_mcp()