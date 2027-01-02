from __future__ import annotations

from providers.base_provider import BaseProvider
from providers.ollama_client import OllamaClient
from core.streaming.chunk import StreamChunk


class OllamaProvider(BaseProvider):

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        model="llama3:latest",
    ):

        self.client = OllamaClient(
            model=model
        )

        print(
            "[OLLAMA] Provider initialized."
        )

    # ============================================================
    # WARM-UP
    # ============================================================

    def warm_up(
        self,
    ) -> bool:
        """
        Warm the configured Ollama model.

        Delegates to OllamaClient so that the provider layer
        remains responsible for provider-specific behavior.
        """

        print(
            "[OLLAMA] Provider warm-up requested."
        )

        return self.client.warm_up()

    def keep_loaded(self):
        """Keep the model in memory for good. Never returns."""

        self.client.keep_loaded()

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message: str,
        system_prompt: str = None,
    ) -> str:

        return self.client.chat(
            message,
            system_prompt=system_prompt,
        )

    # ============================================================
    # STREAMING
    # ============================================================

    def stream(
        self,
        message: str,
        system_prompt: str = None,
    ):

        try:

            for text in self.client.stream(
                message,
                system_prompt=system_prompt,
            ):

                if text is None:
                    continue

                yield StreamChunk(
                    text=text,
                    finished=False,
                    provider=self.get_name(),
                    model=self.get_model(),
                )

            yield StreamChunk(
                text="",
                finished=True,
                provider=self.get_name(),
                model=self.get_model(),
            )

        except Exception as error:

            print(
                f"[OLLAMA STREAM ERROR] "
                f"{error}"
            )

            raise

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_name(
        self,
    ) -> str:

        return "Flash"

    # ============================================================
    # CURRENT MODEL
    # ============================================================

    def get_model(
        self,
    ) -> str:

        return self.client.model

    # ============================================================
    # CHANGE MODEL
    # ============================================================

    def set_model(
        self,
        model: str,
    ):

        if not model:

            raise ValueError(
                "Model name cannot be empty."
            )

        self.client.set_model(
            model
        )

        print(
            f"[OLLAMA] Model changed to: "
            f"{self.client.model}"
        )

    # ============================================================
    # AVAILABLE MODELS
    # ============================================================

    def list_models(
        self,
    ) -> list:

        return self.client.list_models()

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        model_name: str,
    ) -> bool:

        return self.client.model_exists(
            model_name
        )