from __future__ import annotations

from core.config import Config
from core.personality import JarvisPersonality

from providers.gemini_provider import GeminiProvider
from providers.ollama_provider import OllamaProvider
from providers.model_manager import ModelManager


class ProviderManager:
    """
    Central AI provider manager for JARVIS.

    Responsibilities:
        - Manage Gemini and Ollama
        - Primary/fallback providers
        - Manual provider switching
        - Automatic fallback
        - Automatic mode
        - Normal chat
        - Universal streaming
        - Personality
        - Memory context
        - Provider status
        - Model management

    Important:
        ProviderManager does NOT own conversation memory.

        Conversation memory is handled by the individual
        provider/client architecture.

        ProviderManager only constructs the system prompt and
        passes it separately to the provider.
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        print()
        print("[PROVIDER] Initializing ProviderManager...")

        # --------------------------------------------------------
        # CONFIG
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
            "gemini",
        )

        self.fallback_name = self._get_config(
            "provider",
            "fallback",
            "ollama",
        )

        self.primary_name = str(
            self.primary_name
        ).strip().lower()

        self.fallback_name = str(
            self.fallback_name
        ).strip().lower()

        # --------------------------------------------------------
        # PROVIDERS
        # --------------------------------------------------------

        print("[PROVIDER] Loading providers...")

        self.providers = {
            "gemini": GeminiProvider(
                model=self._get_config(
                    "gemini",
                    "model",
                    "gemini-flash-latest",
                )
            ),

            "ollama": OllamaProvider(
                model=self._get_config(
                    "ollama",
                    "model",
                    "llama3:latest",
                )
            ),
        }

        # --------------------------------------------------------
        # VALIDATE CONFIGURATION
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
        # False = automatic
        # True  = manual
        # --------------------------------------------------------

        self.manual_mode = False

        # --------------------------------------------------------
        # MODEL MANAGER
        # --------------------------------------------------------

        self.model_manager = ModelManager(
            self
        )

        # --------------------------------------------------------
        # STATUS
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
        default=None,
    ):
        """
        Safely retrieve a configuration value.
        """

        try:

            value = self.config.get(
                section,
                key,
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
    # SYSTEM PROMPT
    # ============================================================

    def build_system_prompt(
        self,
        memory_context=None,
    ):
        """
        Build the system instruction.

        Personality and memory are kept separate from the
        user's actual message.
        """

        system_prompt = (
            self.personality.get_system_prompt()
        )

        # --------------------------------------------------------
        # MEMORY CONTEXT
        # --------------------------------------------------------

        if memory_context:

            memory_context = str(
                memory_context
            ).strip()

            if memory_context:

                system_prompt += (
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

                    "Do not blindly list stored information.\n\n"

                    "Do not mention the internal memory system "
                    "or memory context to the user.\n\n"

                    "Only use memories relevant to the current "
                    "request.\n\n"

                    "Answer naturally as JARVIS.\n"
                )

        return system_prompt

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
        provider_name,
    ):
        """
        Manually select a provider.

        Manual mode disables automatic fallback.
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
        memory_context=None,
    ):
        """
        Execute a normal request.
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
        # SYSTEM PROMPT
        # --------------------------------------------------------

        system_prompt = (
            self.build_system_prompt(
                memory_context=memory_context
            )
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
                message,
                system_prompt=system_prompt,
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
                message,
                system_prompt=system_prompt,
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
                message,
                system_prompt=system_prompt,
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
        memory_context=None,
    ):
        """
        Universal streaming interface.

        Provider chunks are forwarded immediately.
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
        # SYSTEM PROMPT
        # --------------------------------------------------------

        system_prompt = (
            self.build_system_prompt(
                memory_context=memory_context
            )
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
                message,
                system_prompt=system_prompt,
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
        # PRIMARY
        # ========================================================

        try:

            for chunk in provider.stream(
                message,
                system_prompt=system_prompt,
            ):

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
        # FALLBACK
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
                message,
                system_prompt=system_prompt,
            ):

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
    # STATUS
    # ============================================================

    def get_status(self):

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
        model_name,
    ):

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
        provider_name=None,
    ):
        """
        List models for one provider or all providers.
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
        model_name,
    ):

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