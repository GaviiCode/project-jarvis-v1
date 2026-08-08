import ollama

from memory.conversation import ConversationMemory


class OllamaClient:

    def __init__(self, model="llama3:latest"):

        self.model = model
        self.memory = ConversationMemory()

    # ----------------------------
    # Chat
    # ----------------------------

    def chat(self, message):

        print("[OLLAMA] Starting...")

        self.memory.add_user_message(message)

        print("[OLLAMA] Sending request...")

        response = ollama.chat(
            model=self.model,
            messages=self.memory.get_messages()
        )

        print("[OLLAMA] Response received.")

        reply = response["message"]["content"]

        self.memory.add_assistant_message(reply)

        return reply

    # ----------------------------
    # Model Discovery
    # ----------------------------

    def list_models(self):

        try:

            print("[OLLAMA] Checking installed models...")

            response = ollama.list()

            models = []

            for model in response.models:

                if hasattr(model, "model"):
                    model_name = model.model

                elif hasattr(model, "name"):
                    model_name = model.name

                elif isinstance(model, dict):

                    model_name = (
                        model.get("model")
                        or model.get("name")
                    )

                else:
                    continue

                if model_name:
                    models.append(model_name)

            print(
                f"[OLLAMA] Found {len(models)} installed model(s)."
            )

            return models

        except Exception as e:

            print(
                f"[OLLAMA ERROR] Failed to list models: {e}"
            )

            return []

    # ----------------------------
    # Check Model
    # ----------------------------

    def model_exists(self, model_name):

        models = self.list_models()

        return model_name in models