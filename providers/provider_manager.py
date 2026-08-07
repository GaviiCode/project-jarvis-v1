from providers.ollama_provider import OllamaProvider


class ProviderManager:

    def __init__(self):
        self.provider = OllamaProvider()

    def get_provider(self):
        return self.provider

    def chat(self, message):
        return self.provider.chat(message)