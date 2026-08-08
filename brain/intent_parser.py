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
        # CURRENT MODEL
        # ------------------------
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

        # ------------------------
        # LIST MODELS
        # ------------------------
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

        # ------------------------
        # SWITCH MODEL
        # ------------------------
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
                }
            )

        # ------------------------
        # SWITCH PROVIDER
        # ------------------------
        if lower.startswith((
            "use ",
            "switch to "
        )):

            if "gemini" in lower:

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": "gemini"
                    }
                )

            if "ollama" in lower:

                return Intent(
                    intent="switch_provider",
                    entities={
                        "provider": "ollama"
                    }
                )

        # ------------------------
        # CURRENT PROVIDER
        # ------------------------
        if lower in (
            "current provider",
            "which provider",
            "what provider",
            "what provider are you using"
        ):
            return Intent(
                intent="current_provider",
                entities={}
            )

        # ------------------------
        # LIST PROVIDERS
        # ------------------------
        if lower in (
            "list providers",
            "available providers",
            "show providers"
        ):
            return Intent(
                intent="list_providers",
                entities={}
            )

        # ------------------------
        # AUTO MODE
        # ------------------------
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

        # ------------------------
        # DEFAULT CHAT
        # ------------------------
        return Intent(
            intent="chat",
            entities={
                "message": message
            }
        )