import ollama

from memory.conversation import ConversationMemory
from core.personality import JarvisPersonality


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

        self.system_prompt = (
            JarvisPersonality.get_system_prompt()
        )

        print(
            "[OLLAMA] Client initialized."
        )

        print(
            f"[OLLAMA] Model: {self.model}"
        )

        print(
            "[OLLAMA] JARVIS personality: enabled."
        )

    # ============================================================
    # BUILD MESSAGES
    # ============================================================

    def _build_messages(self, message):
        """
        Build a clean Ollama conversation.

        Personality is sent ONCE as a system message.

        Conversation history is kept separately.
        """

        messages = [
            {
                "role": "system",
                "content": self.system_prompt,
            }
        ]

        # --------------------------------------------------------
        # Existing conversation history
        # --------------------------------------------------------

        messages.extend(
            self.memory.get_messages()
        )

        # --------------------------------------------------------
        # Current user message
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

    def chat(self, message):

        if not message:
            return ""

        message = str(message).strip()

        if not message:
            return ""

        print(
            f"[OLLAMA] Chat -> {self.model}"
        )

        # --------------------------------------------------------
        # Build request
        # --------------------------------------------------------

        messages = self._build_messages(
            message
        )

        # --------------------------------------------------------
        # Send request
        # --------------------------------------------------------

        response = ollama.chat(
            model=self.model,
            messages=messages,
        )

        # --------------------------------------------------------
        # Extract response
        # --------------------------------------------------------

        reply = ""

        if hasattr(response, "message"):

            message_object = response.message

            if hasattr(
                message_object,
                "content",
            ):

                reply = (
                    message_object.content
                    or ""
                )

        elif isinstance(response, dict):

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

        reply = str(reply).strip()

        # --------------------------------------------------------
        # Store conversation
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

    def stream(self, message):

        if not message:
            return

        message = str(message).strip()

        if not message:
            return

        print(
            f"[OLLAMA] Streaming -> {self.model}"
        )

        # --------------------------------------------------------
        # Build clean conversation
        # --------------------------------------------------------

        messages = self._build_messages(
            message
        )

        # --------------------------------------------------------
        # Store user message BEFORE generation
        # --------------------------------------------------------

        self.memory.add_user_message(
            message
        )

        full_response = ""

        # --------------------------------------------------------
        # Native Ollama streaming
        # --------------------------------------------------------

        response_stream = ollama.chat(
            model=self.model,
            messages=messages,
            stream=True,
        )

        # --------------------------------------------------------
        # Stream chunks immediately
        # --------------------------------------------------------

        for chunk in response_stream:

            content = ""

            # ----------------------------------------------------
            # SDK object
            # ----------------------------------------------------

            if hasattr(
                chunk,
                "message",
            ):

                message_object = chunk.message

                if hasattr(
                    message_object,
                    "content",
                ):

                    content = (
                        message_object.content
                        or ""
                    )

            # ----------------------------------------------------
            # Dictionary compatibility
            # ----------------------------------------------------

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

            # ----------------------------------------------------
            # DO NOT STRIP STREAM CHUNKS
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

    def set_model(self, model):

        if not model:

            raise ValueError(
                "Model name cannot be empty."
            )

        self.model = str(model).strip()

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

                    models.append(name)

            return list(
                dict.fromkeys(models)
            )

        except Exception as error:

            print(
                f"[OLLAMA ERROR] "
                f"Model discovery failed: {error}"
            )

            return []

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def model_exists(self, model_name):

        if not model_name:

            return False

        return (
            model_name
            in self.list_models()
        )

    # ============================================================
    # PERSONALITY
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