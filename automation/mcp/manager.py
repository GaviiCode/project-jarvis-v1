from __future__ import annotations

import asyncio
import os
from config.gmail_accounts import active_account, active_paths
import sys
import threading
from dataclasses import dataclass
from typing import Any
from dotenv import load_dotenv
from automation.mcp.client import MCPClient
from config.env_keys import clean

load_dotenv()

# ============================================================
# MCP SERVER CONFIGURATION
# ============================================================

@dataclass
class MCPServerConfig:
    """
    Configuration for one MCP server.

    Example:

        MCPServerConfig(
            name="spotify",
            command="npx",
            args=[
                "-y",
                "@jddoesdev/spotify-mcp-server@1.0.6",
            ],
            env={
                "SPOTIFY_CLIENT_ID": "...",
                "SPOTIFY_CLIENT_SECRET": "...",
                "SPOTIFY_REDIRECT_URI": "...",
},
            },
        )
    """

    name: str
    command: str
    args: list[str]
    env: dict[str, str] | None = None

    # Optional working directory.
    cwd: str | None = None

    # Automatically reconnect when enabled.
    auto_reconnect: bool = True

    # Maximum number of reconnect attempts.
    max_reconnect_attempts: int = 3


# ============================================================
# MCP SERVER STATE
# ============================================================

@dataclass
class MCPServer:
    """
    Runtime state for a connected MCP server.
    """

    config: MCPServerConfig
    client: MCPClient | None = None

    connected: bool = False
    connecting: bool = False

    reconnect_attempts: int = 0

    last_error: Exception | None = None


# ============================================================
# MCP MANAGER
# ============================================================

