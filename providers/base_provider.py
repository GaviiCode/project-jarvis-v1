from abc import ABC, abstractmethod


class BaseProvider(ABC):
    """
    Base class for all AI providers.
    """

    @abstractmethod
    def chat(self, message: str) -> str:
        pass

    @abstractmethod
    def get_name(self) -> str:
        pass