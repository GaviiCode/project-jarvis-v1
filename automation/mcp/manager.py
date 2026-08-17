from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from automation.mcp.client import MCPClient


@dataclass
class MCPServerConfig:
    name: str
    command: str
    args: list[str]


class MCPManager:
    """
    Manages multiple MCP server connections for JARVIS.
    """

    def __init__(self):
        self._servers: dict[str, MCPClient] = {}

    async def connect_server(
        self,
        config: MCPServerConfig,
    ) -> None:
        """
        Connect to an MCP server.
        """

        if config.name in self._servers:
            raise RuntimeError(
                f"MCP server '{config.name}' is already connected."
            )

        client = MCPClient(
            server_command=config.command,
            server_args=config.args,
        )

        await client.connect()

        self._servers[config.name] = client

    async def disconnect_server(
        self,
        name: str,
    ) -> None:
        """
        Disconnect a specific MCP server.
        """

        client = self._servers.pop(name, None)

        if client is None:
            return

        await client.disconnect()

    async def disconnect_all(self) -> None:
        """
        Disconnect all MCP servers.
        """

        for name in list(self._servers.keys()):
            await self.disconnect_server(name)

    def get_server(self, name: str) -> MCPClient:
        """
        Get a connected MCP client.
        """

        client = self._servers.get(name)

        if client is None:
            raise RuntimeError(
                f"MCP server '{name}' is not connected."
            )

        return client

    async def list_tools(self, server_name: str):
        """
        List tools exposed by a specific MCP server.
        """

        client = self.get_server(server_name)

        return await client.list_tools()

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict | None = None,
    ):
        """
        Call a tool on a specific MCP server.
        """

        client = self.get_server(server_name)

        return await client.call_tool(
            tool_name,
            arguments,
        )


def get_project_root() -> Path:
    """
    Return the JARVIS project root directory.
    """

    return Path(__file__).resolve().parents[2]


def create_spotify_config() -> MCPServerConfig:
    """
    Create the configuration for the Spotify MCP server.
    """

    project_root = get_project_root()

    spotify_server = (
        project_root
        / "spotify-mcp-server"
        / "build"
        / "index.js"
    )

    if not spotify_server.exists():
        raise FileNotFoundError(
            f"Spotify MCP server not found:\n{spotify_server}"
        )

    return MCPServerConfig(
        name="spotify",
        command="node",
        args=[str(spotify_server)],
    )