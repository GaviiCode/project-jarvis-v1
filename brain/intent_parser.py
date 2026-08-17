from brain.models import Intent


class IntentParser:
    """
    Determines what the user wants JARVIS to do.

    Supported intent categories:

        Memory:
            remember
            forget
            recall
            memory_summary

        Provider:
            current_provider
            list_providers
            switch_provider
            auto_provider

        Model:
            current_model
            list_models
            switch_model

        MCP / Spotify:
            mcp_tool

    The parser keeps deterministic commands separate from
    normal AI chat.
    """

    def parse(self, message: str) -> Intent:

        message = message.strip()
        lower = message.lower()

        # ========================================================
        # EMPTY MESSAGE
        # ========================================================

        if not message:

            return Intent(
                intent="chat",
                entities={
                    "message": ""
                },
                confidence=1.0
            )

        # ========================================================
        # REMEMBER
        # ========================================================

        remember_prefixes = (
            "remember ",
            "remember that ",
            "remember this ",
            "save ",
            "save that ",
            "save this ",
            "store ",
            "store that ",
            "store this "
        )

        if lower.startswith(remember_prefixes):

            return Intent(
                intent="remember",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        if lower in (
            "remember",
            "save",
            "store"
        ):

            return Intent(
                intent="remember",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        # ========================================================
        # FORGET
        # ========================================================

        forget_prefixes = (
            "forget ",
            "forget that ",
            "forget my ",
            "forget about ",
            "forget this ",
            "remove ",
            "remove my ",
            "remove that ",
            "remove this ",
            "delete ",
            "delete my ",
            "delete that ",
            "delete this "
        )

        if lower.startswith(forget_prefixes):

            return Intent(
                intent="forget",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        if lower in (
            "forget",
            "remove",
            "delete"
        ):

            return Intent(
                intent="forget",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        # ========================================================
        # MEMORY SUMMARY
        # ========================================================

        memory_summary_phrases = (
            "who am i",
            "who am i?",

            "what do you know about me",
            "what do you know about me?",

            "what all do you know about me",
            "what all do you know about me?",

            "what do you remember about me",
            "what do you remember about me?",

            "what all do you remember about me",
            "what all do you remember about me?",

            "tell me about me",
            "tell me about me?",

            "tell me about myself",
            "tell me about myself?",

            "tell me everything about me",
            "tell me everything about me?",

            "tell me what you know about me",
            "tell me what you know about me?",

            "tell me what you remember about me",
            "tell me what you remember about me?",

            "what have you learned about me",
            "what have you learned about me?",

            "summarize my memory",
            "summarize my memory?",

            "summarise my memory",
            "summarise my memory?",

            "show my memory",
            "show my memory?",

            "show me my memory",
            "show me my memory?"
        )

        if lower in memory_summary_phrases:

            return Intent(
                intent="memory_summary",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        # ========================================================
        # RECALL
        # ========================================================

        recall_prefixes = (
            "what is my ",
            "what's my ",
            "whats my ",
            "tell me my ",
            "do you remember my "
        )

        if lower.startswith(recall_prefixes):

            return Intent(
                intent="recall",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        # ========================================================
        # CURRENT MODEL
        # ========================================================

        if lower in (
            "current model",
            "current model?",

            "which model",
            "which model?",

            "what model",
            "what model?",

            "what model are you using",
            "which model are you using",

            "what ai model are you using"
        ):

            return Intent(
                intent="current_model",
                entities={}
            )

        # ========================================================
        # LIST MODELS
        # ========================================================

        if lower in (
            "list models",
            "available models",
            "show models",
            "what models do you have",
            "what models are available"
        ):

            return Intent(
                intent="list_models",
                entities={}
            )

        # ========================================================
        # SWITCH MODEL
        # ========================================================

        if lower.startswith((
            "use model ",
            "switch model to ",
            "switch to model "
        )):

            if lower.startswith(
                "use model "
            ):

                model_name = message[
                    len("use model "):
                ].strip()

            elif lower.startswith(
                "switch model to "
            ):

                model_name = message[
                    len("switch model to "):
                ].strip()

            else:

                model_name = message[
                    len("switch to model "):
                ].strip()

            return Intent(
                intent="switch_model",
                entities={
                    "model": model_name
                },
                confidence=1.0
            )

        # ========================================================
        # SWITCH PROVIDER
        # ========================================================

        if lower.startswith((
            "use ",
            "switch to "
        )):

            if "gemini" in lower:

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": "gemini"
                    },
                    confidence=1.0
                )

            if "ollama" in lower:

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": "ollama"
                    },
                    confidence=1.0
                )

        # ========================================================
        # CURRENT PROVIDER
        # ========================================================

        if lower in (
            "current provider",
            "which provider",
            "what provider",
            "what provider are you using"
        ):

            return Intent(
                intent="current_provider",
                entities={},
                confidence=1.0
            )

        # ========================================================
        # LIST PROVIDERS
        # ========================================================

        if lower in (
            "list providers",
            "available providers",
            "show providers"
        ):

            return Intent(
                intent="list_providers",
                entities={},
                confidence=1.0
            )

        # ========================================================
        # AUTO MODE
        # ========================================================

        if lower in (
            "enable auto mode",
            "automatic mode",
            "auto provider",
            "auto switch"
        ):

            return Intent(
                intent="auto_provider",
                entities={},
                confidence=1.0
            )

        # ========================================================
        # MCP / SPOTIFY
        #
        # These are deterministic mappings for the first MCP
        # integration.
        #
        # The actual tool execution is handled later by the
        # MCP registry/engine.
        # ========================================================

        # --------------------------------------------------------
        # CURRENTLY PLAYING
        # --------------------------------------------------------

        if (
            "spotify" in lower
            and any(
                phrase in lower
                for phrase in (
                    "what's playing",
                    "whats playing",
                    "what is playing",
                    "currently playing",
                    "current song",
                    "what song is playing",
                    "which song is playing",
                    "what am i listening to",
                    "what music is playing"
                )
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getNowPlaying",
                    "arguments": {}
                },
                confidence=1.0
            )

        # Also support the natural version without explicitly
        # saying Spotify.

        if lower in (
            "what's playing",
            "whats playing",
            "what is playing",
            "currently playing",
            "what song is playing",
            "which song is playing",
            "what am i listening to",
            "what music is playing"
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getNowPlaying",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # PAUSE
        # --------------------------------------------------------

        if (
            "spotify" in lower
            and any(
                phrase in lower
                for phrase in (
                    "pause spotify",
                    "pause the music",
                    "pause music",
                    "pause playback"
                )
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "pausePlayback",
                    "arguments": {}
                },
                confidence=1.0
            )

        if lower in (
            "pause spotify",
            "pause the music",
            "pause music",
            "pause playback"
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "pausePlayback",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # RESUME
        # --------------------------------------------------------

        if (
            "spotify" in lower
            and any(
                phrase in lower
                for phrase in (
                    "resume spotify",
                    "resume the music",
                    "resume music",
                    "resume playback",
                    "continue spotify",
                    "continue the music"
                )
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "resumePlayback",
                    "arguments": {}
                },
                confidence=1.0
            )

        if lower in (
            "resume music",
            "resume playback",
            "continue the music",
            "continue playing"
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "resumePlayback",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # NEXT TRACK
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "skip this song",
                "skip the song",
                "next song",
                "next track",
                "skip track",
                "skip to next",
                "play next song",
                "play the next song"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "skipToNext",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # PREVIOUS TRACK
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "previous song",
                "previous track",
                "go back a song",
                "go to previous song",
                "play previous song",
                "skip back"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "skipToPrevious",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # QUEUE
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "show my spotify queue",
                "show spotify queue",
                "what's in my spotify queue",
                "whats in my spotify queue",
                "show my queue",
                "what's in my queue",
                "whats in my queue"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getQueue",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # AVAILABLE DEVICES
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "spotify devices",
                "spotify device",
                "available spotify devices",
                "what devices can spotify play on",
                "show spotify devices"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getAvailableDevices",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # RECENTLY PLAYED
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "recently played on spotify",
                "what did i recently listen to",
                "what have i recently listened to",
                "show recently played",
                "my recently played songs"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getRecentlyPlayed",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # LIKED SONGS
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "my liked songs",
                "show my liked songs",
                "spotify liked songs",
                "what songs have i liked"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getUsersSavedTracks",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # PLAYLISTS
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "my spotify playlists",
                "show my spotify playlists",
                "show my playlists",
                "what playlists do i have"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getMyPlaylists",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # TOP TRACKS
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "my top spotify songs",
                "my top spotify tracks",
                "what are my top spotify songs",
                "what songs do i listen to the most"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getTopTracks",
                    "arguments": {}
                },
                confidence=0.95
            )

        # --------------------------------------------------------
        # TOP ARTISTS
        # --------------------------------------------------------

        if any(
            phrase in lower
            for phrase in (
                "my top spotify artists",
                "what are my top spotify artists",
                "which artists do i listen to the most"
            )
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "spotify",
                    "tool": "getTopArtists",
                    "arguments": {}
                },
                confidence=0.95
            )

        # ========================================================
        # DEFAULT CHAT
        # ========================================================

        return Intent(
            intent="chat",
            entities={
                "message": message
            },
            confidence=1.0
        )