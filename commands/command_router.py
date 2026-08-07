from commands.memory_commands import MemoryCommands


class CommandRouter:

    def __init__(self):
        self.memory_commands = MemoryCommands()

    def process(self, intent):

        # ------------------------
        # Memory Module
        # ------------------------
        handled, response = self.memory_commands.process(intent)

        if handled:
            return handled, response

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