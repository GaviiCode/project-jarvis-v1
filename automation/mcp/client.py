from __future__ import annotations

from contextlib import AsyncExitStack
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPClient:
    """
    Generic MCP client for JARVIS.

    Supports local stdio MCP servers such as:

        Spotify
        Gmail
        Tavily
        Future MCP servers
    """

    def __init__(
        self,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        cwd: str | None = None,
    ):

        self.command = command

        self.args = args or []

        self.env = env

        self.cwd = cwd

        self._session: ClientSession | None = None

        self._exit_stack: AsyncExitStack | None = None

        self._connected = False

    # ============================================================
    # CONNECT
    # ============================================================

    async def connect(self) -> None:

        if self._connected:
            raise RuntimeError(
                "MCP client is already connected."
            )

        exit_stack = AsyncExitStack()

        try:

            await exit_stack.__aenter__()

            server_parameters = StdioServerParameters(
                command=self.command,
                args=self.args,
                env=self.env,
                cwd=self.cwd,
            )

            read_stream, write_stream = (
                await exit_stack.enter_async_context(
                    stdio_client(
                        server_parameters
                    )
                )
            )

            session = ClientSession(
                read_stream,
                write_stream,
            )

            self._session = (
                await exit_stack.enter_async_context(
                    session
                )
            )

            await self._session.initialize()

            self._exit_stack = exit_stack
            self._connected = True

            print(
                "[MCP CLIENT] Connected."
            )

        except Exception:

            try:
                await exit_stack.aclose()
            except Exception as cleanup_error:
                print(
                    "[MCP CLIENT] Cleanup error: "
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

        if not self._connected:
            return

        print(
            "[MCP CLIENT] Disconnecting..."
        )

        exit_stack = self._exit_stack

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

            print(
                "[MCP CLIENT] Cleanup warning: "
                f"{error}"
            )

    # ============================================================
    # STATUS
    # ============================================================

    def is_connected(self) -> bool:

        return self._connected

    # ============================================================
    # LIST TOOLS
    # ============================================================

    async def list_tools(self):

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

        if self._session is None:

            raise RuntimeError(
                "MCP client is not connected."
            )

        return await self._session.call_tool(
            name,
            arguments or {},
        )