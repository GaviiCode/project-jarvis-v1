from __future__ import annotations

import asyncio
import re
import threading
from typing import Any

from brain.intent_parser import IntentParser
from providers.provider_manager import ProviderManager
from commands.command_router import CommandRouter
from core.config import Config
from core.logger import Logger
from automation import calendar_alerts, page_reader, weather
from automation.calendar_commands import (
    account_changed as calendar_account_changed,
    handle_calendar_action,
    is_calendar_action,
)
from memory import learner, personal
from automation.updates import handle_updates_action, is_updates_action
from creation.studio import handle_creation_action, is_creation_action
from automation.weather_commands import handle_weather_action, is_weather_action
from automation.weather_commands import prepare as prepare_weather
from automation.hermes_bridge import HermesBridge, extract_hermes_request
from automation.web_commands import (
    handle_web_action,
    is_web_action,
    open_app_or_site,
)
from control.commands import handle_pc_action, is_pc_action
from security.commands import handle_security_action, is_security_action
from config.gmail_accounts import (
    account_names,
    active_account,
    clear_active_credentials,
    switch_account,
)

from automation.mcp.manager import (
    MCPManager,
    SPOTIFY_NOT_SET_UP,
    create_spotify_config,
    create_gmail_config,
    create_local_web_config,
    gmail_is_set_up,
    spotify_is_set_up,
)
from automation.mcp.tool_registry import MCPToolRegistry

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.voice_engine import VoiceEngine


