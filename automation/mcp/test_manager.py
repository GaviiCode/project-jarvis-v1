import asyncio

from automation.mcp.manager import (
    MCPManager,
    create_spotify_config,
)


async def main():
    manager = MCPManager()

    try:
        print("Connecting to Spotify MCP...")

        await manager.connect_server(
            create_spotify_config()
        )

        print("Connected.")
        print()

        tools = await manager.list_tools("spotify")

        print(f"Spotify tools available: {len(tools)}")
        print()

        for tool in tools:
            print(f"- {tool.name}")

    finally:
        await manager.disconnect_all()

        print()
        print("Disconnected.")


if __name__ == "__main__":
    asyncio.run(main())