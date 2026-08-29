from __future__ import annotations

import os

from dotenv import load_dotenv
from groq import Groq

from providers.base_provider import BaseProvider
from core.streaming.chunk import StreamChunk


class GroqProvider(BaseProvider):

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        model="openai/gpt-oss-20b",
    ):

        load_dotenv()

        api_key = os.getenv("GROQ_API_KEY")

        if not api_key:
            raise ValueError(
                "GROQ_API_KEY not found in .env"
            )

        self.client = Groq(
            api_key=api_key
        )

        self.model = model

        print(
            "[GROQ] Provider initialized."
        )

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message: str,
        system_prompt: str = None,
    ) -> str:

        if not message:
            return ""

        try:

            print(
                f"[GROQ] Model: "
                f"{self.model}"
            )

            messages = []

            # ----------------------------------------------------
            # SYSTEM PROMPT
            # ----------------------------------------------------

            if system_prompt:

                messages.append(
                    {
                        "role": "system",
                        "content": str(
                            system_prompt
                        ).strip(),
                    }
                )

            # ----------------------------------------------------
            # USER MESSAGE
            # ----------------------------------------------------

            messages.append(
                {
                    "role": "user",
                    "content": str(
                        message
                    ).strip(),
                }
            )

            # ----------------------------------------------------
            # REQUEST
            # ----------------------------------------------------

            response = (
                self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0.7,
                )
            )

            # ----------------------------------------------------
            # RESPONSE
            # ----------------------------------------------------

            if not response.choices:

                return (
                    "Groq returned "
                    "an empty response."
                )

            content = (
                response
                .choices[0]
                .message
                .content
            )

            if content:

                return str(
                    content
                )

            return (
                "Groq returned "
                "an empty response."
            )

        except Exception as error:

            print(
                f"[GROQ ERROR] {error}"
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

        if not message:
            return

        try:

            print(
                f"[GROQ] Streaming with model: "
                f"{self.model}"
            )

            messages = []

            # ----------------------------------------------------
            # SYSTEM PROMPT
            # ----------------------------------------------------

            if system_prompt:

                messages.append(
                    {
                        "role": "system",
                        "content": str(
                            system_prompt
                        ).strip(),
                    }
                )

            # ----------------------------------------------------
            # USER MESSAGE
            # ----------------------------------------------------

            messages.append(
                {
                    "role": "user",
                    "content": str(
                        message
                    ).strip(),
                }
            )

            # ----------------------------------------------------
            # START STREAM
            # ----------------------------------------------------

            response_stream = (
                self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0.7,
                    stream=True,
                )
            )

            # ----------------------------------------------------
            # NATIVE DELTA STREAMING
            #
            # IMPORTANT:
            #
            # Do NOT split the text.
            #
            # Groq's streaming deltas already contain the exact
            # whitespace required to reconstruct the response.
            #
            # Example:
            #
            # "I"
            # " can"
            # " answer"
            # " questions"
            #
            # Sending these unchanged preserves the response.
            # ----------------------------------------------------

            for chunk in response_stream:

                if not chunk.choices:
                    continue

                delta = (
                    chunk
                    .choices[0]
                    .delta
                )

                text = getattr(
                    delta,
                    "content",
                    None,
                )

                if not text:
                    continue

                yield StreamChunk(
                    text=text,
                    finished=False,
                    provider=self.get_name(),
                    model=self.get_model(),
                )

            # ----------------------------------------------------
            # FINAL CHUNK
            # ----------------------------------------------------

            yield StreamChunk(
                text="",
                finished=True,
                provider=self.get_name(),
                model=self.get_model(),
            )

        except Exception as error:

            print(
                f"[GROQ STREAM ERROR] "
                f"{error}"
            )

            raise

    # ============================================================
    # PROVIDER INFORMATION
    # ============================================================

    def get_name(
        self,
    ) -> str:

        return "Groq"

    # ============================================================
    # CURRENT MODEL
    # ============================================================

    def get_model(
        self,
    ) -> str:

        return self.model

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

        self.model = str(
            model
        ).strip()

        print(
            f"[GROQ] Model changed to: "
            f"{self.model}"
        )

    # ============================================================
    # AVAILABLE MODELS
    # ============================================================

    def list_models(
        self,
    ) -> list:

        try:

            print(
                "[GROQ] Checking available "
                "models..."
            )

            models = (
                self.client.models.list()
            )

            result = []

            for model in models:

                model_id = getattr(
                    model,
                    "id",
                    None,
                )

                if not model_id:
                    continue

                result.append(
                    model_id
                )

            result = list(
                dict.fromkeys(
                    result
                )
            )

            print(
                f"[GROQ] Found "
                f"{len(result)} model(s)."
            )

            return result

        except Exception as error:

            print(
                "[GROQ ERROR] "
                f"Failed to list models: "
                f"{error}"
            )

            return [
                self.model
            ]

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        model_name: str,
    ) -> bool:

        if not model_name:
            return False

        return (
            model_name
            in self.list_models()
        )