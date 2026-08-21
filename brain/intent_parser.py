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

        MCP:
            mcp_tool

        Chat:
            chat

    Deterministic commands are handled here before normal
    AI chat.
    """

    def parse(
        self,
        message: str,
    ) -> Intent:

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
                confidence=1.0,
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
            "store this ",
        )

        if lower.startswith(
            remember_prefixes
        ):

            return Intent(
                intent="remember",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        if lower in (
            "remember",
            "save",
            "store",
        ):

            return Intent(
                intent="remember",
                entities={
                    "message": message
                },
                confidence=1.0,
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
            "delete this ",
        )

        if lower.startswith(
            forget_prefixes
        ):

            return Intent(
                intent="forget",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        if lower in (
            "forget",
            "remove",
            "delete",
        ):

            return Intent(
                intent="forget",
                entities={
                    "message": message
                },
                confidence=1.0,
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
            "show me my memory?",
        )

        if lower in memory_summary_phrases:

            return Intent(
                intent="memory_summary",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        # ========================================================
        # RECALL
        # ========================================================

        recall_prefixes = (
            "what is my ",
            "what's my ",
            "whats my ",
            "tell me my ",
            "do you remember my ",
        )

        if lower.startswith(
            recall_prefixes
        ):

            return Intent(
                intent="recall",
                entities={
                    "message": message
                },
                confidence=1.0,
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

            "what ai model are you using",
        ):

            return Intent(
                intent="current_model",
                entities={},
            )

        # ========================================================
        # LIST MODELS
        # ========================================================

        if lower in (
            "list models",
            "available models",
            "show models",
            "what models do you have",
            "what models are available",
        ):

            return Intent(
                intent="list_models",
                entities={},
            )

        # ========================================================
        # SWITCH MODEL
        # ========================================================

        if lower.startswith(
            (
                "use model ",
                "switch model to ",
                "switch to model ",
            )
        ):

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
                confidence=1.0,
            )

        # ========================================================
        # SWITCH PROVIDER
        # ========================================================

        if lower.startswith(
            (
                "use ",
                "switch to ",
            )
        ):

            if "gemini" in lower:

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": "gemini"
                    },
                    confidence=1.0,
                )

            if "ollama" in lower:

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": "ollama"
                    },
                    confidence=1.0,
                )

        # ========================================================
        # CURRENT PROVIDER
        # ========================================================

        if lower in (
            "current provider",
            "which provider",
            "what provider",
            "what provider are you using",
        ):

            return Intent(
                intent="current_provider",
                entities={},
                confidence=1.0,
            )

        # ========================================================
        # LIST PROVIDERS
        # ========================================================

        if lower in (
            "list providers",
            "available providers",
            "show providers",
        ):

            return Intent(
                intent="list_providers",
                entities={},
                confidence=1.0,
            )

        # ========================================================
        # AUTO MODE
        # ========================================================

        if lower in (
            "enable auto mode",
            "automatic mode",
            "auto provider",
            "auto switch",
        ):

            return Intent(
                intent="auto_provider",
                entities={},
                confidence=1.0,
            )

        # ========================================================
        # SPOTIFY
        # ========================================================

        spotify_intent = self._parse_spotify(
            message,
            lower,
        )

        if spotify_intent is not None:

            return spotify_intent

        # ========================================================
        # DEFAULT CHAT
        # ========================================================

        return Intent(
            intent="chat",
            entities={
                "message": message
            },
            confidence=1.0,
        )

    # ============================================================
    # SPOTIFY PARSER
    # ============================================================

    def _spotify_intent(
        self,
        tool: str,
        arguments: dict | None = None,
        confidence: float = 0.95,
    ) -> Intent:

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "spotify",
                "tool": tool,
                "arguments": arguments or {},
            },
            confidence=confidence,
        )

    @staticmethod
    def _strip_trailing_on_spotify(
        query: str,
    ) -> str:
        """
        Remove a trailing "on spotify" from a search/play/queue
        query, so that e.g.

            "born to shine on spotify"

        becomes:

            "born to shine"

        This is applied AFTER a leading prefix (like "play ") has
        already been stripped from the original message.
        """

        if query.lower().endswith(" on spotify"):

            query = query[
                : -len(" on spotify")
            ].strip()

        return query

    def _parse_spotify(
        self,
        message: str,
        lower: str,
    ):

        # ========================================================
        # CURRENTLY PLAYING
        # ========================================================

        currently_playing = (
            "what's playing",
            "whats playing",
            "what is playing",
            "currently playing",
            "current song",
            "what song is playing",
            "which song is playing",
            "what am i listening to",
            "what music is playing",
        )

        if lower in currently_playing:

            return self._spotify_intent(
                "getNowPlaying",
                confidence=0.95,
            )

        # ========================================================
        # PAUSE
        # ========================================================

        if lower in (
            "pause spotify",
            "pause the music",
            "pause music",
            "pause playback",
            "spotify pause",
            "pause",
        ):

            return self._spotify_intent(
                "pausePlayback"
            )

        if (
            "pause spotify" in lower
            or "pause the music" in lower
            or "pause playback" in lower
        ):

            return self._spotify_intent(
                "pausePlayback"
            )

        # ========================================================
        # RESUME
        # ========================================================

        if lower in (
            "resume spotify",
            "resume the music",
            "resume music",
            "resume playback",
            "continue spotify",
            "continue the music",
            "continue playing",
            "resume",
        ):

            return self._spotify_intent(
                "resumePlayback"
            )

        # ========================================================
        # NEXT
        # ========================================================

        if lower in (
            "next",
            "next song",
            "next track",
            "skip",
            "skip song",
            "skip this song",
            "skip the song",
            "skip track",
            "skip to next",
            "play next song",
            "play the next song",
        ):

            return self._spotify_intent(
                "skipToNext"
            )

        # ========================================================
        # PREVIOUS
        # ========================================================

        if lower in (
            "previous",
            "previous song",
            "previous track",
            "go back a song",
            "go to previous song",
            "play previous song",
            "skip back",
        ):

            return self._spotify_intent(
                "skipToPrevious"
            )

        # ========================================================
        # SEARCH
        #
        # Examples:
        #
        # search spotify for arjan dhillon
        # search spotify for born to shine
        # find born to shine on spotify
        # search for arjan dhillon on spotify
        # ========================================================

        search_prefixes = (
            "search spotify for ",
            "search spotify ",
            "search for ",
            "find ",
        )

        for prefix in search_prefixes:

            if lower.startswith(prefix):

                query = message[
                    len(prefix):
                ].strip()

                query = self._strip_trailing_on_spotify(
                    query
                )

                if query:

                    return self._spotify_intent(
                        "searchSpotify",
                        {
                            "query": query,
                            "type": "track",
                            "limit": 10,
                            "offset": 0,
                        },
                    )

        if (
            " on spotify" in lower
            and lower.startswith(
                (
                    "search ",
                    "find ",
                )
            )
        ):

            if lower.startswith(
                "search "
            ):

                query = message[
                    len("search "):
                ]

            else:

                query = message[
                    len("find "):
                ]

            query = query[
                :query.lower().rfind(
                    " on spotify"
                )
            ].strip()

            if query:

                return self._spotify_intent(
                    "searchSpotify",
                    {
                        "query": query,
                        "type": "track",
                        "limit": 10,
                        "offset": 0,
                    },
                )

        # ========================================================
        # PLAY
        #
        # These requests search first at the AI/command layer
        # only when the user supplies a normal song name.
        #
        # The actual playMusic call requires a Spotify URI.
        #
        # We therefore return a special two-step request.
        #
        # Examples:
        #
        # play born to shine
        # play born to shine on spotify
        # play song born to shine
        # play the song born to shine on spotify
        # ========================================================

        play_prefixes = (
            "play ",
            "play song ",
            "play the song ",
            "play music ",
            "play the music ",
        )

        for prefix in play_prefixes:

            if lower.startswith(prefix):

                query = message[
                    len(prefix):
                ].strip()

                if not query:
                    continue

                # Strip a trailing "on spotify" so it doesn't
                # get treated as part of the search query.
                query = self._strip_trailing_on_spotify(
                    query
                )

                if not query:
                    continue

                if query.lower() in (
                    "next",
                    "previous",
                    "music",
                    "the music",
                    "spotify",
                ):
                    continue

                return self._spotify_intent(
                    "searchSpotify",
                    {
                        "query": query,
                        "type": "track",
                        "limit": 5,
                        "offset": 0,
                        "_jarvis_action": "play_first_result",
                    },
                )

        # ========================================================
        # ADD TO QUEUE
        # ========================================================

        queue_prefixes = (
            "add ",
            "queue ",
            "add to queue ",
            "put ",
        )

        if (
            "queue" in lower
            and any(
                lower.startswith(prefix)
                for prefix in (
                    "add ",
                    "queue ",
                    "put ",
                )
            )
        ):

            query = lower

            for phrase in (
                "add to spotify queue ",
                "add to queue ",
                "queue ",
                "add ",
                "put ",
            ):

                if lower.startswith(phrase):

                    query = message[
                        len(phrase):
                    ].strip()

                    break

            if query.lower().endswith(
                " to the queue"
            ):

                query = query[
                    :-len(" to the queue")
                ].strip()

            query = self._strip_trailing_on_spotify(
                query
            )

            if query:

                return self._spotify_intent(
                    "searchSpotify",
                    {
                        "query": query,
                        "type": "track",
                        "limit": 5,
                        "offset": 0,
                        "_jarvis_action": "queue_first_result",
                    },
                )

        # ========================================================
        # SET VOLUME
        # ========================================================

        import re

        volume_match = re.match(
            r"^(?:set\s+)?(?:spotify\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*(?:percent|%)?$",
            lower,
        )

        if volume_match:

            volume = int(
                volume_match.group(1)
            )

            if 0 <= volume <= 100:

                return self._spotify_intent(
                    "setVolume",
                    {
                        "volumePercent": volume
                    },
                )

        # ========================================================
        # VOLUME UP
        # ========================================================

        if lower in (
            "volume up",
            "turn the volume up",
            "increase volume",
            "increase spotify volume",
            "make spotify louder",
            "make the music louder",
        ):

            return self._spotify_intent(
                "adjustVolume",
                {
                    "adjustment": 10
                },
            )

        # ========================================================
        # VOLUME DOWN
        # ========================================================

        if lower in (
            "volume down",
            "turn the volume down",
            "decrease volume",
            "decrease spotify volume",
            "make spotify quieter",
            "make the music quieter",
        ):

            return self._spotify_intent(
                "adjustVolume",
                {
                    "adjustment": -10
                },
            )

        # ========================================================
        # QUEUE
        # ========================================================

        if lower in (
            "show my spotify queue",
            "show spotify queue",
            "what's in my spotify queue",
            "whats in my spotify queue",
            "show my queue",
            "what's in my queue",
            "whats in my queue",
        ):

            return self._spotify_intent(
                "getQueue"
            )

        # ========================================================
        # DEVICES
        # ========================================================

        if lower in (
            "spotify devices",
            "spotify device",
            "available spotify devices",
            "what devices can spotify play on",
            "show spotify devices",
            "show my spotify devices",
        ):

            return self._spotify_intent(
                "getAvailableDevices"
            )

        # ========================================================
        # RECENTLY PLAYED
        # ========================================================

        if lower in (
            "recently played on spotify",
            "what did i recently listen to",
            "what have i recently listened to",
            "show recently played",
            "my recently played songs",
        ):

            return self._spotify_intent(
                "getRecentlyPlayed"
            )

        # ========================================================
        # LIKED SONGS
        # ========================================================

        if lower in (
            "my liked songs",
            "show my liked songs",
            "spotify liked songs",
            "what songs have i liked",
        ):

            return self._spotify_intent(
                "getUsersSavedTracks"
            )

        # ========================================================
        # PLAYLISTS
        # ========================================================

        if lower in (
            "my spotify playlists",
            "show my spotify playlists",
            "show my playlists",
            "what playlists do i have",
        ):

            return self._spotify_intent(
                "getMyPlaylists"
            )

        # ========================================================
        # TOP TRACKS
        # ========================================================

        if lower in (
            "my top spotify songs",
            "my top spotify tracks",
            "what are my top spotify songs",
            "what songs do i listen to the most",
        ):

            return self._spotify_intent(
                "getTopTracks"
            )

        # ========================================================
        # TOP ARTISTS
        # ========================================================

        if lower in (
            "my top spotify artists",
            "what are my top spotify artists",
            "which artists do i listen to the most",
        ):

            return self._spotify_intent(
                "getTopArtists"
            )

        return None