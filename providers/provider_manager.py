from core.config import Config

from providers.gemini_provider import GeminiProvider
from providers.ollama_provider import OllamaProvider
from providers.model_manager import ModelManager


class ProviderManager:

    def __init__(self):

        self.config = Config()

        # ----------------------------
        # Load Providers
        # ----------------------------

        self.providers = {
            "gemini": GeminiProvider(
                model=self.config.get("gemini", "model")
            ),

            "ollama": OllamaProvider(
                model=self.config.get("ollama", "model")
            ),
        }

        # ----------------------------
        # Provider Configuration
        # ----------------------------

        self.primary_name = self.config.get(
            "provider",
            "primary"
        )

        self.fallback_name = self.config.get(
            "provider",
            "fallback"
        )

        self.primary_provider = self.providers[self.primary_name]
        self.fallback_provider = self.providers[self.fallback_name]

        # ----------------------------
        # Current Active Provider
        # ----------------------------

        self.active_provider = self.primary_provider

        # False = Auto Mode
        # True = Manual Mode
        self.manual_mode = False

        print(f"[PROVIDER] Primary : {self.primary_name}")
        print(f"[PROVIDER] Fallback: {self.fallback_name}")

        # ----------------------------
        # Model Manager
        # ----------------------------

        self.model_manager = ModelManager(self)

    # ==================================================
    # Provider Information
    # ==================================================

    def get_provider(self):

        return self.active_provider

    def get_provider_name(self):

        return self.active_provider.get_name()

    def list_providers(self):

        return list(self.providers.keys())

    # ==================================================
    # Manual Provider Switching
    # ==================================================

    def set_provider(self, provider_name):

        provider_name = provider_name.lower()

        if provider_name not in self.providers:

            raise Exception(
                f"Unknown provider: {provider_name}"
            )

        self.active_provider = self.providers[provider_name]

        self.manual_mode = True

        print(
            f"[PROVIDER] Manual provider selected: "
            f"{provider_name}"
        )

    def enable_auto_mode(self):

        self.manual_mode = False

        print(
            "[PROVIDER] Automatic provider switching enabled."
        )

    # ==================================================
    # Internal Provider Switching
    # ==================================================

    def switch_to_primary(self):

        if self.active_provider != self.primary_provider:

            print(
                f"[PROVIDER] Switching to "
                f"{self.primary_provider.get_name()}"
            )

        self.active_provider = self.primary_provider

    def switch_to_fallback(self):

        if self.active_provider != self.fallback_provider:

            print(
                f"[PROVIDER] Switching to "
                f"{self.fallback_provider.get_name()}"
            )

        self.active_provider = self.fallback_provider

    # ==================================================
    # Chat
    # ==================================================

    def chat(self, message):

        # ----------------------------
        # MANUAL MODE
        # ----------------------------

        if self.manual_mode:

            print(
                f"[PROVIDER] Manual Mode -> "
                f"{self.active_provider.get_name()}"
            )

            return self.active_provider.chat(message)

        # ----------------------------
        # AUTO MODE
        # ----------------------------

        self.switch_to_primary()

        print(
            f"[PROVIDER] Trying "
            f"{self.active_provider.get_name()}..."
        )

        try:

            return self.active_provider.chat(message)

        except Exception as e:

            print(
                f"[PROVIDER] "
                f"{self.active_provider.get_name()} failed."
            )

            print(f"[ERROR] {e}")

            print("[PROVIDER] Falling back...")

            self.switch_to_fallback()

            try:

                return self.active_provider.chat(message)

            except Exception as e:

                print(
                    f"[PROVIDER] "
                    f"{self.active_provider.get_name()} "
                    f"also failed."
                )

                print(f"[ERROR] {e}")

                raise Exception(
                    "No AI providers are available."
                )