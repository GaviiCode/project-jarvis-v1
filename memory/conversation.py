_forgotten = 0


def forget_all():
    """Empty every running conversation, voice and text, before its next use."""

    global _forgotten
    _forgotten += 1


class ConversationMemory:
    """
    Stores the current conversation between the user and JARVIS.
    """

    def __init__(self, max_messages=12):
        self.messages = []
        self.max_messages = max_messages
        self._forgotten = _forgotten

    def _catch_up(self):
        if self._forgotten != _forgotten:
            self._forgotten = _forgotten
            self.messages = []

    def add_user_message(self, message):
        self._catch_up()
        self.messages.append({
            "role": "user",
            "content": message
        })
        self.messages = self.messages[-self.max_messages:]

    def add_assistant_message(self, message):
        self._catch_up()
        self.messages.append({
            "role": "assistant",
            "content": message
        })
        self.messages = self.messages[-self.max_messages:]

    def get_messages(self):
        self._catch_up()
        return self.messages

    def get_context(self):
        self._catch_up()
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
