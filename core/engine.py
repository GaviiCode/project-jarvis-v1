from brain.intent_parser import IntentParser
from providers.provider_manager import ProviderManager
from commands.command_router import CommandRouter
from core.config import Config
from core.logger import Logger

from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.voice_engine import VoiceEngine


class JarvisEngine:
    """
    Central engine of Project JARVIS.

    Input flow:

        Microphone
            ↓
        AudioNormalizer
            ↓
        VoiceActivityDetector
            ↓
        SpeechCapture
            ↓
        Whisper STT
            ↓
        IntentParser
            ↓
        CommandRouter
            ↓
        Memory Context
            ↓
        ProviderManager
            ↓
        Gemini / Ollama
    """

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(self):

        self.config = None
        self.logger = None

        self.provider_manager = None
        self.command_router = None
        self.intent_parser = IntentParser()

        self.voice_engine = None

        self.running = False

    # ============================================================
    # START
    # ============================================================

    def start(self):

        print()
        print("================================")
        print("       PROJECT JARVIS")
        print("================================")
        print()

        self.load_config()
        self.start_logger()

        self.load_provider()
        self.load_commands()

        self.initialize_voice()
        self.initialize_modules()

        self.system_check()
        self.ready()

        self.voice_loop()

    # ============================================================
    # CONFIG
    # ============================================================

    def load_config(self):

        print(
            "[ENGINE] Loading configuration..."
        )

        self.config = Config()

        print(
            "[ENGINE] Configuration loaded."
        )

    # ============================================================
    # LOGGER
    # ============================================================

    def start_logger(self):

        print(
            "[ENGINE] Starting logger..."
        )

        self.logger = Logger()

        print(
            "[ENGINE] Logger ready."
        )

    # ============================================================
    # PROVIDER
    # ============================================================

    def load_provider(self):

        print(
            "[ENGINE] Loading AI providers..."
        )

        self.provider_manager = (
            ProviderManager()
        )

        print(
            f"[PROVIDER] Loaded: "
            f"{self.provider_manager.get_provider_name()}"
        )

    # ============================================================
    # COMMAND SYSTEM
    # ============================================================

    def load_commands(self):

        print(
            "[ENGINE] Loading command router..."
        )

        self.command_router = (
            CommandRouter(
                self.provider_manager
            )
        )

        print(
            "[COMMANDS] Command router loaded."
        )

    # ============================================================
    # VOICE SYSTEM
    # ============================================================

    def initialize_voice(self):

        print()
        print(
            "[VOICE] Initializing voice system..."
        )
        print()

        # --------------------------------------------------------
        # MICROPHONE
        # --------------------------------------------------------

        microphone = (
            MicrophoneManager()
        )

        active = (
            microphone.get_active_microphone()
        )

        if active is None:

            raise RuntimeError(
                "No microphone was found."
            )

        print(
            f"[MIC] Using: {active['name']}"
        )

        # --------------------------------------------------------
        # AUDIO
        # --------------------------------------------------------

        audio = AudioNormalizer(
            microphone
        )

        print(
            "[AUDIO] Audio pipeline ready."
        )

        # --------------------------------------------------------
        # VAD
        # --------------------------------------------------------

        vad = (
            VoiceActivityDetector()
        )

        # --------------------------------------------------------
        # SPEECH CAPTURE
        # --------------------------------------------------------

        capture = SpeechCapture(
            audio,
            vad,
        )

        # --------------------------------------------------------
        # SPEECH TO TEXT
        # --------------------------------------------------------

        stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        # --------------------------------------------------------
        # VOICE ENGINE
        # --------------------------------------------------------

        self.voice_engine = VoiceEngine(
            microphone=microphone,
            audio=audio,
            vad=vad,
            capture=capture,
            stt=stt,
        )

        print()
        print(
            "[VOICE] Voice system ready."
        )

    # ============================================================
    # OTHER MODULES
    # ============================================================

    def initialize_modules(self):

        print()
        print(
            "[ENGINE] Initializing modules..."
        )

        # Future:
        #
        # Vision
        # Automation
        # Wake word
        # TTS
        # GUI
        #
        # Memory is already initialized through
        # MemoryCommands / CommandRouter.

        print(
            "[ENGINE] Modules initialized."
        )

    # ============================================================
    # SYSTEM CHECK
    # ============================================================

    def system_check(self):

        print()
        print(
            "[ENGINE] Running system checks..."
        )

        if self.provider_manager is None:

            raise RuntimeError(
                "ProviderManager is not initialized."
            )

        if self.command_router is None:

            raise RuntimeError(
                "CommandRouter is not initialized."
            )

        if self.voice_engine is None:

            raise RuntimeError(
                "VoiceEngine is not initialized."
            )

        print(
            "[ENGINE] Provider system: OK"
        )

        print(
            "[ENGINE] Command system: OK"
        )

        print(
            "[ENGINE] Voice system: OK"
        )

    # ============================================================
    # READY
    # ============================================================

    def ready(self):

        print()
        print(
            "================================"
        )
        print(
            "       JARVIS IS ONLINE"
        )
        print(
            "================================"
        )
        print()

        print(
            f"[PROVIDER] Active: "
            f"{self.provider_manager.get_provider_name()}"
        )

        print(
            f"[PROVIDER] Model: "
            f"{self.provider_manager.get_model()}"
        )

        print(
            f"[PROVIDER] Mode: "
            f"{self.provider_manager.get_mode()}"
        )

        print()

        print(
            "[MEMORY] Long-term memory: READY"
        )

        print(
            "[VOICE] Voice input: READY"
        )

        print(
            "[VAD] Voice detection: READY"
        )

        print(
            "[STT] Speech recognition: READY"
        )

        print()

    # ============================================================
    # TEXT PROCESSING
    # ============================================================

    def process_message(self, message):

        if message is None:

            return

        message = str(
            message
        ).strip()

        if not message:

            return

        print()
        print(
            "=" * 60
        )

        print(
            f"[JARVIS] Processing: {message}"
        )

        print(
            "=" * 60
        )

        # ========================================================
        # EXIT COMMAND
        # ========================================================

        if message.lower() in (
            "exit",
            "quit",
            "shutdown jarvis",
        ):

            print(
                "[JARVIS] Shutdown command received."
            )

            self.running = False

            return

        # ========================================================
        # INTENT PARSER
        # ========================================================

        intent = (
            self.intent_parser.parse(
                message
            )
        )

        print(
            f"[INTENT] {intent.intent}"
        )

        # ========================================================
        # COMMAND ROUTER
        # ========================================================

        handled, response = (
            self.command_router.process(
                intent
            )
        )

        # ========================================================
        # COMMAND RESPONSE
        # ========================================================

        if handled:

            print()
            print(
                f"[JARVIS] {response}"
            )
            print()

            return

        # ========================================================
        # MEMORY-AWARE AI CHAT
        # ========================================================

        try:

            print(
                "[MEMORY] Building memory context..."
            )

            memory_context = (
                self.command_router.get_memory_context(
                    message
                )
            )

            if memory_context:

                print(
                    "[MEMORY] Memory context attached."
                )

            else:

                print(
                    "[MEMORY] No memory context available."
                )

            # ----------------------------------------------------
            # PROVIDER
            # ----------------------------------------------------

            print(
                f"[PROVIDER] Processing with "
                f"{self.provider_manager.get_provider_name()}..."
            )

            reply = (
                self.provider_manager.chat(
                    message,
                    memory_context=memory_context
                )
            )

            print()
            print(
                "JARVIS >"
            )

            print(
                reply
            )

            print()

        except Exception as error:

            print()
            print(
                f"[ENGINE ERROR] {error}"
            )
            print()

    # ============================================================
    # VOICE CALLBACK
    # ============================================================

    def handle_voice_command(self, text):

        if not text:
            return

        print()
        print(
            "================================"
        )

        print(
            "       JARVIS VOICE COMMAND"
        )

        print(
            "================================"
        )

        print(text)

        print(
            "================================"
        )

        self.process_message(
            text
        )

    # ============================================================
    # VOICE LOOP
    # ============================================================

    def voice_loop(self):

        print()
        print(
            "================================"
        )

        print(
            "       VOICE MODE ACTIVE"
        )

        print(
            "================================"
        )

        print()

        print(
            "Speak to JARVIS."
        )

        print(
            "Say 'exit' or 'quit' to stop."
        )

        print(
            "Press Ctrl+C to stop."
        )

        print()

        self.running = True

        try:

            while self.running:

                text = (
                    self.voice_engine.listen()
                )

                if not text:

                    continue

                self.handle_voice_command(
                    text
                )

        except KeyboardInterrupt:

            print()
            print(
                "[ENGINE] Keyboard interrupt received."
            )

        finally:

            self.running = False

            if self.voice_engine:

                self.voice_engine.stop()

            print()
            print(
                "[JARVIS] System shutting down."
            )

            print(
                "[JARVIS] Goodbye."
            )

    # ============================================================
    # LEGACY TEXT LOOP
    # ============================================================

    def chat_loop(self):

        """
        Legacy terminal text mode.

        Kept for debugging and development.
        """

        print()
        print(
            "[ENGINE] Text mode active."
        )

        print()

        self.running = True

        while self.running:

            try:

                message = input(
                    "You > "
                ).strip()

            except KeyboardInterrupt:

                print()

                break

            if not message:

                continue

            self.process_message(
                message
            )