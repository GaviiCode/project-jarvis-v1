from __future__ import annotations

import asyncio
from pathlib import Path
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    """
    Generic MCP client for connecting JARVIS to an MCP server
    running through stdio.

    The MCP transport uses AnyIO task groups internally.
    Therefore the stdio/session context managers are kept alive
    through an AsyncExitStack so they are entered and exited
    within the same async execution context.
    """

    def __init__(
        self,
        server_command: str,
        server_args: list[str] | None = None,
    ):

        self.server_command = server_command
        self.server_args = server_args or []

        self._session: ClientSession | None = None

        # --------------------------------------------------------
        # Async context manager lifecycle
        # --------------------------------------------------------

        self._exit_stack: AsyncExitStack | None = None

        # --------------------------------------------------------
        # Connection state
        # --------------------------------------------------------

        self._connected = False

    # ============================================================
    # CONNECT
    # ============================================================

    async def connect(self) -> None:
        """
        Start the MCP server and establish a client session.

        Everything belonging to the MCP transport is entered through
        one AsyncExitStack. This is important because the MCP stdio
        transport internally owns an AnyIO task group.
        """

        if self._connected:

            raise RuntimeError(
                "MCP client is already connected."
            )

        # --------------------------------------------------------
        # Create one lifecycle owner for the entire connection.
        # --------------------------------------------------------

        exit_stack = AsyncExitStack()

        try:

            await exit_stack.__aenter__()

            # ----------------------------------------------------
            # Server parameters
            # ----------------------------------------------------

            server_parameters = StdioServerParameters(
                command=self.server_command,
                args=self.server_args,
            )

            # ----------------------------------------------------
            # Enter stdio transport.
            # ----------------------------------------------------

            read_stream, write_stream = (
                await exit_stack.enter_async_context(
                    stdio_client(
                        server_parameters
                    )
                )
            )

            # ----------------------------------------------------
            # Create MCP session.
            # ----------------------------------------------------

            session = ClientSession(
                read_stream,
                write_stream,
            )

            # ----------------------------------------------------
            # Enter MCP session context.
            # ----------------------------------------------------

            self._session = (
                await exit_stack.enter_async_context(
                    session
                )
            )

            # ----------------------------------------------------
            # Initialize MCP protocol.
            # ----------------------------------------------------

            await self._session.initialize()

            # ----------------------------------------------------
            # Save lifecycle only AFTER successful initialization.
            # ----------------------------------------------------

            self._exit_stack = exit_stack
            self._connected = True

            print(
                "[MCP CLIENT] Connected."
            )

        except Exception:

            # ----------------------------------------------------
            # If anything failed during connection, clean up using
            # the SAME async context that was created above.
            # ----------------------------------------------------

            try:

                await exit_stack.aclose()

            except Exception as cleanup_error:

                print(
                    "[MCP CLIENT] Connection cleanup error: "
                    f"{cleanup_error}"
                )

            self._session = None
            self._exit_stack = None
            self._connected = False

            raise

    # ============================================================
    # DISCONNECT
    # ============================================================

    async def disconnect(self) -> None:
        """
        Cleanly close the MCP session and stdio transport.

        IMPORTANT:

        We do not manually call __aexit__ on stdio_client or
        ClientSession anymore.

        AsyncExitStack owns both contexts and exits them in reverse
        order inside the same async lifecycle in which they were
        entered.
        """

        if not self._connected:

            return

        print(
            "[MCP CLIENT] Disconnecting..."
        )

        exit_stack = self._exit_stack

        # --------------------------------------------------------
        # Clear state first so repeated disconnect calls become
        # harmless.
        # --------------------------------------------------------

        self._exit_stack = None
        self._session = None
        self._connected = False

        if exit_stack is None:

            return

        try:

            await exit_stack.aclose()

            print(
                "[MCP CLIENT] Disconnected."
            )

        except Exception as error:

            # ----------------------------------------------------
            # Cleanup should not crash the entire JARVIS shutdown.
            # ----------------------------------------------------

            print(
                "[MCP CLIENT] Cleanup warning: "
                f"{error}"
            )

    # ============================================================
    # CONNECTION STATUS
    # ============================================================

    def is_connected(self) -> bool:
        """
        Return whether the MCP client currently has an active
        connection.
        """

        return self._connected

    # ============================================================
    # LIST TOOLS
    # ============================================================

    async def list_tools(self):
        """
        Return all tools exposed by the connected MCP server.
        """

        if self._session is None:

            raise RuntimeError(
                "MCP client is not connected."
            )

        result = await self._session.list_tools()

        return result.tools

    # ============================================================
    # CALL TOOL
    # ============================================================

    async def call_tool(
        self,
        name: str,
        arguments: dict | None = None,
    ):
        """
        Call an MCP tool by name.
        """

        if self._session is None:

            raise RuntimeError(
                "MCP client is not connected."
            )

        return await self._session.call_tool(
            name,
            arguments or {},
        )


# ================================================================
# STANDALONE TEST
# ================================================================

async def main():
    """
    Basic standalone MCP connectivity test.
    """

    project_root = (
        Path(__file__).resolve().parents[2]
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

    client = MCPClient(
        server_command="node",
        server_args=[
            str(spotify_server)
        ],
    )

    try:

        print(
            "Connecting to Spotify MCP server..."
        )

        await client.connect()

        print(
            "Connected successfully."
        )

        print()

        tools = await client.list_tools()

        print(
            f"Discovered {len(tools)} Spotify tools:"
        )

        print()

        for tool in tools:

            print(
                f"- {tool.name}"
            )

            if getattr(
                tool,
                "description",
                None,
            ):

                print(
                    f"  {tool.description}"
                )

            print()

    finally:

        await client.disconnect()

        print(
            "Disconnected from Spotify MCP server."
        )


# ================================================================
# ENTRY POINT
# ================================================================

if __name__ == "__main__":

    asyncio.run(main())