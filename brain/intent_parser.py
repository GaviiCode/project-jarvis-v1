from __future__ import annotations

import re
from brain.models import Intent
from automation.browser import is_known_site, site_key
from automation.browser_control import controller as browser_controller
from automation import calendar_commands, updates, weather_commands
from automation.reminders import WHEN, parse_due_time, tidy_time_words
from automation.youtube import is_youtube
from automation.youtube_phrases import parse_youtube
from automation.web_phrases import (
    has_web_words,
    is_idiom,
    is_web_target,
    parse_browser_control,
    parse_page_request,
    parse_site_search,
    split_target,
    tidy,
)
from control.agent import agent as pc_agent
from creation.phrases import parse_command as parse_creation_command
from creation.phrases import parse_later as parse_later_creation
from control.commands import parse_command as parse_pc_command
from control.commands import parse_in_control
from commands.groq_key_commands import parse_command as parse_groq_key_command
from security.commands import parse_command as parse_security_command
from dataclasses import dataclass
from datetime import datetime
from typing import Any


# ============================================================
# INTENT
# ============================================================

@dataclass
class Intent:
    intent: str
    entities: dict[str, Any]
    confidence: float = 1.0


# Sites that open in the browser even when an app of that name is installed.
WEB_FIRST_SITES = {
    "youtube", "spotify", "google", "wikipedia", "gmail", "gmail inbox", "facebook",
    "instagram", "linkedin", "reddit", "accaglobal", "browser",
}


# ============================================================
# INTENT PARSER
# ============================================================

_MEMORY_COMMANDS = (
    ("memory_erase", r"erase all (?:of )?my memories"),
    (
        "memory_erase_ask",
        r"(?:forget|erase|delete|clear) (?:everything(?: (?:that )?(?:you (?:know|remember|have) )?(?:about|on) me| i(?:'ve| have)? told you)?"
        r"|(?:all (?:of )?)?(?:my|your) memor(?:y|ies))",
    ),
    ("memory_learning_off", r"(?:stop|quit) (?:remembering|learning)(?: (?:things|stuff|everything|anything))?(?: about me)?"),
    ("memory_learning_on", r"(?:start|resume) (?:remembering|learning)(?: (?:things|stuff|everything))?(?: about me)?(?: again)?"),
    (
        "memory_asking_off",
        r"(?:(?:stop|quit) asking(?: me)?|(?:don'?t|do not) ask(?: me)?(?: any(?: more)?)?)(?: (?:personal|your))? questions(?: anymore)?",
    ),
    ("memory_asking_on", r"(?:start asking(?: me)?|(?:you can )?ask me)(?: (?:personal|your))? questions(?: again)?"),
    ("forget", r"forget (?!(?:about )?(?:it|that|this|him|her|them|me|you|what i (?:just )?said)$|to ).+"),
)


