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
        return self.tool.inputSchema


class MCPToolRegistry:
    """
    Central registry for tools exposed by connected MCP servers.
    """

    def __init__(self, manager: MCPManager):
        self.manager = manager

        self._tools: dict[str, RegisteredTool] = {}

    async def discover_server(
        self,
        server_name: str,
    ) -> list[RegisteredTool]:
        """
        Discover and register all tools exposed by an MCP server.
        """

        tools = await self.manager.list_tools(server_name)

        registered_tools: list[RegisteredTool] = []

        for tool in tools:
            registered = RegisteredTool(
                server_name=server_name,
                tool=tool,
            )

            key = self._make_key(
                server_name,
                tool.name,
            )

            self._tools[key] = registered
            registered_tools.append(registered)

        return registered_tools

    async def discover_all(
        self,
        server_names: list[str] | None = None,
    ) -> list[RegisteredTool]:
        """
        Discover tools from multiple connected MCP servers.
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

            discovered.extend(tools)

        return discovered

    def get_tool(
        self,
        server_name: str,
        tool_name: str,
    ) -> RegisteredTool:
        """
        Retrieve a registered tool.
        """

        key = self._make_key(
            server_name,
            tool_name,
        )

        tool = self._tools.get(key)

        if tool is None:
            raise KeyError(
                f"MCP tool not found: "
                f"{server_name}.{tool_name}"
            )

        return tool

    def list_tools(
        self,
        server_name: str | None = None,
    ) -> list[RegisteredTool]:
        """
        Return registered tools.

        If server_name is supplied, only tools from that
        server are returned.
        """

        tools = list(self._tools.values())

        if server_name is not None:
            tools = [
                tool
                for tool in tools
                if tool.server_name == server_name
            ]

        return tools

    async def call_tool(
        self,
        server_name: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ):
        """
        Call a registered MCP tool.
        """

        # Verify that the tool exists in the registry.
        self.get_tool(
            server_name,
            tool_name,
        )

        return await self.manager.call_tool(
            server_name,
            tool_name,
            arguments,
        )

    def clear(self) -> None:
        """
        Remove all registered tools.
        """

        self._tools.clear()

    @staticmethod
    def _make_key(
        server_name: str,
        tool_name: str,
    ) -> str:
        """
        Create a unique identifier for an MCP tool.
        """

        return f"{server_name}.{tool_name}"