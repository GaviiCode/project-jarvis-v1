import asyncio

from automation.mcp.manager import MCPManager, create_gmail_config
from automation.mcp.tool_registry import MCPToolRegistry


async def main():

    manager = MCPManager()
    registry = MCPToolRegistry(manager)

    try:

        print("[TEST] Connecting Gmail...")

        await manager.connect_server(
            create_gmail_config()
        )

        print("[TEST] Discovering Gmail tools...")

        await registry.discover_server("gmail")

        print("[TEST] Calling Gmail list_email_labels...")

        result = await registry.call_tool(
            "gmail",
            "list_email_labels",
            {},
        )

        print()
        print("================================")
        print("       GMAIL TOOL RESULT")
        print("================================")
        print(result)
        print("================================")
        print()

    finally:

        await manager.disconnect_all()


asyncio.run(main())