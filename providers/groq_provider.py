from __future__ import annotations

import os

from dotenv import load_dotenv
from groq import Groq

from providers.base_provider import BaseProvider
from core.streaming.chunk import StreamChunk
from config.groq_keys import get_active_index, get_groq_keys, set_active_index


class GroqProvider(BaseProvider):

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        model="openai/gpt-oss-20b",
        power_model="openai/gpt-oss-120b",
        power_key_index=2,
    ):

        load_dotenv()

        self.api_keys = get_groq_keys()

        if not self.api_keys:
            raise ValueError(
                "GROQ_API_KEY not found in .env"
            )

        self.standard_model = model
        self.power_model = power_model
        self.power_key_index = int(power_key_index)
        self.model = model
        self.active_key_index = get_active_index(len(self.api_keys))
        self._set_active_key(self.active_key_index, persist=False)

        print(
            "[GROQ] Provider initialized."
        )

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def _set_active_key(self, index: int, persist: bool = True):
        self.active_key_index = int(index) % len(self.api_keys)
        self.model = (
            self.power_model
            if self.active_key_index == self.power_key_index
            else self.standard_model
        )
        self.client = Groq(api_key=self.api_keys[self.active_key_index])
        if persist:
            set_active_index(self.active_key_index, len(self.api_keys))

    @staticmethod
    def _is_key_failure(error: Exception) -> bool:
        text = str(error).lower()
        return any(
            phrase in text
            for phrase in (
                "401", "403", "429", "rate limit", "quota",
                "invalid api key", "authentication", "unauthorized",
                "expired", "too many requests",
            )
        )

    def _rotate_key(self) -> bool:
        if len(self.api_keys) <= 1:
            return False
        next_index = (self.active_key_index + 1) % len(self.api_keys)
        if next_index == self.active_key_index:
            return False
        self._set_active_key(next_index)
        print(f"[GROQ] Rotating to key {next_index + 1} after API failure.")
        return True

    def reload_keys(self):
        current = self.api_keys[self.active_key_index] if self.api_keys else None
        self.api_keys = get_groq_keys()
        if not self.api_keys:
            raise ValueError("At least one Groq API key is required.")
        if current in self.api_keys:
            index = self.api_keys.index(current)
        else:
            index = get_active_index(len(self.api_keys))
        self._set_active_key(index)

    def list_key_status(self) -> list[dict]:
        from config.groq_keys import mask_groq_key
        self.reload_keys()
        return [
            {
                "index": index,
                "key": mask_groq_key(key),
                "active": index == self.active_key_index,
            }
            for index, key in enumerate(self.api_keys)
        ]

    def add_key(self, key: str) -> int:
        from config.groq_keys import add_groq_key
        index = add_groq_key(key)
        self.reload_keys()
        return index

    def select_key(self, index: int) -> int:
        index = int(index)
        if not 0 <= index < len(self.api_keys):
            raise ValueError("Groq key index is out of range.")
        self._set_active_key(index)
        return index

    def remove_key(self, index: int) -> None:
        from config.groq_keys import remove_groq_key
        from config.groq_keys import get_groq_keys
        remove_groq_key(index)
        self.api_keys = get_groq_keys()
        if not self.api_keys:
            raise ValueError("At least one Groq API key is required.")
        self._set_active_key(min(self.active_key_index, len(self.api_keys) - 1))

    def chat(
        self,
        message: str,
        system_prompt: str = None,
    ) -> str:
        attempts = len(self.api_keys)
        for attempt in range(attempts):
            try:
                return self._chat_once(message, system_prompt)
            except Exception as error:
                print(f"[GROQ ERROR] {error}")
                if not self._is_key_failure(error) or attempt >= attempts - 1:
                    raise
                self._rotate_key()
        raise RuntimeError("No Groq API keys are available.")

    def _chat_once(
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
        attempts = len(self.api_keys)
        for attempt in range(attempts):
            emitted = False
            try:
                for chunk in self._stream_once(message, system_prompt):
                    emitted = True
                    yield chunk
                return
            except Exception as error:
                print(f"[GROQ STREAM ERROR] {error}")
                if emitted or not self._is_key_failure(error) or attempt >= attempts - 1:
                    raise
                self._rotate_key()

    def _stream_once(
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
