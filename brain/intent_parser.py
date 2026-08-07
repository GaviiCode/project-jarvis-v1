from brain.models import Intent


class IntentParser:
    """
    Determines what the user wants to do.
    """

    def parse(self, message: str) -> Intent:

        lower = message.lower().strip()

        # ------------------------
        # REMEMBER
        # ------------------------
        if lower.startswith((
            "remember",
            "save",
            "store"
        )):
            return Intent(
                intent="remember",
                entities={
                    "message": message
                }
            )

        # ------------------------
        # RECALL
        # ------------------------
        if lower.startswith((
            "what is my",
            "what's my",
            "whats my",
            "tell me my",
            "do you remember my"
        )):
            return Intent(
                intent="recall",
                entities={
                    "message": message
                }
            )

        # ------------------------
        # MEMORY SUMMARY
        # ------------------------
        if lower in (
            "who am i",
            "who am i?",
            "what do you know about me",
            "what do you know about me?",
            "tell me about me",
            "tell me everything about me",
            "summarize my memory",
            "summarise my memory",
            "show my memory"
        ):
            return Intent(
                intent="memory_summary",
                entities={
                    "message": message
                }
            )

        # ------------------------
        # DEFAULT CHAT
        # ------------------------
        return Intent(
            intent="chat",
            entities={
                "message": message
            }
        )