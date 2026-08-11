import ollama

from memory.conversation import ConversationMemory


class OllamaClient:

    def __init__(
        self,
        model="llama3:latest"
    ):

        self.model = model
        self.memory = ConversationMemory()

    # ==================================================
    # Normal Chat
    # ==================================================

    def chat(
        self,
        message
    ):

        print("[OLLAMA] Starting...")

        self.memory.add_user_message(
            message
        )

        print("[OLLAMA] Sending request...")

        response = ollama.chat(
            model=self.model,
            messages=self.memory.get_messages()
        )

        print("[OLLAMA] Response received.")

        reply = response["message"]["content"]

        self.memory.add_assistant_message(
            reply
        )

        return reply

    # ==================================================
    # Native Ollama Streaming
    # ==================================================

    def stream(
        self,
        message
    ):
        """
        Stream Ollama text chunks.

        Ollama can split a response at arbitrary positions.
        A chunk may contain a word, part of a word, whitespace,
        punctuation, or several words.

        We therefore preserve the original Ollama text exactly
        and do NOT strip whitespace from individual chunks.
        """

        print("[OLLAMA] Starting streaming...")

        self.memory.add_user_message(
            message
        )

        print(
            "[OLLAMA] Sending streaming request..."
        )

        full_response = ""

        response_stream = ollama.chat(
            model=self.model,
            messages=self.memory.get_messages(),
            stream=True
        )

        for chunk in response_stream:

            content = ""

            # --------------------------------------------------
            # Current Ollama Python SDK response
            # --------------------------------------------------

            if hasattr(
                chunk,
                "message"
            ):

                message_object = chunk.message

                if hasattr(
                    message_object,
                    "content"
                ):

                    content = (
                        message_object.content
                        or ""
                    )

            # --------------------------------------------------
            # Compatibility with dictionary responses
            # --------------------------------------------------

            elif isinstance(
                chunk,
                dict
            ):

                message_data = chunk.get(
                    "message",
                    {}
                )

                if isinstance(
                    message_data,
                    dict
                ):

                    content = (
                        message_data.get(
                            "content",
                            ""
                        )
                        or ""
                    )

            # --------------------------------------------------
            # IMPORTANT
            #
            # Do NOT call:
            #
            # content.strip()
            #
            # because that removes spaces which may be required
            # between streamed chunks.
            # --------------------------------------------------

            if content:

                full_response += content

                yield content

        print(
            "\n[OLLAMA] Streaming complete."
        )

        self.memory.add_assistant_message(
            full_response
        )

    # ==================================================
    # Model Discovery
    # ==================================================

    def list_models(
        self
    ):

        try:

            print(
                "[OLLAMA] Checking installed models..."
            )

            response = ollama.list()

            models = []

            for model in response.models:

                if hasattr(
                    model,
                    "model"
                ):

                    model_name = model.model

                elif hasattr(
                    model,
                    "name"
                ):

                    model_name = model.name

                elif isinstance(
                    model,
                    dict
                ):

                    model_name = (
                        model.get("model")
                        or model.get("name")
                    )

                else:

                    continue

                if model_name:

                    models.append(
                        model_name
                    )

            print(
                f"[OLLAMA] Found "
                f"{len(models)} "
                f"installed model(s)."
            )

            return models

        except Exception as e:

            print(
                "[OLLAMA ERROR] "
                f"Failed to list models: {e}"
            )

            return []

    # ==================================================
    # Model Validation
    # ==================================================

    def model_exists(
        self,
        model_name
    ):

        models = self.list_models()

        return model_name in models