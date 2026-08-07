import ollama
from memory.conversation import ConversationMemory


class OllamaClient:

    def __init__(self, model="llama3.1:8b"):
        self.model = model
        self.memory = ConversationMemory()

    def chat(self, message):

        # Store the user's message
        self.memory.add_user_message(message)

        # Send the whole conversation to Ollama
        response = ollama.chat(
            model=self.model,
            messages=self.memory.get_messages()
        )

        # Extract the AI's reply
        reply = response["message"]["content"]

        # Store the AI's reply
        self.memory.add_assistant_message(reply)

        return reply