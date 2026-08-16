from core.config import Config
from core.personality import JarvisPersonality

from providers.gemini_provider import GeminiProvider
from providers.ollama_provider import OllamaProvider
from providers.model_manager import ModelManager


class ProviderManager:
    """
    Central AI provider manager for JARVIS.

    Responsibilities:
        - Load Gemini and Ollama
        - Manage primary/fallback providers
        - Manual provider switching
        - Automatic provider fallback
        - Automatic mode
        - Normal chat
        - Universal streaming
        - JARVIS personality
        - Optional memory context
        - Provider status
        - Model management

    Architecture:

        JARVIS
           |
           v
        ProviderManager
           |
           +------ Gemini
           |
           +------ Ollama

    Memory architecture:

        User Message
             |
             v
        CommandRouter
             |
             v
        MemoryCommands
             |
             v
        MemoryContextBuilder
             |
             v
        ProviderManager
             |
             +---- Personality
             |
             +---- Memory Context
             |
             +---- User Message
             |
             v
        Gemini / Ollama

    IMPORTANT:

        ProviderManager does NOT own memory.

        It only receives optional memory_context and places
        that context into the provider prompt.

    IMPORTANT:

        Streaming is never buffered by this class.

        Provider.stream()
            -> chunk
            -> ProviderManager
            -> caller
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        print()
        print("[PROVIDER] Initializing ProviderManager...")

        # --------------------------------------------------------
        # CONFIGURATION
        # --------------------------------------------------------

        self.config = Config()

        # --------------------------------------------------------
        # PERSONALITY
        # --------------------------------------------------------

        self.personality = JarvisPersonality()

        print(
            f"[PERSONALITY] "
            f"{self.personality.get_name()} personality loaded."
        )

        # --------------------------------------------------------
        # PROVIDER CONFIGURATION
        # --------------------------------------------------------

        self.primary_name = self._get_config(
            "provider",
            "primary",
            "gemini"
        )

        self.fallback_name = self._get_config(
            "provider",
            "fallback",
            "ollama"
        )

        # --------------------------------------------------------
        # PROVIDERS
        # --------------------------------------------------------

        print("[PROVIDER] Loading providers...")

        self.providers = {
            "gemini": GeminiProvider(
                model=self._get_config(
                    "gemini",
                    "model",
                    "gemini-flash-latest"
                )
            ),

            "ollama": OllamaProvider(
                model=self._get_config(
                    "ollama",
                    "model",
                    "llama3:latest"
                )
            ),
        }

        # --------------------------------------------------------
        # VALIDATION
        # --------------------------------------------------------

        self._validate_provider_configuration()

        # --------------------------------------------------------
        # PROVIDER REFERENCES
        # --------------------------------------------------------

        self.primary_provider = (
            self.providers[self.primary_name]
        )

        self.fallback_provider = (
            self.providers[self.fallback_name]
        )

        # --------------------------------------------------------
        # ACTIVE PROVIDER
        # --------------------------------------------------------

        self.active_provider = (
            self.primary_provider
        )

        # --------------------------------------------------------
        # MODE
        #
        # False -> automatic mode
        # True  -> manual mode
        # --------------------------------------------------------

        self.manual_mode = False

        # --------------------------------------------------------
        # MODEL MANAGER
        # --------------------------------------------------------

        self.model_manager = ModelManager(
            self
        )

        # --------------------------------------------------------
        # STARTUP INFORMATION
        # --------------------------------------------------------

        self._print_startup_status()

        print(
            "[PROVIDER] ProviderManager ready."
        )

        print()

    # ============================================================
    # CONFIGURATION
    # ============================================================

    def _get_config(
        self,
        section,
        key,
        default=None
    ):
        """
        Safely retrieve a configuration value.
        """

        try:

            value = self.config.get(
                section,
                key
            )

            if value is not None:

                return value

        except Exception as error:

            print(
                f"[PROVIDER] Config lookup failed "
                f"for {section}.{key}: {error}"
            )

        return default

    # ------------------------------------------------------------

    def _validate_provider_configuration(self):
        """
        Validate primary and fallback provider names.
        """

        if self.primary_name not in self.providers:

            raise ValueError(
                f"Unknown primary provider: "
                f"{self.primary_name}"
            )

        if self.fallback_name not in self.providers:

            raise ValueError(
                f"Unknown fallback provider: "
                f"{self.fallback_name}"
            )

    # ------------------------------------------------------------

    def _print_startup_status(self):

        print(
            f"[PROVIDER] Primary: "
            f"{self.primary_name}"
        )

        print(
            f"[PROVIDER] Primary model: "
            f"{self.primary_provider.get_model()}"
        )

        print(
            f"[PROVIDER] Fallback: "
            f"{self.fallback_name}"
        )

        print(
            f"[PROVIDER] Fallback model: "
            f"{self.fallback_provider.get_model()}"
        )

        print(
            "[PROVIDER] Mode: auto"
        )

    # ============================================================
    # PERSONALITY
    # ============================================================

    def get_personality(self):

        return self.personality

    # ------------------------------------------------------------

    def get_personality_name(self):

        return self.personality.get_name()

    # ------------------------------------------------------------

    def get_personality_prompt(self):

        return self.personality.get_system_prompt()

    # ============================================================
    # PROMPT CONSTRUCTION
    # ============================================================

    def build_prompt(
        self,
        message,
        memory_context=None
    ):
        """
        Build the final prompt sent to the provider.

        Structure:

            JARVIS Personality
                    +
            Optional Memory Context
                    +
            User Message
        """

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(
            message
        ).strip()

        if not message:

            return ""

        # --------------------------------------------------------
        # PERSONALITY
        # --------------------------------------------------------

        prompt = self.personality.build_prompt(
            message
        )

        # --------------------------------------------------------
        # MEMORY
        # --------------------------------------------------------

        if memory_context:

            memory_context = str(
                memory_context
            ).strip()

            if memory_context:

                prompt += (
                    "\n\n"
                    "==============================\n"
                    "USER MEMORY CONTEXT\n"
                    "==============================\n\n"

                    "The following information was stored "
                    "from previous interactions with the user.\n\n"

                    f"{memory_context}\n\n"

                    "==============================\n"
                    "MEMORY INSTRUCTIONS\n"
                    "==============================\n\n"

                    "Use the stored information as background "
                    "knowledge when relevant.\n\n"

                    "Do not blindly list all stored information.\n\n"

                    "Do not mention the internal memory system "
                    "or memory context to the user.\n\n"

                    "Only use memories relevant to the user's "
                    "current request.\n\n"

                    "Answer naturally as JARVIS.\n"
                )

        return prompt

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_provider(self):

        return self.active_provider

    # ------------------------------------------------------------

    def get_provider_name(self):

        return self.active_provider.get_name()

    # ------------------------------------------------------------

    def get_model(self):

        return self.active_provider.get_model()

    # ------------------------------------------------------------

    def list_providers(self):

        return list(
            self.providers.keys()
        )

    # ------------------------------------------------------------

    def get_mode(self):

        if self.manual_mode:

            return "manual"

        return "auto"

    # ============================================================
    # MANUAL PROVIDER SWITCHING
    # ============================================================

    def set_provider(
        self,
        provider_name
    ):
        """
        Manually select a provider.

        Manual mode disables automatic fallback.

        Example:

            set_provider("ollama")
        """

        if provider_name is None:

            raise ValueError(
                "Provider name cannot be None."
            )

        provider_name = str(
            provider_name
        ).strip().lower()

        if not provider_name:

            raise ValueError(
                "Provider name cannot be empty."
            )

        if provider_name not in self.providers:

            raise ValueError(
                f"Unknown provider: "
                f"{provider_name}"
            )

        self.active_provider = (
            self.providers[provider_name]
        )

        self.manual_mode = True

        print(
            f"[PROVIDER] Manual mode -> "
            f"{provider_name}"
        )

        print(
            f"[PROVIDER] Model -> "
            f"{self.active_provider.get_model()}"
        )

        return self.active_provider

    # ============================================================
    # AUTOMATIC MODE
    # ============================================================

    def enable_auto_mode(self):
        """
        Enable automatic primary/fallback mode.
        """

        self.manual_mode = False

        self.active_provider = (
            self.primary_provider
        )

        print(
            "[PROVIDER] Automatic mode enabled."
        )

        print(
            f"[PROVIDER] Primary -> "
            f"{self.primary_name} / "
            f"{self.primary_provider.get_model()}"
        )

        print(
            f"[PROVIDER] Fallback -> "
            f"{self.fallback_name} / "
            f"{self.fallback_provider.get_model()}"
        )

        return self.active_provider

    # ============================================================
    # INTERNAL PROVIDER SWITCHING
    # ============================================================

    def switch_to_primary(self):

        if (
            self.active_provider
            is not self.primary_provider
        ):

            print(
                f"[PROVIDER] Switching -> "
                f"{self.primary_provider.get_name()}"
            )

        self.active_provider = (
            self.primary_provider
        )

    # ------------------------------------------------------------

    def switch_to_fallback(self):

        if (
            self.active_provider
            is not self.fallback_provider
        ):

            print(
                f"[PROVIDER] Switching -> "
                f"{self.fallback_provider.get_name()}"
            )

        self.active_provider = (
            self.fallback_provider
        )

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message,
        memory_context=None
    ):
        """
        Execute a normal non-streaming request.

        Parameters:

            message:
                The user's actual message.

            memory_context:
                Optional context generated by the memory system.
        """

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(
            message
        ).strip()

        if not message:

            return ""

        # --------------------------------------------------------
        # BUILD PROMPT
        # --------------------------------------------------------

        prompt = self.build_prompt(
            message,
            memory_context=memory_context
        )

        # ========================================================
        # MANUAL MODE
        # ========================================================

        if self.manual_mode:

            provider = (
                self.active_provider
            )

            print(
                f"[PROVIDER] Chat -> "
                f"{provider.get_name()} / "
                f"{provider.get_model()}"
            )

            return provider.chat(
                prompt
            )

        # ========================================================
        # AUTOMATIC MODE
        # ========================================================

        self.switch_to_primary()

        provider = (
            self.active_provider
        )

        print(
            f"[PROVIDER] Chat -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            return provider.chat(
                prompt
            )

        except Exception as primary_error:

            print(
                f"[PROVIDER] Primary failed: "
                f"{primary_error}"
            )

        # --------------------------------------------------------
        # FALLBACK
        # --------------------------------------------------------

        self.switch_to_fallback()

        provider = (
            self.active_provider
        )

        print(
            f"[PROVIDER] Fallback chat -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            return provider.chat(
                prompt
            )

        except Exception as fallback_error:

            print(
                f"[PROVIDER] Fallback failed: "
                f"{fallback_error}"
            )

            raise RuntimeError(
                "No AI providers are available."
            ) from fallback_error

    # ============================================================
    # UNIVERSAL STREAMING
    # ============================================================

    def stream(
        self,
        message,
        memory_context=None
    ):
        """
        Universal streaming interface.

        No response buffering occurs here.

        Each provider chunk is yielded immediately.
        """

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(
            message
        ).strip()

        if not message:

            return

        # --------------------------------------------------------
        # BUILD PROMPT ONCE
        # --------------------------------------------------------

        prompt = self.build_prompt(
            message,
            memory_context=memory_context
        )

        # ========================================================
        # MANUAL MODE
        # ========================================================

        if self.manual_mode:

            provider = (
                self.active_provider
            )

            print(
                f"[PROVIDER] Streaming -> "
                f"{provider.get_name()} / "
                f"{provider.get_model()}"
            )

            for chunk in provider.stream(
                prompt
            ):

                yield chunk

            return

        # ========================================================
        # AUTOMATIC MODE
        # ========================================================

        self.switch_to_primary()

        provider = (
            self.active_provider
        )

        print(
            f"[PROVIDER] Streaming -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        # ========================================================
        # PRIMARY STREAM
        # ========================================================

        try:

            for chunk in provider.stream(
                prompt
            ):

                # IMPORTANT:
                # Forward immediately.
                yield chunk

            return

        except Exception as primary_error:

            print(
                f"[PROVIDER] "
                f"{provider.get_name()} "
                f"streaming failed: "
                f"{primary_error}"
            )

        # ========================================================
        # FALLBACK STREAM
        # ========================================================

        self.switch_to_fallback()

        provider = (
            self.active_provider
        )

        print(
            f"[PROVIDER] Fallback streaming -> "
            f"{provider.get_name()} / "
            f"{provider.get_model()}"
        )

        try:

            for chunk in provider.stream(
                prompt
            ):

                # IMPORTANT:
                # Forward fallback chunks immediately.
                yield chunk

            return

        except Exception as fallback_error:

            print(
                f"[PROVIDER] "
                f"{provider.get_name()} "
                f"streaming failed: "
                f"{fallback_error}"
            )

            raise RuntimeError(
                "No AI providers are available."
            ) from fallback_error

    # ============================================================
    # PROVIDER STATUS
    # ============================================================

    def get_status(self):
        """
        Return complete provider status.
        """

        return {
            "provider":
                self.get_provider_name(),

            "model":
                self.get_model(),

            "mode":
                self.get_mode(),

            "manual_mode":
                self.manual_mode,

            "primary":
                self.primary_name,

            "fallback":
                self.fallback_name,

            "primary_model":
                self.primary_provider.get_model(),

            "fallback_model":
                self.fallback_provider.get_model(),

            "providers":
                self.list_providers(),

            "available_providers":
                self.list_providers(),

            "personality":
                self.get_personality_name(),
        }

    # ============================================================
    # MODEL MANAGEMENT
    # ============================================================

    def set_model(
        self,
        provider_name,
        model_name
    ):
        """
        Change the model used by a provider.
        """

        if not provider_name:

            raise ValueError(
                "Provider name cannot be empty."
            )

        if not model_name:

            raise ValueError(
                "Model name cannot be empty."
            )

        provider_name = str(
            provider_name
        ).strip().lower()

        model_name = str(
            model_name
        ).strip()

        if provider_name not in self.providers:

            raise ValueError(
                f"Unknown provider: "
                f"{provider_name}"
            )

        provider = (
            self.providers[provider_name]
        )

        provider.set_model(
            model_name
        )

        print(
            f"[PROVIDER] "
            f"{provider_name} model -> "
            f"{model_name}"
        )

        return provider

    # ============================================================
    # LIST MODELS
    # ============================================================

    def list_models(
        self,
        provider_name=None
    ):
        """
        List models.

        If provider_name is provided:
            return models for that provider.

        Otherwise:
            return models for every provider.
        """

        if provider_name is not None:

            provider_name = str(
                provider_name
            ).strip().lower()

            if provider_name not in self.providers:

                raise ValueError(
                    f"Unknown provider: "
                    f"{provider_name}"
                )

            return self.providers[
                provider_name
            ].list_models()

        result = {}

        for name, provider in (
            self.providers.items()
        ):

            try:

                result[name] = (
                    provider.list_models()
                )

            except Exception as error:

                print(
                    f"[PROVIDER] Failed to list "
                    f"{name} models: {error}"
                )

                result[name] = []

        return result

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        provider_name,
        model_name
    ):
        """
        Check whether a model exists for a provider.
        """

        if provider_name is None:

            return False

        provider_name = str(
            provider_name
        ).strip().lower()

        if provider_name not in self.providers:

            return False

        if not model_name:

            return False

        return self.providers[
            provider_name
        ].model_exists(
            model_name
        )