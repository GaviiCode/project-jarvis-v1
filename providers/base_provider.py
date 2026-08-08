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

    @abstractmethod
    def get_model(self) -> str:
        pass

    @abstractmethod
    def set_model(self, model: str):
        pass

    @abstractmethod
    def list_models(self) -> list:
        pass

    @abstractmethod
    def model_exists(self, model_name: str) -> bool:
        pass