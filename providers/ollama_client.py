import ollama
from memory.conversation import ConversationMemory


class OllamaClient:

    def __init__(self, model="llama3:latest"):
        self.model = model
        self.memory = ConversationMemory()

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