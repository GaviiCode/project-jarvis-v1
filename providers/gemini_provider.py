import re

from google import genai
from google.genai import types

from config.env_keys import read_key
from providers.base_provider import BaseProvider
from core.streaming.chunk import StreamChunk


class GeminiProvider(BaseProvider):

    # ============================================================
    # THINKING
    #
    # Gemini 2.5-generation models (including gemini-flash-latest)
    # have "thinking" enabled by default. The SDK often runs the
    # entire thinking pass server-side BEFORE streaming any
    # visible text back, which makes generate_content_stream look
    # like it isn't streaming at all - you get one long pause,
    # then the whole answer arrives close together.
    #
    # Setting thinking_budget=0 disables that pass for
    # flash-family models, so tokens actually stream as they're
    # generated instead of arriving in one late burst.
    #
    # NOTE: thinking_budget is only supported on 2.5 flash-family
    # models. If you switch to a Pro-family model that requires
    # thinking, remove/adjust _build_config() below.
    # ============================================================

    THINKING_CONFIG = types.ThinkingConfig(
        thinking_budget=0
    )

    def __init__(
        self,
        model="gemini-flash-latest"
    ):

        self.model = model
        self._client = None
        self._client_key = ""

        if not read_key("GEMINI_API_KEY"):

            print(
                "[GEMINI] No API key in .env, so Gemini can't be used yet."
            )

    @property
    def client(self):
        """Made on first use, because the key is optional."""

        api_key = read_key("GEMINI_API_KEY")

        if not api_key:

            raise ValueError(
                "I need a Gemini API key for that. "
                "Open JARVIS Setup and choose Change API keys."
            )

        if api_key != self._client_key:

            self._client = genai.Client(
                api_key=api_key
            )
            self._client_key = api_key

        return self._client

    # ============================================================
    # CONFIG BUILDER
    # ============================================================

    def _build_config(
        self,
        system_prompt: str = None,
    ) -> types.GenerateContentConfig:
        """
        Build the per-request Gemini config.

        system_prompt (JARVIS personality + memory context) is
        sent through Gemini's actual system_instruction field
        here - NOT concatenated into the user message. This is
        what makes persona/memory instructions authoritative
        instead of being just more text the model can deprioritize.
        """

        system_instruction = None

        if system_prompt:

            system_instruction = str(
                system_prompt
            ).strip() or None

        return types.GenerateContentConfig(
            system_instruction=system_instruction,
            thinking_config=self.THINKING_CONFIG,
        )

    # ============================================================
    # CHAT
    # ============================================================

    def chat(
        self,
        message: str,
        system_prompt: str = None,
    ) -> str:
        """
        Normal Gemini request.

        system_prompt (personality + memory) is sent as a real
        Gemini system_instruction. message is the user's actual
        turn, unmodified.
        """

        try:

            print(
                f"[GEMINI] Model: "
                f"{self.model}"
            )

            response = (
                self.client.models.generate_content(
                    model=self.model,
                    contents=message,
                    config=self._build_config(
                        system_prompt
                    ),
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

    # ============================================================
    # UNIVERSAL STREAMING
    # ============================================================

    def stream(
        self,
        message: str,
        system_prompt: str = None,
    ):
        """
        Gemini native streaming -> JARVIS StreamChunk.

        system_prompt (personality + memory) is sent as a real
        Gemini system_instruction, exactly like chat().

        Gemini may return larger chunks, so those chunks are
        divided into smaller pieces while preserving
        whitespace.

        thinking_budget=0 (see THINKING_CONFIG above) is what
        actually makes this feel like real-time streaming
        instead of "generate everything, then dump it".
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
                    config=self._build_config(
                        system_prompt
                    ),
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

                # ------------------------------------------------
                # Preserve whitespace while splitting chunks.
                # ------------------------------------------------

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

            # ------------------------------------------------
            # Explicit final universal chunk.
            # ------------------------------------------------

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

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_name(
        self
    ) -> str:

        return "Gemini"

    # ============================================================
    # CURRENT MODEL
    # ============================================================

    def get_model(
        self
    ) -> str:

        return self.model

    # ============================================================
    # CHANGE MODEL
    # ============================================================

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

    # ============================================================
    # AVAILABLE MODELS
    # ============================================================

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

                # Gemini may return:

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

            # ------------------------------------------------
            # Remove duplicates.
            # ------------------------------------------------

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

            # Keep currently configured model available
            # if model discovery fails.

            return [
                self.model
            ]

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        model_name: str
    ) -> bool:

        return (
            model_name
            in self.list_models()
        )