class MCPManager:
    """
    Central MCP lifecycle manager for JARVIS.

    Responsibilities:

        - Register MCP servers
        - Connect MCP servers
        - Disconnect MCP servers
        - Discover MCP tools
        - Execute MCP tools
        - Keep connections alive
        - Reconnect failed servers
        - Provide server status
        - Safely shut everything down

    The manager intentionally does NOT contain natural-language
    command parsing.

    Natural language:

        IntentParser
            ↓
        JarvisEngine
            ↓
        MCPToolRegistry
            ↓
        MCPManager
            ↓
        MCP server
    """

    # ========================================================
    # INITIALIZATION
    # ========================================================

    def __init__(self):

        self._servers: dict[str, MCPServer] = {}

        self._lock = threading.RLock()

        self._shutdown = False

        self._initialized = False

    # ========================================================
    # SERVER REGISTRATION
    # ========================================================

    def register_server(
        self,
        config: MCPServerConfig,
    ) -> MCPServer:

        if not isinstance(
            config,
            MCPServerConfig,
        ):
            raise TypeError(
                "config must be an MCPServerConfig."
            )

        name = config.name.strip()

        if not name:

            raise ValueError(
                "MCP server name cannot be empty."
            )

        key = name.lower()

        with self._lock:

            if key in self._servers:

                raise RuntimeError(
                    f"MCP server already registered: {name}"
                )

            server = MCPServer(
                config=config
            )

            self._servers[key] = server

        print(
            f"[MCP] Registered server: {name}"
        )

        return server

    # ========================================================
    # SERVER LOOKUP
    # ========================================================

    def get_server(
        self,
        server_name: str,
    ) -> MCPServer:

        if not server_name:

            raise RuntimeError(
                "MCP server name is empty."
            )

        key = str(
            server_name
        ).strip().lower()

        with self._lock:

            server = self._servers.get(
                key
            )

        if server is None:

            raise RuntimeError(
                f"MCP server not found: "
                f"{server_name}"
            )

        return server

    # ========================================================
    # LIST SERVERS
    # ========================================================

    def list_servers(self) -> list[str]:

        with self._lock:

            return [
                server.config.name
                for server in self._servers.values()
            ]

    # ========================================================
    # CONNECT SERVER
    # ========================================================

    async def connect_server(
        self,
        config: MCPServerConfig,
    ) -> MCPServer:

        if self._shutdown:

            raise RuntimeError(
                "MCPManager is shutting down."
            )

        key = config.name.strip().lower()

        # ----------------------------------------------------
        # Register if necessary
        # ----------------------------------------------------

        with self._lock:

            server = self._servers.get(
                key
            )

            if server is None:

                server = MCPServer(
                    config=config
                )

                self._servers[key] = server

            else:

                server.config = config

        # ----------------------------------------------------
        # Already connected
        # ----------------------------------------------------

        if server.connected and server.client:

            print(
                f"[MCP] {config.name} already connected."
            )

            return server

        # ----------------------------------------------------
        # Prevent duplicate connection attempts
        # ----------------------------------------------------

        if server.connecting:

            raise RuntimeError(
                f"MCP server is already connecting: "
                f"{config.name}"
            )

        server.connecting = True
        server.last_error = None

        try:

            print(
                f"[MCP] Starting server: "
                f"{config.name}"
            )

            print(
                f"[MCP] Command: "
                f"{config.command}"
            )

            print(
                f"[MCP] Arguments: "
                f"{config.args}"
            )

            # ------------------------------------------------
            # Environment
            # ------------------------------------------------

            environment = os.environ.copy()

            if config.env:

                for key_name, value in config.env.items():

                    if value is None:
                        continue

                    environment[
                        str(key_name)
                    ] = str(value)

            # ------------------------------------------------
            # Create client
            # ------------------------------------------------

            client = MCPClient(
                command=config.command,
                args=config.args,
                env=environment,
                cwd=config.cwd,
            )

            # ------------------------------------------------
            # Connect
            # ------------------------------------------------

            await client.connect()

            server.client = client
            server.connected = True
            server.connecting = False
            server.reconnect_attempts = 0
            server.last_error = None

            print(
                f"[MCP] Connected: "
                f"{config.name}"
            )

            return server

        except Exception as error:

            server.connecting = False
            server.connected = False
            server.client = None
            server.last_error = error

            print(
                f"[MCP] Connection failed: "
                f"{config.name}: {error}"
            )

            raise

    # ========================================================
    # CONNECT ALL
    # ========================================================

    async def connect_all(
        self,
        configs: list[MCPServerConfig],
    ) -> dict[str, MCPServer]:

        results: dict[str, MCPServer] = {}

        for config in configs:

            try:

                server = await self.connect_server(
                    config
                )

                results[
                    config.name
                ] = server

            except Exception as error:

                print(
                    f"[MCP] Failed to connect "
                    f"{config.name}: {error}"
                )

        self._initialized = True

        return results

    # ========================================================
    # DISCONNECT SERVER
    # ========================================================

    async def disconnect_server(
        self,
        server_name: str,
    ):

        server = self.get_server(
            server_name
        )

        client = server.client

        if client is None:

            server.connected = False

            return

        print(
            f"[MCP] Disconnecting: "
            f"{server.config.name}"
        )

        try:

            await client.disconnect()

        except Exception as error:

            print(
                f"[MCP] Disconnect error "
                f"for {server.config.name}: "
                f"{error}"
            )

        finally:

            server.client = None
            server.connected = False
            server.connecting = False

    # ========================================================
    # DISCONNECT ALL
    # ========================================================

    async def disconnect_all(self):

        print(
            "[MCP] Disconnecting all servers..."
        )

        with self._lock:

            servers = list(
                self._servers.values()
            )

        for server in servers:

            try:

                await self.disconnect_server(
                    server.config.name
                )

            except Exception as error:

                print(
                    f"[MCP] Failed to disconnect "
                    f"{server.config.name}: "
                    f"{error}"
                )

        self._initialized = False

        print(
            "[MCP] All MCP servers disconnected."
        )

    # ========================================================
    # DISCOVER TOOLS
    # ========================================================

    async def discover_tools(
        self,
        server_name: str,
    ):

        server = self.get_server(
            server_name
        )

        if not server.connected:

            raise RuntimeError(
                f"MCP server is not connected: "
                f"{server_name}"
            )

        if server.client is None:

            raise RuntimeError(
                f"MCP client unavailable: "
                f"{server_name}"
            )

        return await server.client.list_tools()

    # ========================================================
    # CALL TOOL
    # ========================================================

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ):

        if self._shutdown:

            raise RuntimeError(
                "MCPManager is shutting down."
            )

        server = self.get_server(
            server_name
        )

        if not server.connected:

            raise RuntimeError(
                f"MCP server is offline: "
                f"{server_name}"
            )

        client = server.client

        if client is None:

            raise RuntimeError(
                f"MCP client unavailable: "
                f"{server_name}"
            )

        if not tool_name:

            raise RuntimeError(
                "MCP tool name cannot be empty."
            )

        if arguments is None:

            arguments = {}

        print(
            "[MCP] Tool call:"
            f" {server_name}.{tool_name}"
        )

        print(
            "[MCP] Arguments:"
            f" {arguments}"
        )

        try:

            result = await client.call_tool(
                tool_name,
                arguments,
            )

            print(
                "[MCP] Tool completed:"
                f" {server_name}.{tool_name}"
            )

            return result

        except Exception as error:

            server.last_error = error

            print(
                "[MCP] Tool failed:"
                f" {server_name}.{tool_name}: "
                f"{error}"
            )

            # ------------------------------------------------
            # Mark connection unhealthy.
            #
            # We don't automatically reconnect here because
            # some MCP failures are tool-level failures.
            # ------------------------------------------------

            raise

    # ========================================================
    # SERVER STATUS
    # ========================================================

    def is_connected(
        self,
        server_name: str,
    ) -> bool:

        try:

            server = self.get_server(
                server_name
            )

            return (
                server.connected
                and server.client is not None
            )

        except Exception:

            return False

    # ========================================================
    # SERVER INFORMATION
    # ========================================================

    def get_server_status(
        self,
        server_name: str,
    ) -> dict[str, Any]:

        server = self.get_server(
            server_name
        )

        return {
            "name": server.config.name,
            "connected": server.connected,
            "connecting": server.connecting,
            "reconnect_attempts": (
                server.reconnect_attempts
            ),
            "last_error": (
                str(server.last_error)
                if server.last_error
                else None
            ),
        }

    # ========================================================
    # ALL SERVER STATUS
    # ========================================================

    def get_all_server_status(
        self,
    ) -> list[dict[str, Any]]:

        with self._lock:

            servers = list(
                self._servers.values()
            )

        return [
            {
                "name": server.config.name,
                "connected": server.connected,
                "connecting": server.connecting,
                "reconnect_attempts": (
                    server.reconnect_attempts
                ),
                "last_error": (
                    str(server.last_error)
                    if server.last_error
                    else None
                ),
            }
            for server in servers
        ]

    # ========================================================
    # RECONNECT SERVER
    # ========================================================

    async def reconnect_server(
        self,
        server_name: str,
    ):

        server = self.get_server(
            server_name
        )

        if self._shutdown:

            raise RuntimeError(
                "MCPManager is shutting down."
            )

        server.reconnect_attempts += 1

        print(
            f"[MCP] Reconnecting "
            f"{server.config.name} "
            f"(attempt "
            f"{server.reconnect_attempts})..."
        )

        try:

            await self.disconnect_server(
                server.config.name
            )

        except Exception:
            pass

        return await self.connect_server(
            server.config
        )

    # ========================================================
    # HEALTH CHECK
    # ========================================================

    async def health_check(
        self,
        server_name: str,
    ) -> bool:

        server = self.get_server(
            server_name
        )

        if not server.connected:
            return False

        if server.client is None:
            return False

        try:

            await server.client.list_tools()

            return True

        except Exception as error:

            server.last_error = error

            return False

    # ========================================================
    # HEALTH CHECK ALL
    # ========================================================

    async def health_check_all(
        self,
    ) -> dict[str, bool]:

        with self._lock:

            names = [
                server.config.name
                for server in self._servers.values()
            ]

        results = {}

        for name in names:

            try:

                results[name] = (
                    await self.health_check(
                        name
                    )
                )

            except Exception:

                results[name] = False

        return results

    # ========================================================
    # RECONNECT OFFLINE SERVERS
    # ========================================================

    async def reconnect_offline_servers(self):

        if self._shutdown:
            return

        with self._lock:

            servers = list(
                self._servers.values()
            )

        for server in servers:

            if server.connected:
                continue

            if not server.config.auto_reconnect:
                continue

            if (
                server.reconnect_attempts
                >= server.config.max_reconnect_attempts
            ):
                continue

            try:

                await self.reconnect_server(
                    server.config.name
                )

            except Exception as error:

                print(
                    f"[MCP] Reconnect failed "
                    f"for {server.config.name}: "
                    f"{error}"
                )

    # ========================================================
    # SHUTDOWN
    # ========================================================

    async def shutdown(self):

        if self._shutdown:
            return

        self._shutdown = True

        print(
            "[MCP] MCPManager shutdown started."
        )

        try:

            await self.disconnect_all()

        finally:

            with self._lock:

                self._servers.clear()

            self._initialized = False

            print(
                "[MCP] MCPManager shutdown complete."
            )

    # ========================================================
    # PROPERTIES
    # ========================================================

    @property
    def initialized(self) -> bool:

        return self._initialized

    @property
    def shutting_down(self) -> bool:

        return self._shutdown


