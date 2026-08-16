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
        - Automatic fallback
        - Normal non-streaming chat
        - Universal streaming
        - JARVIS personality integration
        - Provider/model status reporting

    IMPORTANT:
        This class does NOT buffer streaming responses.

        Provider.stream() -> token/chunk -> ProviderManager.stream()
        -> caller immediately.

    This keeps the streaming pipeline as fast as possible.
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        print("[PROVIDER] Initializing ProviderManager...")

        # --------------------------------------------------------
        # Configuration
        # --------------------------------------------------------

        self.config = Config()

        # --------------------------------------------------------
        # Personality
        # --------------------------------------------------------

        self.personality = JarvisPersonality()

        print(
            f"[PERSONALITY] "
            f"{self.personality.get_name()} personality loaded."
        )

        # --------------------------------------------------------
        # Provider configuration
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
        # Load providers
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
        # Validate provider configuration
        # --------------------------------------------------------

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

        # --------------------------------------------------------
        # Provider references
        # --------------------------------------------------------

        self.primary_provider = self.providers[
            self.primary_name
        ]

        self.fallback_provider = self.providers[
            self.fallback_name
        ]

        # --------------------------------------------------------
        # Active provider
        # --------------------------------------------------------

        self.active_provider = self.primary_provider

        # --------------------------------------------------------
        # Mode
        #
        # False = automatic
        # True  = manual
        # --------------------------------------------------------

        self.manual_mode = False

        # --------------------------------------------------------
        # Model manager
        # --------------------------------------------------------

        self.model_manager = ModelManager(
            self
        )

        # --------------------------------------------------------
        # Startup information
        # --------------------------------------------------------

        print(
            f"[PROVIDER] Primary : "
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

        print(
            "[PROVIDER] ProviderManager ready."
        )

    # ============================================================
    # CONFIGURATION HELPER
    # ============================================================

    def _get_config(
        self,
        section,
        key,
        default=None
    ):
        """
        Safely retrieve configuration values.

        Falls back to the supplied default if configuration
        lookup fails or returns None.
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

    # ------------------------------------------------------------

    def build_prompt(
        self,
        message
    ):
        """
        Build the JARVIS personality-aware prompt.
        """

        return self.personality.build_prompt(
            message
        )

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

        return (
            "manual"
            if self.manual_mode
            else "auto"
        )

    # ============================================================
    # MANUAL PROVIDER SWITCHING
    # ============================================================

    def set_provider(
        self,
        provider_name
    ):
        """
        Manually select a provider.

        Once manually selected, automatic fallback is disabled
        until enable_auto_mode() is called.
        """

        if provider_name is None:

            raise ValueError(
                "Provider name cannot be None."
            )

        provider_name = (
            str(provider_name)
            .strip()
            .lower()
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
        Return to automatic primary/fallback operation.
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
    # INTERNAL SWITCHING
    # ============================================================

    def switch_to_primary(self):

        if self.active_provider is not self.primary_provider:

            print(
                f"[PROVIDER] Switching -> "
                f"{self.primary_provider.get_name()}"
            )

        self.active_provider = (
            self.primary_provider
        )

    # ------------------------------------------------------------

    def switch_to_fallback(self):

        if self.active_provider is not self.fallback_provider:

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
        message
    ):
        """
        Normal non-streaming request.

        This waits for the provider to finish the complete
        response.

        For the voice/GUI live response pipeline, prefer stream().
        """

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(message).strip()

        if not message:

            return ""

        # --------------------------------------------------------
        # Build personality prompt
        # --------------------------------------------------------

        prompt = self.build_prompt(
            message
        )

        # ========================================================
        # MANUAL MODE
        # ========================================================

        if self.manual_mode:

            print(
                f"[PROVIDER] Chat -> "
                f"{self.active_provider.get_name()} "
                f"/ "
                f"{self.active_provider.get_model()}"
            )

            return self.active_provider.chat(
                prompt
            )

        # ========================================================
        # AUTOMATIC MODE
        # ========================================================

        self.switch_to_primary()

        print(
            f"[PROVIDER] Chat -> "
            f"{self.active_provider.get_name()} "
            f"/ "
            f"{self.active_provider.get_model()}"
        )

        try:

            return self.active_provider.chat(
                prompt
            )

        except Exception as primary_error:

            print(
                f"[PROVIDER] Primary failed: "
                f"{primary_error}"
            )

            # ----------------------------------------------------
            # Fallback
            # ----------------------------------------------------

            self.switch_to_fallback()

            print(
                f"[PROVIDER] Fallback chat -> "
                f"{self.active_provider.get_name()} "
                f"/ "
                f"{self.active_provider.get_model()}"
            )

            try:

                return self.active_provider.chat(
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
        message
    ):
        """
        Universal streaming interface.

        IMPORTANT:

        This function does NOT collect the response.

        Every chunk is yielded immediately.

        Pipeline:

            User
              ↓
            ProviderManager
              ↓
            Gemini/Ollama
              ↓
            StreamChunk
              ↓
            GUI / Voice / TTS

        This is critical for low-latency JARVIS responses.
        """

        if message is None:

            raise ValueError(
                "Message cannot be None."
            )

        message = str(message).strip()

        if not message:

            return

        # --------------------------------------------------------
        # Build personality prompt once
        # --------------------------------------------------------

        prompt = self.build_prompt(
            message
        )

        # ========================================================
        # MANUAL MODE
        # ========================================================

        if self.manual_mode:

            provider = self.active_provider

            print(
                f"[PROVIDER] Streaming -> "
                f"{provider.get_name()} "
                f"/ "
                f"{provider.get_model()}"
            )

            # ----------------------------------------------------
            # IMPORTANT:
            #
            # yield immediately.
            #
            # No buffering.
            # ----------------------------------------------------

            for chunk in provider.stream(
                prompt
            ):

                yield chunk

            return

        # ========================================================
        # AUTOMATIC MODE
        # ========================================================

        self.switch_to_primary()

        provider = self.active_provider

        print(
            f"[PROVIDER] Streaming -> "
            f"{provider.get_name()} "
            f"/ "
            f"{provider.get_model()}"
        )

        # ========================================================
        # PRIMARY STREAM
        # ========================================================

        try:

            for chunk in provider.stream(
                prompt
            ):

                # -----------------------------------------------
                # Immediately forward chunk.
                # -----------------------------------------------

                yield chunk

            return

        except Exception as primary_error:

            print(
                f"[PROVIDER] "
                f"{provider.get_name()} streaming failed:"
            )

            print(
                f"[ERROR] {primary_error}"
            )

        # ========================================================
        # FALLBACK STREAM
        # ========================================================

        self.switch_to_fallback()

        provider = self.active_provider

        print(
            f"[PROVIDER] Fallback streaming -> "
            f"{provider.get_name()} "
            f"/ "
            f"{provider.get_model()}"
        )

        try:

            for chunk in provider.stream(
                prompt
            ):

                # -----------------------------------------------
                # Immediately forward fallback chunks.
                # -----------------------------------------------

                yield chunk

            return

        except Exception as fallback_error:

            print(
                f"[PROVIDER] "
                f"{provider.get_name()} "
                f"streaming also failed:"
            )

            print(
                f"[ERROR] {fallback_error}"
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

        Useful for:

            GET /provider
            GUI status display
            debugging
            voice system
        """

        return {
            "provider": self.get_provider_name(),
            "model": self.get_model(),

            "mode": self.get_mode(),
            "manual_mode": self.manual_mode,

            "primary": self.primary_name,
            "fallback": self.fallback_name,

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
        Change the model of a specific provider.
        """

        if not provider_name:

            raise ValueError(
                "Provider name cannot be empty."
            )

        if not model_name:

            raise ValueError(
                "Model name cannot be empty."
            )

        provider_name = (
            str(provider_name)
            .strip()
            .lower()
        )

        model_name = (
            str(model_name)
            .strip()
        )

        if provider_name not in self.providers:

            raise ValueError(
                f"Unknown provider: "
                f"{provider_name}"
            )

        provider = self.providers[
            provider_name
        ]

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
        List installed/available models.

        If provider_name is omitted, models for every provider
        are returned.
        """

        if provider_name is not None:

            provider_name = (
                str(provider_name)
                .strip()
                .lower()
            )

            if provider_name not in self.providers:

                raise ValueError(
                    f"Unknown provider: "
                    f"{provider_name}"
                )

            provider = self.providers[
                provider_name
            ]

            return provider.list_models()

        result = {}

        for name, provider in self.providers.items():

            try:

                result[name] = provider.list_models()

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

        if provider_name not in self.providers:

            return False

        return self.providers[
            provider_name
        ].model_exists(
            model_name
        )