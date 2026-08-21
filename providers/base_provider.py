from abc import ABC, abstractmethod


class BaseProvider(ABC):
    """
    Base interface for every JARVIS AI provider.

    Providers may use completely different APIs internally,
    but JARVIS communicates with all of them through this
    common interface.

    IMPORTANT:

    system_prompt (personality + memory context) is passed
    SEPARATELY from the user's message wherever the underlying
    API supports a real system-instruction concept (Gemini's
    system_instruction, Ollama's "system" role, etc).

    Concatenating everything into one big user-turn string
    dilutes how much authority the model gives the persona/
    memory instructions, especially as memory context grows.
    Each provider decides how best to apply system_prompt using
    its own API's actual mechanism for it.
    """

    # ==================================================
    # Normal Chat
    # ==================================================

    @abstractmethod
    def chat(
        self,
        message: str,
        system_prompt: str = None,
    ) -> str:
        pass

    # ==================================================
    # Universal Streaming
    # ==================================================

    @abstractmethod
    def stream(
        self,
        message: str,
        system_prompt: str = None,
    ):
        """
        Yield JARVIS StreamChunk objects.

        Every provider must convert its native streaming
        format into the universal JARVIS format.
        """
        pass

    # ==================================================
    # Provider Information
    # ==================================================

    @abstractmethod
    def get_name(
        self
    ) -> str:
        pass

    # ==================================================
    # Model
    # ==================================================

    @abstractmethod
    def get_model(
        self
    ) -> str:
        pass

    @abstractmethod
    def set_model(
        self,
        model: str
    ):
        pass

    # ==================================================
    # Model Discovery
    # ==================================================

    @abstractmethod
    def list_models(
        self
    ) -> list:
        pass

    @abstractmethod
    def model_exists(
        self,
        model_name: str
    ) -> bool:
        pass