# ============================================================
# ENVIRONMENT HELPER
# ============================================================

def _get_env(
    name: str,
) -> str | None:

    value = os.getenv(
        name
    )

    value = clean(value)

    if not value:
        return None

    return value


# ============================================================
# WHAT IS SET UP
# ============================================================

SPOTIFY_NOT_SET_UP = (
    "Spotify isn't set up yet. Add its keys in JARVIS Setup, "
    "under Change API keys, then restart JARVIS."
)


def spotify_is_set_up() -> bool:
    """Without both keys the connector can't work, and waiting for it slows the start."""

    return bool(
        _get_env("SPOTIFY_CLIENT_ID")
        and _get_env("SPOTIFY_CLIENT_SECRET")
    )


def gmail_is_set_up() -> bool:
    """The Gmail connector stops at once without Google's sign-in file.

    It also accepts that file from the folder JARVIS runs in.
    """

    sign_in_file = active_paths()[0]

    return sign_in_file.exists() or os.path.exists(sign_in_file.name)


# ============================================================
# SPOTIFY CONFIG
# ============================================================

def create_spotify_config() -> MCPServerConfig:

    env = {}

    client_id = _get_env(
        "SPOTIFY_CLIENT_ID"
    )

    client_secret = _get_env(
        "SPOTIFY_CLIENT_SECRET"
    )

    redirect_uri = _get_env(
        "SPOTIFY_REDIRECT_URI"
    )

    if client_id:
        env["SPOTIFY_CLIENT_ID"] = client_id

    if client_secret:
        env["SPOTIFY_CLIENT_SECRET"] = client_secret

    if redirect_uri:
        env["SPOTIFY_REDIRECT_URI"] = redirect_uri

    return MCPServerConfig(
        name="spotify",
        command="npx",
        args=[
            "-y",
            "@jddoesdev/spotify-mcp-server@1.0.6",
        ],
        env=env,
        auto_reconnect=True,
        max_reconnect_attempts=3,
    )


