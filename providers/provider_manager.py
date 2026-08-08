from core.config import Config

from providers.gemini_provider import GeminiProvider
from providers.ollama_provider import OllamaProvider
from providers.model_manager import ModelManager


class ProviderManager:

    def __init__(self):

        self.config = Config()

        # ==================================================
        # Load Providers
        # ==================================================

        self.providers = {
            "gemini": GeminiProvider(
                model=self.config.get(
                    "gemini",
                    "model"
                )
            ),

            "ollama": OllamaProvider(
                model=self.config.get(
                    "ollama",
                    "model"
                )
            ),
        }

        # ==================================================
        # Provider Configuration
        # ==================================================

        self.primary_name = self.config.get(
            "provider",
            "primary"
        )

        self.fallback_name = self.config.get(
            "provider",
            "fallback"
        )

        # Safety check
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

        self.primary_provider = self.providers[
            self.primary_name
        ]

        self.fallback_provider = self.providers[
            self.fallback_name
        ]

        # ==================================================
        # Current Active Provider
        # ==================================================

        self.active_provider = self.primary_provider

        # False = Automatic Mode
        # True  = Manual Mode
        self.manual_mode = False

        print(
            f"[PROVIDER] Primary : "
            f"{self.primary_name}"
        )

        print(
            f"[PROVIDER] Fallback: "
            f"{self.fallback_name}"
        )

        # ==================================================
        # Model Manager
        # ==================================================

        self.model_manager = ModelManager(
            self
        )

    # ==================================================
    # Provider Information
    # ==================================================

    def get_provider(self):

        return self.active_provider

    # --------------------------------------------------

    def get_provider_name(self):

        return self.active_provider.get_name()

    # --------------------------------------------------

    def list_providers(self):

        return list(
            self.providers.keys()
        )

    # --------------------------------------------------

    def get_mode(self):

        if self.manual_mode:
            return "manual"

        return "auto"

    # ==================================================
    # Manual Provider Switching
    # ==================================================

    def set_provider(
        self,
        provider_name
    ):

        provider_name = (
            provider_name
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
            f"[PROVIDER] Manual provider "
            f"selected: {provider_name}"
        )

        return self.active_provider

    # ==================================================
    # Automatic Mode
    # ==================================================

    def enable_auto_mode(self):

        self.manual_mode = False

        # Always begin automatic mode from
        # the configured primary provider.

        self.active_provider = (
            self.primary_provider
        )

        print(
            "[PROVIDER] Automatic provider "
            "switching enabled."
        )

        print(
            f"[PROVIDER] Primary provider: "
            f"{self.primary_name}"
        )

        print(
            f"[PROVIDER] Fallback provider: "
            f"{self.fallback_name}"
        )

        return self.active_provider

    # ==================================================
    # Internal Provider Switching
    # ==================================================

    def switch_to_primary(self):

        if (
            self.active_provider
            != self.primary_provider
        ):

            print(
                f"[PROVIDER] Switching to "
                f"{self.primary_provider.get_name()}"
            )

        self.active_provider = (
            self.primary_provider
        )

    # --------------------------------------------------

    def switch_to_fallback(self):

        if (
            self.active_provider
            != self.fallback_provider
        ):

            print(
                f"[PROVIDER] Switching to "
                f"{self.fallback_provider.get_name()}"
            )

        self.active_provider = (
            self.fallback_provider
        )

    # ==================================================
    # Normal Chat
    # ==================================================

    def chat(
        self,
        message
    ):

        # ==================================================
        # MANUAL MODE
        # ==================================================

        if self.manual_mode:

            print(
                f"[PROVIDER] Manual Mode -> "
                f"{self.active_provider.get_name()}"
            )

            return self.active_provider.chat(
                message
            )

        # ==================================================
        # AUTO MODE
        # ==================================================

        self.switch_to_primary()

        print(
            f"[PROVIDER] Trying "
            f"{self.active_provider.get_name()}..."
        )

        try:

            return self.active_provider.chat(
                message
            )

        except Exception as primary_error:

            print(
                f"[PROVIDER] "
                f"{self.active_provider.get_name()} "
                f"failed."
            )

            print(
                f"[ERROR] {primary_error}"
            )

            # ==================================================
            # FALLBACK
            # ==================================================

            print(
                "[PROVIDER] Falling back..."
            )

            self.switch_to_fallback()

            try:

                return self.active_provider.chat(
                    message
                )

            except Exception as fallback_error:

                print(
                    f"[PROVIDER] "
                    f"{self.active_provider.get_name()} "
                    f"also failed."
                )

                print(
                    f"[ERROR] {fallback_error}"
                )

                raise Exception(
                    "No AI providers are available."
                ) from fallback_error

    # ==================================================
    # UNIVERSAL STREAMING
    # ==================================================

    def stream(
        self,
        message
    ):
        """
        Universal JARVIS streaming interface.

        The ProviderManager does not care how an
        individual provider streams internally.

        Every provider converts its native streaming
        response into the universal JARVIS StreamChunk
        format.
        """

        # ==================================================
        # MANUAL MODE
        # ==================================================

        if self.manual_mode:

            print(
                f"[PROVIDER] Manual Mode -> "
                f"{self.active_provider.get_name()}"
            )

            yield from self.active_provider.stream(
                message
            )

            return

        # ==================================================
        # AUTO MODE
        # ==================================================

        self.switch_to_primary()

        print(
            f"[PROVIDER] Trying "
            f"{self.active_provider.get_name()} "
            f"with streaming..."
        )

        try:

            yield from self.active_provider.stream(
                message
            )

            return

        except Exception as primary_error:

            print(
                f"[PROVIDER] "
                f"{self.active_provider.get_name()} "
                f"streaming failed."
            )

            print(
                f"[ERROR] {primary_error}"
            )

            # ==================================================
            # FALLBACK
            # ==================================================

            print(
                "[PROVIDER] Falling back..."
            )

            self.switch_to_fallback()

            try:

                yield from self.active_provider.stream(
                    message
                )

                return

            except Exception as fallback_error:

                print(
                    f"[PROVIDER] "
                    f"{self.active_provider.get_name()} "
                    f"also failed."
                )

                print(
                    f"[ERROR] {fallback_error}"
                )

                raise Exception(
                    "No AI providers are available."
                ) from fallback_error

    # ==================================================
    # CURRENT PROVIDER MODEL
    # ==================================================

    def get_model(self):

        return self.active_provider.get_model()

    # ==================================================
    # CURRENT PROVIDER + MODEL
    # ==================================================

    def get_status(self):

        return {
            "provider": self.get_provider_name(),
            "model": self.get_model(),
            "manual_mode": self.manual_mode,
            "mode": self.get_mode(),
            "primary": self.primary_name,
            "fallback": self.fallback_name,
            "available_providers": self.list_providers(),
        }