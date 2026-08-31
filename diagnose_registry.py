import asyncio

from automation.mcp.manager import MCPManager, create_gmail_config
from automation.mcp.tool_registry import MCPToolRegistry


async def main():

    manager = MCPManager()
    registry = MCPToolRegistry(manager)

    await manager.connect_server(
        create_gmail_config()
    )

    await registry.discover_server("gmail")

    print()
    print("=== RAW REGISTRY STORAGE ===")

    print(registry._tools)

    print()
    print("=== REGISTERED TOOL NAMES ===")

    for key, value in registry._tools.items():

        print("KEY:", key)
        print("TYPE:", type(value))
        print("SERVER:", getattr(value, "server_name", None))
        print("NAME:", getattr(value, "name", None))
        print("TOOL:", getattr(value, "tool", None))
        print()

    await manager.disconnect_all()


asyncio.run(main())
