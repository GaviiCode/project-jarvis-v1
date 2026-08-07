from brain.intent_parser import IntentParser
from providers.provider_manager import ProviderManager
from commands.command_router import CommandRouter
from core.config import Config
from core.logger import Logger


class JarvisEngine:
    """
    The central engine of Project JARVIS.
    """

    def __init__(self):
        self.config = None
        self.logger = None
        self.provider_manager = None
        self.command_router = None
        self.intent_parser = IntentParser()

    def start(self):
        print("[ENGINE] Initializing Jarvis Engine...\n")

        self.load_config()
        self.start_logger()
        self.load_provider()
        self.load_commands()
        self.initialize_modules()
        self.system_check()
        self.ready()
        self.chat_loop()

    def load_config(self):
        self.config = Config()

    def start_logger(self):
        self.logger = Logger()

    def load_provider(self):
        self.provider_manager = ProviderManager()

        print(
            f"[PROVIDER] Loaded: {self.provider_manager.get_provider_name()}"
        )

    def load_commands(self):
        # Pass ProviderManager into the router
        self.command_router = CommandRouter(self.provider_manager)
        print("[COMMANDS] Command router loaded.")

    def initialize_modules(self):
        print("[ENGINE] Initializing modules...")

    def system_check(self):
        print("[ENGINE] Running system checks...")

    def ready(self):
        print(
            f"[PROVIDER] Active Provider: {self.provider_manager.get_provider_name()}"
        )
        print("[JARVIS] System is ONLINE.\n")

    def chat_loop(self):

        while True:

            message = input("You > ").strip()

            if not message:
                continue

            if message.lower() in ["exit", "quit"]:
                print("Goodbye!")
                break

            # Convert text into an Intent
            intent = self.intent_parser.parse(message)

            # Let internal modules try first
            handled, response = self.command_router.process(intent)

            if handled:
                print(f"JARVIS > {response}\n")
                continue

            # Otherwise send to the active AI provider
            try:
                reply = self.provider_manager.chat(message)
                print(f"JARVIS > {reply}\n")

            except Exception as e:
                print(f"[ENGINE ERROR] {e}\n")