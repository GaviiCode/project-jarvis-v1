from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mcp.types import Tool

from automation.mcp.manager import MCPManager


@dataclass
class RegisteredTool:
    """
    Represents an MCP tool registered with JARVIS.
    """

    server_name: str
    tool: Tool

    @property
    def name(self) -> str:
        return self.tool.name

    @property
    def description(self) -> str:
        return self.tool.description or ""

    @property
    def input_schema(self) -> dict[str, Any]:
        """
        Return the MCP tool input schema.

        Supports both modern and older MCP SDK versions.
        """

        schema = getattr(
            self.tool,
            "input_schema",
            None,
        )

        if schema is None:

            schema = getattr(
                self.tool,
                "inputSchema",
                None,
            )

        return schema or {}


class MCPToolRegistry:
    """
    Central registry for MCP tools exposed by
    connected MCP servers.

    The registry belongs to the JarvisEngine MCP
    lifecycle and is populated after each server
    connects.
    """

    def __init__(
        self,
        manager: MCPManager,
    ):

        self.manager = manager

        self._tools: dict[str, RegisteredTool] = {}

    # ============================================================
    # DISCOVERY
    # ============================================================

    async def discover_server(
        self,
        server_name: str,
    ) -> list[RegisteredTool]:
        """
        Discover and register all tools exposed by
        one MCP server.
        """

        server_name = str(
            server_name
        ).strip()

        # ------------------------------------------------------
        # FIX: MCPManager exposes tool discovery through
        # discover_tools(), not list_tools(). The registry was
        # previously calling a method that does not exist on
        # MCPManager, which raised an AttributeError and, because
        # Spotify connects first and was not wrapped in a
        # try/except in the engine, took down the entire MCP
        # startup sequence before Gmail or Web were ever
        # attempted.
        # ------------------------------------------------------

        tools = await self.manager.discover_tools(
            server_name
        )

        registered_tools: list[RegisteredTool] = []

        for tool in tools:

            tool_name = str(
                tool.name
            ).strip()

            registered = RegisteredTool(
                server_name=server_name,
                tool=tool,
            )

            key = self._make_key(
                server_name,
                tool_name,
            )

            self._tools[key] = registered

            registered_tools.append(
                registered
            )

        print(
            f"[MCP REGISTRY] "
            f"{server_name}: "
            f"{len(registered_tools)} tools registered."
        )

        return registered_tools

    async def discover_all(
        self,
        server_names: list[str] | None = None,
    ) -> list[RegisteredTool]:
        """
        Discover tools from all specified MCP servers.
        """

        if server_names is None:

            server_names = list(
                self.manager._servers.keys()
            )

        discovered: list[RegisteredTool] = []

        for server_name in server_names:

            tools = await self.discover_server(
                server_name
            )

            discovered.extend(
                tools
            )

        return discovered

    # ============================================================
    # LOOKUP
    # ============================================================

    def get_tool(
        self,
        server_name: str,
        tool_name: str,
    ) -> RegisteredTool:
        """
        Retrieve a registered MCP tool.

        Lookup is normalized so accidental whitespace
        or casing differences don't break commands.
        """

        server_name = str(
            server_name
        ).strip()

        tool_name = str(
            tool_name
        ).strip()

        key = self._make_key(
            server_name,
            tool_name,
        )

        tool = self._tools.get(
            key
        )

        if tool is not None:

            return tool

        # --------------------------------------------------------
        # Case-insensitive fallback
        # --------------------------------------------------------

        normalized_key = (
            key.lower()
        )

        for registered_key, registered_tool in (
            self._tools.items()
        ):

            if registered_key.lower() == normalized_key:

                return registered_tool

        # --------------------------------------------------------
        # Diagnostic information
        # --------------------------------------------------------

        available = sorted(
            self._tools.keys()
        )

        print()
        print(
            "[MCP REGISTRY] Tool lookup failed:"
        )

        print(
            f"[MCP REGISTRY] Requested: {key}"
        )

        if available:

            print(
                "[MCP REGISTRY] "
                "Available tools:"
            )

            for available_tool in available:

                print(
                    f"[MCP REGISTRY]   - "
                    f"{available_tool}"
                )

        else:

            print(
                "[MCP REGISTRY] "
                "Registry is empty."
            )

        print()

        raise KeyError(
            f"MCP tool not found: "
            f"{server_name}.{tool_name}"
        )

    # ============================================================
    # HAS TOOL
    # ============================================================

    def has_tool(
        self,
        server_name: str,
        tool_name: str,
    ) -> bool:
        """
        Return True when a tool is registered.
        """

        try:

            self.get_tool(
                server_name,
                tool_name,
            )

            return True

        except KeyError:

            return False

    # ============================================================
    # LIST
    # ============================================================

    def list_tools(
        self,
        server_name: str | None = None,
    ) -> list[RegisteredTool]:
        """
        Return registered tools.

        If server_name is supplied, only tools belonging
        to that server are returned.
        """

        tools = list(
            self._tools.values()
        )

        if server_name is not None:

            server_name = str(
                server_name
            ).strip()

            tools = [
                tool
                for tool in tools
                if tool.server_name.lower()
                == server_name.lower()
            ]

        return tools

    # ============================================================
    # LIST NAMES
    # ============================================================

    def list_tool_names(
        self,
        server_name: str | None = None,
    ) -> list[str]:
        """
        Return the names of registered tools.
        """

        return [
            tool.name
            for tool in self.list_tools(
                server_name
            )
        ]

    # ============================================================
    # CALL
    # ============================================================

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ):
        """
        Call a registered MCP tool.
        """

        registered_tool = self.get_tool(
            server_name,
            tool_name,
        )

        if arguments is None:

            arguments = {}

        return await self.manager.call_tool(
            registered_tool.server_name,
            registered_tool.name,
            arguments,
        )

    # ============================================================
    # CLEAR
    # ============================================================

    def clear(self) -> None:
        """
        Remove all registered tools.
        """

        self._tools.clear()

        print(
            "[MCP REGISTRY] Registry cleared."
        )

    # ============================================================
    # INTERNAL
    # ============================================================

    @staticmethod
    def _make_key(
        server_name: str,
        tool_name: str,
    ) -> str:
        """
        Create a normalized unique identifier.
        """

        return (
            f"{str(server_name).strip()}."
            f"{str(tool_name).strip()}"
        )