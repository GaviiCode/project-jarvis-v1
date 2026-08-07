from commands.memory_commands import MemoryCommands
from commands.provider_commands import ProviderCommands


class CommandRouter:

    def __init__(self, provider_manager):

        self.memory_commands = MemoryCommands()
        self.provider_commands = ProviderCommands(provider_manager)

    def process(self, intent):

        # ------------------------
        # Memory Module
        # ------------------------

        handled, response = self.memory_commands.process(intent)

        if handled:
            return handled, response

        # ------------------------
        # Provider Module
        # ------------------------

        if intent.intent == "switch_provider":

            provider = intent.entities["provider"]

            return (
                True,
                self.provider_commands.switch_provider(provider)
            )

        if intent.intent == "current_provider":

            return (
                True,
                self.provider_commands.current_provider()
            )

        if intent.intent == "list_providers":

            return (
                True,
                self.provider_commands.list_providers()
            )

        if intent.intent == "auto_provider":

            return (
                True,
                self.provider_commands.enable_auto_mode()
            )

        # ------------------------
        # Future Modules
        # ------------------------

        # handled, response = self.system_commands.process(intent)
        # if handled:
        #     return handled, response

        # handled, response = self.browser_commands.process(intent)
        # if handled:
        #     return handled, response

        # handled, response = self.spotify_commands.process(intent)
        # if handled:
        #     return handled, response

        return False, None