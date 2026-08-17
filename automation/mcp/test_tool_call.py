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

        print("Discovering tools...")

        await registry.discover_server("spotify")

        print("Tools registered.")
        print()

        print("Calling spotify.getNowPlaying...")
        print()

        result = await registry.call_tool(
            "spotify",
            "getNowPlaying",
        )

        print("Spotify response:")
        print(result)

    finally:
        await manager.disconnect_all()

        print()
        print("Disconnected.")


if __name__ == "__main__":
    asyncio.run(main())