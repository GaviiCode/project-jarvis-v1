from abc import ABC, abstractmethod


class BaseProvider(ABC):
    """
    Base interface for every JARVIS AI provider.

    Providers may use completely different APIs internally,
    but JARVIS communicates with all of them through this
    common interface.
    """

    # ==================================================
    # Normal Chat
    # ==================================================

    @abstractmethod
    def chat(
        self,
        message: str
    ) -> str:
        pass

    # ==================================================
    # Universal Streaming
    # ==================================================

    @abstractmethod
    def stream(
        self,
        message: str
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