from __future__ import annotations

from automation.mcp.manager import (
    MCPManager,
    create_spotify_config,
)

from automation.mcp.tool_registry import (
    MCPToolRegistry,
)


class SpotifyCommands:
    """
    JARVIS Spotify automation layer.

    Connects to the existing Spotify MCP server and exposes
    deterministic Spotify commands to the command router.
    """

    def __init__(self):

        self.manager = MCPManager()

        self.registry = MCPToolRegistry(
            self.manager
        )

        self._connected = False

    async def connect(self):

        if self._connected:
            return

        print("[SPOTIFY] Connecting to Spotify MCP...")

        await self.manager.connect_server(
            create_spotify_config()
        )

        await self.registry.discover_server(
            "spotify"
        )

        self._connected = True

        print(
            "[SPOTIFY] Spotify MCP connected."
        )

    async def disconnect(self):

        if not self._connected:
            return

        await self.manager.disconnect_all()

        self.registry.clear()

        self._connected = False

        print(
            "[SPOTIFY] Spotify MCP disconnected."
        )

    async def call(
        self,
        tool_name: str,
        arguments: dict | None = None,
    ):

        await self.connect()

        return await self.registry.call_tool(
            "spotify",
            tool_name,
            arguments or {},
        )

    async def now_playing(self):

        return await self.call(
            "getNowPlaying"
        )

    async def play(
        self,
        query: str,
    ):

        # First search Spotify.
        search_result = await self.call(
            "searchSpotify",
            {
                "query": query,
                "type": "track",
                "limit": 5,
            }
        )

        return search_result

    async def pause(self):

        return await self.call(
            "pausePlayback"
        )

    async def resume(self):

        return await self.call(
            "resumePlayback"
        )

    async def next(self):

        return await self.call(
            "skipToNext"
        )

    async def previous(self):

        return await self.call(
            "skipToPrevious"
        )

    async def queue(self):

        return await self.call(
            "getQueue"
        )

    async def volume(
        self,
        volume: int,
    ):

        return await self.call(
            "setVolume",
            {
                "volume": volume
            }
        )