from __future__ import annotations

import time

import ollama

from config.server_mode import SERVER_MODE
from memory.conversation import ConversationMemory


class OllamaClient:

    # ============================================================
    # CONFIGURATION
    # ============================================================

    # Keep the model loaded after warm-up / normal requests.
    # This prevents another cold start after a short idle period.
    # A server has nothing else to do with the memory, so there it stays (-1).
    DEFAULT_KEEP_ALIVE = -1 if SERVER_MODE else "30m"

    # How often keep_loaded() looks.
    CHECK_SECONDS = 60

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        model="llama3:latest",
    ):

        self.model = model

        self.memory = ConversationMemory()

        self.system_prompt = ""

        print(
            "[OLLAMA] Client initialized."
        )

        print(
            f"[OLLAMA] Model: {self.model}"
        )

    # ============================================================
    # SYSTEM PROMPT
    # ============================================================

    def set_system_prompt(
        self,
        system_prompt=None,
    ):

        if system_prompt is None:

            self.system_prompt = ""

            return

        self.system_prompt = str(
            system_prompt
        ).strip()

    # ============================================================
    # BUILD MESSAGES
    # ============================================================

    def _build_messages(
        self,
        message,
        system_prompt=None,
    ):

        prompt = (
            system_prompt
            if system_prompt is not None
            else self.system_prompt
        )

        messages = []

        # --------------------------------------------------------
        # SYSTEM
        # --------------------------------------------------------

        if prompt:

            messages.append(
                {
                    "role": "system",
                    "content": prompt,
                }
            )

        # --------------------------------------------------------
        # CONVERSATION HISTORY
        # --------------------------------------------------------

        history = self.memory.get_messages()

        if history:

            messages.extend(
                history
            )

        # --------------------------------------------------------
        # CURRENT USER MESSAGE
        # --------------------------------------------------------

        messages.append(
            {
                "role": "user",
                "content": message,
            }
        )

        return messages

    # ============================================================
    # WARM-UP
    # ============================================================

    def warm_up(
        self,
        keep_alive=None,
    ) -> bool:
        """
        Fully load the configured Ollama model before JARVIS
        becomes available for normal interaction.

        IMPORTANT:

        This method intentionally does NOT touch ConversationMemory.

        The purpose is only to force Ollama to load the model and
        generate at least one token.

        Returns:
            True  -> model successfully warmed
            False -> warm-up failed
        """

        if not self.model:

            print(
                "[OLLAMA] Warm-up failed: "
                "no model configured."
            )

            return False

        if keep_alive is None:

            keep_alive = self.DEFAULT_KEEP_ALIVE

        print()
        print(
            "[OLLAMA] ================================="
        )
        print(
            "[OLLAMA] Starting model warm-up..."
        )
        print(
            f"[OLLAMA] Model: {self.model}"
        )
        print(
            f"[OLLAMA] Keep alive: {keep_alive}"
        )
        print(
            "[OLLAMA] ================================="
        )

        start_time = time.perf_counter()

        try:

            # ----------------------------------------------------
            # Verify the model exists first.
            # ----------------------------------------------------

            if not self.model_exists(self.model):

                print(
                    "[OLLAMA] Model is not installed:"
                    f" {self.model}"
                )

                return False

            print(
                "[OLLAMA] Model found."
            )

            print(
                "[OLLAMA] Loading model into memory..."
            )

            # ----------------------------------------------------
            # Minimal inference.
            #
            # num_predict=1 forces Ollama to actually perform
            # inference instead of merely checking availability.
            #
            # keep_alive prevents immediate unloading.
            # ----------------------------------------------------

            response = ollama.chat(
                model=self.model,
                messages=[
                    {
                        "role": "user",
                        "content": "Reply with OK.",
                    }
                ],
                options={
                    "num_predict": 1,
                },
                keep_alive=keep_alive,
            )

            # ----------------------------------------------------
            # Verify Ollama actually returned a response.
            # ----------------------------------------------------

            content = ""

            if hasattr(
                response,
                "message",
            ):

                message_object = (
                    response.message
                )

                if hasattr(
                    message_object,
                    "content",
                ):

                    content = (
                        message_object.content
                        or ""
                    )

            elif isinstance(
                response,
                dict,
            ):

                message_data = response.get(
                    "message",
                    {},
                )

                if isinstance(
                    message_data,
                    dict,
                ):

                    content = (
                        message_data.get(
                            "content",
                            "",
                        )
                        or ""
                    )

            elapsed = (
                time.perf_counter()
                - start_time
            )

            if not content:

                print(
                    "[OLLAMA] Warm-up returned "
                    "no generated content."
                )

                return False

            print(
                "[OLLAMA] Model warm-up complete."
            )

            print(
                f"[OLLAMA] Warm-up time: "
                f"{elapsed:.2f}s"
            )

            print(
                f"[OLLAMA] {self.model} is READY."
            )

            print()

            return True

        except Exception as error:

            elapsed = (
                time.perf_counter()
                - start_time
            )

            print(
                "[OLLAMA] Warm-up FAILED."
            )

            print(
                f"[OLLAMA] Time before failure: "
                f"{elapsed:.2f}s"
            )

            print(
                f"[OLLAMA ERROR] {error}"
            )

            return False

    # ============================================================
    # STAY LOADED
    # ============================================================

    def is_loaded(self) -> bool:

        return any(
            loaded.model == self.model
            for loaded in ollama.ps().models
        )

    def keep_loaded(self, wait=time.sleep):
        """Load the model, and load it again if Ollama restarts. Never returns.

        For a thread of its own in server mode.
        """

        kept = None

        while True:

            model = self.model

            try:

                if kept and kept != model:

                    # Two models at once may not fit in the memory.
                    ollama.generate(model=kept, keep_alive=0)
                    kept = None

                if self.is_loaded() or self.warm_up():
                    kept = model

            except Exception as error:

                print(f"[OLLAMA] Could not keep {model} loaded: {error}")

            wait(self.CHECK_SECONDS)

    # ============================================================
    # NORMAL CHAT
    # ============================================================

    def chat(
        self,
        message,
        system_prompt=None,
    ):

        if not message:
            return ""

        message = str(
            message
        ).strip()

        if not message:
            return ""

        print(
            f"[OLLAMA] Chat -> {self.model}"
        )

        if system_prompt is not None:

            self.set_system_prompt(
                system_prompt
            )

        messages = self._build_messages(
            message,
            system_prompt=system_prompt,
        )

        response = ollama.chat(
            model=self.model,
            messages=messages,
            keep_alive=self.DEFAULT_KEEP_ALIVE,
        )

        reply = ""

        if hasattr(
            response,
            "message",
        ):

            message_object = (
                response.message
            )

            if hasattr(
                message_object,
                "content",
            ):

                reply = (
                    message_object.content
                    or ""
                )

        elif isinstance(
            response,
            dict,
        ):

            message_data = response.get(
                "message",
                {},
            )

            if isinstance(
                message_data,
                dict,
            ):

                reply = (
                    message_data.get(
                        "content",
                        "",
                    )
                    or ""
                )

        reply = str(
            reply
        ).strip()

        self.memory.add_user_message(
            message
        )

        if reply:

            self.memory.add_assistant_message(
                reply
            )

        return reply

    # ============================================================
    # STREAMING
    # ============================================================

    def stream(
        self,
        message,
        system_prompt=None,
    ):
        """
        Native Ollama streaming.

        Raw text chunks are yielded immediately.
        """

        if not message:
            return

        message = str(
            message
        ).strip()

        if not message:
            return

        print(
            f"[OLLAMA] Streaming -> {self.model}"
        )

        if system_prompt is not None:

            self.set_system_prompt(
                system_prompt
            )

        messages = self._build_messages(
            message,
            system_prompt=system_prompt,
        )

        self.memory.add_user_message(
            message
        )

        full_response = ""

        response_stream = ollama.chat(
            model=self.model,
            messages=messages,
            stream=True,
            keep_alive=self.DEFAULT_KEEP_ALIVE,
        )

        for chunk in response_stream:

            content = ""

            if hasattr(
                chunk,
                "message",
            ):

                message_object = (
                    chunk.message
                )

                if hasattr(
                    message_object,
                    "content",
                ):

                    content = (
                        message_object.content
                        or ""
                    )

            elif isinstance(
                chunk,
                dict,
            ):

                message_data = chunk.get(
                    "message",
                    {},
                )

                if isinstance(
                    message_data,
                    dict,
                ):

                    content = (
                        message_data.get(
                            "content",
                            "",
                        )
                        or ""
                    )

            if not content:
                continue

            full_response += content

            yield content

        if full_response:

            self.memory.add_assistant_message(
                full_response
            )

        print(
            "\n[OLLAMA] Streaming complete."
        )

    # ============================================================
    # MODEL
    # ============================================================

    def set_model(
        self,
        model,
    ):

        if not model:

            raise ValueError(
                "Model name cannot be empty."
            )

        self.model = str(
            model
        ).strip()

        print(
            f"[OLLAMA] Model changed to: "
            f"{self.model}"
        )

    # ============================================================
    # MODEL DISCOVERY
    # ============================================================

    def list_models(self):

        try:

            response = ollama.list()

            models = []

            if hasattr(
                response,
                "models",
            ):

                entries = response.models

            elif isinstance(
                response,
                dict,
            ):

                entries = response.get(
                    "models",
                    [],
                )

            else:

                entries = []

            for model in entries:

                name = None

                if hasattr(
                    model,
                    "model",
                ):

                    name = model.model

                elif hasattr(
                    model,
                    "name",
                ):

                    name = model.name

                elif isinstance(
                    model,
                    dict,
                ):

                    name = (
                        model.get("model")
                        or model.get("name")
                    )

                if name:

                    models.append(
                        name
                    )

            return list(
                dict.fromkeys(
                    models
                )
            )

        except Exception as error:

            print(
                f"[OLLAMA ERROR] "
                f"Model discovery failed: "
                f"{error}"
            )

            return []

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(
        self,
        model_name,
    ):

        if not model_name:
            return False

        return (
            model_name
            in self.list_models()
        )

    # ============================================================
    # PERSONALITY PROMPT
    # ============================================================

    def get_personality_prompt(self):

        return self.system_prompt

    # ============================================================
    # RESET MEMORY
    # ============================================================

    def reset_memory(self):

        self.memory = ConversationMemory()

        print(
            "[OLLAMA] Conversation memory reset."
        )