class JarvisEngine:
    """
    Main JARVIS orchestration engine.

    Responsibilities:
        - Configuration
        - AI provider management
        - MCP lifecycle
        - Spotify integration
        - Gmail integration
        - Web search/extraction
        - Command routing
        - Voice input
        - Text input
        - Graceful shutdown

    MCP architecture:

        Main Thread
             |
             +---- JARVIS Engine
             |
             +---- ProviderManager
             |
             +---- CommandRouter
             |
             +---- VoiceEngine
             |
             +---- MCP Manager
                       |
                       +---- asyncio event loop
                       |
                       +---- Spotify MCP
                       +---- Gmail MCP
                       +---- Tavily MCP
    """

    # ============================================================
    # TIMEOUTS
    # ============================================================

    MCP_INIT_TIMEOUT = 90
    MCP_LOOP_START_TIMEOUT = 10
    MCP_TOOL_TIMEOUT = 90
    MCP_SHUTDOWN_TIMEOUT = 30
    MCP_THREAD_JOIN_TIMEOUT = 10

    # ============================================================
    # INIT
    # ============================================================

    def __init__(self):

        # ========================================================
        # CORE
        # ========================================================

        self.config: Config | None = None
        self.logger: Logger | None = None

        self.provider_manager: ProviderManager | None = None
        self.command_router: CommandRouter | None = None

        self.intent_parser = IntentParser()

        self.voice_engine: VoiceEngine | None = None
        self.hermes = HermesBridge()

        self.running = False

        # ========================================================
        # MCP
        # ========================================================

        self.mcp_manager: MCPManager | None = None
        self.mcp_registry: MCPToolRegistry | None = None

        self._mcp_loop: asyncio.AbstractEventLoop | None = None
        self._mcp_thread: threading.Thread | None = None

        self._mcp_ready = threading.Event()
        self._mcp_initialized = threading.Event()

        self._mcp_initialization_error: Exception | None = None

        self._mcp_lifecycle_future = None
        self._mcp_shutdown_event: asyncio.Event | None = None

        self._shutdown_lock = threading.Lock()
        self._mcp_shutdown_started = False

    # ============================================================
    # START
    # ============================================================

    def start(self):

        print()
        print("================================")
        print("       PROJECT JARVIS")
        print("================================")
        print()

        try:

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

        except Exception as error:

            print()
            print(
                "[JARVIS] Startup failed:"
                f" {error}"
            )

            self.running = False

            try:
                self.shutdown_mcp()

            except Exception as shutdown_error:

                print(
                    "[JARVIS] Shutdown error:"
                    f" {shutdown_error}"
                )

            raise

    # ============================================================
    # CONFIG
    # ============================================================

    def load_config(self):

        print("[ENGINE] Loading configuration...")

        self.config = Config()

        print("[ENGINE] Configuration loaded.")

    # ============================================================
    # LOGGER
    # ============================================================

    def start_logger(self):

        print("[ENGINE] Starting logger...")

        self.logger = Logger()

        print("[ENGINE] Logger ready.")

    # ============================================================
    # PROVIDER
    # ============================================================

    def load_provider(self):

        print("[ENGINE] Loading AI providers...")

        self.provider_manager = ProviderManager()

        print(
            "[PROVIDER] Active:"
            f" {self.provider_manager.get_provider_name()}"
        )

        print(
            "[PROVIDER] Model:"
            f" {self.provider_manager.get_model()}"
        )

        print(
            "[PROVIDER] Mode:"
            f" {self.provider_manager.get_mode()}"
        )

    # ============================================================
    # MCP INITIALIZATION
    # ============================================================

    def initialize_mcp(self):

        print()
        print("[MCP] Initializing MCP system...")
        print()

        self._mcp_ready.clear()
        self._mcp_initialized.clear()

        self._mcp_initialization_error = None
        self._mcp_shutdown_event = None
        self._mcp_shutdown_started = False

        self.mcp_manager = MCPManager()

        self.mcp_registry = MCPToolRegistry(
            self.mcp_manager
        )

        self._mcp_thread = threading.Thread(
            target=self._run_mcp_loop,
            name="JARVIS-MCP",
            daemon=True,
        )

        self._mcp_thread.start()

        if not self._mcp_ready.wait(
            timeout=self.MCP_LOOP_START_TIMEOUT
        ):

            raise RuntimeError(
                "MCP event loop failed to start."
            )

        if self._mcp_loop is None:

            raise RuntimeError(
                "MCP event loop is unavailable."
            )

        self._mcp_lifecycle_future = (
            asyncio.run_coroutine_threadsafe(
                self._mcp_lifecycle(),
                self._mcp_loop,
            )
        )

        if not self._mcp_initialized.wait(
            timeout=self.MCP_INIT_TIMEOUT
        ):

            # Connectors that are ready can be used. The rest join later.
            print(
                "[MCP] Some connectors are still starting. "
                "JARVIS continues meanwhile."
            )

            return

        if self._mcp_initialization_error:

            error = self._mcp_initialization_error

            self.shutdown_mcp()

            raise RuntimeError(
                f"MCP initialization failed: {error}"
            )

        print()
        print("[MCP] MCP system READY.")
        print()

        self._print_mcp_registry()

    # ============================================================
    # MCP EVENT LOOP
    # ============================================================

    def _run_mcp_loop(self):

        loop = asyncio.new_event_loop()

        asyncio.set_event_loop(loop)

        self._mcp_loop = loop

        print(
            "[MCP] Async event loop started."
        )

        self._mcp_ready.set()

        try:

            loop.run_forever()

        finally:

            try:

                pending = asyncio.all_tasks(loop)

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
                    "[MCP] Event loop cleanup error:"
                    f" {error}"
                )

            try:
                asyncio.set_event_loop(None)

            except Exception:
                pass

            loop.close()

            print(
                "[MCP] Async event loop closed."
            )

    # ============================================================
    # MCP LIFECYCLE
    # ============================================================

    async def _mcp_lifecycle(self):

        shutdown_event = asyncio.Event()

        self._mcp_shutdown_event = shutdown_event

        connected = False

        try:

            await self._connect_mcp_servers()

            connected = True

            self._mcp_initialization_error = None

            self._mcp_initialized.set()

            print(
                "[MCP] MCP lifecycle owner active."
            )

            await shutdown_event.wait()

        except asyncio.CancelledError:

            if not self._mcp_initialized.is_set():

                self._mcp_initialization_error = (
                    RuntimeError(
                        "MCP lifecycle was cancelled."
                    )
                )

                self._mcp_initialized.set()

            raise

        except Exception as error:

            self._mcp_initialization_error = error

            self._mcp_initialized.set()

            print(
                "[MCP] MCP lifecycle error:"
                f" {error}"
            )

        finally:

            if connected:

                print(
                    "[MCP] Disconnecting MCP servers..."
                )

                try:

                    await self.mcp_manager.disconnect_all()

                    print(
                        "[MCP] MCP servers disconnected."
                    )

                except Exception as error:

                    print(
                        "[MCP] Disconnect error:"
                        f" {error}"
                    )

            self._mcp_shutdown_event = None

    # ============================================================
    # CONNECT MCP SERVERS
    # ============================================================

    async def _connect_mcp_servers(self):

        if self.mcp_manager is None:
            raise RuntimeError(
                "MCPManager is not initialized."
            )

        if self.mcp_registry is None:
            raise RuntimeError(
                "MCPToolRegistry is not initialized."
            )

        # ========================================================
        # SPOTIFY
        # ========================================================

        try:

            if not spotify_is_set_up():

                raise RuntimeError("its keys are not set.")

            await self._connect_mcp_server(
                name="spotify",
                config=create_spotify_config(),
            )

        except Exception as error:

            print()
            print(
                "[MCP] Spotify unavailable:"
                f" {error}"
            )

            print(
                "[MCP] JARVIS will continue without "
                "Spotify."
            )

        # ========================================================
        # GMAIL
        # ========================================================

        try:

            if not gmail_is_set_up():

                raise RuntimeError("it is not signed in.")

            await self._connect_mcp_server(
                name="gmail",
                config=create_gmail_config(),
            )

        except Exception as error:

            print()
            print(
                "[MCP] Gmail unavailable:"
                f" {error}"
            )

            print(
                "[MCP] JARVIS will continue without "
                "Gmail."
            )

        # ========================================================
        # TAVILY WEB
        # ========================================================

        try:

            await self._connect_mcp_server(
                name="web",
                config=create_local_web_config(),
            )

        except Exception as error:

            print()
            print(
                "[MCP] Web server unavailable:"
                f" {error}"
            )

            print(
                "[MCP] JARVIS will continue without "
                "web access."
            )

        # ========================================================
        # SUMMARY
        # ========================================================

        print()
        print("[MCP] Server status:")

        print(
            "[MCP] Spotify:"
            f" {'READY' if self._server_ready('spotify') else 'OFFLINE'}"
        )

        print(
            "[MCP] Gmail:"
            f" {'READY' if self._server_ready('gmail') else 'OFFLINE'}"
        )

        print(
            "[MCP] Web:"
            f" {'READY' if self._server_ready('web') else 'OFFLINE'}"
        )

        print()

    # ============================================================
    # CONNECT ONE MCP SERVER
    # ============================================================

    async def _connect_mcp_server(
        self,
        name: str,
        config,
    ):

        if self.mcp_manager is None:
            raise RuntimeError(
                "MCPManager unavailable."
            )

        if self.mcp_registry is None:
            raise RuntimeError(
                "MCPToolRegistry unavailable."
            )

        print(
            f"[MCP] Connecting to {name}..."
        )

        await self.mcp_manager.connect_server(
            config
        )

        print(
            f"[MCP] {name} connected."
        )

        print(
            f"[MCP] Discovering {name} tools..."
        )

        tools = (
            await self.mcp_registry.discover_server(
                name
            )
        )

        print(
            f"[MCP] Registered "
            f"{len(tools)} {name} tools."
        )

        for tool in tools:

            print(
                "[MCP]   - "
                f"{tool.server_name}.{tool.name}"
            )

    # ============================================================
    # SERVER STATUS
    # ============================================================

    def _server_ready(
        self,
        server_name: str,
    ) -> bool:

        if self.mcp_manager is None:
            return False

        try:

            server = self.mcp_manager.get_server(
                server_name
            )

            return (
                server.connected
                and server.client is not None
            )

        except Exception:

            return False

    # ============================================================
    # MCP REGISTRY
    # ============================================================

    def _print_mcp_registry(self):

        if self.mcp_registry is None:
            return

        print(
            "[MCP] ================================"
        )

        print(
            "[MCP] Registered MCP tools"
        )

        print(
            "[MCP] ================================"
        )

        try:

            servers = (
                "spotify",
                "gmail",
                "web",
            )

            for server in servers:

                names = (
                    self.mcp_registry.list_tool_names(
                        server
                    )
                )

                print(
                    f"[MCP] {server}: "
                    f"{len(names)} tools"
                )

                for name in names:

                    print(
                        f"[MCP]   - "
                        f"{server}.{name}"
                    )

        except Exception as error:

            print(
                "[MCP] Registry display error:"
                f" {error}"
            )

        print(
            "[MCP] ================================"
        )

    # ============================================================
    # GET REGISTERED TOOL NAMES
    # ============================================================

    def _get_registered_tool_names(
        self,
        server_name: str,
    ) -> list[str]:

        if self.mcp_registry is None:
            return []

        server = str(
            server_name
        ).strip()

        if not server:
            return []

        try:

            names = (
                self.mcp_registry.list_tool_names(
                    server
                )
            )

        except Exception as error:

            print(
                "[MCP] Registry lookup failed:"
                f" {error}"
            )

            return []

        result = []
        seen = set()

        for name in names:

            name = str(
                name
            ).strip()

            if not name:
                continue

            key = name.lower()

            if key in seen:
                continue

            seen.add(key)
            result.append(name)

        return result

    # ============================================================
    # NORMALIZE TOOL NAME
    # ============================================================

    @staticmethod
    def _normalize_tool_name(
        value: str,
    ) -> str:

        if value is None:
            return ""

        return re.sub(
            r"[^a-z0-9]",
            "",
            str(value).strip().lower(),
        )

    # ============================================================
    # RESOLVE TOOL
    # ============================================================

    def _resolve_mcp_tool_name(
        self,
        server_name: str,
        tool_name: str,
    ) -> str:

        server = str(
            server_name
        ).strip()

        requested = str(
            tool_name
        ).strip()

        if not server:
            raise RuntimeError(
                "MCP server name is empty."
            )

        if not requested:
            raise RuntimeError(
                "MCP tool name is empty."
            )

        # --------------------------------------------------------
        # server.tool
        # --------------------------------------------------------

        if "." in requested:

            prefix, suffix = requested.split(
                ".",
                1,
            )

            if prefix.lower() == server.lower():

                requested = suffix.strip()

        registered = (
            self._get_registered_tool_names(
                server
            )
        )

        if not registered:

            raise RuntimeError(
                f"No tools registered for "
                f"MCP server '{server}'."
            )

        # --------------------------------------------------------
        # Exact
        # --------------------------------------------------------

        for name in registered:

            if name == requested:
                return name

        # --------------------------------------------------------
        # Case insensitive
        # --------------------------------------------------------

        for name in registered:

            if name.lower() == requested.lower():
                return name

        # --------------------------------------------------------
        # Normalized
        # --------------------------------------------------------

        normalized = (
            self._normalize_tool_name(
                requested
            )
        )

        for name in registered:

            if (
                self._normalize_tool_name(name)
                == normalized
            ):

                return name

        # --------------------------------------------------------
        # Aliases
        # --------------------------------------------------------

        aliases = {

            "gmail": {

                "search": [
                    "search_emails",
                    "searchEmails",
                    "search_email",
                ],

                "search_emails": [
                    "search_emails",
                    "searchEmails",
                    "search_email",
                ],

                "read": [
                    "read_email",
                    "readEmail",
                    "get_email",
                    "getEmail",
                ],

                "send": [
                    "send_email",
                    "sendEmail",
                ],

                "draft": [
                    "draft_email",
                    "draftEmail",
                ],

                "delete": [
                    "delete_email",
                    "deleteEmail",
                ],

                "labels": [
                    "list_email_labels",
                    "listEmailLabels",
                    "list_labels",
                    "listLabels",
                ],
            },

            "spotify": {

                "search": [
                    "searchSpotify",
                    "search_spotify",
                    "search",
                ],

                "play": [
                    "playMusic",
                    "play_music",
                    "play",
                ],

                "pause": [
                    "pausePlayback",
                    "pause_playback",
                    "pause",
                ],

                "resume": [
                    "resumePlayback",
                    "resume_playback",
                    "resume",
                ],

                "next": [
                    "skipToNext",
                    "skip_to_next",
                    "next",
                ],

                "previous": [
                    "skipToPrevious",
                    "skip_to_previous",
                    "previous",
                ],

                "queue": [
                    "addToQueue",
                    "add_to_queue",
                    "queue",
                ],

                "nowplaying": [
                    "getNowPlaying",
                    "get_now_playing",
                    "nowPlaying",
                ],
            },

            "web": {

                "search": [
                    "tavily_search",
                    "web_search",
                    "search",
                ],

                "web_search": [
                    "tavily_search",
                    "web_search",
                    "search",
                ],

                "search_web": [
                    "tavily_search",
                    "web_search",
                    "search",
                ],

                "browse": [
                    "open_webpage",
                    "tavily_extract",
                    "extract",
                ],

                "open": [
                    "open_in_browser",
                    "open_webpage",
                    "tavily_extract",
                    "extract",
                ],

                "read": [
                    "open_webpage",
                    "fetch_url",
                    "tavily_extract",
                    "extract",
                ],

                "extract": [
                    "open_webpage",
                    "fetch_url",
                    "tavily_extract",
                    "extract",
                ],

                "crawl": [
                    "tavily_crawl",
                    "crawl",
                ],

                "map": [
                    "tavily_map",
                    "map",
                ],
            },

            "tavily": {

                "search": [
                    "tavily_search",
                    "search",
                ],

                "web_search": [
                    "tavily_search",
                    "search",
                ],

                "extract": [
                    "tavily_extract",
                    "extract",
                ],

                "browse": [
                    "tavily_extract",
                    "extract",
                ],
            },
        }

        server_aliases = aliases.get(
            server.lower(),
            {},
        )

        candidates = server_aliases.get(
            requested.lower(),
            [],
        )

        for candidate in candidates:

            normalized_candidate = (
                self._normalize_tool_name(
                    candidate
                )
            )

            for name in registered:

                if (
                    self._normalize_tool_name(name)
                    == normalized_candidate
                ):

                    print(
                        "[MCP] Alias resolved:"
                        f" {server}.{requested}"
                        f" -> {server}.{name}"
                    )

                    return name

        # --------------------------------------------------------
        # Partial matching
        # --------------------------------------------------------

        for name in registered:

            normalized_name = (
                self._normalize_tool_name(
                    name
                )
            )

            if normalized and (
                normalized in normalized_name
                or normalized_name in normalized
            ):

                print(
                    "[MCP] Partial tool match:"
                    f" {requested} -> {name}"
                )

                return name

        available = ", ".join(
            registered
        )

        raise RuntimeError(
            f"Tool not found: "
            f"{server}.{requested}. "
            f"Available tools: {available}"
        )

    # ============================================================
    # EXECUTE MCP TOOL
    # ============================================================

    def execute_mcp_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        timeout: float = MCP_TOOL_TIMEOUT,
    ):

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

        resolved = (
            self._resolve_mcp_tool_name(
                server_name,
                tool_name,
            )
        )

        print()
        print(
            "[MCP] Executing:"
            f" {server_name}.{resolved}"
        )

        print(
            "[MCP] Arguments:"
            f" {arguments}"
        )

        coroutine = (
            self.mcp_registry.call_tool(
                server_name,
                resolved,
                arguments,
            )
        )

        future = (
            asyncio.run_coroutine_threadsafe(
                coroutine,
                self._mcp_loop,
            )
        )

        try:

            return future.result(
                timeout=timeout
            )

        except TimeoutError:

            future.cancel()

            raise RuntimeError(
                f"MCP tool timed out after "
                f"{timeout} seconds."
            )

        except Exception:

            future.cancel()

            raise

    # ============================================================
    # FORMAT MCP RESULT
    # ============================================================

    @staticmethod
    def _extract_text_from_content(
        content,
    ) -> str:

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

        return "\n".join(texts)

    @classmethod
    def format_mcp_result(
        cls,
        result,
    ) -> str:

        if result is None:

            return (
                "The MCP tool returned no result."
            )

        if getattr(
            result,
            "is_error",
            False,
        ):

            text = (
                cls._extract_text_from_content(
                    getattr(
                        result,
                        "content",
                        None,
                    )
                )
            )

            return (
                text
                if text
                else "The MCP tool returned an error."
            )

        text = (
            cls._extract_text_from_content(
                getattr(
                    result,
                    "content",
                    None,
                )
            )
        )

        if text:
            return text

        structured = getattr(
            result,
            "structured_content",
            None,
        )

        if structured:
            return str(structured)

        return str(result)

    # ============================================================
    # GMAIL PARSER
    # ============================================================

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

        messages = (
            cls._extract_gmail_messages(
                result
            )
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

        messages = (
            cls._extract_gmail_messages(
                result
            )
        )

        senders = []
        seen = set()

        for message in messages:

            sender = cls._extract_sender_name(
                message.get(
                    "from",
                    "",
                )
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

        messages = (
            cls._extract_gmail_messages(
                result
            )
        )

        if not messages:
            return cls.format_mcp_result(
                result
            )

        if len(messages) == 1:

            message = messages[0]

            sender = cls._extract_sender_name(
                message.get(
                    "from",
                    "",
                )
            )

            subject = message.get(
                "subject",
                "",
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
                message.get(
                    "from",
                    "",
                )
            )

            subject = message.get(
                "subject",
                "",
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

    # ============================================================
    # GMAIL READ
    # ============================================================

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

            self._print_response(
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

            self._print_response(
                response
            )

            return response

        response = self.format_mcp_result(
            result
        )

        self._print_response(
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
        self._print_response(response)
        return response

    def _handle_gmail_full_results(self, search_result):
        messages = self._extract_gmail_messages(search_result)[:10]
        if not messages:
            response = "I couldn't find any emails."
            self._print_response(response)
            return response
        bodies = []
        for message in messages:
            try:
                result = self.execute_mcp_tool(
                    "gmail", "read_email", {"messageId": message["id"]}
                )
                bodies.append(self.format_mcp_result(result))
            except Exception as error:
                bodies.append(
                    f"I couldn't read the email from {message.get('from', 'unknown sender')}: {error}"
                )
        response = "\n\n---\n\n".join(bodies)
        self._print_response(response)
        return response

    # ============================================================
    # GMAIL COUNT / SENDERS
    # ============================================================

    def _handle_gmail_count(
        self,
        result,
        label: str | None,
    ):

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

        self._print_response(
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

        self._print_response(
            response
        )

        return response

    # ============================================================
    # SPOTIFY
    # ============================================================

    @staticmethod
    def _extract_first_spotify_track_id(
        result,
    ):

        text = (
            JarvisEngine.format_mcp_result(
                result
            )
        )

        if not text:
            return None

        match = re.search(
            r"\bID:\s*([A-Za-z0-9]+)",
            text,
            re.IGNORECASE,
        )

        if match:
            return match.group(1)

        match = re.search(
            r"spotify:track:([A-Za-z0-9]+)",
            text,
            re.IGNORECASE,
        )

        if match:
            return match.group(1)

        return None

    @staticmethod
    def _spotify_track_uri(
        track_id,
    ):

        return (
            f"spotify:track:{track_id}"
        )

    # ============================================================
    # COMMAND ROUTER
    # ============================================================

    def load_commands(self):

        print(
            "[ENGINE] Loading command router..."
        )

        if self.provider_manager is None:
            raise RuntimeError(
                "ProviderManager unavailable."
            )

        self.command_router = CommandRouter(
            self.provider_manager,
            mcp_registry=self.mcp_registry,
        )

        print(
            "[COMMANDS] Command router loaded."
        )

    # ============================================================
    # VOICE
    # ============================================================

    def initialize_voice(self):

        print()
        print(
            "[VOICE] Initializing voice system..."
        )
        print()

        microphone = MicrophoneManager()

        active = (
            microphone.get_active_microphone()
        )

        if active is None:

            raise RuntimeError(
                "No microphone was found."
            )

        print(
            "[MIC] Using:"
            f" {active['name']}"
        )

        audio = AudioNormalizer(
            microphone
        )

        vad = VoiceActivityDetector()

        capture = SpeechCapture(
            audio,
            vad,
        )

        print(
            "[STT] Loading Whisper..."
        )

        stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        self.voice_engine = VoiceEngine(
            microphone=microphone,
            audio=audio,
            vad=vad,
            capture=capture,
            stt=stt,
        )

        print(
            "[VOICE] Voice system ready."
        )

    # ============================================================
    # MODULES
    # ============================================================

    def initialize_modules(self):

        print(
            "[ENGINE] Initializing modules..."
        )

        calendar_alerts.start()

        learner.start(self.provider_manager.ask_quietly)
        weather.use_ai(self.provider_manager.ask_quietly)
        page_reader.use_ai(self.provider_manager.ask_quietly)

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
                "ProviderManager unavailable."
            )

        if self.command_router is None:
            raise RuntimeError(
                "CommandRouter unavailable."
            )

        if self.voice_engine is None:
            raise RuntimeError(
                "VoiceEngine unavailable."
            )

        if self.mcp_manager is None:
            raise RuntimeError(
                "MCPManager unavailable."
            )

        if self.mcp_registry is None:
            raise RuntimeError(
                "MCPToolRegistry unavailable."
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
        print("================================")
        print("       JARVIS IS ONLINE")
        print("================================")
        print()

        if self.provider_manager:

            print(
                "[PROVIDER] Active:"
                f" {self.provider_manager.get_provider_name()}"
            )

            print(
                "[PROVIDER] Model:"
                f" {self.provider_manager.get_model()}"
            )

            print(
                "[PROVIDER] Mode:"
                f" {self.provider_manager.get_mode()}"
            )

        print()

        print(
            "[MEMORY] Long-term memory: READY"
        )

        print(
            "[MCP] Automation: READY"
        )

        print(
            "[MCP] Spotify:"
            f" {'READY' if self._server_ready('spotify') else 'OFFLINE'}"
        )

        print(
            "[MCP] Gmail:"
            f" {'READY' if self._server_ready('gmail') else 'OFFLINE'}"
        )

        print(
            "[MCP] Web Search:"
            f" {'READY' if self._server_ready('web') else 'OFFLINE'}"
        )

        print()

        print(
            "[VOICE] Voice input: READY"
        )

        print(
            "[STT] Speech recognition: READY"
        )

        print()

    # ============================================================
    # RESPONSE
    # ============================================================

    @staticmethod
    def _print_response(
        response,
    ):

        print()
        print("JARVIS >")
        print(response)
        print()

    # ============================================================
    # PROCESS MESSAGE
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
        print("=" * 60)
        print(
            "[JARVIS] Processing:"
            f" {message}"
        )
        print("=" * 60)

        # --------------------------------------------------------
        # EXIT
        # --------------------------------------------------------

        if message.lower() in (
            "exit",
            "quit",
            "shutdown jarvis",
            "goodbye jarvis",
        ):

            print(
                "[JARVIS] Shutdown command received."
            )

            self.running = False

            return None

        hermes_request = extract_hermes_request(message)
        if hermes_request:
            print("[HERMES] Processing delegated request...")
            try:
                response = self.hermes.ask(hermes_request)
            except Exception as error:
                response = f"[HERMES] {error}"
            self._print_response(response)
            return response

        # --------------------------------------------------------
        # INTENT
        # --------------------------------------------------------

        intent = self.intent_parser.parse(
            message
        )

        print(
            "[INTENT]"
            f" {intent.intent}"
        )

        if getattr(
            intent,
            "entities",
            None,
        ):

            print(
                "[ENTITIES]"
                f" {intent.entities}"
            )

        # --------------------------------------------------------
        # DIRECT MCP
        # --------------------------------------------------------

        if intent.intent == "local_action":
            entities = intent.entities or {}
            action = entities.get("action")
            arguments = entities.get("arguments", {})
            if not isinstance(arguments, dict):
                arguments = {}

            if is_security_action(action):
                response = handle_security_action(action, arguments)
                self._print_response(response)
                return response

            if is_calendar_action(action):
                response = handle_calendar_action(action, arguments)
                self._print_response(response)
                return response

            if is_weather_action(action):
                response = handle_weather_action(action, arguments)
                self._print_response(response)
                return response

            if is_updates_action(action):
                response = handle_updates_action(action)
                self._print_response(response)
                return response

            if is_creation_action(action):
                response = handle_creation_action(action, arguments, self.provider_manager)
                self._print_response(response)
                return response

            if is_pc_action(action):
                response = handle_pc_action(action, arguments)
                self._print_response(response)
                return response

            if action == "list_gmail_accounts":
                response = (
                    f"Gmail accounts: {', '.join(account_names())}. "
                    f"Active account: {active_account()}."
                )
                self._print_response(response)
                return response

            if action == "switch_gmail_account":
                selected = switch_account(str(arguments.get("account", "")))
                response = f"Switched to Gmail account {selected}.{calendar_account_changed()}"
                if (
                    self.mcp_manager is not None
                    and self.mcp_registry is not None
                    and self._mcp_loop is not None
                ):
                    async def reconnect_gmail():
                        try:
                            await self.mcp_manager.disconnect_server("gmail")
                        except Exception:
                            pass
                        await self.mcp_manager.connect_server(create_gmail_config())
                        await self.mcp_registry.discover_server("gmail")

                    try:
                        future = asyncio.run_coroutine_threadsafe(
                            reconnect_gmail(), self._mcp_loop
                        )
                        future.result(timeout=90)
                    except Exception as error:
                        response = f"Selected {selected}, but Gmail reconnection failed: {error}"
                self._print_response(response)
                return response

            if action == "reauthenticate_gmail":
                clear_active_credentials()
                response = "The Gmail token was cleared. Restart JARVIS to sign in again."
                self._print_response(response)
                return response

            if entities.get("action") == "launch_application":
                response = open_app_or_site(
                    str(arguments.get("name", "")),
                    str(arguments.get("kind", "any")),
                )
                self._print_response(response)
                return response

        if intent.intent == "mcp_tool":

            request = (
                self._build_mcp_request(
                    intent
                )
            )

            if request:

                if is_web_action(
                    request.get("server"), request.get("tool")
                ):
                    response = handle_web_action(
                        request.get("tool"), request.get("arguments")
                    )
                    self._print_response(response)
                    return response

                return (
                    self.handle_mcp_tool_request(
                        request
                    )
                )

        # --------------------------------------------------------
        # COMMAND ROUTER
        # --------------------------------------------------------

        if self.command_router is None:

            raise RuntimeError(
                "CommandRouter is not initialized."
            )

        handled, response = (
            self.command_router.process(
                intent
            )
        )

        if (
            handled
            and isinstance(
                response,
                dict,
            )
            and response.get("type")
            == "mcp_tool_call"
        ):

            return (
                self.handle_mcp_tool_request(
                    response
                )
            )

        if handled:

            self._print_response(
                response
            )

            return response

        # --------------------------------------------------------
        # AI FALLBACK
        # --------------------------------------------------------

        try:

            if self.provider_manager is None:

                raise RuntimeError(
                    "ProviderManager unavailable."
                )

            memory_context = (
                self.command_router
                .get_memory_context(
                    message
                )
            )

            print(
                "[PROVIDER] Processing with"
                f" {self.provider_manager.get_provider_name()}..."
            )

            memory_context = "\n\n".join(
                part
                for part in (
                    memory_context,
                    personal.context(message),
                )
                if part
            )

            reply = self.provider_manager.chat(
                message,
                memory_context=memory_context,
            )

            personal.record(message, reply)

            self._print_response(
                reply
            )

            return reply

        except Exception as error:

            print(
                "[ENGINE ERROR]"
                f" {error}"
            )

            response = (
                "I encountered an error while "
                f"processing that request: {error}"
            )

            self._print_response(
                response
            )

            return response

    # ============================================================
    # BUILD MCP REQUEST
    # ============================================================

    @staticmethod
    def _build_mcp_request(
        intent,
    ):

        entities = getattr(
            intent,
            "entities",
            None,
        )

        if not isinstance(
            entities,
            dict,
        ):

            return None

        server = (
            entities.get("server")
            or entities.get("mcp_server")
        )

        tool = (
            entities.get("tool")
            or entities.get("mcp_tool")
        )

        arguments = (
            entities.get("arguments")
            or entities.get("args")
            or {}
        )

        if not server or not tool:
            return None

        if not isinstance(
            arguments,
            dict,
        ):

            arguments = {}

        return {
            "type": "mcp_tool_call",
            "server": server,
            "tool": tool,
            "arguments": arguments,
        }

    # ============================================================
    # MCP HANDLER
    # ============================================================

    def handle_mcp_tool_request(
        self,
        request,
    ):

        if not isinstance(
            request,
            dict,
        ):

            response = (
                "[MCP] Invalid MCP request."
            )

            self._print_response(
                response
            )

            return response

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

        if not isinstance(
            arguments,
            dict,
        ):

            arguments = {}

        if not server_name:

            response = (
                "[MCP] No MCP server specified."
            )

            self._print_response(
                response
            )

            return response

        if not tool_name:

            response = (
                "[MCP] No MCP tool specified."
            )

            self._print_response(
                response
            )

            return response

        if server_name == "spotify" and not spotify_is_set_up():

            self._print_response(
                SPOTIFY_NOT_SET_UP
            )

            return SPOTIFY_NOT_SET_UP

        jarvis_action = arguments.get(
            "_jarvis_action"
        )

        jarvis_label = arguments.get(
            "_jarvis_label"
        )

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
                self._print_response(clean_arguments)
                return clean_arguments

        print()
        print(
            "[MCP] Server:"
            f" {server_name}"
        )

        print(
            "[MCP] Requested tool:"
            f" {tool_name}"
        )

        print(
            "[MCP] Arguments:"
            f" {clean_arguments}"
        )

        # --------------------------------------------------------
        # Resolve
        # --------------------------------------------------------

        try:

            resolved_tool = (
                self._resolve_mcp_tool_name(
                    server_name,
                    tool_name,
                )
            )

        except Exception as error:

            response = (
                f"I couldn't find "
                f"{server_name}.{tool_name}: "
                f"{error}"
            )

            self._print_response(
                response
            )

            return response

        # --------------------------------------------------------
        # Execute
        # --------------------------------------------------------

        try:

            result = self.execute_mcp_tool(
                server_name,
                resolved_tool,
                clean_arguments,
            )

            if "invalid_grant" in self.format_mcp_result(result).lower():
                response = (
                    "Gmail authorization has expired or was revoked. "
                    "Say 'reauthenticate my Gmail' to sign in again."
                )
                self._print_response(response)
                return response

        except Exception as error:

            print(
                "[MCP ERROR]"
                f" {error}"
            )

            if "invalid_grant" in str(error).lower():
                response = (
                    "Gmail authorization has expired or was revoked. "
                    "Say 'reauthenticate my Gmail' to sign in again."
                )
            else:
                response = (
                    f"I couldn't execute "
                    f"{server_name}.{resolved_tool}: "
                    f"{error}"
                )

            self._print_response(
                response
            )

            return response

        # ========================================================
        # GMAIL
        # ========================================================

        if (
            server_name.lower() == "gmail"
            and self._normalize_tool_name(
                resolved_tool
            )
            == self._normalize_tool_name(
                "search_emails"
            )
        ):

            if jarvis_action == "read_first_result":

                return (
                    self._handle_gmail_read_first_result(
                        result
                    )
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

                response = (
                    self._summarize_gmail_inbox(
                        result
                    )
                )

                self._print_response(
                    response
                )

                return response

            if jarvis_action in (
                "summarize_senders",
                "senders",
            ):

                return self._handle_gmail_senders(
                    result
                )

            if jarvis_action == "count":

                return self._handle_gmail_count(
                    result,
                    jarvis_label,
                )

        # ========================================================
        # SPOTIFY
        # ========================================================

        if (
            server_name.lower() == "spotify"
            and self._normalize_tool_name(
                resolved_tool
            )
            == self._normalize_tool_name(
                "searchSpotify"
            )
        ):

            if jarvis_action in (
                "play_first_result",
                "queue_first_result",
            ):

                return (
                    self._handle_spotify_search_action(
                        result,
                        jarvis_action,
                    )
                )

        # ========================================================
        # WEB
        # ========================================================

        if server_name.lower() in (
            "web",
            "tavily",
        ):

            return self._handle_web_result(
                result,
                resolved_tool,
            )

        # ========================================================
        # NORMAL RESULT
        # ========================================================

        response = self.format_mcp_result(
            result
        )

        self._print_response(
            response
        )

        return response

    # ============================================================
    # WEB RESULT
    # ============================================================

    def _handle_web_result(
        self,
        result,
        tool_name,
    ):

        response = self.format_mcp_result(
            result
        )

        if not response:

            response = (
                "The web service returned no content."
            )

        print()
        print(
            "[WEB] Tool:"
            f" {tool_name}"
        )

        self._print_response(
            response
        )

        return response

    # ============================================================
    # SPOTIFY MULTI STEP
    # ============================================================

    def _handle_spotify_search_action(
        self,
        search_result,
        action,
    ):

        # --------------------------------------------------------
        # Extract the actual Spotify track ID.
        # --------------------------------------------------------

        track_id = (
            self._extract_first_spotify_track_id(
                search_result
            )
        )

        if not track_id:

            response = (
                "I couldn't find a matching "
                "Spotify track."
            )

            self._print_response(
                response
            )

            return response

        print()
        print(
            "[SPOTIFY] Selected track ID:"
            f" {track_id}"
        )

        # --------------------------------------------------------
        # Select tool
        # --------------------------------------------------------

        if action == "play_first_result":

            tool = "playMusic"

        elif action == "queue_first_result":

            tool = "addToQueue"

        else:

            response = (
                f"Unknown Spotify action: {action}"
            )

            self._print_response(
                response
            )

            return response

        # --------------------------------------------------------
        # IMPORTANT SPOTIFY FIX
        #
        # @jddoesdev/spotify-mcp-server@1.0.6
        #
        # The verified working playMusic format is:
        #
        # {
        #     "type": "track",
        #     "id": track_id,
        # }
        #
        # The URI format:
        #
        # {
        #     "uri": "spotify:track:..."
        # }
        #
        # previously produced:
        #
        #     400 Non supported context uri
        #
        # Therefore playMusic MUST use type + id.
        # --------------------------------------------------------

        if action == "play_first_result":

            spotify_arguments = {
                "type": "track",
                "id": track_id,
            }

        else:

            # addToQueue uses the Spotify URI.
            spotify_arguments = {
                "uri": self._spotify_track_uri(
                    track_id
                )
            }

        print()
        print(
            "[SPOTIFY] Executing:"
            f" spotify.{tool}"
        )

        print(
            "[SPOTIFY] Arguments:"
            f" {spotify_arguments}"
        )

        # --------------------------------------------------------
        # Execute
        # --------------------------------------------------------

        try:

            result = self.execute_mcp_tool(
                "spotify",
                tool,
                spotify_arguments,
            )

        except Exception as error:

            response = (
                "I found the track, but "
                f"Spotify failed: {error}"
            )

            self._print_response(
                response
            )

            return response

        # --------------------------------------------------------
        # Format result
        # --------------------------------------------------------

        response = self.format_mcp_result(
            result
        )

        if not response:

            if action == "play_first_result":

                response = (
                    "Playing the first matching track."
                )

            else:

                response = (
                    "Added the first matching track "
                    "to your queue."
                )

        # --------------------------------------------------------
        # Playback verification
        #
        # We verify playMusic by checking getNowPlaying.
        # This prevents JARVIS from claiming success merely
        # because the MCP server returned a success message.
        # --------------------------------------------------------

        if action == "play_first_result":

            try:

                import time

                time.sleep(1.0)

                now_playing = (
                    self.execute_mcp_tool(
                        "spotify",
                        "getNowPlaying",
                        {},
                    )
                )

                now_playing_text = (
                    self.format_mcp_result(
                        now_playing
                    )
                )

                actual_track_id = (
                    self._extract_now_playing_track_id(
                        now_playing
                    )
                )

                if (
                    actual_track_id
                    and actual_track_id.lower()
                    == track_id.lower()
                ):

                    response = (
                        "Now playing the requested "
                        "track on Spotify."
                    )

                elif actual_track_id:

                    response = (
                        "Spotify accepted the playback "
                        "command, but a different track "
                        "is currently playing."
                    )

                    print()
                    print(
                        "[SPOTIFY] WARNING:"
                        " Requested track ID:"
                        f" {track_id}"
                    )

                    print(
                        "[SPOTIFY] Actual track ID:"
                        f" {actual_track_id}"
                    )

                    print(
                        "[SPOTIFY] Now playing:"
                        f" {now_playing_text}"
                    )

                else:

                    response = (
                        "Spotify accepted the playback "
                        "command, but I couldn't verify "
                        "the active track."
                    )

            except Exception as error:

                print(
                    "[SPOTIFY] Playback verification "
                    f"failed: {error}"
                )

                # Do not turn a successful play command
                # into a hard failure merely because
                # verification failed.

                response = (
                    "Spotify accepted the playback "
                    "command."
                )

        self._print_response(
            response
        )

        return response

    # ============================================================
    # SPOTIFY NOW PLAYING ID
    # ============================================================

    @staticmethod
    def _extract_now_playing_track_id(
        result,
    ):

        text = (
            JarvisEngine.format_mcp_result(
                result
            )
        )

        if not text:
            return None

        match = re.search(
            r"\*\*ID\*\*:\s*([A-Za-z0-9]+)",
            text,
            re.IGNORECASE,
        )

        if match:
            return match.group(1)

        match = re.search(
            r"\bID:\s*([A-Za-z0-9]+)",
            text,
            re.IGNORECASE,
        )

        if match:
            return match.group(1)

        return None

    # ============================================================
    # VOICE COMMAND
    # ============================================================

    def handle_voice_command(
        self,
        text,
    ):

        if not text:
            return None

        print()
        print("================================")
        print("       JARVIS VOICE COMMAND")
        print("================================")
        print(text)
        print("================================")

        return self.process_message(
            text
        )

    # ============================================================
    # VOICE LOOP
    # ============================================================

    def voice_loop(self):

        print()
        print("================================")
        print("       VOICE MODE ACTIVE")
        print("================================")
        print()

        print(
            "JARVIS is listening."
        )

        print(
            "Try:"
        )

        print(
            "  Search the web for today's AI news."
        )

        print(
            "  Search the internet for NVIDIA news."
        )

        print(
            "  Read this webpage: https://example.com"
        )

        print(
            "  Search my emails for unread messages."
        )

        print(
            "  Play Drake on Spotify."
        )

        print(
            "Say 'exit' or 'quit' to stop."
        )

        print()

        self.running = True

        try:

            while self.running:

                if self.voice_engine is None:

                    raise RuntimeError(
                        "VoiceEngine is not initialized."
                    )

                text = (
                    self.voice_engine.listen()
                )

                if text:

                    self.handle_voice_command(
                        text
                    )

        except KeyboardInterrupt:

            print(
                "[ENGINE] Keyboard interrupt."
            )

        except Exception as error:

            print(
                "[ENGINE] Voice loop error:"
                f" {error}"
            )

        finally:

            self.running = False

            if self.voice_engine:

                try:

                    self.voice_engine.stop()

                except Exception as error:

                    print(
                        "[VOICE] Shutdown error:"
                        f" {error}"
                    )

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

        with self._shutdown_lock:

            if self._mcp_shutdown_started:
                return

            self._mcp_shutdown_started = True

        loop = self._mcp_loop

        if loop is None:
            return

        print(
            "[MCP] Shutting down..."
        )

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
                    "[MCP] Shutdown signal error:"
                    f" {error}"
                )

        lifecycle = (
            self._mcp_lifecycle_future
        )

        if lifecycle is not None:

            try:

                lifecycle.result(
                    timeout=self.MCP_SHUTDOWN_TIMEOUT
                )

            except Exception as error:

                print(
                    "[MCP] Lifecycle shutdown error:"
                    f" {error}"
                )

        try:

            loop.call_soon_threadsafe(
                loop.stop
            )

        except Exception as error:

            print(
                "[MCP] Event loop stop error:"
                f" {error}"
            )

        thread = self._mcp_thread

        if (
            thread is not None
            and thread.is_alive()
        ):

            thread.join(
                timeout=self.MCP_THREAD_JOIN_TIMEOUT
            )

        self._mcp_loop = None
        self._mcp_thread = None

        self._mcp_ready.clear()
        self._mcp_initialized.clear()

        self._mcp_lifecycle_future = None
        self._mcp_shutdown_event = None
        self._mcp_initialization_error = None

        print(
            "[MCP] MCP system stopped."
        )

    # ============================================================
    # TEXT MODE
    # ============================================================

    def chat_loop(self):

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


# ================================================================
# OPTIONAL DIRECT ENTRY POINT
# ================================================================

if __name__ == "__main__":

    engine = JarvisEngine()

    try:

        engine.start()

    except KeyboardInterrupt:

        print(
            "\n[JARVIS] Interrupted."
        )

    except Exception as error:

        print(
            f"\n[JARVIS] Fatal error: {error}"
        )

    finally:

        try:
            engine.shutdown_mcp()

        except Exception:
            pass
