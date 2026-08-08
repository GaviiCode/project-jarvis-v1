from providers.base_provider import BaseProvider
from providers.ollama_client import OllamaClient

from core.streaming.chunk import StreamChunk


class OllamaProvider(BaseProvider):

    def __init__(
        self,
        model="llama3:latest"
    ):

        self.client = OllamaClient(
            model=model
        )

    # ==================================================
    # Normal Chat
    # ==================================================

    def chat(
        self,
        message: str
    ) -> str:

        return self.client.chat(
            message
        )

    # ==================================================
    # Universal Streaming
    # ==================================================

    def stream(
        self,
        message: str
    ):
        """
        Convert Ollama's native stream into
        the universal JARVIS StreamChunk format.
        """

        for text in self.client.stream(
            message
        ):

            yield StreamChunk(
                text=text,
                finished=False,
                provider=self.get_name(),
                model=self.get_model()
            )

        # Explicit final chunk
        yield StreamChunk(
            text="",
            finished=True,
            provider=self.get_name(),
            model=self.get_model()
        )

    # ==================================================
    # Provider Information
    # ==================================================

    def get_name(
        self
    ) -> str:

        return "Ollama"

    # ==================================================
    # Current Model
    # ==================================================

    def get_model(
        self
    ) -> str:

        return self.client.model

    # ==================================================
    # Change Model
    # ==================================================

    def set_model(
        self,
        model: str
    ):

        if not model:

            raise ValueError(
                "Model name cannot be empty."
            )

        self.client.model = model

        print(
            f"[OLLAMA] Model changed to: "
            f"{self.client.model}"
        )

    # ==================================================
    # Model Discovery
    # ==================================================

    def list_models(
        self
    ) -> list:

        return self.client.list_models()

    # ==================================================
    # Model Validation
    # ==================================================

    def model_exists(
        self,
        model_name: str
    ) -> bool:

        return self.client.model_exists(
            model_name
        )