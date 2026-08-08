from core.config import Config


class ModelManager:

    def __init__(self, provider_manager):

        self.config = Config()
        self.provider_manager = provider_manager

        print("[MODEL] Model Manager initialized.")

    # ==================================================
    # Current Model
    # ==================================================

    def get_current_model(self):

        provider = self.provider_manager.get_provider()

        return provider.get_model()

    # ==================================================
    # Current Provider
    # ==================================================

    def get_current_provider(self):

        return self.provider_manager.get_provider_name()

    # ==================================================
    # Model Information
    # ==================================================

    def get_model_info(self):

        provider = self.provider_manager.get_provider()

        return {
            "provider": provider.get_name(),
            "model": provider.get_model()
        }

    # ==================================================
    # List Current Provider Models
    # ==================================================

    def list_models(self):

        provider = self.provider_manager.get_provider()

        return provider.list_models()

    # ==================================================
    # List All Provider Models
    # ==================================================

    def list_all_models(self):

        result = {}

        for name, provider in self.provider_manager.providers.items():

            try:

                models = provider.list_models()

                result[name] = models

            except Exception as e:

                print(
                    f"[MODEL] Failed to list models "
                    f"for {name}: {e}"
                )

                result[name] = []

        return result

    # ==================================================
    # Check If Model Exists
    # ==================================================

    def model_exists(self, model_name):

        provider = self.provider_manager.get_provider()

        return provider.model_exists(model_name)

    # ==================================================
    # Change Model
    # ==================================================

    def set_model(self, model_name):

        if not model_name:
            raise ValueError(
                "Model name cannot be empty."
            )

        provider = self.provider_manager.get_provider()

        if not provider.model_exists(model_name):

            raise ValueError(
                f"Model '{model_name}' is not available "
                f"for {provider.get_name()}."
            )

        provider.set_model(model_name)

        print(
            f"[MODEL] {provider.get_name()} "
            f"model changed to: {model_name}"
        )