class IntentParser:
    """
    Rule-based intent parser for April.

    Supported systems:

        WEB
        GMAIL
        SPOTIFY
        PROVIDERS
        MEMORY
        GENERAL CHAT

    The parser intentionally produces normalized MCP tool names.
    The engine / MCP registry is responsible for resolving aliases
    to the actual discovered MCP tool names.
    """

    # ========================================================
    # INITIALIZATION
    # ========================================================

    def __init__(self):

        self.provider_aliases = {
            # Groq
            "mars": "groq",
            "flash 2": "groq",
            "flash2": "groq",
            "groq": "groq",
            "groq cloud": "groq",

            # Ollama
            "flash": "ollama",
            "ollama": "ollama",
            "local": "ollama",
            "local model": "ollama",

            # Gemini
            "gemini": "gemini",
            "google": "gemini",
            "google gemini": "gemini",
        }

    # ========================================================
    # PUBLIC PARSE
    # ========================================================

    def parse(
        self,
        message: str,
    ) -> Intent:

        if message is None:

            return Intent(
                "chat",
                {"message": ""},
                0.0,
            )

        original = str(message).strip()

        if not original:

            return Intent(
                "chat",
                {"message": ""},
                0.0,
            )

        text = self._normalize(original)

        # ----------------------------------------------------
        # The updates April offers when she wakes
        #
        # Always checked, because any other sentence drops the offer.
        # ----------------------------------------------------

        command = updates.parse_command(original)
        if command:
            pc_agent.forget_question()
            calendar_commands.forget_question()
            weather_commands.forget_question()
            return Intent(intent="local_action", entities=command, confidence=0.99)

        # ----------------------------------------------------
        # Groq keys
        #
        # First, so that a pasted key goes nowhere else and
        # "switch to the second key" isn't taken for a window.
        # ----------------------------------------------------

        command = parse_groq_key_command(original)
        if command:
            pc_agent.forget_question()
            calendar_commands.forget_question()
            weather_commands.forget_question()
            return Intent(intent="local_action", entities=command, confidence=0.99)

        # ----------------------------------------------------
        # Security checks
        # ----------------------------------------------------

        intent = self._parse_security(text)
        if intent:
            calendar_commands.forget_question()
            weather_commands.forget_question()
            return intent

        # ----------------------------------------------------
        # Calendar
        #
        # Before YouTube and PC control, so a "yes" reaches the
        # calendar's question. Any other sentence drops it.
        # ----------------------------------------------------

        command = calendar_commands.parse_command(original)
        if command:
            pc_agent.forget_question()
            weather_commands.forget_question()
            return Intent(intent="local_action", entities=command, confidence=0.99)
        unnamed_event = calendar_commands.forget_question()

        # ----------------------------------------------------
        # Weather
        #
        # Never left to the AI, which has no live weather and
        # would make it up.
        # ----------------------------------------------------

        homeless_weather = weather_commands.forget_question()
        command = weather_commands.parse_command(original)
        if command is None and homeless_weather is not None:
            command = weather_commands.parse_no(original)
        if command:
            pc_agent.forget_question()
            if "action" in command:
                return Intent(intent="local_action", entities=command, confidence=0.99)
            return Intent(
                intent="mcp_tool",
                entities={"server": "web", "tool": "get_weather", "arguments": command["tool"]},
                confidence=0.99,
            )

        # ----------------------------------------------------
        # Making documents, pictures, sound and video
        # ----------------------------------------------------

        command = parse_creation_command(original)
        if command:
            pc_agent.forget_question()
            return Intent(intent="local_action", entities=command, confidence=0.99)

        # ----------------------------------------------------
        # YouTube
        #
        # Before PC control and Spotify, so "click", "play" and
        # "volume up" go to the video while YouTube is open.
        # ----------------------------------------------------

        intent = self._parse_youtube(original)
        if intent:
            pc_agent.forget_question()
            return intent

        # ----------------------------------------------------
        # Seeing and controlling the whole PC
        #
        # Plain "click", "type" and "scroll" go to the JARVIS
        # browser while it is in use.
        # ----------------------------------------------------

        command = parse_pc_command(
            original,
            browser_active=browser_controller.is_open()
            and browser_controller.used_recently(),
        )
        if command:
            return Intent(intent="local_action", entities=command, confidence=0.99)
        # Anything else drops an unanswered PC question, so a later "yes"
        # can't start it.
        pc_agent.forget_question()

        # ----------------------------------------------------
        # Controlling the open browser page
        #
        # Checked early: "type hello in the email box" must not
        # become a Gmail command.
        # ----------------------------------------------------

        intent = self._parse_browser_control(original)
        if intent:
            return intent

        # ----------------------------------------------------
        # Provider
        # ----------------------------------------------------

        intent = self._parse_provider_switch(
            original,
            text,
        )

        if intent:
            return intent

        intent = self._parse_provider_status(
            original,
            text,
        )

        if intent:
            return intent

        intent = self._parse_humor(original, text)
        if intent:
            return intent

        # ----------------------------------------------------
        # Memory
        # ----------------------------------------------------

        intent = self._parse_memory(
            original,
            text,
        )

        if intent:
            return intent

        # ----------------------------------------------------
        # Reminders
        # ----------------------------------------------------

        intent = self._parse_reminder(original, text)
        if intent:
            return intent

        # ----------------------------------------------------
        # Gmail
        # ----------------------------------------------------

        intent = self._parse_gmail(
            original,
            text,
        )

        if intent:
            return intent

        # ----------------------------------------------------
        # Spotify
        # ----------------------------------------------------

        intent = self._parse_spotify(
            original,
            text,
        )

        if intent:
            return intent

        # ----------------------------------------------------
        # Local applications
        # ----------------------------------------------------

        intent = self._parse_application(
            original,
            text,
        )

        if intent:
            return intent

        # ----------------------------------------------------
        # Web
        # ----------------------------------------------------

        intent = self._parse_web(
            original,
            text,
        )

        if intent:
            return intent

        # ----------------------------------------------------
        # The name of a new event, when April just asked for it
        # ----------------------------------------------------

        if unnamed_event:
            command = calendar_commands.parse_title(unnamed_event, original)
            if command:
                return Intent(intent="local_action", entities=command, confidence=0.9)

        # ----------------------------------------------------
        # The home place, when April just asked for it
        # ----------------------------------------------------

        if homeless_weather is not None:
            command = weather_commands.parse_answer(homeless_weather, original)
            if command:
                return Intent(intent="local_action", entities=command, confidence=0.9)

        # ----------------------------------------------------
        # Control mode: what nothing above wanted is a PC task
        # ----------------------------------------------------

        command = parse_in_control(original)
        if command:
            return Intent(intent="local_action", entities=command, confidence=0.8)

        # ----------------------------------------------------
        # A file asked for later in a longer message
        # ----------------------------------------------------

        command = parse_later_creation(original)
        if command:
            return Intent(intent="local_action", entities=command, confidence=0.8)

        # ----------------------------------------------------
        # General chat
        # ----------------------------------------------------

        return Intent(
            intent="chat",
            entities={
                "message": original
            },
            confidence=1.0,
        )

    # ========================================================
    # NORMALIZATION
    # ========================================================

    @staticmethod
    def _normalize(
        text: str,
    ) -> str:

        text = text.strip().lower()

        # ----------------------------------------------------
        # FIX: normalize hyphenated/spaced variants that people
        # actually say/type before any phrase matching happens,
        # so every existing Gmail pattern below ("read my latest
        # email", etc.) also matches "e-mail" or "e mail"
        # without needing every phrase duplicated. Add future
        # variants here rather than in each individual pattern.
        # ----------------------------------------------------

        text = text.replace(
            "e-mail",
            "email",
        )

        text = text.replace(
            "e mail",
            "email",
        )

        text = re.sub(
            r"\s+",
            " ",
            text,
        )

        return text

    # ========================================================
    # PROVIDER SWITCH
    # ========================================================

    def _parse_provider_switch(
        self,
        original: str,
        text: str,
    ):

        patterns = (
            r"^(?:switch|change|use|select|activate)"
            r"(?:\s+the)?"
            r"\s+(?:ai\s+)?(?:model|provider)?"
            r"\s*(?:to\s+)?(.+?)\s*$",

            r"^(?:switch|change)"
            r"\s+(?:over\s+)?to\s+(.+?)\s*$",
        )

        candidate = None

        for pattern in patterns:

            match = re.match(
                pattern,
                text,
                re.IGNORECASE,
            )

            if match:

                candidate = match.group(1).strip()

                break

        # Also support direct:
        #
        # "MARS"
        # "Flash 2"
        # "Flash"
        #
        # only when explicitly recognizable.

        if candidate is None:

            for alias in sorted(
                self.provider_aliases,
                key=len,
                reverse=True,
            ):

                if text == alias:

                    candidate = alias

                    break

        if candidate is None:
            return None

        provider = self.provider_aliases.get(
            candidate
        )

        if provider is None:

            return None

        return Intent(
            intent="switch_provider",
            entities={
                "provider": provider,
                "alias": candidate,
            },
            confidence=1.0,
        )

    # ========================================================
    # PROVIDER STATUS
    # ========================================================

    @staticmethod
    def _parse_provider_status(
        original: str,
        text: str,
    ):

        provider_patterns = (
            "what provider are you using",
            "which provider are you using",
            "what ai provider are you using",
            "which ai provider are you using",
            "what provider are you on",
            "which provider are you on",
            "what ai are you using",
            "which ai are you using",
            "what llm are you using",
            "which llm are you using",
            "what model provider are you using",
        )

        for phrase in provider_patterns:

            if text == phrase:

                return Intent(
                    intent="current_provider",
                    entities={},
                    confidence=1.0,
                )

        model_patterns = (
            "what model are you using",
            "which model are you using",
            "what ai model are you using",
            "which ai model are you using",
            "what model are you running",
            "which model are you running",
            "what model is running",
            "what model is active",
            "which model is active",
        )

        for phrase in model_patterns:

            if text == phrase:

                return Intent(
                    intent="current_model",
                    entities={},
                    confidence=1.0,
                )

        return None

    # ========================================================
    # HUMOR / PERSONALITY
    # ========================================================

    @staticmethod
    def _parse_humor(original: str, text: str):
        if not re.search(r"\b(?:humor|humour|humorous|funny|funnier|jokes|witty)\b", text):
            return None

        number = re.search(r"\b(?:to|at|level)\s+(\d{1,3})\b", text)
        if number:
            level = max(0, min(100, int(number.group(1))))
        elif re.search(r"\b(?:more|increase|higher|funni(?:er|est)|boost)\b", text):
            level = None
            direction = "increase"
        elif re.search(r"\b(?:less|decrease|lower|serious|professional|deadpan)\b", text):
            level = None
            direction = "decrease"
        elif re.search(r"\b(?:off|none|zero)\b", text):
            level = 0
            direction = None
        elif re.search(r"\b(?:maximum|max|full|100)\b", text):
            level = 100
            direction = None
        else:
            return Intent(
                intent="local_action",
                entities={"action": "get_humor", "arguments": {}},
                confidence=0.95,
            )

        arguments = {"level": level}
        if level is None:
            arguments["direction"] = direction
        return Intent(
            intent="local_action",
            entities={"action": "set_humor", "arguments": arguments},
            confidence=0.97,
        )

    # ========================================================
    # MEMORY
    # ========================================================

    @classmethod
    def is_memory_setting(cls, message: str) -> bool:
        """True for "stop remembering" and the like, which start with "stop"."""

        intent = cls._parse_memory(message, cls._normalize(message))
        return intent is not None and intent.intent.startswith("memory_")

    @staticmethod
    def _parse_memory(
        original: str,
        text: str,
    ):

        # The rest of the sentence is what to forget. "Forget it" and
        # "forget that" only mean "never mind".
        plain = re.sub(
            r"^(?:(?:hey |okay |ok )?(?:april|jarvis),? )?(?:(?:can|could|would) you )?(?:please )?",
            "",
            text.rstrip(" .!?"),
        )
        plain = re.sub(r",? (?:please|april|jarvis)$", "", plain)

        for name, pattern in _MEMORY_COMMANDS:
            if re.fullmatch(pattern, plain):
                return Intent(
                    intent=name,
                    entities={
                        # "Forget" is read again from the start of the message.
                        "message": plain if name == "forget" else original
                    },
                    confidence=1.0,
                )

        remember_patterns = (
            "remember that ",
            "remember ",
            "don't forget that ",
            "do not forget that ",
            "keep in mind that ",
            "keep in mind ",
        )

        for prefix in remember_patterns:

            if text.startswith(prefix):

                return Intent(
                    intent="remember",
                    entities={
                        "message": original
                    },
                    confidence=1.0,
                )

        summary_patterns = (
            "who am i",
            "what do you know about me",
            "what do you remember about me",
            "tell me what you remember about me",
            "what do you remember",
            "show my memory",
            "show my memories",
            "show my saved memories",
            "what do you know about me",
            "what have you remembered about me",
        )

        if plain in summary_patterns:

            return Intent(
                intent="memory_summary",
                entities={
                    "message": original
                },
                confidence=1.0,
            )

        return None

    # ========================================================
    # GMAIL
    # ========================================================

    def _parse_gmail(
        self,
        original: str,
        text: str,
    ):

        auth_request = re.search(
            r"\b(?:re[-\s]?authenticate|authenticate|sign\s+in|log\s*in|"
            r"login)\b",
            text,
            re.IGNORECASE,
        )
        gmail_reference = re.search(
            r"\b(?:gmail|g[-\s]?mail\w*|email|mail|account)\b",
            text,
            re.IGNORECASE,
        )
        if auth_request and gmail_reference:
            return Intent(
                intent="local_action",
                entities={
                    "action": "reauthenticate_gmail",
                    "arguments": {},
                },
                confidence=0.99,
            )

        # ----------------------------------------------------
        # Only consider this an email command at all if the
        # message actually references email/mail/inbox.
        # ----------------------------------------------------

        if not self._contains_any(
            text,
            (
                "email",
                "mail",
                "gmail",
                "inbox",
            ),
        ):

            return None

        account_match = re.match(
            r"^(?:please\s+)?(?:switch|change|use|select)\s+(?:my\s+)?"
            r"(?:gmail|email|mail)\s+account\s+(?:to|as)\s+(.+?)\s*$",
            original,
            re.IGNORECASE,
        )
        if not account_match:
            account_match = re.match(
                r"^(?:please\s+)?(?:switch|change|use|select)\s+"
                r"(?:to|my)\s+(.+?)\s+(?:gmail|email|mail)\s*$",
                original,
                re.IGNORECASE,
            )

        if account_match:
            return Intent(
                intent="local_action",
                entities={
                    "action": "switch_gmail_account",
                    "arguments": {"account": account_match.group(1).strip()},
                },
                confidence=0.99,
            )

        if re.search(
            r"\b(?:list|show|what are)\b.*\b(?:gmail|email|mail)\s+accounts?\b",
            original,
            re.IGNORECASE,
        ):
            return Intent(
                intent="local_action",
                entities={
                    "action": "list_gmail_accounts",
                    "arguments": {},
                },
                confidence=0.98,
            )

        if re.search(
            r"\b(?:summarize|brief|briefing|tell me what i need to know|"
            r"important|overview)\b.*\b(?:email|mail|inbox)\b",
            text,
            re.IGNORECASE,
        ):
            return self._gmail_search(
                query="in:inbox newer_than:7d",
                max_results=20,
                action="summarize_results",
                label="your recent inbox",
            )

        # ----------------------------------------------------
        # Send email
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "send an email",
                "send email",
                "send a mail",
                "send mail",
                "email this",
                "mail this",
                "write an email",
                "write a mail",
            ),
        ):

            return self._build_send_email_intent(
                original,
                text,
            )

        # ----------------------------------------------------
        # Draft email
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "draft an email",
                "draft email",
                "draft a mail",
                "draft mail",
            ),
        ):

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "gmail",
                    "tool": "draft_email",
                    "arguments": {
                        "instruction": original
                    },
                },
                confidence=0.95,
            )

        # ----------------------------------------------------
        # FIX: keyword-based classification below, instead of
        # long lists of exact phrases. This is what actually
        # fixes "how many unread emails did we get today" -
        # the old version only matched a fixed list of exact
        # phrases and had no pattern for the combination of
        # "unread" + "today" together, so it silently fell
        # through to plain chat. Any combination of these
        # keywords now resolves correctly.
        # ----------------------------------------------------

        has_unread = "unread" in text

        has_today = "today" in text

        wants_count = bool(
            re.search(
                r"\bhow many\b|\bnumber of\b|\bcount of\b",
                text,
            )
        )

        wants_who = bool(
            re.search(
                r"\bwho\b",
                text,
            )
        )

        wants_latest = self._contains_any(
            text,
            (
                "latest",
                "most recent",
                "newest",
            ),
        )

        wants_full_content = bool(
            re.search(
                r"\b(?:full|entire|complete|body|content)\b",
                text,
                re.IGNORECASE,
            )
        )

        wants_read = bool(
            re.search(r"\b(?:read|show|tell me)\b", text, re.IGNORECASE)
        )

        # ----------------------------------------------------
        # Count queries
        #
        # Covers every combination of unread/today, e.g.:
        #
        #   "how many emails today"
        #   "how many unread emails"
        #   "how many unread emails did we get today"
        #   "number of unread emails"
        # ----------------------------------------------------

        if wants_count:

            if has_unread and has_today:

                query = f"is:unread {self._gmail_today()}"

                label = "unread today"

            elif has_unread:

                query = "is:unread"

                label = "unread"

            elif has_today:

                query = self._gmail_today()

                label = "today"

            else:

                query = "in:inbox"

                label = "in your inbox"

            return self._gmail_search(
                query=query,
                max_results=50,
                action="count",
                label=label,
            )

        # ----------------------------------------------------
        # Who emailed me (today or overall)
        # ----------------------------------------------------

        if wants_who:

            query = (
                self._gmail_today()
                if has_today
                else "in:inbox"
            )

            return self._gmail_search(
                query=query,
                max_results=50,
                action="senders",
            )

        # ----------------------------------------------------
        # Latest email
        # ----------------------------------------------------

        if wants_latest:

            return self._gmail_search(
                query="in:anywhere",
                max_results=1,
                action=(
                    "read_first_result"
                    if wants_full_content
                    else "subject_first_result"
                ),
            )

        # ----------------------------------------------------
        # Plain unread (no count/who/latest matched above)
        # ----------------------------------------------------

        if has_unread:

            return self._gmail_search(
                query=(
                    f"is:unread {self._gmail_today()}"
                    if has_today
                    else "is:unread"
                ),
                max_results=10,
                action="summarize_results",
            )

        if has_today and wants_read:
            return self._gmail_search(
                query=self._gmail_today(),
                max_results=50,
                action=(
                    "read_full_results"
                    if wants_full_content
                    else "subjects_results"
                ),
                label="received today",
            )

        if wants_read and self._contains_any(text, ("all emails", "all email", "every email")):
            return self._gmail_search(
                query="in:anywhere",
                max_results=50,
                action=(
                    "read_full_results"
                    if wants_full_content
                    else "subjects_results"
                ),
                label="your emails",
            )

        # ----------------------------------------------------
        # Search email
        # ----------------------------------------------------

        match = re.match(
            r"^(?:search|find|look for)"
            r"\s+(?:my\s+)?emails?"
            r"(?:\s+for|\s+about|\s+containing)?"
            r"\s+(.+)$",
            text,
            re.IGNORECASE,
        )

        if match:

            query = match.group(1).strip()

            return self._gmail_search(
                query=query,
                max_results=10,
                action="summarize_results",
            )

        # ----------------------------------------------------
        # Check emails / inbox (generic catch-all)
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "check my emails",
                "check my email",
                "check my mail",
                "show my emails",
                "show my email",
                "show my mail",
                "check inbox",
                "check my inbox",
                "show my inbox",
                "read my emails",
                "read my mail",
                "read my email",
            ),
        ):

            return self._gmail_search(
                query="in:inbox",
                max_results=10,
                action="summarize_results",
            )

        return None

    # ========================================================
    # GMAIL SEND
    # ========================================================

    @staticmethod
    def _build_send_email_intent(
        original: str,
        text: str,
    ):

        # ----------------------------------------------------
        # Try to extract recipient.
        #
        # Examples:
        #
        # send an email to john@example.com
        # send mail to john@example.com saying hello
        # email john@example.com about the meeting
        # ----------------------------------------------------

        recipient = None

        email_match = re.search(
            r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
            original,
        )

        if email_match:

            recipient = email_match.group(0)

        # ----------------------------------------------------
        # Extract "saying"
        # ----------------------------------------------------

        body = ""

        body_match = re.search(
            r"\b(?:saying|that says|with message|message)\s+(.+)$",
            original,
            re.IGNORECASE,
        )

        if body_match:

            body = body_match.group(1).strip()

        # ----------------------------------------------------
        # Extract "about"
        # ----------------------------------------------------

        subject = ""

        subject_match = re.search(
            r"\babout\s+(.+?)(?:\s+saying\s+|\s+with\s+message\s+|$)",
            original,
            re.IGNORECASE,
        )

        if subject_match:

            subject = subject_match.group(1).strip()

        arguments = {
            "_jarvis_action": "send_email",
        }

        if recipient:

            arguments["to"] = recipient

        if subject:

            arguments["subject"] = subject

        if body:

            arguments["body"] = body

        # Preserve the complete natural-language request so
        # the command layer can ask for missing fields.

        arguments["instruction"] = original

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "gmail",
                "tool": "send_email",
                "arguments": arguments,
            },
            confidence=0.95,
        )

    # ========================================================
    # GMAIL SEARCH BUILDER
    # ========================================================

    @staticmethod
    def _gmail_today(now: datetime | None = None) -> str:
        """
        Return a Gmail filter for mail received since local midnight.

        Gmail does not understand "after:today", and it reads plain dates
        as midnight Pacific time, so an exact timestamp is used instead.
        """

        midnight = (now or datetime.now()).replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0,
        )

        return f"after:{int(midnight.timestamp())}"

    @staticmethod
    def _gmail_search(
        query: str,
        max_results: int = 10,
        action: str | None = None,
        label: str | None = None,
    ):

        arguments = {
            "query": query,
            "maxResults": max_results,
        }

        if action:

            arguments["_jarvis_action"] = action

        if label:

            # FIX: a short human-readable phrase (e.g. "unread
            # today") used only to build the spoken response in
            # engine.py / voice_assistant.py. Stripped before
            # the actual Gmail MCP tool call, same as
            # _jarvis_action.

            arguments["_jarvis_label"] = label

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "gmail",
                "tool": "search_emails",
                "arguments": arguments,
            },
            confidence=0.95,
        )

    # ========================================================
    # ========================================================
    # SPOTIFY
    # ========================================================

    def _parse_spotify(
        self,
        original: str,
        text: str,
    ):

        # ----------------------------------------------------
        # Pause
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "pause spotify",
                "pause the music",
                "pause music",
                "pause song",
                "pause playback",
                "stop the music",
            ),
        ):

            return self._spotify_tool(
                "pausePlayback"
            )

        # ----------------------------------------------------
        # Resume
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "resume spotify",
                "resume music",
                "resume the music",
                "resume playback",
                "continue music",
                "continue playing",
            ),
        ):

            return self._spotify_tool(
                "resumePlayback"
            )

        # ----------------------------------------------------
        # Next
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "next song",
                "next track",
                "skip song",
                "skip this song",
                "skip track",
                "skip to next",
                "next on spotify",
            ),
        ):

            return self._spotify_tool(
                "skipToNext"
            )

        # ----------------------------------------------------
        # Previous
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "previous song",
                "previous track",
                "last song",
                "go back",
                "skip back",
                "previous on spotify",
            ),
        ):

            return self._spotify_tool(
                "skipToPrevious"
            )

        # ----------------------------------------------------
        # Now playing
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "what is playing",
                "what's playing",
                "what song is playing",
                "what is currently playing",
                "current song",
                "current track",
                "now playing",
                "what am i listening to",
            ),
        ):

            return self._spotify_tool(
                "getNowPlaying"
            )

        # ----------------------------------------------------
        # Playlists
        # ----------------------------------------------------

        if self._contains_any(
            text,
            (
                "show my playlists",
                "show playlists",
                "list my playlists",
                "list playlists",
                "my spotify playlists",
            ),
        ):

            return self._spotify_tool(
                "getMyPlaylists"
            )

        # ----------------------------------------------------
        # Volume
        # ----------------------------------------------------

        volume_match = re.search(
            r"(?:set|change|put)"
            r"(?:\s+the)?"
            r"\s+(?:spotify\s+)?volume"
            r"\s+(?:to\s+)?"
            r"(\d{1,3})"
            r"(?:\s*%|\s+percent)?",
            text,
            re.IGNORECASE,
        )

        if volume_match:

            volume = int(
                volume_match.group(1)
            )

            volume = max(
                0,
                min(
                    100,
                    volume,
                ),
            )

            return self._spotify_tool(
                "setVolume",
                {
                    "volumePercent": volume
                },
            )

        # ----------------------------------------------------
        # Queue
        # ----------------------------------------------------

        queue_patterns = (
            r"^(?:add|put|queue)\s+(.+?)"
            r"\s+(?:to|into)\s+(?:my\s+)?queue$",

            r"^queue\s+(.+)$",
        )

        for pattern in queue_patterns:

            match = re.match(
                pattern,
                text,
                re.IGNORECASE,
            )

            if match:

                query = match.group(1).strip()

                return self._spotify_search(
                    query=query,
                    action="queue_first_result",
                )

        # ----------------------------------------------------
        # Play
        # ----------------------------------------------------

        play_patterns = (
            r"^(?:play|listen to)"
            r"\s+(.+?)"
            r"(?:\s+on\s+spotify)?$",

            r"^(?:play|listen)"
            r"\s+(.+?)"
            r"\s+spotify$",
        )

        for pattern in play_patterns:

            match = re.match(
                pattern,
                text,
                re.IGNORECASE,
            )

            if not match:
                continue

            query = match.group(1).strip()

            # Avoid treating generic commands as tracks.

            if query in (
                "music",
                "spotify",
                "the music",
                "song",
            ):

                return self._spotify_tool(
                    "resumePlayback"
                )

            return self._spotify_search(
                query=query,
                action="play_first_result",
            )

        return None

    # ========================================================
    # SPOTIFY SEARCH
    # ========================================================

    @staticmethod
    def _spotify_search(
        query: str,
        action: str = "play_first_result",
    ):

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "spotify",
                "tool": "searchSpotify",
                "arguments": {
                    "query": query,
                    "type": "track",
                    "limit": 5,
                    "offset": 0,
                    "_jarvis_action": action,
                },
            },
            confidence=0.95,
        )

    # ========================================================
    # SPOTIFY TOOL
    # ========================================================

    @staticmethod
    def _spotify_tool(
        tool: str,
        arguments: dict | None = None,
    ):

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "spotify",
                "tool": tool,
                "arguments": arguments or {},
            },
            confidence=0.95,
        )

    # ========================================================
    # REMINDERS
    # ========================================================

    @staticmethod
    def _parse_security(text: str):
        command = parse_security_command(text)
        if command is None:
            return None
        return Intent(intent="local_action", entities=command, confidence=0.99)

    def _parse_reminder(self, original: str, text: str):
        if not re.search(r"\bremind(?:ers?)?\b", text):
            return None

        # Allow "Jarvis, remind me ..." as well as "remind me ...".
        text = re.sub(
            r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+",
            "",
            text,
        )

        if re.search(r"\b(?:list|show|what are)\b.*\breminders?\b", text):
            return Intent(
                intent="local_action",
                entities={"action": "list_reminders", "arguments": {}},
                confidence=0.98,
            )

        asked = re.match(
            r"^(?:(?:can|could|will|would) you )?(?:please )?"
            r"(?P<verb>remind me|(?:set|create|add|make)(?: me)?(?: an?)? reminder)\b(?: please)?,? ?(?P<rest>.*)$",
            tidy_time_words(text).rstrip(" .!?"),
        )
        if not asked:
            return None
        said = asked.group("rest")
        rest = re.sub(r",? (?:and )?(?:email|mail) me(?: too| as well)?$", "", said)
        rest = re.sub(r",? (?:only|just) (?:on |with |as )?(?:a |the |my )?(?:desktop|pc)(?: notifications?)?$", "", rest)
        rest = re.sub(r" please$", "", rest)

        # The time can come first ("at 5 pm to call mum") or last.
        match = re.match(rf"(?:for )?(?P<when>{WHEN})\b,?(?: (?:to|that|about))? (?P<message>.+)$", rest)
        if match is None:
            match = re.match(rf"(?:(?:to|that|about) )?(?P<message>.+?),? (?P<when>{WHEN})$", rest)
        if match:
            when, message = match.group("when"), match.group("message")
            # "tomorrow to call mum at 5 pm"
            clock = re.search(r" (?:at|by) \d{1,2}(?::\d{2})?(?: ?[ap]m)?$", message)
            if clock and not re.search(r"\d|^in ", when):
                when, message = when + clock.group(), message[:clock.start()]
            due = parse_due_time(when)
        else:
            due, message = None, ""
        if due is None:
            # "remind me what we said" is a question. The others need a time.
            if asked.group("verb") == "remind me" and not (match or rest.startswith("to ")):
                return None
            return Intent(
                intent="local_action",
                entities={"action": "create_reminder", "arguments": {"due_at": "", "message": rest, "email": False}},
                confidence=0.9,
            )
        desktop_only = bool(
            re.search(r"\b(?:only|just)\b.*\b(?:desktop|pc|notification)\b", said, re.I)
        )
        wants_email = not desktop_only
        wants_email = wants_email or bool(
            re.search(r"\b(?:email|e-mail|mail)\s+me\b|\bsend me an email\b", said, re.I)
        )
        message = re.sub(r"\s*(?:and\s+)?(?:email|e-mail|mail)\s+me\b", "", message, flags=re.I).strip()
        return Intent(
            intent="local_action",
            entities={
                "action": "create_reminder",
                "arguments": {
                    "due_at": due.isoformat(),
                    "message": message or "Your reminder",
                    "email": wants_email,
                },
            },
            confidence=0.99,
        )

    # ========================================================
    # LOCAL APPLICATIONS
    # ========================================================

    def _parse_application(
        self,
        original: str,
        text: str,
    ):
        del text

        cleaned = re.sub(
            r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,-:]?\s+",
            "",
            original.strip(),
            flags=re.IGNORECASE,
        )

        cleaned = tidy(cleaned)
        asks_for_app = re.search(
            r"\b(?:app|application|program)\s*$",
            cleaned,
            re.IGNORECASE,
        )
        opened = re.match(
            r"^(?:launch|start|run|open(?:\s+up)?)\s+(.+)$",
            cleaned,
            re.IGNORECASE,
        )

        # Well-known sites open in the browser unless the user explicitly
        # asks for the app ("open the Spotify app"). Other names, such as
        # Discord, open the installed app first and the website otherwise.
        if opened and not asks_for_app:
            target = opened.group(1)
            if site_key(target) in WEB_FIRST_SITES:
                return None
            if has_web_words(original):
                return None
            if is_web_target(target) and not is_known_site(target):
                return None

        app_match = re.match(
            r"^(?:please\s+)?(?:launch|start|run)\s+(?:the\s+)?(.+?)\s*$",
            cleaned,
            re.IGNORECASE,
        )
        if not app_match:
            app_match = re.match(
                r"^(?:please\s+)?open(?:\s+up)?\s+(?:the\s+)?(.+?)\s+"
                r"(?:app|application|program|desktop app)\s*$",
                cleaned,
                re.IGNORECASE,
            )

        if not app_match:
            app_match = re.match(
                r"^(?:please\s+)?open(?:\s+up)?\s+(?:the\s+)?(.+?)\s*$",
                cleaned,
                re.IGNORECASE,
            )

        if not app_match:
            return None

        name = re.sub(
            r"\s+(?:app|application|program|desktop app)\s*$",
            "",
            app_match.group(1).strip(),
            flags=re.IGNORECASE,
        ).strip()
        if not name:
            return None

        return Intent(
            intent="local_action",
            entities={
                "action": "launch_application",
                "arguments": {
                    "name": name,
                    "kind": (
                        "app"
                        if asks_for_app
                        else "any"
                        if re.match(r"open\b", cleaned, re.IGNORECASE)
                        else "launch"
                    ),
                },
            },
            confidence=0.99,
        )

    # ========================================================
    # WEB
    # ========================================================

    def _parse_web(
        self,
        original: str,
        text: str,
    ):

        # Remove optional wake-name/addressing language before matching the
        # user's actual intention: "Jarvis, could you take me to ...".
        original = re.sub(
            r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+",
            "",
            original.strip(),
            flags=re.IGNORECASE,
        )
        text = self._normalize(original)

        # ----------------------------------------------------
        # Explicit URL
        # ----------------------------------------------------

        url_match = re.search(
            r"(https?://[^\s]+|"
            r"(?:www\.)?[a-zA-Z0-9-]+"
            r"\.(?:com|org|net|in|io|dev|ai|co|app)"
            r"(?:/[^\s]*)?)",
            original,
            re.IGNORECASE,
        )

        # ----------------------------------------------------
        # Read or summarize a page, without opening it on screen
        # ----------------------------------------------------

        page_request = parse_page_request(original)
        if page_request:
            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "web",
                    "tool": "read_page",
                    "arguments": page_request,
                },
                confidence=0.95,
            )

        # ----------------------------------------------------
        # Open / visit / go to
        # ----------------------------------------------------

        site_search = parse_site_search(original)
        if site_search:
            return self._open_website(site_search)

        # These always mean "open", so anything after them is a target.
        open_match = re.match(
            r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+(?:please\s+)?)?"
            r"(?:now\s+)?(?:open(?:\s+up)?|visit|navigate to)\s+(.+)$",
            original,
            re.IGNORECASE,
        )
        if open_match:
            return self._open_website(split_target(open_match.group(1)))

        go_match = re.match(
            r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+(?:please\s+)?)?"
            r"(?:now\s+)?(?:take me to|go to)\s+(.+)$",
            original,
            re.IGNORECASE,
        )
        if go_match and not is_idiom(go_match.group(1)):
            return self._open_website(split_target(go_match.group(1)))

        # "Show me my emails" and "I want to see a film" are ordinary chat, so
        # these need something that is clearly a website.
        loose_match = re.match(
            r"^(?:please\s+)?(?:(?:can|could|would)\s+you\s+(?:please\s+)?)?"
            r"(?:show me|bring up|pull up|"
            r"i\s+(?:want|would like|need)\s+to\s+(?:open|visit|see|go to)|"
            r"(?:let us|let's)\s+go to)\s+(.+)$",
            original,
            re.IGNORECASE,
        )
        if loose_match and is_web_target(loose_match.group(1)):
            return self._open_website(split_target(loose_match.group(1)))

        # ----------------------------------------------------
        # Bare URL
        # ----------------------------------------------------

        if url_match and text == url_match.group(1).lower():

            url = self._normalize_url(
                url_match.group(1)
            )

            return Intent(
                intent="mcp_tool",
                entities={
                    "server": "web",
                    "tool": "open_in_browser",
                    "arguments": {
                        "url": url
                    },
                },
                confidence=1.0,
            )

        # ----------------------------------------------------
        # Explicit search
        # ----------------------------------------------------

        search_patterns = (
            r"^search\s+(?:the\s+)?web\s+for\s+(.+)$",

            r"^search\s+(?:the\s+)?internet\s+for\s+(.+)$",

            r"^search\s+for\s+(.+?)\s+on\s+the\s+internet$",

            r"^search\s+for\s+(.+?)\s+online$",

            r"^search\s+(?:the\s+)?web\s+(.+)$",

            r"^search\s+google\s+for\s+(.+)$",

            r"^search\s+google\s+(.+)$",

            r"^search\s+(.+?)\s+on\s+google$",

            r"^search\s+(.+?)\s+on\s+the\s+web$",

            r"^search\s+(.+?)\s+on\s+web$",

            r"^google\s+(.+)$",

            r"^look\s+up\s+(.+?)\s+on\s+google$",

            r"^look\s+up\s+(.+?)\s+on\s+the\s+web$",

            r"^find\s+(.+?)\s+on\s+the\s+internet$",

            r"^find\s+(.+?)\s+on\s+internet$",

            r"^look\s+up\s+(.+)$",
        )

        for pattern in search_patterns:

            match = re.match(
                pattern,
                text,
                re.IGNORECASE,
            )

            if match:

                query = match.group(1).strip()

                # Clean accidental trailing provider words.

                query = re.sub(
                    r"\s+(?:on\s+)?(?:google|the\s+web|web)$",
                    "",
                    query,
                    flags=re.IGNORECASE,
                ).strip()

                return self._web_search(
                    query
                )

        # ----------------------------------------------------
        # Natural web-search requests
        # ----------------------------------------------------

        natural_patterns = (
            r"^(?:find|look for)"
            r"\s+(.+?)"
            r"(?:\s+online|\s+on the internet)$",

            r"^(?:find|look for)"
            r"\s+(.+)$",
        )

        for pattern in natural_patterns:

            match = re.match(
                pattern,
                text,
                re.IGNORECASE,
            )

            if match:

                query = match.group(1).strip()

                if query:

                    return self._web_search(
                        query
                    )

        return None

    # ========================================================
    # OPENING SITES AND CONTROLLING THE BROWSER
    # ========================================================

    @staticmethod
    def _open_website(arguments: dict):

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "web",
                "tool": "open_in_browser",
                "arguments": arguments,
            },
            confidence=0.98,
        )

    @staticmethod
    def _parse_youtube(original: str):

        arguments = parse_youtube(
            original,
            on_youtube=is_youtube(browser_controller.current_url()),
        )
        # "continue" picks a stopped PC task back up first.
        if arguments is None or (
            arguments["do"] == "resume" and pc_agent.can_continue()
        ):
            return None

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "web",
                "tool": "browser_control",
                "arguments": arguments,
            },
            confidence=0.99,
        )

    @staticmethod
    def _parse_browser_control(original: str):

        arguments = parse_browser_control(
            original,
            is_open=browser_controller.is_open(),
            recent=browser_controller.used_recently(),
            pending=browser_controller.has_pending(),
        )
        if arguments is None:
            return None

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "web",
                "tool": "browser_control",
                "arguments": arguments,
            },
            confidence=0.99,
        )

    # ========================================================
    # WEB SEARCH
    # ========================================================

    @staticmethod
    def _web_search(
        query: str,
    ):

        return Intent(
            intent="mcp_tool",
            entities={
                "server": "web",
                "tool": "web_search",
                "arguments": {
                    "query": query
                },
            },
            confidence=1.0,
        )

    # ========================================================
    # URL NORMALIZATION
    # ========================================================

    @staticmethod
    def _normalize_url(
        target: str,
    ) -> str:

        target = target.strip()

        # Remove common punctuation accidentally captured
        # from spoken/text commands.

        target = target.rstrip(
            ".,!?;:"
        )

        # Keep natural website names intact so the browser helper can search
        # for the correct homepage instead of opening an invalid URL such as
        # "https://homepage of acca global".
        if re.search(r"\s", target):
            return target

        if re.match(
            r"^https?://",
            target,
            re.IGNORECASE,
        ):

            return target

        if target.startswith(
            "www.",
        ):

            return (
                "https://"
                + target
            )

        return (
            "https://"
            + target
        )

    # ========================================================
    # HELPERS
    # ========================================================

    @staticmethod
    def _contains_any(
        text: str,
        phrases: tuple[str, ...],
    ) -> bool:

        return any(
            phrase in text
            for phrase in phrases
        )
