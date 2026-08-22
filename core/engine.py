from __future__ import annotations

import asyncio
import re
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
from automation.mcp.tool_registry import MCPToolRegistry

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.voice_engine import VoiceEngine


class JarvisEngine:
    """
    Central runtime engine for Project JARVIS.

    Architecture:

        User / Voice
              |
              v
        Speech-to-Text
              |
              v
        IntentParser
              |
              v
        CommandRouter
              |
              +----------------------+
              |                      |
              v                      v
        Deterministic             MCP
        Commands                    |
                                    v
                              MCPToolRegistry
                                    |
                                    v
                              MCPManager
                               /       \
                              /         \
                         Spotify       Gmail

        Normal conversation
              |
              v
        ProviderManager
          Gemini/Ollama

    IMPORTANT:

    MCP tool resolution is owned by this engine.

    The engine does NOT assume that the registry exposes tools
    as a list. The current registry stores them internally as:

        {
            "spotify.searchSpotify": RegisteredTool(...),
            "gmail.search_emails": RegisteredTool(...),
            ...
        }

    Therefore this engine explicitly understands qualified MCP
    names while remaining compatible with alternative registry
    layouts.
    """

    # ============================================================
    # CONSTANTS
    # ============================================================

    MCP_INIT_TIMEOUT = 60
    MCP_LOOP_START_TIMEOUT = 10
    MCP_TOOL_TIMEOUT = 60
    MCP_SHUTDOWN_TIMEOUT = 30
    MCP_THREAD_JOIN_TIMEOUT = 10

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        # --------------------------------------------------------
        # Core
        # --------------------------------------------------------

        self.config: Config | None = None
        self.logger: Logger | None = None

        self.provider_manager: ProviderManager | None = None
        self.command_router: CommandRouter | None = None

        self.intent_parser = IntentParser()

        self.voice_engine: VoiceEngine | None = None

        self.running = False

        # --------------------------------------------------------
        # MCP
        # --------------------------------------------------------

        self.mcp_manager: MCPManager | None = None
        self.mcp_registry: MCPToolRegistry | None = None

        self._mcp_loop: asyncio.AbstractEventLoop | None = None
        self._mcp_thread: threading.Thread | None = None

        self._mcp_ready = threading.Event()
        self._mcp_initialized = threading.Event()

        self._mcp_initialization_error: Exception | None = None

        self._mcp_lifecycle_future: Future | None = None
        self._mcp_shutdown_event: asyncio.Event | None = None

        # --------------------------------------------------------
        # Shutdown
        # --------------------------------------------------------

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
            "[PROVIDER] Loaded: "
            f"{self.provider_manager.get_provider_name()}"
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

        # --------------------------------------------------------
        # Manager
        # --------------------------------------------------------

        self.mcp_manager = MCPManager()

        # --------------------------------------------------------
        # Registry
        # --------------------------------------------------------

        self.mcp_registry = MCPToolRegistry(
            self.mcp_manager
        )

        # --------------------------------------------------------
        # Dedicated MCP event loop
        # --------------------------------------------------------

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
            timeout=self.MCP_INIT_TIMEOUT
        ):

            print(
                "[MCP] Initialization timed out."
            )

            self.shutdown_mcp()

            raise RuntimeError(
                "MCP initialization timed out."
            )

        # --------------------------------------------------------
        # Check initialization error
        # --------------------------------------------------------

        if self._mcp_initialization_error:

            error = self._mcp_initialization_error

            print(
                "[MCP] Initialization failed:"
                f" {error}"
            )

            self.shutdown_mcp()

            raise RuntimeError(
                f"MCP initialization failed: {error}"
            )

        print()
        print("[MCP] MCP system READY.")
        print()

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

            finally:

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

            print(
                "[MCP] MCP lifecycle cancelled."
            )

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
                    "[MCP] MCP lifecycle shutting down..."
                )

                try:

                    await self.mcp_manager.disconnect_all()

                    print(
                        "[MCP] MCP servers disconnected."
                    )

                except Exception as error:

                    print(
                        "[MCP] MCP disconnect error:"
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

        print("[MCP] Connecting to Spotify...")

        await self.mcp_manager.connect_server(
            create_spotify_config()
        )

        print("[MCP] Spotify connected.")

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
                "[MCP]   - "
                f"{tool.server_name}.{tool.name}"
            )

        # ========================================================
        # GMAIL
        # ========================================================

        print()
        print("[MCP] Connecting to Gmail...")

        await self.mcp_manager.connect_server(
            create_gmail_config()
        )

        print("[MCP] Gmail connected.")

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
                "[MCP]   - "
                f"{tool.server_name}.{tool.name}"
            )

        print()
        print("[MCP] All MCP servers connected.")
        print("[MCP] Spotify: READY")
        print("[MCP] Gmail: READY")
        print()

    # ============================================================
    # MCP REGISTRY ACCESS
    # ============================================================

    def _get_registry_storage(self):

        """
        Find the registry's actual tool storage.

        Current MCPToolRegistry uses:

            self._tools

        but this method also supports alternative names.
        """

        if self.mcp_registry is None:
            return None

        registry = self.mcp_registry

        possible_names = (
            "_tools",
            "tools",
            "_tool_registry",
            "tool_registry",
            "_registered_tools",
            "registered_tools",
        )

        for name in possible_names:

            try:

                storage = getattr(
                    registry,
                    name,
                    None,
                )

            except Exception:

                continue

            if storage is not None:
                return storage

        return None

    # ============================================================
    # GET REGISTERED TOOL NAMES
    # ============================================================

    def _get_registered_tool_names(
        self,
        server_name: str,
    ) -> list[str]:

        """
        Return normalized tool names for one MCP server.

        Handles the current registry format:

            {
                "gmail.search_emails": RegisteredTool(...)
            }

        and list-style registries.
        """

        storage = self._get_registry_storage()

        if storage is None:
            return []

        names: list[str] = []

        # --------------------------------------------------------
        # Dictionary
        # --------------------------------------------------------

        if isinstance(storage, dict):

            for key, value in storage.items():

                # ----------------------------------------------
                # Qualified dictionary key
                # ----------------------------------------------

                if isinstance(key, str):

                    if "." in key:

                        prefix, suffix = key.split(
                            ".",
                            1,
                        )

                        if (
                            prefix.lower()
                            == server_name.lower()
                        ):

                            names.append(
                                suffix
                            )

                    else:

                        tool_server = getattr(
                            value,
                            "server_name",
                            None,
                        )

                        if (
                            tool_server is None
                            or tool_server.lower()
                            == server_name.lower()
                        ):

                            names.append(key)

                # ----------------------------------------------
                # RegisteredTool value
                # ----------------------------------------------

                value_name = getattr(
                    value,
                    "name",
                    None,
                )

                if value_name is None:

                    tool = getattr(
                        value,
                        "tool",
                        None,
                    )

                    value_name = getattr(
                        tool,
                        "name",
                        None,
                    )

                value_server = getattr(
                    value,
                    "server_name",
                    None,
                )

                if (
                    value_name
                    and (
                        value_server is None
                        or value_server.lower()
                        == server_name.lower()
                    )
                ):

                    names.append(
                        str(value_name)
                    )

        # --------------------------------------------------------
        # List / tuple / set
        # --------------------------------------------------------

        elif isinstance(
            storage,
            (list, tuple, set),
        ):

            for value in storage:

                value_name = getattr(
                    value,
                    "name",
                    None,
                )

                if value_name is None:

                    tool = getattr(
                        value,
                        "tool",
                        None,
                    )

                    value_name = getattr(
                        tool,
                        "name",
                        None,
                    )

                value_server = getattr(
                    value,
                    "server_name",
                    None,
                )

                if (
                    value_name
                    and (
                        value_server is None
                        or value_server.lower()
                        == server_name.lower()
                    )
                ):

                    names.append(
                        str(value_name)
                    )

        # --------------------------------------------------------
        # Deduplicate
        # --------------------------------------------------------

        result = []

        seen = set()

        for name in names:

            normalized = str(name).strip()

            if not normalized:
                continue

            key = normalized.lower()

            if key in seen:
                continue

            seen.add(key)
            result.append(normalized)

        return result

    # ============================================================
    # RESOLVE MCP TOOL
    # ============================================================

    def _resolve_mcp_tool_name(
        self,
        server_name: str,
        tool_name: str,
    ) -> str:

        """
        Resolve a tool to the actual MCP tool name.

        Examples:

            gmail.search_emails
                -> search_emails

            search_emails
                -> search_emails

            SEARCH_EMAILS
                -> search_emails

            gmail.search
                -> search_emails

        This method NEVER trusts the CommandRouter's internal
        validation.
        """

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
        # Remove server prefix
        # --------------------------------------------------------

        if "." in requested:

            prefix, suffix = requested.split(
                ".",
                1,
            )

            if prefix.lower() == server.lower():

                requested = suffix

        # --------------------------------------------------------
        # Registered tools
        # --------------------------------------------------------

        registered = (
            self._get_registered_tool_names(
                server
            )
        )

        requested_lower = requested.lower()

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

            if name.lower() == requested_lower:

                print(
                    "[MCP] Case-normalized:"
                    f" {tool_name} -> {name}"
                )

                return name

        # ========================================================
        # GMAIL ALIASES
        # ========================================================

        if server.lower() == "gmail":

            aliases = {
                "search": "search_emails",
                "search_email": "search_emails",
                "search_emails": "search_emails",

                "read": "read_email",
                "read_email": "read_email",

                "send": "send_email",
                "send_email": "send_email",

                "draft": "draft_email",
                "draft_email": "draft_email",

                "modify": "modify_email",
                "delete": "delete_email",

                "labels": "list_email_labels",
                "list_labels": "list_email_labels",
            }

            target = aliases.get(
                requested_lower
            )

            if target:

                for name in registered:

                    if name.lower() == target.lower():

                        print(
                            "[MCP] Gmail alias:"
                            f" {tool_name} -> {name}"
                        )

                        return name

        # ========================================================
        # SPOTIFY ALIASES
        # ========================================================

        if server.lower() == "spotify":

            aliases = {
                "search": "searchSpotify",
                "searchspotify": "searchSpotify",

                "play": "playMusic",
                "playmusic": "playMusic",

                "pause": "pausePlayback",
                "pauseplayback": "pausePlayback",

                "resume": "resumePlayback",
                "resumeplayback": "resumePlayback",

                "next": "skipToNext",
                "skip": "skipToNext",

                "previous": "skipToPrevious",
                "prev": "skipToPrevious",

                "queue": "addToQueue",
                "addtoqueue": "addToQueue",

                "nowplaying": "getNowPlaying",
                "current": "getNowPlaying",
            }

            target = aliases.get(
                requested_lower
            )

            if target:

                for name in registered:

                    if name.lower() == target.lower():

                        print(
                            "[MCP] Spotify alias:"
                            f" {tool_name} -> {name}"
                        )

                        return name

        # --------------------------------------------------------
        # Qualified registry lookup
        # --------------------------------------------------------

        qualified_requested = (
            f"{server}.{requested}"
        ).lower()

        storage = self._get_registry_storage()

        if isinstance(storage, dict):

            for key in storage.keys():

                if (
                    isinstance(key, str)
                    and key.lower()
                    == qualified_requested
                ):

                    if "." in key:

                        return key.split(
                            ".",
                            1,
                        )[1]

        # --------------------------------------------------------
        # Failure
        # --------------------------------------------------------

        available = ", ".join(
            registered
        )

        if available:

            raise RuntimeError(
                f"Tool not found: "
                f"{server}.{requested}. "
                f"Available {server} tools: "
                f"{available}"
            )

        raise RuntimeError(
            f"Tool not found: "
            f"{server}.{requested}. "
            f"No tools are registered for {server}."
        )

    # ============================================================
    # EXECUTE MCP TOOL
    # ============================================================

    def execute_mcp_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict | None = None,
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

        # --------------------------------------------------------
        # Resolve
        # --------------------------------------------------------

        resolved = (
            self._resolve_mcp_tool_name(
                server_name,
                tool_name,
            )
        )

        # --------------------------------------------------------
        # Lifecycle check
        # --------------------------------------------------------

        lifecycle = (
            self._mcp_lifecycle_future
        )

        if (
            lifecycle is not None
            and lifecycle.done()
        ):

            raise RuntimeError(
                "MCP lifecycle is no longer running."
            )

        print(
            "[MCP] Calling:"
            f" {server_name}.{resolved}"
        )

        print(
            "[MCP] Arguments:"
            f" {arguments}"
        )

        # --------------------------------------------------------
        # IMPORTANT:
        #
        # call_tool gets the normalized unqualified name.
        #
        # Registry internally resolves:
        #
        #     server + tool
        #
        # to:
        #
        #     gmail.search_emails
        # --------------------------------------------------------

        coroutine = self.mcp_registry.call_tool(
            server_name,
            resolved,
            arguments,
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

    # ============================================================
    # MCP RESULT TEXT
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

    # ============================================================
    # FORMAT MCP RESULT
    # ============================================================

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

        structured = getattr(
            result,
            "structured_content",
            None,
        )

        if structured:
            return str(structured)

        return str(result)

    # ============================================================
    # GMAIL PARSING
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
                re.MULTILINE
                | re.IGNORECASE,
            )

            if not id_match:
                continue

            subject_match = re.search(
                r"^\s*Subject:\s*(.*)$",
                block,
                re.MULTILINE
                | re.IGNORECASE,
            )

            sender_match = re.search(
                r"^\s*From:\s*(.*)$",
                block,
                re.MULTILINE
                | re.IGNORECASE,
            )

            date_match = re.search(
                r"^\s*Date:\s*(.*)$",
                block,
                re.MULTILINE
                | re.IGNORECASE,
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

        # --------------------------------------------------------
        # Fallback
        # --------------------------------------------------------

        if not messages:

            ids = re.findall(
                r"(?:^|\n)\s*ID:\s*([^\s\n]+)",
                text,
                re.IGNORECASE,
            )

            for message_id in ids:

                messages.append(
                    {
                        "id": message_id.strip(),
                        "subject": "",
                        "from": "",
                        "date": "",
                    }
                )

        return messages

    # ============================================================
    # FIRST GMAIL MESSAGE
    # ============================================================

    @classmethod
    def _extract_first_gmail_message_id(
        cls,
        result,
    ) -> str | None:

        messages = (
            cls._extract_gmail_messages(
                result
            )
        )

        if not messages:
            return None

        return messages[0]["id"]

    # ============================================================
    # SENDER
    # ============================================================

    @staticmethod
    def _extract_sender_name(
        sender: str,
    ) -> str:

        if not sender:
            return "Unknown sender"

        sender = sender.strip()

        match = re.match(
            r'^"?([^"<]+?)"?\s*<[^>]+>$',
            sender,
        )

        if match:
            return match.group(1).strip()

        return sender

    # ============================================================
    # UNIQUE SENDERS
    # ============================================================

    @classmethod
    def _extract_unique_senders(
        cls,
        result,
    ) -> list[str]:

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

    # ============================================================
    # GMAIL SUMMARY
    # ============================================================

    @classmethod
    def _summarize_gmail_inbox(
        cls,
        result,
    ) -> str:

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
    # GMAIL TODAY
    # ============================================================

    def _handle_gmail_today_action(
        self,
        result,
        action: str,
    ):

        messages = (
            self._extract_gmail_messages(
                result
            )
        )

        if action == "count_today":

            count = len(messages)

            if count == 0:
                response = (
                    "You received no emails today."
                )

            elif count == 1:
                response = (
                    "You received 1 email today."
                )

            else:
                response = (
                    f"You received {count} "
                    "emails today."
                )

            self._print_response(
                response
            )

            return response

        if action == "senders_today":

            senders = (
                self._extract_unique_senders(
                    result
                )
            )

            if not senders:

                response = (
                    "You haven't received any "
                    "emails today."
                )

            elif len(senders) == 1:

                response = (
                    f"Today's email was from "
                    f"{senders[0]}."
                )

            else:

                response = (
                    "Today's emails were from "
                    + ", ".join(senders)
                    + "."
                )

            self._print_response(
                response
            )

            return response

        return None

    # ============================================================
    # GMAIL READ FIRST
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

        print(
            "[GMAIL] Reading:"
            f" {message_id}"
        )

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
                "I found the email, but I "
                f"couldn't read it: {error}"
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

    # ============================================================
    # SPOTIFY TRACK ID
    # ============================================================

    @staticmethod
    def _extract_first_spotify_track_id(
        result,
    ) -> str | None:

        text = JarvisEngine.format_mcp_result(
            result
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
        track_id: str,
    ) -> str:

        return (
            f"spotify:track:{track_id}"
        )

    # ============================================================
    # COMMANDS
    # ============================================================

    def load_commands(self):

        print(
            "[ENGINE] Loading command router..."
        )

        if self.provider_manager is None:

            raise RuntimeError(
                "ProviderManager must be initialized."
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
        print("[VOICE] Initializing voice system...")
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

        print("[ENGINE] Provider system: OK")
        print("[ENGINE] Command system: OK")
        print("[ENGINE] MCP system: OK")
        print("[ENGINE] Voice system: OK")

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
        print("[MEMORY] Long-term memory: READY")
        print("[MCP] MCP automation: READY")
        print("[MCP] Spotify: READY")
        print("[MCP] Gmail: READY")
        print("[VOICE] Voice input: READY")
        print("[VAD] Voice detection: READY")
        print("[STT] Speech recognition: READY")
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
        # Shutdown
        # --------------------------------------------------------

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

        # --------------------------------------------------------
        # Parse intent
        # --------------------------------------------------------

        intent = self.intent_parser.parse(
            message
        )

        print(
            "[INTENT]"
            f" {intent.intent}"
        )

        if intent.entities:

            print(
                "[ENTITIES]"
                f" {intent.entities}"
            )

        # ========================================================
        # MCP DIRECT PATH
        # ========================================================
        #
        # IMPORTANT FIX:
        #
        # Do not allow CommandRouter's old MCP validation to
        # reject a tool that is actually registered.
        #
        # If IntentParser identified an MCP intent, let the Engine
        # own MCP execution.
        # ========================================================

        if intent.intent == "mcp_tool":

            request = self._build_mcp_request(
                intent
            )

            if request is not None:

                return (
                    self.handle_mcp_tool_request(
                        request
                    )
                )

        # --------------------------------------------------------
        # Normal CommandRouter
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

        # --------------------------------------------------------
        # MCP returned by router
        # --------------------------------------------------------

        if (
            handled
            and isinstance(response, dict)
            and response.get("type")
            == "mcp_tool_call"
        ):

            return (
                self.handle_mcp_tool_request(
                    response
                )
            )

        # --------------------------------------------------------
        # Normal command
        # --------------------------------------------------------

        if handled:

            self._print_response(
                response
            )

            return response

        # ========================================================
        # AI
        # ========================================================

        try:

            memory_context = (
                self.command_router
                .get_memory_context(
                    message
                )
            )

            if self.provider_manager is None:

                raise RuntimeError(
                    "ProviderManager is not initialized."
                )

            print(
                "[PROVIDER] Processing with"
                f" {self.provider_manager.get_provider_name()}..."
            )

            reply = self.provider_manager.chat(
                message,
                memory_context=memory_context,
            )

            self._print_response(
                reply
            )

            return reply

        except Exception as error:

            print(
                "[ENGINE ERROR]"
                f" {error}"
            )

            return None

    # ============================================================
    # BUILD MCP REQUEST DIRECTLY FROM INTENT
    # ============================================================

    @staticmethod
    def _build_mcp_request(
        intent,
    ) -> dict | None:

        """
        Extract MCP request information from Intent.

        This intentionally supports multiple IntentParser entity
        layouts because the parser has evolved during development.
        """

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
        request: dict,
    ):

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

        print()
        print("[MCP] Executing tool")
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
            f" {arguments}"
        )

        if not server_name:

            response = (
                "[MCP] No MCP server was specified."
            )

            self._print_response(
                response
            )

            return response

        if not tool_name:

            response = (
                "[MCP] No MCP tool was specified."
            )

            self._print_response(
                response
            )

            return response

        # --------------------------------------------------------
        # Internal JARVIS action
        # --------------------------------------------------------

        jarvis_action = arguments.get(
            "_jarvis_action"
        )

        clean_arguments = dict(
            arguments
        )

        clean_arguments.pop(
            "_jarvis_action",
            None,
        )

        # --------------------------------------------------------
        # Resolve first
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

        except Exception as error:

            print(
                "[MCP ERROR]"
                f" {error}"
            )

            response = (
                f"I couldn't execute "
                f"{server_name}.{resolved_tool}: "
                f"{error}"
            )

            self._print_response(
                response
            )

            return response

        print(
            "[MCP] Tool execution successful."
        )

        # ========================================================
        # GMAIL
        # ========================================================

        if (
            server_name.lower() == "gmail"
            and resolved_tool.lower()
            == "search_emails"
        ):

            if jarvis_action == (
                "read_first_result"
            ):

                return (
                    self._handle_gmail_read_first_result(
                        result
                    )
                )

            if jarvis_action in (
                "count_today",
                "senders_today",
            ):

                return (
                    self._handle_gmail_today_action(
                        result,
                        jarvis_action,
                    )
                )

            if jarvis_action in (
                "summarize_results",
                "summarize_inbox",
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

            if jarvis_action == (
                "summarize_senders"
            ):

                senders = (
                    self._extract_unique_senders(
                        result
                    )
                )

                if not senders:

                    response = (
                        "I couldn't find any "
                        "email senders."
                    )

                else:

                    response = (
                        "Your recent emails are from "
                        + ", ".join(senders)
                        + "."
                    )

                self._print_response(
                    response
                )

                return response

        # ========================================================
        # SPOTIFY
        # ========================================================

        if (
            server_name.lower() == "spotify"
            and resolved_tool.lower()
            == "searchspotify"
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
    # SPOTIFY MULTI-STEP
    # ============================================================

    def _handle_spotify_search_action(
        self,
        search_result,
        action: str,
    ):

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

        uri = (
            self._spotify_track_uri(
                track_id
            )
        )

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

        try:

            result = self.execute_mcp_tool(
                "spotify",
                tool,
                {
                    "uri": uri
                },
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

        response = self.format_mcp_result(
            result
        )

        if not response or response.startswith(
            "The MCP tool returned"
        ):

            if action == "play_first_result":

                response = (
                    "Playing the first matching track."
                )

            else:

                response = (
                    "Added the first matching track "
                    "to your queue."
                )

        self._print_response(
            response
        )

        return response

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

        print("Speak to JARVIS.")
        print("Say 'exit' or 'quit' to stop.")
        print("Press Ctrl+C to stop.")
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
                "[ENGINE] Keyboard interrupt received."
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
                    "[MCP] Shutdown signal error:"
                    f" {error}"
                )

        # --------------------------------------------------------
        # Wait for lifecycle
        # --------------------------------------------------------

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

        # --------------------------------------------------------
        # Stop loop
        # --------------------------------------------------------

        try:

            loop.call_soon_threadsafe(
                loop.stop
            )

        except Exception as error:

            print(
                "[MCP] Event loop stop error:"
                f" {error}"
            )

        # --------------------------------------------------------
        # Join thread
        # --------------------------------------------------------

        thread = self._mcp_thread

        if (
            thread is not None
            and thread.is_alive()
        ):

            thread.join(
                timeout=self.MCP_THREAD_JOIN_TIMEOUT
            )

        # --------------------------------------------------------
        # Clear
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
    # TEXT LOOP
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