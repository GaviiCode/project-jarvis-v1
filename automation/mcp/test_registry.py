import asyncio

from automation.mcp.manager import (
    MCPManager,
    create_spotify_config,
)

from automation.mcp.tool_registry import (
    MCPToolRegistry,
)


async def main():
    manager = MCPManager()
    registry = MCPToolRegistry(manager)

    try:
        print("Connecting to Spotify MCP...")
        await manager.connect_server(
            create_spotify_config()
        )

        print("Connected.")
        print()

        print("Discovering Spotify tools...")

        tools = await registry.discover_server(
            "spotify"
        )

        print(
            f"Registered {len(tools)} Spotify tools."
        )
        print()

        for tool in tools:
            print(
                f"- {tool.server_name}.{tool.name}"
            )

        print()
        print("Registry test successful.")

    finally:
        await manager.disconnect_all()

        print()
        print("Disconnected.")


if __name__ == "__main__":
    asyncio.run(main())