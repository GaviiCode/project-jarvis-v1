class ProviderCommands:

    def __init__(self, provider_manager):
        self.provider_manager = provider_manager

    def switch_provider(self, provider_name):
        try:
            self.provider_manager.set_provider(provider_name)

            return (
                f"Switched to "
                f"{self.provider_manager.get_provider_name()}."
            )

        except Exception as e:
            return str(e)

    def current_provider(self):
        return (
            "Current provider: "
            f"{self.provider_manager.get_provider_name()}"
        )

    def list_providers(self):
        providers = self.provider_manager.list_providers()

        return "Available providers:\n- " + "\n- ".join(providers)

    def enable_auto_mode(self):
        self.provider_manager.enable_auto_mode()
        return "Automatic provider switching enabled."