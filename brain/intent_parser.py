from brain.models import Intent


class IntentParser:
    """
    Determines what the user wants JARVIS to do.

    Supported intents:

        Memory:
            remember
            forget
            recall
            memory_summary

        Provider:
            switch_provider
            current_provider
            list_providers
            auto_provider

        Model:
            current_model
            list_models
            switch_model

        Spotify:
            spotify_now_playing
            spotify_play
            spotify_pause
            spotify_resume
            spotify_next
            spotify_previous
            spotify_queue
            spotify_volume

        Default:
            chat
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
        # SPOTIFY
        #
        # IMPORTANT:
        # Spotify commands are checked before normal chat.
        # ========================================================

        # --------------------------------------------------------
        # NOW PLAYING
        # --------------------------------------------------------

        if lower in (
            "what's playing",
            "whats playing",
            "what is playing",
            "what song is playing",
            "which song is playing",
            "what am i listening to",
            "what am i listening to?",
            "what's playing right now",
            "whats playing right now",
            "what is playing right now",
            "current song",
            "current track",
            "now playing",
            "spotify now playing",
        ):

            return Intent(
                intent="spotify_now_playing",
                entities={},
                confidence=1.0
            )

        # --------------------------------------------------------
        # PAUSE
        # --------------------------------------------------------

        if lower in (
            "pause",
            "pause spotify",
            "pause music",
            "pause the music",
            "stop the music",
            "stop spotify",
        ):

            return Intent(
                intent="spotify_pause",
                entities={},
                confidence=1.0
            )

        # --------------------------------------------------------
        # RESUME / PLAY
        # --------------------------------------------------------

        if lower in (
            "resume",
            "resume spotify",
            "resume music",
            "resume the music",
            "continue",
            "continue playing",
            "continue music",
        ):

            return Intent(
                intent="spotify_resume",
                entities={},
                confidence=1.0
            )

        # --------------------------------------------------------
        # NEXT TRACK
        # --------------------------------------------------------

        if lower in (
            "next",
            "next song",
            "next track",
            "skip",
            "skip song",
            "skip this song",
            "skip this track",
            "play next",
            "play the next song",
            "spotify next",
        ):

            return Intent(
                intent="spotify_next",
                entities={},
                confidence=1.0
            )

        # --------------------------------------------------------
        # PREVIOUS TRACK
        # --------------------------------------------------------

        if lower in (
            "previous",
            "previous song",
            "previous track",
            "last song",
            "go back",
            "play previous",
            "play the previous song",
            "spotify previous",
        ):

            return Intent(
                intent="spotify_previous",
                entities={},
                confidence=1.0
            )

        # --------------------------------------------------------
        # QUEUE
        # --------------------------------------------------------

        if lower in (
            "spotify queue",
            "show spotify queue",
            "show me the queue",
            "what's in the queue",
            "whats in the queue",
            "what is in the queue",
            "what's next in the queue",
            "whats next in the queue",
            "show my queue",
            "show the queue",
        ):

            return Intent(
                intent="spotify_queue",
                entities={},
                confidence=1.0
            )

        # --------------------------------------------------------
        # VOLUME
        # --------------------------------------------------------

        volume_prefixes = (
            "set spotify volume to ",
            "set spotify volume ",
            "set music volume to ",
            "set music volume ",
            "set volume to ",
            "set volume ",
        )

        if lower.startswith(volume_prefixes):

            volume_text = None

            for prefix in volume_prefixes:

                if lower.startswith(prefix):

                    volume_text = message[
                        len(prefix):
                    ].strip()

                    break

            if volume_text:

                # Remove common percentage wording.
                volume_text = (
                    volume_text
                    .lower()
                    .replace("%", "")
                    .replace("percent", "")
                    .strip()
                )

                try:
                    volume = int(volume_text)

                    if 0 <= volume <= 100:

                        return Intent(
                            intent="spotify_volume",
                            entities={
                                "volume": volume
                            },
                            confidence=1.0
                        )

                except ValueError:
                    pass

        # ========================================================
        # SPOTIFY PLAY / SEARCH
        # ========================================================

        play_prefixes = (
            "play ",
            "play spotify ",
            "play song ",
            "play track ",
        )

        for prefix in play_prefixes:

            if lower.startswith(prefix):

                query = message[
                    len(prefix):
                ].strip()

                if query:

                    return Intent(
                        intent="spotify_play",
                        entities={
                            "query": query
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

            if lower.startswith("use model "):

                model_name = message[
                    len("use model "):
                ].strip()

            elif lower.startswith("switch model to "):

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
                entities={}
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
                entities={}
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