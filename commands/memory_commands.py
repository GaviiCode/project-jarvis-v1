from memory.parser import MemoryParser
from memory.long_term import LongTermMemory
from memory.context import MemoryContextBuilder


class MemoryCommands:

    def __init__(self):

        self.memory = LongTermMemory()

        self.parser = MemoryParser()

        self.context_builder = MemoryContextBuilder(
            self.memory
        )

    # ============================================================
    # MAIN ENTRY
    # ============================================================

    def process(self, intent):

        if intent.intent == "remember":

            return self.handle_remember(
                intent
            )

        if intent.intent == "forget":

            return self.handle_forget(
                intent
            )

        if intent.intent == "recall":

            return self.handle_recall(
                intent
            )

        # --------------------------------------------------------
        # IMPORTANT:
        #
        # memory_summary is handled by CommandRouter because
        # it needs to be sent through the AI provider.
        # --------------------------------------------------------

        if intent.intent == "memory_summary":

            return False, None

        return False, None

    # ============================================================
    # REMEMBER
    # ============================================================

    def handle_remember(self, intent):

        message = intent.entities.get(
            "message",
            ""
        )

        text = self.clean_remember_text(
            message
        )

        # --------------------------------------------------------
        # Empty memory
        # --------------------------------------------------------

        if not text:

            return True, (
                "What would you like me to remember?"
            )

        # --------------------------------------------------------
        # Parse memory
        # --------------------------------------------------------

        memory = self.parser.parse(
            text
        )

        # ========================================================
        # STRUCTURED MEMORY
        # ========================================================

        if memory["type"] == "structured":

            key = memory["key"]
            value = memory["value"]

            if not key or not value:

                return True, (
                    "I couldn't determine what "
                    "you want me to remember."
                )

            self.memory.remember(
                key,
                value
            )

            return True, (
                f"I'll remember that your "
                f"{key} is {value}."
            )

        # ========================================================
        # FACT MEMORY
        # ========================================================

        fact = memory["text"].strip()

        if not fact:

            return True, (
                "I couldn't determine what "
                "you want me to remember."
            )

        self.memory.remember_fact(
            fact
        )

        return True, (
            "Okay. I'll remember that."
        )

    # ============================================================
    # CLEAN REMEMBER COMMAND
    # ============================================================

    def clean_remember_text(
        self,
        message
    ):
        """
        Remove the natural-language command portion from
        a remember request.

        Examples:

            remember my name is Gavi
                -> name is Gavi

            remember that my name is Gavi
                -> name is Gavi

            save that I created you
                -> I created you

            store my favourite colour is black
                -> favourite colour is black
        """

        text = str(
            message
        ).strip()

        lower = text.lower()

        prefixes = (
            "remember",
            "save",
            "store"
        )

        for prefix in prefixes:

            if lower.startswith(prefix):

                text = text[
                    len(prefix):
                ].strip()

                break

        # --------------------------------------------------------
        # Remove "that"
        # --------------------------------------------------------

        if text.lower().startswith(
            "that "
        ):

            text = text[
                5:
            ].strip()

        elif text.lower() == "that":

            text = ""

        # --------------------------------------------------------
        # Remove leading "this"
        #
        # Only when it is a command filler.
        # --------------------------------------------------------

        if text.lower().startswith(
            "this "
        ):

            text = text[
                5:
            ].strip()

        # --------------------------------------------------------
        # Remove leading "my"
        #
        # This preserves:
        #
        # "my favourite colour is black"
        #
        # as:
        #
        # "favourite colour is black"
        # --------------------------------------------------------

        if text.lower().startswith(
            "my "
        ):

            text = text[
                3:
            ].strip()

        # --------------------------------------------------------
        # Remove trailing punctuation
        # --------------------------------------------------------

        text = text.strip()

        if text.endswith("."):

            text = text[:-1].strip()

        return text

    # ============================================================
    # FORGET
    # ============================================================

    def handle_forget(self, intent):

        message = intent.entities.get(
            "message",
            ""
        )

        target = self.clean_forget_text(
            message
        )

        if not target:

            return True, (
                "What would you like me to forget?"
            )

        # --------------------------------------------------------
        # First try structured memory.
        # --------------------------------------------------------

        key = self.find_memory_key(
            target
        )

        if key is not None:

            deleted = self.memory.forget(
                key
            )

            if deleted:

                return True, (
                    f"I've forgotten your "
                    f"{key}."
                )

        # --------------------------------------------------------
        # Then try facts.
        # --------------------------------------------------------

        fact = self.find_fact(
            target
        )

        if fact is not None:

            deleted = self.memory.forget_fact(
                fact
            )

            if deleted:

                return True, (
                    "I've forgotten that."
                )

        # --------------------------------------------------------
        # Nothing matched.
        # --------------------------------------------------------

        return True, (
            f"I don't have a memory matching "
            f"'{target}'."
        )

    # ============================================================
    # CLEAN FORGET COMMAND
    # ============================================================

    def clean_forget_text(
        self,
        message
    ):
        """
        Convert a natural-language forget command into its target.

        Examples:

            forget my favourite colour
                -> favourite colour

            forget that my favourite colour is black
                -> favourite colour is black

            forget my name
                -> name

            remove my favourite team
                -> favourite team
        """

        text = str(
            message
        ).strip()

        lower = text.lower()

        prefixes = (
            "forget",
            "remove",
            "delete"
        )

        for prefix in prefixes:

            if lower.startswith(prefix):

                text = text[
                    len(prefix):
                ].strip()

                break

        # --------------------------------------------------------
        # Remove "about"
        # --------------------------------------------------------

        if text.lower().startswith(
            "about "
        ):

            text = text[
                6:
            ].strip()

        # --------------------------------------------------------
        # Remove "that"
        # --------------------------------------------------------

        if text.lower().startswith(
            "that "
        ):

            text = text[
                5:
            ].strip()

        elif text.lower() == "that":

            text = ""

        # --------------------------------------------------------
        # Remove leading "my"
        # --------------------------------------------------------

        if text.lower().startswith(
            "my "
        ):

            text = text[
                3:
            ].strip()

        # --------------------------------------------------------
        # Remove trailing punctuation
        # --------------------------------------------------------

        text = text.strip()

        while text.endswith(
            (".", "?", "!")
        ):

            text = text[:-1].strip()

        return text

    # ============================================================
    # FIND STRUCTURED MEMORY KEY
    # ============================================================

    def find_memory_key(
        self,
        target
    ):
        """
        Find a structured-memory key using a case-insensitive
        comparison.

        Example:

            target = "Favourite Colour"

            stored key = "favourite colour"

            -> returns "favourite colour"
        """

        target = target.lower().strip()

        if not target:

            return None

        memories = self.memory.get_memories()

        # --------------------------------------------------------
        # Exact match
        # --------------------------------------------------------

        for key in memories:

            if key.lower().strip() == target:

                return key

        # --------------------------------------------------------
        # Normalized match
        # --------------------------------------------------------

        normalized_target = (
            " ".join(
                target.split()
            )
        )

        for key in memories:

            normalized_key = (
                " ".join(
                    key.lower().split()
                )
            )

            if normalized_key == normalized_target:

                return key

        return None

    # ============================================================
    # FIND FACT
    # ============================================================

    def find_fact(
        self,
        target
    ):
        """
        Find a fact using exact or normalized matching.
        """

        target = target.lower().strip()

        if not target:

            return None

        facts = self.memory.get_facts()

        # --------------------------------------------------------
        # Exact match
        # --------------------------------------------------------

        for fact in facts:

            if fact.lower().strip() == target:

                return fact

        # --------------------------------------------------------
        # Normalized match
        # --------------------------------------------------------

        normalized_target = (
            " ".join(
                target.split()
            )
        )

        for fact in facts:

            normalized_fact = (
                " ".join(
                    fact.lower().split()
                )
            )

            if normalized_fact == normalized_target:

                return fact

        # --------------------------------------------------------
        # Flexible fact matching
        #
        # This allows:
        #
        # "forget I am straight"
        #
        # to match:
        #
        # "I am straight."
        # --------------------------------------------------------

        target_words = set(
            normalized_target.rstrip(
                ".!?"
            ).split()
        )

        if target_words:

            for fact in facts:

                normalized_fact = (
                    " ".join(
                        fact.lower().split()
                    )
                )

                fact_words = set(
                    normalized_fact.rstrip(
                        ".!?"
                    ).split()
                )

                if (
                    target_words == fact_words
                ):

                    return fact

        return None

    # ============================================================
    # RECALL
    # ============================================================

    def handle_recall(self, intent):

        message = intent.entities.get(
            "message",
            ""
        )

        text = message.strip()

        prefixes = (
            "what is my",
            "what's my",
            "whats my",
            "tell me my",
            "do you remember my",
            "do you remember"
        )

        for prefix in prefixes:

            if text.lower().startswith(
                prefix
            ):

                text = text[
                    len(prefix):
                ].strip()

                break

        key = text.rstrip(
            "?"
        ).strip()

        # --------------------------------------------------------
        # Try structured memory first.
        # --------------------------------------------------------

        value = self.memory.recall(
            key
        )

        if value is not None:

            return True, (
                f"Your {key} is {value}."
            )

        # --------------------------------------------------------
        # Try case-insensitive structured memory.
        # --------------------------------------------------------

        memory_key = self.find_memory_key(
            key
        )

        if memory_key is not None:

            value = self.memory.recall(
                memory_key
            )

            return True, (
                f"Your {memory_key} is {value}."
            )

        # --------------------------------------------------------
        # Search facts.
        # --------------------------------------------------------

        fact = self.find_fact(
            key
        )

        if fact is not None:

            return True, (
                f"I remember that {fact}"
            )

        # --------------------------------------------------------
        # Nothing found.
        # --------------------------------------------------------

        return True, (
            f"I don't know your "
            f"{key} yet."
        )

    # ============================================================
    # MEMORY CONTEXT
    # ============================================================

    def get_context(
        self,
        query=None
    ):

        return self.context_builder.build(
            query
        )

    # ============================================================
    # MEMORY STATUS
    # ============================================================

    def has_memory(self):

        return self.context_builder.has_memory()