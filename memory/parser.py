class MemoryParser:
    """
    Converts natural language into structured memory.
    """

    def parse(self, text):

        text = text.strip()

        # Structured memory
        if " is " in text:

            key, value = text.split(" is ", 1)

            return {
                "type": "structured",
                "key": key.strip(),
                "value": value.strip()
            }

        # Fact memory
        return {
            "type": "fact",
            "text": text
        }