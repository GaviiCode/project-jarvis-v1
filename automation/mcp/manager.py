from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from automation.mcp.client import MCPClient


@dataclass
class MCPServerConfig:
    """
    Configuration for one MCP server.
    """

    name: str
    command: str
    args: list[str]
    env: dict[str, str] | None = None


class MCPManager:
    """
    Manages multiple MCP server connections for JARVIS.

    Currently supported:

        Spotify
        Gmail
    """

    def __init__(self):

        self._servers: dict[str, MCPClient] = {}

    # ============================================================
    # CONNECT
    # ============================================================

    async def connect_server(
        self,
        config: MCPServerConfig,
    ) -> None:

        if config.name in self._servers:

            raise RuntimeError(
                f"MCP server '{config.name}' "
                f"is already connected."
            )

        client = MCPClient(
            server_command=config.command,
            server_args=config.args,
            server_env=config.env,
        )

        await client.connect()

        self._servers[config.name] = client

    # ============================================================
    # DISCONNECT
    # ============================================================

    async def disconnect_server(
        self,
        name: str,
    ) -> None:

        client = self._servers.pop(
            name,
            None,
        )

        if client is None:

            return

        await client.disconnect()

    # ============================================================
    # DISCONNECT ALL
    # ============================================================

    async def disconnect_all(self) -> None:

        for name in list(
            self._servers.keys()
        ):

            await self.disconnect_server(
                name
            )

    # ============================================================
    # GET SERVER
    # ============================================================

    def get_server(
        self,
        name: str,
    ) -> MCPClient:

        client = self._servers.get(
            name
        )

        if client is None:

            raise RuntimeError(
                f"MCP server '{name}' "
                f"is not connected."
            )

        return client

    # ============================================================
    # LIST TOOLS
    # ============================================================

    async def list_tools(
        self,
        server_name: str,
    ):

        client = self.get_server(
            server_name
        )

        return await client.list_tools()

    # ============================================================
    # CALL TOOL
    # ============================================================

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict | None = None,
    ):

        client = self.get_server(
            server_name
        )

        return await client.call_tool(
            tool_name,
            arguments,
        )


# ================================================================
# PROJECT ROOT
# ================================================================

def get_project_root() -> Path:
    """
    Return the JARVIS project root directory.
    """

    return Path(
        __file__
    ).resolve().parents[2]


# ================================================================
# SPOTIFY
# ================================================================

def create_spotify_config() -> MCPServerConfig:
    """
    Create the configuration for the Spotify MCP server.
    """

    project_root = (
        get_project_root()
    )

    spotify_server = (
        project_root
        / "spotify-mcp-server"
        / "build"
        / "index.js"
    )

    if not spotify_server.exists():

        raise FileNotFoundError(
            "Spotify MCP server not found:\n"
            f"{spotify_server}"
        )

    return MCPServerConfig(
        name="spotify",
        command="node",
        args=[
            str(spotify_server)
        ],
    )


# ================================================================
# GMAIL
# ================================================================

def create_gmail_config() -> MCPServerConfig:
    """
    Create the configuration for the Gmail MCP server.

    The Gmail MCP package handles Google OAuth itself.

    Required OAuth file:

        %USERPROFILE%\\.gmail-mcp\\gcp-oauth.keys.json
    """

    return MCPServerConfig(
        name="gmail",

        command="npx",

        args=[
            "-y",
            "@gongrzhe/server-gmail-autoauth-mcp",
        ],
    )