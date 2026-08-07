from providers.base_provider import BaseProvider
from providers.ollama_client import OllamaClient


class OllamaProvider(BaseProvider):

    def __init__(self):
        self.client = OllamaClient()

    def chat(self, message: str) -> str:
        return self.client.chat(message)

    def get_name(self) -> str:
        return "Ollama"