import asyncio

from automation.mcp.manager import MCPManager, create_gmail_config
from automation.mcp.tool_registry import MCPToolRegistry


async def main():

    manager = MCPManager()
    registry = MCPToolRegistry(manager)

    print("[TEST] Connecting Gmail...")

    await manager.connect_server(
        create_gmail_config()
    )

    print("[TEST] Discovering Gmail tools...")

    tools = await registry.discover_server("gmail")

    print()
    print("================================")
    print("       GMAIL MCP TOOLS")
    print("================================")

    for tool in tools:
        print(tool.name)

    print("================================")
    print()

    await manager.disconnect_all()


asyncio.run(main())
