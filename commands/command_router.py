from commands.memory_commands import MemoryCommands
from commands.provider_commands import ProviderCommands
from commands.model_commands import ModelCommands


class CommandRouter:
    """
    Central command router for JARVIS.

    Responsibilities:

        - Route memory commands
        - Route provider commands
        - Route model commands
        - Handle AI-powered memory summaries

    Normal chat is NOT handled here.

    The caller should use:

        provider_manager.chat(...)
        provider_manager.stream(...)

    with memory context when appropriate.
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self, provider_manager):

        self.provider_manager = provider_manager

        # --------------------------------------------------------
        # Memory
        # --------------------------------------------------------

        self.memory_commands = MemoryCommands()

        # --------------------------------------------------------
        # Provider
        # --------------------------------------------------------

        self.provider_commands = ProviderCommands(
            provider_manager
        )

        # --------------------------------------------------------
        # Model
        # --------------------------------------------------------

        self.model_commands = ModelCommands(
            provider_manager.model_manager
        )

    # ============================================================
    # MAIN PROCESSOR
    # ============================================================

    def process(self, intent):

        if intent is None:
            return False, None

        # ========================================================
        # MEMORY
        # ========================================================

        result = self.process_memory(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # PROVIDER
        # ========================================================

        result = self.process_provider(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # MODEL
        # ========================================================

        result = self.process_model(
            intent
        )

        if result is not None:
            return result

        # ========================================================
        # NOT A COMMAND
        # ========================================================

        return False, None

    # ============================================================
    # MEMORY PROCESSING
    # ============================================================

    def process_memory(self, intent):

        # --------------------------------------------------------
        # MEMORY SUMMARY
        # --------------------------------------------------------

        if intent.intent == "memory_summary":

            return self.handle_memory_summary(
                intent
            )

        # --------------------------------------------------------
        # NORMAL MEMORY COMMANDS
        #
        # remember
        # forget
        # recall
        # --------------------------------------------------------

        handled, response = (
            self.memory_commands.process(
                intent
            )
        )

        if handled:
            return True, response

        return None

    # ============================================================
    # MEMORY SUMMARY
    # ============================================================

    def handle_memory_summary(self, intent):

        message = intent.entities.get(
            "message",
            "What do you know about me?"
        )

        # --------------------------------------------------------
        # Build complete/relevant memory context.
        # --------------------------------------------------------

        memory_context = (
            self.memory_commands.get_context(
                message
            )
        )

        # --------------------------------------------------------
        # Ask the AI to interpret the memory.
        # --------------------------------------------------------

        response = (
            self.provider_manager.chat(
                message,
                memory_context=memory_context
            )
        )

        return True, response

    # ============================================================
    # MEMORY CONTEXT FOR NORMAL CHAT
    # ============================================================

    def get_memory_context(
        self,
        message
    ):
        """
        Build memory context for normal AI conversations.

        This allows the main engine to do:

            message
                ↓
            memory context
                ↓
            ProviderManager
                ↓
            Gemini / Ollama

        without making CommandRouter responsible for
        normal chat generation.
        """

        if not message:
            return None

        try:

            context = (
                self.memory_commands.get_context(
                    message
                )
            )

            return context

        except Exception as error:

            print(
                f"[COMMAND] Memory context failed: "
                f"{error}"
            )

            return None

    # ============================================================
    # PROVIDER PROCESSING
    # ============================================================

    def process_provider(self, intent):

        # --------------------------------------------------------
        # SWITCH PROVIDER
        # --------------------------------------------------------

        if intent.intent == "switch_provider":

            provider = (
                intent.entities.get(
                    "provider"
                )
            )

            if not provider:

                return (
                    True,
                    "Please specify which provider "
                    "you want me to use."
                )

            return (
                True,
                self.provider_commands.switch_provider(
                    provider
                )
            )

        # --------------------------------------------------------
        # CURRENT PROVIDER
        # --------------------------------------------------------

        if intent.intent == "current_provider":

            return (
                True,
                self.provider_commands.current_provider()
            )

        # --------------------------------------------------------
        # LIST PROVIDERS
        # --------------------------------------------------------

        if intent.intent == "list_providers":

            return (
                True,
                self.provider_commands.list_providers()
            )

        # --------------------------------------------------------
        # AUTO PROVIDER MODE
        # --------------------------------------------------------

        if intent.intent == "auto_provider":

            return (
                True,
                self.provider_commands.enable_auto_mode()
            )

        return None

    # ============================================================
    # MODEL PROCESSING
    # ============================================================

    def process_model(self, intent):

        # --------------------------------------------------------
        # CURRENT MODEL
        # --------------------------------------------------------

        if intent.intent == "current_model":

            return (
                True,
                self.model_commands.current_model()
            )

        # --------------------------------------------------------
        # LIST MODELS
        # --------------------------------------------------------

        if intent.intent == "list_models":

            return (
                True,
                self.model_commands.list_all_models()
            )

        # --------------------------------------------------------
        # SWITCH MODEL
        # --------------------------------------------------------

        if intent.intent == "switch_model":

            model = (
                intent.entities.get(
                    "model"
                )
            )

            if not model:

                return (
                    True,
                    "Please specify which model "
                    "you want me to use."
                )

            return (
                True,
                self.model_commands.switch_model(
                    model
                )
            )

        return None