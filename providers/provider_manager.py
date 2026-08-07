from core.config import Config

from providers.gemini_provider import GeminiProvider
from providers.ollama_provider import OllamaProvider


class ProviderManager:

    def __init__(self):
        self.config = Config()

        self.providers = {
            "gemini": GeminiProvider(),
            "ollama": OllamaProvider(),
        }

        self.primary_name = self.config.get("provider", "primary")
        self.fallback_name = self.config.get("provider", "fallback")

        self.primary_provider = self.providers[self.primary_name]
        self.fallback_provider = self.providers[self.fallback_name]

        self.active_provider = self.primary_provider

        print(f"[PROVIDER] Primary : {self.primary_name}")
        print(f"[PROVIDER] Fallback: {self.fallback_name}")

    def get_provider(self):
        return self.active_provider

    def get_provider_name(self):
        return self.active_provider.get_name()

    def switch_to_primary(self):
        if self.active_provider != self.primary_provider:
            print(f"[PROVIDER] Switching to {self.primary_provider.get_name()}")
            self.active_provider = self.primary_provider

    def switch_to_fallback(self):
        if self.active_provider != self.fallback_provider:
            print(f"[PROVIDER] Switching to {self.fallback_provider.get_name()}")
            self.active_provider = self.fallback_provider

    def chat(self, message):

        # Always try the primary provider first
        self.switch_to_primary()

        print(f"[PROVIDER] Trying {self.active_provider.get_name()}...")

        try:
            reply = self.active_provider.chat(message)
            return reply

        except Exception as e:

            print(f"[PROVIDER] {self.active_provider.get_name()} failed.")
            print(f"[ERROR] {e}")

            print("[PROVIDER] Falling back...")

            self.switch_to_fallback()

            try:
                reply = self.active_provider.chat(message)
                return reply

            except Exception as e:

                print(f"[PROVIDER] {self.active_provider.get_name()} also failed.")
                print(f"[ERROR] {e}")

                raise Exception("No AI providers are available.")