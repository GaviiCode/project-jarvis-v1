from __future__ import annotations

import ollama

from memory.conversation import ConversationMemory


class OllamaClient:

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
        """
        Set the system prompt supplied by ProviderManager.
        """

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
        """
        Build the complete Ollama conversation.

        System instructions are sent as an actual system message.

        Conversation history remains separate.
        """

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

        # --------------------------------------------------------
        # Save system prompt
        # --------------------------------------------------------

        if system_prompt is not None:

            self.set_system_prompt(
                system_prompt
            )

        # --------------------------------------------------------
        # Build messages
        # --------------------------------------------------------

        messages = self._build_messages(
            message,
            system_prompt=system_prompt,
        )

        # --------------------------------------------------------
        # Request
        # --------------------------------------------------------

        response = ollama.chat(
            model=self.model,
            messages=messages,
        )

        # --------------------------------------------------------
        # Extract response
        # --------------------------------------------------------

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

        # --------------------------------------------------------
        # Memory
        # --------------------------------------------------------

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

        No stripping.
        No buffering.
        No artificial whitespace.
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

        # --------------------------------------------------------
        # Save system prompt
        # --------------------------------------------------------

        if system_prompt is not None:

            self.set_system_prompt(
                system_prompt
            )

        # --------------------------------------------------------
        # Build messages BEFORE modifying memory
        # --------------------------------------------------------

        messages = self._build_messages(
            message,
            system_prompt=system_prompt,
        )

        # --------------------------------------------------------
        # Save user message
        # --------------------------------------------------------

        self.memory.add_user_message(
            message
        )

        full_response = ""

        # --------------------------------------------------------
        # Native streaming
        # --------------------------------------------------------

        response_stream = ollama.chat(
            model=self.model,
            messages=messages,
            stream=True,
        )

        # --------------------------------------------------------
        # Process chunks
        # --------------------------------------------------------

        for chunk in response_stream:

            content = ""

            # ====================================================
            # Ollama SDK response object
            # ====================================================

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

            # ====================================================
            # Dictionary response
            # ====================================================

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

            # ----------------------------------------------------
            # Ignore empty chunks
            # ----------------------------------------------------

            if not content:
                continue

            # ----------------------------------------------------
            # Preserve EXACT Ollama text
            # ----------------------------------------------------

            full_response += content

            yield content

        # --------------------------------------------------------
        # Save final response
        # --------------------------------------------------------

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