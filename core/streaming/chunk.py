class StreamChunk:
    """
    Universal streaming chunk used by JARVIS.

    Every AI provider converts its native streaming
    response into this format.
    """

    def __init__(
        self,
        text="",
        finished=False,
        provider=None,
        model=None
    ):
        self.text = text
        self.finished = finished
        self.provider = provider
        self.model = model

    def __repr__(self):
        return (
            f"StreamChunk("
            f"text={self.text!r}, "
            f"finished={self.finished}, "
            f"provider={self.provider!r}, "
            f"model={self.model!r}"
            f")"
        )