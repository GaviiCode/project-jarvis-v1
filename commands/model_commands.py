class ModelCommands:

    def __init__(self, model_manager):

        self.model_manager = model_manager

    # ----------------------------
    # Current Model
    # ----------------------------

    def current_model(self):

        info = self.model_manager.get_model_info()

        return (
            f"Current provider: {info['provider']}\n"
            f"Current model: {info['model']}"
        )

    # ----------------------------
    # List Current Provider Models
    # ----------------------------

    def list_models(self):

        models = self.model_manager.list_models()

        provider = (
            self.model_manager.get_current_provider()
        )

        if not models:

            return f"No models found for {provider}."

        result = f"{provider} models:\n"

        for model in models:

            result += f"- {model}\n"

        return result.rstrip()

    # ----------------------------
    # List All Provider Models
    # ----------------------------

    def list_all_models(self):

        all_models = (
            self.model_manager.list_all_models()
        )

        result = []

        for provider, models in all_models.items():

            result.append(
                f"{provider.capitalize()}:"
            )

            if models:

                for model in models:

                    result.append(
                        f"- {model}"
                    )

            else:

                result.append(
                    "- No models available"
                )

            result.append("")

        return "\n".join(result).rstrip()

    # ----------------------------
    # Change Model
    # ----------------------------

    def switch_model(self, model_name):

        try:

            self.model_manager.set_model(model_name)

            provider = (
                self.model_manager.get_current_provider()
            )

            return (
                f"Switched {provider} model to: "
                f"{model_name}"
            )

        except Exception as e:

            return f"Failed to switch model: {e}"