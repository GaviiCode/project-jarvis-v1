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

        provider = self.provider_manager.get_provider()

        print(f"[PROVIDER] Loaded: {provider.get_name()}")

    def load_commands(self):
        self.command_router = CommandRouter()
        print("[COMMANDS] Command router loaded.")

    def initialize_modules(self):
        print("[ENGINE] Initializing modules...")

    def system_check(self):
        print("[ENGINE] Running system checks...")

    def ready(self):
        provider = self.config.get("provider")

        print(f"\n[PROVIDER] Active Provider: {provider}")
        print("[JARVIS] System is ONLINE.\n")

    def chat_loop(self):

        provider = self.provider_manager.get_provider()

        while True:

            message = input("You > ")

            if message.lower() in ["exit", "quit"]:
                print("Goodbye!")
                break

            intent = self.intent_parser.parse(message)

            handled, response = self.command_router.process(intent)

            if handled:
                print(f"JARVIS > {response}\n")
                continue

            reply = provider.chat(message)

            print(f"JARVIS > {reply}\n")