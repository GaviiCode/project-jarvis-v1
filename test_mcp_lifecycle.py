import asyncio

from automation.mcp.client import MCPClient
from automation.mcp.manager import create_spotify_config


async def main():

    config = create_spotify_config()

    client = MCPClient(
        server_command=config.command,
        server_args=config.args,
    )

    try:

        print("Connecting...")

        await client.connect()

        print("CONNECTED")

        tools = await client.list_tools()

        print(
            f"TOOLS: {len(tools)}"
        )

    finally:

        print("Disconnecting...")

        await client.disconnect()

        print("DONE")


if __name__ == "__main__":

    asyncio.run(main())