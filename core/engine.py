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
    create_gmail_config,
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

    Main flow:

        Input
          ↓
        IntentParser
          ↓
        CommandRouter
          ↓
        MCPToolRegistry
          ↓
        MCPManager
          ├── Spotify MCP
          └── Gmail MCP


    Normal chat:

        Input
          ↓
        IntentParser
          ↓
        CommandRouter
          ↓
        Memory context
          ↓
        ProviderManager
          ↓
        Gemini / Ollama


    Spotify multi-step actions:

        "play Brown Munde"
                ↓
        searchSpotify
                ↓
        extract first track ID
                ↓
        spotify:track:<id>
                ↓
        playMusic


    Queue:

        "add Brown Munde to queue"
                ↓
        searchSpotify
                ↓
        extract first track ID
                ↓
        spotify:track:<id>
                ↓
        addToQueue


    MCP uses a dedicated asyncio event-loop thread.

    The MCP lifecycle coroutine remains alive for the entire
    lifetime of the MCP system and owns all MCP connections.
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

        self._mcp_ready = threading.Event()

        self._mcp_initialized = threading.Event()

        self._mcp_initialization_error = None

        self._mcp_lifecycle_future: Future | None = None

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

        Creates a dedicated asyncio event loop in a background
        thread and starts the persistent MCP lifecycle.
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
        # Wait for event loop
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
        # Wait for initialization
        # --------------------------------------------------------

        if not self._mcp_initialized.wait(
            timeout=60
        ):

            print(
                "[MCP] MCP initialization timed out."
            )

            self.shutdown_mcp()

            raise RuntimeError(
                "MCP initialization timed out."
            )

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
    # MCP LIFECYCLE
    # ============================================================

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
            # CONNECT ALL MCP SERVERS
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

    # ============================================================
    # MCP SERVER CONNECTION
    # ============================================================

    async def _connect_mcp_servers(self):
        """
        Connect all configured MCP servers and discover tools.

        Currently:

            Spotify
            Gmail
        """

        # ========================================================
        # SPOTIFY
        # ========================================================

        print()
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
        # Discover Spotify tools
        # --------------------------------------------------------

        print(
            "[MCP] Discovering Spotify tools..."
        )

        spotify_tools = (
            await self.mcp_registry.discover_server(
                "spotify"
            )
        )

        print(
            f"[MCP] Registered "
            f"{len(spotify_tools)} Spotify tools."
        )

        for tool in spotify_tools:

            print(
                f"[MCP]   - "
                f"{tool.server_name}.{tool.name}"
            )

        print()

        # ========================================================
        # GMAIL
        # ========================================================

        print(
            "[MCP] Connecting to Gmail..."
        )

        await self.mcp_manager.connect_server(
            create_gmail_config()
        )

        print(
            "[MCP] Gmail connected."
        )

        # --------------------------------------------------------
        # Discover Gmail tools
        # --------------------------------------------------------

        print(
            "[MCP] Discovering Gmail tools..."
        )

        gmail_tools = (
            await self.mcp_registry.discover_server(
                "gmail"
            )
        )

        print(
            f"[MCP] Registered "
            f"{len(gmail_tools)} Gmail tools."
        )

        for tool in gmail_tools:

            print(
                f"[MCP]   - "
                f"{tool.server_name}.{tool.name}"
            )

        print()

        # ========================================================
        # SUMMARY
        # ========================================================

        print(
            "[MCP] All MCP servers connected."
        )

        print(
            "[MCP] Spotify: READY"
        )

        print(
            "[MCP] Gmail: READY"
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
        # Verify lifecycle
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
        # Execute on MCP event loop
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
    # MCP RESULT TEXT
    # ============================================================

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
                None,
            )

            if text:

                texts.append(
                    str(text)
                )

        return "\n".join(
            texts
        )

    # ============================================================
    # MCP RESULT FORMATTER
    # ============================================================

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
            False,
        ):

            content = getattr(
                result,
                "content",
                None,
            )

            text = (
                cls._extract_text_from_content(
                    content
                )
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
            None,
        )

        text = (
            cls._extract_text_from_content(
                content
            )
        )

        if text:

            return text

        # --------------------------------------------------------
        # Structured content
        # --------------------------------------------------------

        structured = getattr(
            result,
            "structured_content",
            None,
        )

        if structured:

            return str(
                structured
            )

        return str(
            result
        )

    # ============================================================
    # SPOTIFY SEARCH RESULT
    # ============================================================

    @staticmethod
    def _extract_first_spotify_track_id(
        result,
    ) -> str | None:
        """
        Extract the first Spotify track ID from a search result.
        """

        text = (
            JarvisEngine.format_mcp_result(
                result
            )
        )

        if not text:

            return None

        import re

        # --------------------------------------------------------
        # Preferred format
        # --------------------------------------------------------

        match = re.search(
            r"\bID:\s*([A-Za-z0-9]+)",
            text,
            flags=re.IGNORECASE,
        )

        if match:

            return match.group(1)

        # --------------------------------------------------------
        # Spotify URI fallback
        # --------------------------------------------------------

        uri_match = re.search(
            r"spotify:track:([A-Za-z0-9]+)",
            text,
            flags=re.IGNORECASE,
        )

        if uri_match:

            return uri_match.group(1)

        return None

    # ============================================================
    # SPOTIFY URI
    # ============================================================

    @staticmethod
    def _spotify_track_uri(
        track_id: str,
    ) -> str:

        return (
            f"spotify:track:{track_id}"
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
        # STT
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
            "[MCP] Gmail: READY"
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

            return None

        message = str(
            message
        ).strip()

        if not message:

            return None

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
        # EXIT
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

            return None

        # ========================================================
        # INTENT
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
        # ROUTER
        # ========================================================

        handled, response = (
            self.command_router.process(
                intent
            )
        )

        # ========================================================
        # MCP
        # ========================================================

        if (
            handled
            and isinstance(
                response,
                dict,
            )
            and response.get(
                "type"
            ) == "mcp_tool_call"
        ):

            return (
                self.handle_mcp_tool_request(
                    response
                )
            )

        # ========================================================
        # NORMAL COMMAND
        # ========================================================

        if handled:

            print()
            print(
                f"JARVIS > {response}"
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

        Supports:

            Normal MCP calls

            Spotify multi-step actions
        """

        server_name = request.get(
            "server"
        )

        tool_name = request.get(
            "tool"
        )

        arguments = request.get(
            "arguments",
            {},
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

        # ========================================================
        # VALIDATION
        # ========================================================

        if not server_name:

            response = (
                "[MCP] No MCP server was specified."
            )

            print(
                f"JARVIS > {response}"
            )

            return response

        if not tool_name:

            response = (
                "[MCP] No MCP tool was specified."
            )

            print(
                f"JARVIS > {response}"
            )

            return response

        # ========================================================
        # SPECIAL JARVIS ACTION
        # ========================================================

        jarvis_action = arguments.get(
            "_jarvis_action"
        )

        # --------------------------------------------------------
        # Never send JARVIS metadata to MCP
        # --------------------------------------------------------

        clean_arguments = dict(
            arguments
        )

        clean_arguments.pop(
            "_jarvis_action",
            None,
        )

        # ========================================================
        # EXECUTE TOOL
        # ========================================================

        try:

            result = self.execute_mcp_tool(
                server_name,
                tool_name,
                clean_arguments,
            )

        except Exception as error:

            print()
            print(
                f"[MCP ERROR] {error}"
            )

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

        print()
        print(
            "[MCP] Tool execution successful."
        )

        # ========================================================
        # SPOTIFY MULTI-STEP ACTION
        # ========================================================

        if (
            server_name == "spotify"
            and tool_name == "searchSpotify"
            and jarvis_action in (
                "play_first_result",
                "queue_first_result",
            )
        ):

            return (
                self._handle_spotify_search_action(
                    result,
                    jarvis_action,
                )
            )

        # ========================================================
        # NORMAL MCP RESPONSE
        # ========================================================

        response = (
            self.format_mcp_result(
                result
            )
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

    # ============================================================
    # SPOTIFY SEARCH ACTION
    # ============================================================

    def _handle_spotify_search_action(
        self,
        search_result,
        action: str,
    ):
        """
        Continue a Spotify search into playback/queue.
        """

        # --------------------------------------------------------
        # Extract first track ID
        # --------------------------------------------------------

        track_id = (
            self._extract_first_spotify_track_id(
                search_result
            )
        )

        if not track_id:

            print()
            print(
                "[SPOTIFY] No track ID found in search result."
            )

            response = (
                "I couldn't find a matching Spotify track."
            )

            print(
                f"JARVIS > {response}"
            )

            print()

            return response

        # --------------------------------------------------------
        # Build URI
        # --------------------------------------------------------

        track_uri = (
            self._spotify_track_uri(
                track_id
            )
        )

        print()
        print(
            "[SPOTIFY] First result selected."
        )

        print(
            f"[SPOTIFY] Track ID: {track_id}"
        )

        print(
            f"[SPOTIFY] URI: {track_uri}"
        )

        # ========================================================
        # PLAY
        # ========================================================

        if action == "play_first_result":

            next_tool = "playMusic"

            next_arguments = {
                "uri": track_uri
            }

            print()
            print(
                "[SPOTIFY] Starting playback..."
            )

        # ========================================================
        # QUEUE
        # ========================================================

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

            print(
                f"JARVIS > {response}"
            )

            return response

        # ========================================================
        # EXECUTE SECOND TOOL
        # ========================================================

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

            if action == "play_first_result":

                response = (
                    f"I found the track, but I couldn't "
                    f"start playback: {error}"
                )

            else:

                response = (
                    f"I found the track, but I couldn't "
                    f"add it to the queue: {error}"
                )

            print(
                f"JARVIS > {response}"
            )

            print()

            return response

        print()
        print(
            f"[SPOTIFY] {next_tool} successful."
        )

        # ========================================================
        # RESPONSE
        # ========================================================

        if action == "play_first_result":

            response = (
                "Playing the first matching track."
            )

        else:

            response = (
                "Added the first matching track to your queue."
            )

        tool_response = (
            self.format_mcp_result(
                result
            )
        )

        if (
            tool_response
            and not tool_response.startswith(
                "The MCP tool returned"
            )
        ):

            response = tool_response

        print()
        print(
            "JARVIS >"
        )

        print(
            response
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

        return self.process_message(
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
        # Signal lifecycle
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