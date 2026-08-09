import os
import re

from dotenv import load_dotenv
from google import genai

from providers.base_provider import BaseProvider
from core.streaming.chunk import StreamChunk


class GeminiProvider(BaseProvider):

    def __init__(
        self,
        model="gemini-flash-latest"
    ):

        load_dotenv()

        api_key = os.getenv(
            "GEMINI_API_KEY"
        )

        if not api_key:

            raise ValueError(
                "GEMINI_API_KEY not found in .env"
            )

        self.client = genai.Client(
            api_key=api_key
        )

        self.model = model

    # ==================================================
    # Chat
    # ==================================================

    def chat(
        self,
        message: str
    ) -> str:

        try:

            print(
                f"[GEMINI] Model: "
                f"{self.model}"
            )

            response = (
                self.client.models.generate_content(
                    model=self.model,
                    contents=message,
                )
            )

            if response.text:

                return response.text

            return (
                "Gemini returned "
                "an empty response."
            )

        except Exception as e:

            print(
                f"[GEMINI ERROR] {e}"
            )

            raise

    # ==================================================
    # Universal Streaming
    # ==================================================

    def stream(
        self,
        message: str
    ):
        """
        Gemini native streaming -> JARVIS StreamChunk.

        Gemini does not necessarily send tiny word-sized
        chunks. A single Gemini chunk can contain several
        words or even a sentence.

        To keep the JARVIS GUI visually streaming smoothly,
        each Gemini chunk is divided into smaller pieces
        before being yielded.
        """

        try:

            print(
                f"[GEMINI] Streaming with model: "
                f"{self.model}"
            )

            response_stream = (
                self.client.models.generate_content_stream(
                    model=self.model,
                    contents=message,
                )
            )

            for chunk in response_stream:

                text = getattr(
                    chunk,
                    "text",
                    None
                )

                if not text:
                    continue

                # --------------------------------------------------
                # Split Gemini's larger chunks into smaller pieces.
                #
                # We preserve whitespace so words don't get joined.
                #
                # Example:
                #
                # "Hello, how are you today?"
                #
                # becomes approximately:
                #
                # "Hello,"
                # " "
                # "how"
                # " "
                # "are"
                # ...
                # --------------------------------------------------

                pieces = re.findall(
                    r"\S+\s*",
                    text
                )

                for piece in pieces:

                    if not piece:
                        continue

                    yield StreamChunk(
                        text=piece,
                        finished=False,
                        provider=self.get_name(),
                        model=self.get_model()
                    )

            # --------------------------------------------------
            # Explicit final universal chunk
            # --------------------------------------------------

            yield StreamChunk(
                text="",
                finished=True,
                provider=self.get_name(),
                model=self.get_model()
            )

        except Exception as e:

            print(
                f"[GEMINI STREAM ERROR] "
                f"{e}"
            )

            raise

    # ==================================================
    # Provider Information
    # ==================================================

    def get_name(
        self
    ) -> str:

        return "Gemini"

    # ==================================================
    # Current Model
    # ==================================================

    def get_model(
        self
    ) -> str:

        return self.model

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

        self.model = model

        print(
            f"[GEMINI] Model changed to: "
            f"{self.model}"
        )

    # ==================================================
    # Available Models
    # ==================================================

    def list_models(
        self
    ) -> list:

        try:

            print(
                "[GEMINI] Checking available "
                "models..."
            )

            models = self.client.models.list()

            result = []

            for model in models:

                name = getattr(
                    model,
                    "name",
                    None
                )

                if not name:
                    continue

                # Gemini API may return names such as:
                #
                # models/gemini-2.5-flash

                if name.startswith(
                    "models/"
                ):

                    name = name.replace(
                        "models/",
                        "",
                        1
                    )

                result.append(
                    name
                )

            # Remove duplicates

            result = list(
                dict.fromkeys(result)
            )

            print(
                f"[GEMINI] Found "
                f"{len(result)} model(s)."
            )

            return result

        except Exception as e:

            print(
                "[GEMINI ERROR] "
                f"Failed to list models: "
                f"{e}"
            )

            # Keep currently configured model
            # available if discovery fails.

            return [
                self.model
            ]

    # ==================================================
    # Model Validation
    # ==================================================

    def model_exists(
        self,
        model_name: str
    ) -> bool:

        return (
            model_name
            in self.list_models()
        )