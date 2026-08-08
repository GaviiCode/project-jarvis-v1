from providers.base_provider import BaseProvider
from providers.ollama_client import OllamaClient


class OllamaProvider(BaseProvider):

    def __init__(self, model="llama3:latest"):

        self.client = OllamaClient(
            model=model
        )

    # ----------------------------
    # Chat
    # ----------------------------

    def chat(self, message: str) -> str:

        return self.client.chat(message)

    # ----------------------------
    # Provider Information
    # ----------------------------

    def get_name(self) -> str:

        return "Ollama"

    # ----------------------------
    # Current Model
    # ----------------------------

    def get_model(self) -> str:

        return self.client.model

    # ----------------------------
    # Change Model
    # ----------------------------

    def set_model(self, model: str):

        self.client.model = model

        print(
            f"[OLLAMA] Model changed to: "
            f"{self.client.model}"
        )

    # ----------------------------
    # Model Discovery
    # ----------------------------

    def list_models(self) -> list:

        return self.client.list_models()

    # ----------------------------
    # Model Validation
    # ----------------------------

    def model_exists(self, model_name: str) -> bool:

        return self.client.model_exists(model_name)