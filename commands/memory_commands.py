from memory.parser import MemoryParser
from memory.long_term import LongTermMemory


class MemoryCommands:

    def __init__(self):
        self.memory = LongTermMemory()
        self.parser = MemoryParser()

    # =====================================================
    # Main Entry
    # =====================================================

    def process(self, intent):

        if intent.intent == "remember":
            return self.handle_remember(intent)

        if intent.intent == "recall":
            return self.handle_recall(intent)

        if intent.intent == "memory_summary":
            return self.handle_summary()

        return False, None

    # =====================================================
    # Remember
    # =====================================================

    def handle_remember(self, intent):

        message = intent.entities["message"]
        text = message

        lower = text.lower()

        if lower.startswith("remember"):
            text = text[len("remember"):].strip()
        elif lower.startswith("save"):
            text = text[len("save"):].strip()
        elif lower.startswith("store"):
            text = text[len("store"):].strip()

        if text.lower().startswith("that "):
            text = text[5:]

        if text.lower().startswith("my "):
            text = text[3:]

        memory = self.parser.parse(text)

        if memory["type"] == "structured":

            self.memory.remember(
                memory["key"],
                memory["value"]
            )

            return True, (
                f"I'll remember that your "
                f"{memory['key']} is {memory['value']}."
            )

        self.memory.remember_fact(memory["text"])

        return True, "Okay! I'll remember that."

    # =====================================================
    # Recall
    # =====================================================

    def handle_recall(self, intent):

        message = intent.entities["message"]

        text = message

        prefixes = [
            "what is my",
            "what's my",
            "whats my",
            "tell me my",
            "do you remember my"
        ]

        for prefix in prefixes:
            if text.lower().startswith(prefix):
                text = text[len(prefix):].strip()
                break

        key = text.rstrip("?")

        value = self.memory.recall(key)

        if value is None:
            return True, f"I don't know your {key} yet."

        return True, f"Your {key} is {value}."

    # =====================================================
    # Memory Summary
    # =====================================================

    def handle_summary(self):

        data = self.memory.summary()

        memories = data["memory"]
        facts = data["facts"]

        if not memories and not facts:
            return True, "I don't know anything about you yet."

        response = "Here's what I know about you:\n\n"

        if memories:

            response += "Memory\n"

            for key, value in memories.items():
                response += f"- {key.title()}: {value}\n"

        if facts:

            response += "\nFacts\n"

            for fact in facts:
                response += f"- {fact}\n"

        return True, response