# ============================================================
# GMAIL CONFIG
# ============================================================

def create_gmail_config() -> MCPServerConfig:

    oauth_path, credentials_path = active_paths()
    oauth_file = str(oauth_path)
    credentials_file = str(credentials_path)

    env = {}

    env["JARVIS_GMAIL_ACCOUNT"] = active_account()

    # --------------------------------------------------------
    # OAuth file
    # --------------------------------------------------------

    env[
        "GMAIL_OAUTH_PATH"
    ] = oauth_file

    # --------------------------------------------------------
    # Credentials
    # --------------------------------------------------------

    env[
        "GMAIL_CREDENTIALS_PATH"
    ] = credentials_file

    return MCPServerConfig(
        name="gmail",
        command="npx",
        args=[
            "-y",
            "@gongrzhe/server-gmail-autoauth-mcp",
        ],
        env=env,
        auto_reconnect=True,
        max_reconnect_attempts=3,
    )


# ============================================================
# TAVILY / WEB CONFIG
# ============================================================

def create_tavily_config() -> MCPServerConfig:

    env = {}

    api_key = _get_env(
        "TAVILY_API_KEY"
    )

    if api_key:

        env[
            "TAVILY_API_KEY"
        ] = api_key

    return MCPServerConfig(
        name="web",
        command="npx",
        args=[
            "-y",
            "tavily-mcp@latest",
        ],
        env=env,
        auto_reconnect=True,
        max_reconnect_attempts=3,
    )


# ============================================================
# LOCAL WEB CONFIG
# ============================================================

def create_local_web_config() -> MCPServerConfig:
    """Use JARVIS's built-in web MCP server without an API key."""

    project_root = os.path.dirname(
        os.path.dirname(
            os.path.dirname(
                os.path.abspath(__file__)
            )
        )
    )

    return MCPServerConfig(
        name="web",
        command=sys.executable,
        args=[
            "-m",
            "automation.web_mcp_server",
        ],
        cwd=project_root,
        auto_reconnect=True,
        max_reconnect_attempts=3,
    )


# ============================================================
# OPTIONAL GENERIC MCP CONFIG
# ============================================================

def create_generic_mcp_config(
    name: str,
    command: str,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
    cwd: str | None = None,
) -> MCPServerConfig:

    return MCPServerConfig(
        name=name,
        command=command,
        args=args or [],
        env=env or {},
        cwd=cwd,
        auto_reconnect=True,
        max_reconnect_attempts=3,
    )
