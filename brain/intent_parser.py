from brain.models import Intent


class IntentParser:
    """
    Determines what the user wants JARVIS to do.

    Supported memory intents:

        remember
        forget
        recall
        memory_summary

    The parser intentionally handles common natural-language
    variations while keeping command routing deterministic.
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

        if lower.startswith(
            remember_prefixes
        ):

            return Intent(
                intent="remember",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        # --------------------------------------------------------
        # Bare remember commands
        # --------------------------------------------------------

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

        if lower.startswith(
            forget_prefixes
        ):

            return Intent(
                intent="forget",
                entities={
                    "message": message
                },
                confidence=1.0
            )

        # --------------------------------------------------------
        # Bare forget commands
        # --------------------------------------------------------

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
        #
        # IMPORTANT:
        #
        # This is checked BEFORE general recall.
        #
        # Examples:
        #
        #   Who am I?
        #   What do you know about me?
        #   What do you remember about me?
        #
        # These request an overall understanding of the user,
        # not one specific memory.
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
        #
        # These ask for ONE specific piece of memory.
        #
        # Examples:
        #
        #   What is my name?
        #   What's my favourite colour?
        #   Do you remember my favourite team?
        # ========================================================

        recall_prefixes = (
            "what is my ",
            "what's my ",
            "whats my ",
            "tell me my ",
            "do you remember my "
        )

        if lower.startswith(
            recall_prefixes
        ):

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
        # DEFAULT CHAT
        # ========================================================

        return Intent(
            intent="chat",
            entities={
                "message": message
            },
            confidence=1.0
        )