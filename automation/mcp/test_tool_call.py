from __future__ import annotations

import asyncio
import re

from automation.mcp.manager import (
    MCPManager,
    create_spotify_config,
)

from automation.mcp.tool_registry import (
    MCPToolRegistry,
)


# ================================================================
# HELPERS
# ================================================================


def extract_result_text(result) -> str:
    """Extract normal text from an MCP result."""

    if result is None:
        return ""

    content = getattr(result, "content", None)

    if not content:
        return ""

    texts = []

    for item in content:
        text = getattr(item, "text", None)

        if text:
            texts.append(str(text))

    return "\n".join(texts)


def extract_first_track_id(result):
    """
    Extract the first Spotify track ID from an MCP search result.
    """

    text = extract_result_text(result)

    if not text:
        return None

    match = re.search(
        r"\bID:\s*([A-Za-z0-9]+)",
        text,
        re.IGNORECASE,
    )

    if match:
        return match.group(1)

    match = re.search(
        r"spotify:track:([A-Za-z0-9]+)",
        text,
        re.IGNORECASE,
    )

    if match:
        return match.group(1)

    return None


def extract_now_playing_track_id(result):
    """Extract the currently playing Spotify track ID."""

    text = extract_result_text(result)

    if not text:
        return None

    match = re.search(
        r"\*\*ID\*\*:\s*([A-Za-z0-9]+)",
        text,
        re.IGNORECASE,
    )

    if match:
        return match.group(1)

    match = re.search(
        r"\bID:\s*([A-Za-z0-9]+)",
        text,
        re.IGNORECASE,
    )

    if match:
        return match.group(1)

    return None


def extract_track_name(result):
    """Extract the currently playing track name."""

    text = extract_result_text(result)

    if not text:
        return None

    match = re.search(
        r'\*\*Track\*\*:\s*"([^"]+)"',
        text,
        re.IGNORECASE,
    )

    if match:
        return match.group(1)

    return None


# ================================================================
# MAIN TEST
# ================================================================


