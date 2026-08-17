import asyncio
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    """
    Generic MCP client for connecting JARVIS to an MCP server
    running through stdio.
    """

    def __init__(self, server_command: str, server_args: list[str] | None = None):
        self.server_command = server_command
        self.server_args = server_args or []

        self._session: ClientSession | None = None
        self._stdio_context = None
        self._session_context = None

    async def connect(self) -> None:
        """Start the MCP server and establish a client session."""

        server_parameters = StdioServerParameters(
            command=self.server_command,
            args=self.server_args,
        )

        self._stdio_context = stdio_client(server_parameters)

        read_stream, write_stream = await self._stdio_context.__aenter__()

        self._session_context = ClientSession(
            read_stream,
            write_stream,
        )

        self._session = await self._session_context.__aenter__()

        await self._session.initialize()

    async def disconnect(self) -> None:
        """Close the MCP session and server process."""

        if self._session_context is not None:
            await self._session_context.__aexit__(None, None, None)
            self._session_context = None

        if self._stdio_context is not None:
            await self._stdio_context.__aexit__(None, None, None)
            self._stdio_context = None

        self._session = None

    async def list_tools(self):
        """Return all tools exposed by the connected MCP server."""

        if self._session is None:
            raise RuntimeError("MCP client is not connected.")

        result = await self._session.list_tools()

        return result.tools

    async def call_tool(self, name: str, arguments: dict | None = None):
        """Call an MCP tool by name."""

        if self._session is None:
            raise RuntimeError("MCP client is not connected.")

        return await self._session.call_tool(
            name,
            arguments or {},
        )


async def main():
    """Basic standalone MCP connectivity test."""

    project_root = Path(__file__).resolve().parents[2]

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

    client = MCPClient(
        server_command="node",
        server_args=[str(spotify_server)],
    )

    try:
        print("Connecting to Spotify MCP server...")

        await client.connect()

        print("Connected successfully.")
        print()

        tools = await client.list_tools()

        print(f"Discovered {len(tools)} Spotify tools:")
        print()

        for tool in tools:
            print(f"- {tool.name}")
            print(f"  {tool.description}")
            print()

    finally:
        await client.disconnect()

        print("Disconnected from Spotify MCP server.")


if __name__ == "__main__":
    asyncio.run(main())