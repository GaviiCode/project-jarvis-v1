from __future__ import annotations

import re
from datetime import date

from brain.models import Intent


class IntentParser:
    """
    Deterministic intent parser for Project JARVIS.

    Supported systems:

        Memory
            remember
            forget
            recall
            memory_summary

        Provider
            current_provider
            list_providers
            switch_provider
            auto_provider

        Provider aliases
            MARS -> Groq

        Model
            current_model
            list_models
            switch_model

        Spotify
            currently playing
            pause
            resume
            next
            previous
            search
            play
            queue
            volume
            devices
            recently played
            liked songs
            playlists
            top tracks
            top artists

        Gmail
            inbox
            emails
            unread emails
            latest email
            search
            read
            send
            draft
            delete
            mark read
            mark unread
            emails today
            senders today

        Chat
            everything else
    """

    # ============================================================
    # PROVIDER ALIASES
    # ============================================================

    # Voice-friendly names for providers.
    #
    # MARS -> Groq
    #
    # This means:
    #
    #   "switch to MARS"
    #   "use MARS"
    #   "change to MARS"
    #
    # all resolve to:
    #
    #   provider = "groq"
    #

    PROVIDER_ALIASES = {
        "mars": "groq",
        "groq": "groq",
        "ollama": "ollama",
        "gemini": "gemini",
    }

    # ============================================================
    # MAIN PARSER
    # ============================================================

    def parse(self, message: str) -> Intent:

        message = str(message or "").strip()

        # Normalize whitespace.
        message = re.sub(r"\s+", " ", message)

        lower = message.lower().strip()

        # Remove terminal punctuation.
        normalized = lower.rstrip("!?.,;:")

        # ========================================================
        # EMPTY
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
        # GMAIL
        # ========================================================

        gmail_intent = self._parse_gmail(
            message,
            normalized,
        )

        if gmail_intent is not None:
            return gmail_intent

        # ========================================================
        # MEMORY
        # ========================================================

        # --------------------------------------------------------
        # REMEMBER
        # --------------------------------------------------------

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

        if lower.startswith(remember_prefixes):

            return Intent(
                intent="remember",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        if normalized in (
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

        # --------------------------------------------------------
        # FORGET
        # --------------------------------------------------------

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

        if lower.startswith(forget_prefixes):

            return Intent(
                intent="forget",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        if normalized in (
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

        # --------------------------------------------------------
        # MEMORY SUMMARY
        # --------------------------------------------------------

        memory_summary_phrases = {
            "who am i",

            "what do you know about me",
            "what all do you know about me",

            "what do you remember about me",
            "what all do you remember about me",

            "tell me about me",
            "tell me about myself",

            "tell me everything about me",

            "tell me what you know about me",
            "tell me what you remember about me",

            "what have you learned about me",

            "summarize my memory",
            "summarise my memory",

            "show my memory",
            "show me my memory",
        }

        if normalized in memory_summary_phrases:

            return Intent(
                intent="memory_summary",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        # --------------------------------------------------------
        # RECALL
        # --------------------------------------------------------

        recall_prefixes = (
            "what is my ",
            "what's my ",
            "whats my ",
            "tell me my ",
            "do you remember my ",
        )

        if lower.startswith(recall_prefixes):

            return Intent(
                intent="recall",
                entities={
                    "message": message
                },
                confidence=1.0,
            )

        # ========================================================
        # MODEL
        # ========================================================

        # --------------------------------------------------------
        # CURRENT MODEL
        # --------------------------------------------------------

        if normalized in (
            "current model",
            "which model",
            "what model",
            "what model are you using",
            "which model are you using",
            "what ai model are you using",
        ):

            return Intent(
                intent="current_model",
                entities={},
            )

        # --------------------------------------------------------
        # LIST MODELS
        # --------------------------------------------------------

        if normalized in (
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

        # --------------------------------------------------------
        # SWITCH MODEL
        # --------------------------------------------------------

        model_prefixes = (
            "use model ",
            "switch model to ",
            "switch to model ",
        )

        for prefix in model_prefixes:

            if lower.startswith(prefix):

                model_name = message[
                    len(prefix):
                ].strip()

                if model_name:

                    return Intent(
                        intent="switch_model",
                        entities={
                            "model": model_name
                        },
                        confidence=1.0,
                    )

        # ========================================================
        # PROVIDER
        # ========================================================

        # --------------------------------------------------------
        # CURRENT PROVIDER
        # --------------------------------------------------------

        if normalized in (
            "current provider",
            "which provider",
            "what provider",
            "what provider are you using",
            "which ai provider are you using",
        ):

            return Intent(
                intent="current_provider",
                entities={},
            )

        # --------------------------------------------------------
        # LIST PROVIDERS
        # --------------------------------------------------------

        if normalized in (
            "list providers",
            "available providers",
            "show providers",
            "what providers do you have",
        ):

            return Intent(
                intent="list_providers",
                entities={},
            )

        # --------------------------------------------------------
        # AUTO MODE
        # --------------------------------------------------------

        if normalized in (
            "enable auto mode",
            "automatic mode",
            "auto provider",
            "auto switch",
            "enable auto switch",
            "use auto mode",
        ):

            return Intent(
                intent="auto_provider",
                entities={},
            )

        # --------------------------------------------------------
        # SWITCH PROVIDER
        # --------------------------------------------------------

        provider_switch_prefixes = (
            "use ",
            "switch to ",
            "switch provider to ",
            "change to ",
            "change provider to ",
        )

        for prefix in provider_switch_prefixes:

            if not lower.startswith(prefix):
                continue

            provider_text = message[
                len(prefix):
            ].strip().lower()

            # Remove punctuation.
            provider_text = provider_text.rstrip(
                "!?.,;:"
            ).strip()

            if not provider_text:
                continue

            # Direct alias lookup.
            if provider_text in self.PROVIDER_ALIASES:

                provider_name = self.PROVIDER_ALIASES[
                    provider_text
                ]

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": provider_name,
                        "alias": provider_text,
                    },
                    confidence=1.0,
                )

            # Also allow commands such as:
            #
            # "switch to MARS please"
            #

            words = provider_text.split()

            for word in words:

                if word in self.PROVIDER_ALIASES:

                    provider_name = (
                        self.PROVIDER_ALIASES[word]
                    )

                    return Intent(
                        intent="switch_provider",
                        entities={
                            "provider": provider_name,
                            "alias": word,
                        },
                        confidence=1.0,
                    )

        # ========================================================
        # SPOTIFY
        # ========================================================

        spotify_intent = self._parse_spotify(
            message,
            normalized,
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
    # GENERIC MCP INTENT
    # ============================================================

    @staticmethod
    def _mcp_intent(
        server: str,
        tool: str,
        arguments: dict | None = None,
        confidence: float = 0.95,
    ) -> Intent:

        return Intent(
            intent="mcp_tool",
            entities={
                "server": server,
                "tool": tool,
                "arguments": arguments or {},
            },
            confidence=confidence,
        )

    # ============================================================
    # GMAIL PARSER
    # ============================================================

    def _parse_gmail(
        self,
        message: str,
        lower: str,
    ) -> Intent | None:

        # ========================================================
        # NORMALIZE E-MAIL / E-MAILS
        # ========================================================

        lower = re.sub(
            r"\be[\-\s]?mails?\b",
            "email",
            lower,
        )

        # ========================================================
        # DYNAMIC TODAY DATE
        # ========================================================

        today = date.today()

        today_query = today.strftime(
            "%Y/%m/%d"
        )

        # ========================================================
        # EMAILS TODAY
        # ========================================================

        count_today_phrases = (
            "how many emails did i get today",
            "how many emails did i receive today",
            "how many emails have i received today",
            "how many emails today",
            "how many mails did i get today",
            "how many mails did i receive today",
        )

        if lower in count_today_phrases:

            return self._mcp_intent(
                "gmail",
                "search_emails",
                {
                    "query": f"after:{today_query}",
                    "maxResults": 100,
                    "_jarvis_action": "count_today",
                },
            )

        # ========================================================
        # SENDERS TODAY
        # ========================================================

        senders_today_phrases = (
            "who emailed me today",
            "who sent me emails today",
            "who sent me email today",
        )

        if lower in senders_today_phrases:

            return self._mcp_intent(
                "gmail",
                "search_emails",
                {
                    "query": f"after:{today_query}",
                    "maxResults": 100,
                    "_jarvis_action": "senders_today",
                },
            )

        # ========================================================
        # LATEST EMAIL
        # ========================================================

        latest_phrases = (
            "latest email",
            "my latest email",
            "most recent email",
            "my most recent email",
            "last email",
            "my last email",

            "read my latest email",
            "read the latest email",
            "read latest email",
            "read my most recent email",
            "read the most recent email",
            "read most recent email",
            "read my last email",
            "read the last email",
            "read last email",

            "open my latest email",
            "open the latest email",
            "open latest email",
            "open my most recent email",
            "open the most recent email",
            "open most recent email",
            "open my last email",
            "open the last email",
            "open last email",
        )

        if lower in latest_phrases:

            return self._mcp_intent(
                "gmail",
                "search_emails",
                {
                    "query": "in:anywhere",
                    "maxResults": 1,
                    "_jarvis_action": "read_first_result",
                },
            )

        # ========================================================
        # UNREAD EMAILS
        # ========================================================

        unread_phrases = (
            "unread emails",
            "my unread emails",
            "show unread emails",
            "show my unread emails",
            "check unread emails",
            "check my unread emails",
            "do i have unread emails",
            "do i have any unread emails",
            "are there any unread emails",
            "any unread emails",
            "any unread email",
            "check unread mail",
            "check my unread mail",
            "show unread mail",
            "show my unread mail",
            "do i have unread mail",
            "do i have any unread mail",
        )

        if lower in unread_phrases:

            return self._mcp_intent(
                "gmail",
                "search_emails",
                {
                    "query": "is:unread",
                    "maxResults": 10,
                },
            )

        # ========================================================
        # INBOX / GENERAL EMAIL
        # ========================================================

        inbox_phrases = (
            "check my email",
            "check my emails",
            "check email",
            "check emails",

            "check my mail",
            "check my mails",
            "check mail",
            "check mails",

            "check my inbox",
            "check inbox",

            "show my inbox",
            "show inbox",

            "what's in my inbox",
            "whats in my inbox",
            "what is in my inbox",

            "show my email",
            "show my emails",
            "show my mail",
            "show my mails",

            "show me my emails",
            "show me my email",
            "show me my mail",
            "show me my mails",
            "show me my inbox",

            "what emails did i get",
            "what emails did i receive",
            "what emails have i received",
            "what emails have i got",
            "what emails came in",
            "what emails came today",

            "what mail did i get",
            "what mail did i receive",

            "did i get any emails",
            "did i receive any emails",
            "have i received any emails",
            "have i got any emails",

            "did i get an email",
            "did i receive an email",
            "have i received an email",
            "have i got an email",

            "who emailed me",
            "who sent me an email",
            "who sent me emails",
            "who sent me mail",
            "who emailed me recently",
            "who has emailed me",
            "who has sent me an email",

            "check gmail",
            "check my gmail",
            "show my gmail",
            "show me my gmail",
        )

        if lower in inbox_phrases:

            return self._mcp_intent(
                "gmail",
                "search_emails",
                {
                    "query": "in:inbox",
                    "maxResults": 10,
                    "_jarvis_action": "summarize_results",
                },
            )

        # ========================================================
        # NATURAL LANGUAGE EMAIL DETECTION
        # ========================================================

        email_words = (
            "email",
            "emails",
            "mail",
            "mails",
            "gmail",
            "inbox",
        )

        has_email_word = any(
            word in lower
            for word in email_words
        )

        if has_email_word:

            # CHECK / SHOW / READ / LOOK AT
            if re.search(
                r"\b(?:check|show|look at|view)\b.*"
                r"\b(?:email|emails|mail|mails|gmail|inbox)\b",
                lower,
            ):

                return self._mcp_intent(
                    "gmail",
                    "search_emails",
                    {
                        "query": "in:inbox",
                        "maxResults": 10,
                        "_jarvis_action": "summarize_results",
                    },
                )

            # DID I GET...
            if re.search(
                r"\b(?:did|have)\s+i\s+"
                r"(?:get|receive|received|got)\b",
                lower,
            ):

                return self._mcp_intent(
                    "gmail",
                    "search_emails",
                    {
                        "query": "in:inbox",
                        "maxResults": 10,
                        "_jarvis_action": "summarize_results",
                    },
                )

            # WHAT EMAILS...
            if re.search(
                r"\bwhat\s+(?:emails?|mails?)\b",
                lower,
            ):

                return self._mcp_intent(
                    "gmail",
                    "search_emails",
                    {
                        "query": "in:inbox",
                        "maxResults": 10,
                        "_jarvis_action": "summarize_results",
                    },
                )

            # WHO EMAILED...
            if re.search(
                r"\bwho\s+(?:emailed|sent)\b",
                lower,
            ):

                return self._mcp_intent(
                    "gmail",
                    "search_emails",
                    {
                        "query": "in:inbox",
                        "maxResults": 10,
                        "_jarvis_action": "summarize_results",
                    },
                )

        # ========================================================
        # SEARCH GMAIL
        # ========================================================

        search_prefixes = (
            "search gmail for ",
            "search gmail ",
            "search my gmail for ",
            "search my gmail ",

            "search email for ",
            "search emails for ",
            "search my email for ",
            "search my emails for ",

            "search my mail for ",
            "search mail for ",

            "find emails from ",
            "find email from ",
            "find emails about ",
            "find email about ",

            "search emails from ",
            "search email from ",
        )

        for prefix in search_prefixes:

            if not lower.startswith(prefix):
                continue

            query_text = message[
                len(prefix):
            ].strip()

            if not query_text:
                continue

            if prefix in (
                "find emails from ",
                "find email from ",
                "search emails from ",
                "search email from ",
            ):

                query = f"from:{query_text}"

            elif prefix in (
                "find emails about ",
                "find email about ",
            ):

                query = f"subject:{query_text}"

            else:

                query = query_text

            return self._mcp_intent(
                "gmail",
                "search_emails",
                {
                    "query": query,
                    "maxResults": 10,
                },
            )

        # ========================================================
        # SEARCH "... IN GMAIL"
        # ========================================================

        if lower.endswith(" in gmail"):

            if lower.startswith(
                (
                    "search ",
                    "find ",
                )
            ):

                if lower.startswith("search "):

                    query_text = message[
                        len("search "):
                    ]

                else:

                    query_text = message[
                        len("find "):
                    ]

                query_text = query_text[
                    :query_text.lower().rfind(
                        " in gmail"
                    )
                ].strip()

                if query_text:

                    return self._mcp_intent(
                        "gmail",
                        "search_emails",
                        {
                            "query": query_text,
                            "maxResults": 10,
                        },
                    )

        # ========================================================
        # READ EMAIL BY MESSAGE ID
        # ========================================================

        read_prefixes = (
            "read email ",
            "read the email ",
            "open email ",
            "open the email ",
        )

        for prefix in read_prefixes:

            if lower.startswith(prefix):

                message_id = message[
                    len(prefix):
                ].strip()

                if message_id:

                    return self._mcp_intent(
                        "gmail",
                        "read_email",
                        {
                            "messageId": message_id
                        },
                    )

        # ========================================================
        # SEND EMAIL
        # ========================================================

        send_phrases = (
            "send an email",
            "send email",
            "send a mail",
            "send mail",
            "compose an email",
            "compose email",
        )

        if lower in send_phrases:

            return self._mcp_intent(
                "gmail",
                "send_email",
                {
                    "_jarvis_action": "compose",
                },
            )

        # ========================================================
        # DRAFT EMAIL
        # ========================================================

        draft_phrases = (
            "draft an email",
            "draft email",
            "draft a mail",
            "draft mail",
            "create an email draft",
            "create a draft email",
            "create email draft",
        )

        if lower in draft_phrases:

            return self._mcp_intent(
                "gmail",
                "draft_email",
                {
                    "_jarvis_action": "compose",
                },
            )

        # ========================================================
        # DELETE EMAIL
        # ========================================================

        delete_prefixes = (
            "delete email ",
            "delete the email ",
            "delete my email ",
            "delete mail ",
            "delete the mail ",
            "delete my mail ",
        )

        for prefix in delete_prefixes:

            if lower.startswith(prefix):

                message_id = message[
                    len(prefix):
                ].strip()

                if message_id:

                    return self._mcp_intent(
                        "gmail",
                        "delete_email",
                        {
                            "messageId": message_id,
                        },
                    )

        # ========================================================
        # MARK READ / UNREAD
        # ========================================================

        mark_prefixes = (
            "mark email ",
            "mark the email ",
            "mark my email ",
            "mark mail ",
            "mark the mail ",
            "mark my mail ",
        )

        for prefix in mark_prefixes:

            if not lower.startswith(prefix):
                continue

            remainder = message[
                len(prefix):
            ].strip()

            remainder_lower = remainder.lower()

            # AS READ
            if remainder_lower.startswith(
                "as read "
            ):

                message_id = remainder[
                    len("as read "):
                ].strip()

                if message_id:

                    return self._mcp_intent(
                        "gmail",
                        "modify_email",
                        {
                            "messageId": message_id,
                            "removeLabelIds": [
                                "UNREAD"
                            ],
                        },
                    )

            elif remainder_lower.endswith(
                " as read"
            ):

                message_id = remainder[
                    :-len(" as read")
                ].strip()

                if message_id:

                    return self._mcp_intent(
                        "gmail",
                        "modify_email",
                        {
                            "messageId": message_id,
                            "removeLabelIds": [
                                "UNREAD"
                            ],
                        },
                    )

            # AS UNREAD
            if remainder_lower.startswith(
                "as unread "
            ):

                message_id = remainder[
                    len("as unread "):
                ].strip()

                if message_id:

                    return self._mcp_intent(
                        "gmail",
                        "modify_email",
                        {
                            "messageId": message_id,
                            "addLabelIds": [
                                "UNREAD"
                            ],
                        },
                    )

            elif remainder_lower.endswith(
                " as unread"
            ):

                message_id = remainder[
                    :-len(" as unread")
                ].strip()

                if message_id:

                    return self._mcp_intent(
                        "gmail",
                        "modify_email",
                        {
                            "messageId": message_id,
                            "addLabelIds": [
                                "UNREAD"
                            ],
                        },
                    )

        return None

    # ============================================================
    # SPOTIFY INTENT BUILDER
    # ============================================================

    def _spotify_intent(
        self,
        tool: str,
        arguments: dict | None = None,
        confidence: float = 0.95,
    ) -> Intent:

        return self._mcp_intent(
            "spotify",
            tool,
            arguments,
            confidence,
        )

    # ============================================================
    # SPOTIFY HELPERS
    # ============================================================

    @staticmethod
    def _strip_trailing_on_spotify(
        query: str,
    ) -> str:

        query = query.strip()

        if query.lower().endswith(
            " on spotify"
        ):

            query = query[
                :-len(" on spotify")
            ].strip()

        return query

    # ============================================================
    # SPOTIFY PARSER
    # ============================================================

    def _parse_spotify(
        self,
        message: str,
        lower: str,
    ) -> Intent | None:

        # ========================================================
        # NOW PLAYING
        # ========================================================

        if lower in (
            "what's playing",
            "whats playing",
            "what is playing",
            "currently playing",
            "current song",
            "what song is playing",
            "which song is playing",
            "what am i listening to",
            "what music is playing",
        ):

            return self._spotify_intent(
                "getNowPlaying"
            )

        # ========================================================
        # PAUSE
        # ========================================================

        if lower in (
            "pause",
            "pause spotify",
            "pause the music",
            "pause music",
            "pause playback",
            "spotify pause",
        ):

            return self._spotify_intent(
                "pausePlayback"
            )

        # ========================================================
        # RESUME
        # ========================================================

        if lower in (
            "resume",
            "resume spotify",
            "resume the music",
            "resume music",
            "resume playback",
            "continue spotify",
            "continue the music",
            "continue playing",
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

                query = (
                    self._strip_trailing_on_spotify(
                        query
                    )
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

        # ========================================================
        # PLAY
        # ========================================================

        play_prefixes = (
            "play ",
            "play song ",
            "play the song ",
            "play music ",
            "play the music ",
        )

        for prefix in play_prefixes:

            if not lower.startswith(prefix):
                continue

            query = message[
                len(prefix):
            ].strip()

            query = (
                self._strip_trailing_on_spotify(
                    query
                )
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
        # QUEUE
        # ========================================================

        if "queue" in lower:

            queue_prefixes = (
                "add to spotify queue ",
                "add to queue ",
                "queue ",
                "add ",
                "put ",
            )

            query = None

            for prefix in queue_prefixes:

                if lower.startswith(prefix):

                    query = message[
                        len(prefix):
                    ].strip()

                    break

            if query:

                if query.lower().endswith(
                    " to the queue"
                ):

                    query = query[
                        :-len(" to the queue")
                    ].strip()

                query = (
                    self._strip_trailing_on_spotify(
                        query
                    )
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

        volume_match = re.match(
            r"^(?:set\s+)?"
            r"(?:spotify\s+)?"
            r"volume\s+"
            r"(?:to\s+)?"
            r"(\d{1,3})"
            r"\s*(?:percent|%)?$",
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
        # QUEUE INFORMATION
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