async def main():

    manager = MCPManager()
    registry = MCPToolRegistry(manager)

    try:

        # ========================================================
        # CONNECT
        # ========================================================

        print()
        print("=" * 70)
        print("SPOTIFY MCP PLAYBACK TEST")
        print("=" * 70)
        print()

        print("Connecting to Spotify MCP...")

        await manager.connect_server(
            create_spotify_config()
        )

        print("[TEST] Connected.")
        print()

        # ========================================================
        # DISCOVER
        # ========================================================

        print("Discovering Spotify tools...")

        tools = await registry.discover_server(
            "spotify"
        )

        print(
            f"[TEST] {len(tools)} tools registered."
        )

        print()

        # ========================================================
        # CHECK REQUIRED TOOLS
        # ========================================================

        tool_names = registry.list_tool_names(
            "spotify"
        )

        print("Checking required Spotify tools...")

        if "playMusic" in tool_names:
            print("[TEST] playMusic FOUND.")
        else:
            print(
                "[TEST] WARNING: playMusic was not found."
            )

        if "getNowPlaying" in tool_names:
            print("[TEST] getNowPlaying FOUND.")
        else:
            print(
                "[TEST] WARNING: getNowPlaying was not found."
            )

        print()

        # ========================================================
        # SEARCH
        # ========================================================

        query = "Generational"

        print(
            f'Searching Spotify for: "{query}"'
        )

        print()

        search_result = await registry.call_tool(
            "spotify",
            "searchSpotify",
            {
                "query": query,
                "type": "track",
                "limit": 5,
            },
        )

        print("SEARCH RESULT:")
        print()

        search_text = extract_result_text(
            search_result
        )

        print(search_text)

        print()

        # ========================================================
        # EXTRACT TRACK ID
        # ========================================================

        requested_track_id = (
            extract_first_track_id(
                search_result
            )
        )

        if not requested_track_id:

            print(
                "[TEST] ERROR: Could not extract "
                "a Spotify track ID."
            )

            return

        print("FIRST TRACK ID:")
        print(requested_track_id)

        print()

        # ========================================================
        # PLAY
        # ========================================================

        print("=" * 70)
        print("ATTEMPTING PLAYBACK")
        print("=" * 70)
        print()

        print("Calling:")
        print("spotify.playMusic")
        print()

        # IMPORTANT:
        #
        # This is the format that successfully reached
        # the Spotify MCP server.
        #
        # Do NOT use:
        #
        #     {"uri": "spotify:track:..."}
        #
        # That previously produced:
        #
        #     Non supported context uri
        #

        play_arguments = {
            "type": "track",
            "id": requested_track_id,
        }

        print("Arguments:")
        print(play_arguments)

        print()

        play_result = await registry.call_tool(
            "spotify",
            "playMusic",
            play_arguments,
        )

        play_text = extract_result_text(
            play_result
        )

        print("PLAY RESULT:")

        if play_text:
            print(play_text)
        else:
            print(play_result)

        print()

        # ========================================================
        # WAIT FOR SPOTIFY PLAYER STATE
        # ========================================================

        print(
            "Waiting for Spotify player state..."
        )

        await asyncio.sleep(1.5)

        print()

        # ========================================================
        # GET NOW PLAYING
        # ========================================================

        print("=" * 70)
        print("VERIFYING ACTUAL PLAYBACK")
        print("=" * 70)
        print()

        now_playing = await registry.call_tool(
            "spotify",
            "getNowPlaying",
            {},
        )

        now_playing_text = extract_result_text(
            now_playing
        )

        print("NOW PLAYING:")

        if now_playing_text:
            print(now_playing_text)
        else:
            print(now_playing)

        print()

        # ========================================================
        # EXTRACT ACTUAL TRACK
        # ========================================================

        actual_track_id = (
            extract_now_playing_track_id(
                now_playing
            )
        )

        actual_track_name = (
            extract_track_name(
                now_playing
            )
        )

        # ========================================================
        # VERIFICATION
        # ========================================================

        print("=" * 70)
        print("PLAYBACK VERIFICATION")
        print("=" * 70)
        print()

        print("REQUESTED TRACK ID:")
        print(requested_track_id)

        print()

        print("ACTUAL TRACK ID:")
        print(
            actual_track_id
            if actual_track_id
            else "None"
        )

        print()

        print("ACTUAL TRACK:")
        print(
            actual_track_name
            if actual_track_name
            else "None"
        )

        print()

        # ========================================================
        # FINAL VERDICT
        # ========================================================

        if (
            actual_track_id
            and actual_track_id.lower()
            == requested_track_id.lower()
        ):

            print("SUCCESS:")
            print(
                "Spotify is actually playing "
                "the requested track."
            )

        elif actual_track_id:

            print("WARNING:")
            print(
                "Spotify reports that another "
                "track is playing."
            )

            print()

            print(
                "The MCP server accepted the "
                "playMusic request, but the Spotify "
                "player did not switch to the requested track."
            )

        else:

            print("WARNING:")
            print(
                "Spotify did not report an active track."
            )

        print()

        print("=" * 70)
        print("SPOTIFY SEARCH -> PLAY TEST COMPLETE")
        print("=" * 70)

    except Exception as error:

        print()

        print("=" * 70)
        print("TEST FAILED")
        print("=" * 70)

        print()

        print(
            f"{type(error).__name__}: {error}"
        )

        print()

        raise

    finally:

        print()

        print(
            "Disconnecting Spotify MCP..."
        )

        try:

            await manager.disconnect_all()

        except Exception as error:

            print(
                "[TEST] Disconnect error:"
                f" {error}"
            )

        print("Disconnected.")
        print()


# ================================================================
# ENTRY POINT
# ================================================================


if __name__ == "__main__":

    asyncio.run(main())