class ConversationMemory:
    """
    Stores the current conversation between the user and JARVIS.
    """

    def __init__(self, max_messages=12):
        self.messages = []
        self.max_messages = max_messages

    def add_user_message(self, message):
        self.messages.append({
            "role": "user",
            "content": message
        })
        self.messages = self.messages[-self.max_messages:]

    def add_assistant_message(self, message):
        self.messages.append({
            "role": "assistant",
            "content": message
        })
        self.messages = self.messages[-self.max_messages:]

    def get_messages(self):
        return self.messages

    def get_context(self):
        if not self.messages:
            return ""
        lines = [
            "RECENT CONVERSATION HISTORY",
            "Use this history to understand follow-up questions and references.",
        ]
        for message in self.messages:
            role = "User" if message["role"] == "user" else "APRIL"
            content = str(message["content"])
            if len(content) > 1200:
                content = content[:1200] + "..."
            lines.append(f"{role}: {content}")
        return "\n".join(lines)[-6000:]

    def clear(self):
        self.messages = []
