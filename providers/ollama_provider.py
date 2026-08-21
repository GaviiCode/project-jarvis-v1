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
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message: str,
        system_prompt: str = None,
    ) -> str:
        """
        Normal Ollama chat.

        OllamaClient already maintains the JARVIS personality
        and conversation memory through its system message.

        system_prompt is accepted because BaseProvider requires
        a universal provider interface.
        """

        return self.client.chat(
            message
        )

    # ============================================================
    # UNIVERSAL STREAMING
    # ============================================================

    def stream(
        self,
        message: str,
        system_prompt: str = None,
    ):
        """
        Convert Ollama's native text stream into JARVIS's
        universal StreamChunk format.

        OllamaClient.stream() yields raw text chunks.

        IMPORTANT:
        Do not strip or modify the chunks here.
        OllamaClient deliberately preserves whitespace.
        """

        try:

            for text in self.client.stream(
                message
            ):

                if text is None:
                    continue

                # ------------------------------------------------
                # Preserve raw streamed text.
                # ------------------------------------------------

                yield StreamChunk(
                    text=text,
                    finished=False,
                    provider=self.get_name(),
                    model=self.get_model(),
                )

            # ----------------------------------------------------
            # Explicit final universal chunk.
            # ----------------------------------------------------

            yield StreamChunk(
                text="",
                finished=True,
                provider=self.get_name(),
                model=self.get_model(),
            )

        except Exception as e:

            print(
                f"[OLLAMA STREAM ERROR] "
                f"{e}"
            )

            raise

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_name(
        self
    ) -> str:

        return "Ollama"

    # ============================================================
    # CURRENT MODEL
    # ============================================================

    def get_model(
        self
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
        self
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