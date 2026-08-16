from memory.long_term import LongTermMemory


class MemoryContextBuilder:
    """
    Builds memory context for the AI provider.

    This class does NOT generate responses.

    Responsibilities:
        - Read long-term memory
        - Format user memories
        - Format user facts
        - Format project information

    The AI provider is responsible for interpreting this context.
    """

    def __init__(self, memory=None):

        self.memory = (
            memory
            if memory is not None
            else LongTermMemory()
        )

    # ============================================================
    # BUILD CONTEXT
    # ============================================================

    def build(self, query=None):

        data = self.memory.summary()

        project = data.get(
            "project",
            {}
        )

        memories = data.get(
            "memory",
            {}
        )

        facts = data.get(
            "facts",
            []
        )

        sections = []

        # ========================================================
        # USER MEMORY
        # ========================================================

        if memories:

            sections.append(
                "USER MEMORY:"
            )

            for key, value in memories.items():

                sections.append(
                    f"- {key}: {value}"
                )

        # ========================================================
        # USER FACTS
        # ========================================================

        if facts:

            sections.append("")

            sections.append(
                "USER FACTS:"
            )

            for fact in facts:

                sections.append(
                    f"- {fact}"
                )

        # ========================================================
        # PROJECT INFORMATION
        # ========================================================

        if project:

            sections.append("")

            sections.append(
                "PROJECT INFORMATION:"
            )

            for key, value in project.items():

                sections.append(
                    f"- {key}: {value}"
                )

        # ========================================================
        # EMPTY MEMORY
        # ========================================================

        if not sections:

            return (
                "No stored memory is currently available."
            )

        return "\n".join(
            sections
        )

    # ============================================================
    # MEMORY AVAILABILITY
    # ============================================================

    def has_memory(self):

        data = self.memory.summary()

        return bool(
            data.get("memory")
            or data.get("facts")
        )