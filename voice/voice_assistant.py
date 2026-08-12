from voice.microphone import MicrophoneManager
from voice.audio import AudioNormalizer
from voice.vad import VoiceActivityDetector
from voice.speech_capture import SpeechCapture
from voice.stt import SpeechToText
from voice.tts_engine import TextToSpeech
from voice.speech_formatter import SpeechFormatter

from providers.provider_manager import ProviderManager
from brain.intent_parser import IntentParser
from commands.command_router import CommandRouter


class VoiceAssistant:
    """
    Complete JARVIS voice interface.

    Microphone
        ↓
    AudioNormalizer
        ↓
    Silero VAD
        ↓
    SpeechCapture
        ↓
    Whisper STT
        ↓
    IntentParser / CommandRouter
        ↓
    ProviderManager
        ↓
    SpeechFormatter
        ↓
    Piper TTS
    """

    def __init__(self):

        print("[VOICE] Initializing voice assistant...")

        # ==================================================
        # MICROPHONE
        # ==================================================

        self.microphone = MicrophoneManager()

        active = self.microphone.get_active_microphone()

        if active is None:
            raise RuntimeError("No microphone found.")

        print(
            f"[MIC] Using: {active['name']}"
        )

        # ==================================================
        # AUDIO
        # ==================================================

        self.audio = AudioNormalizer(
            self.microphone
        )

        print("[AUDIO] Audio pipeline ready.")

        # ==================================================
        # VAD
        # ==================================================

        self.vad = VoiceActivityDetector()

        # ==================================================
        # SPEECH CAPTURE
        # ==================================================

        self.capture = SpeechCapture(
            self.audio,
            self.vad,
        )

        # ==================================================
        # STT
        # ==================================================

        self.stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        # ==================================================
        # TTS
        # ==================================================

        self.tts = TextToSpeech(
            provider="offline",
            speed=0.85,
            volume=1.0,
        )

        # ==================================================
        # SPEECH FORMATTER
        # ==================================================

        self.speech_formatter = SpeechFormatter()

        # ==================================================
        # JARVIS BRAIN
        # ==================================================

        print("[BRAIN] Initializing ProviderManager...")

        self.provider_manager = ProviderManager()

        # ==================================================
        # COMMAND SYSTEM
        # ==================================================

        self.intent_parser = IntentParser()

        self.command_router = CommandRouter(
            self.provider_manager
        )

        # ==================================================
        # STATE
        # ==================================================

        self.running = False

        print()
        print("[VOICE] Voice assistant initialized.")

    # ======================================================
    # LISTEN
    # ======================================================

    def listen(self):

        print()
        print("[VOICE] Waiting for speech...")

        speech = self.capture.listen()

        if speech is None:
            return None

        if len(speech) == 0:
            return None

        print(
            f"[VOICE] Captured "
            f"{len(speech)} samples "
            f"({len(speech) / 16000:.2f} seconds)"
        )

        # --------------------------------------------------
        # STT
        # --------------------------------------------------

        print("[STT] Transcribing...")

        text = self.stt.transcribe(
            speech
        )

        if not text:
            return None

        text = text.strip()

        if not text:
            return None

        print()
        print("================================")
        print(f"[YOU] {text}")
        print("================================")

        return text

    # ======================================================
    # PROCESS COMMAND
    # ======================================================

    def process(self, message):

        if not message:
            return

        # --------------------------------------------------
        # EXIT
        # --------------------------------------------------

        if message.lower().strip() in [
            "exit",
            "quit",
            "goodbye jarvis",
            "shutdown jarvis",
        ]:

            print(
                "[JARVIS] Shutdown requested."
            )

            self.speak(
                "Goodbye, sir."
            )

            self.running = False

            return

        # --------------------------------------------------
        # INTENT
        # --------------------------------------------------

        intent = self.intent_parser.parse(
            message
        )

        # --------------------------------------------------
        # INTERNAL COMMANDS
        # --------------------------------------------------

        try:

            handled, response = (
                self.command_router.process(
                    intent
                )
            )

        except Exception as e:

            print(
                f"[COMMAND ERROR] {e}"
            )

            handled = False
            response = None

        if handled:

            if response:

                print()
                print(
                    f"[JARVIS COMMAND] "
                    f"{response}"
                )

                self.speak(
                    response
                )

            return

        # --------------------------------------------------
        # AI PROVIDER
        # --------------------------------------------------

        print()
        print("[BRAIN] Thinking...")

        try:

            response = (
                self.provider_manager.chat(
                    message
                )
            )

        except Exception as e:

            print(
                f"[BRAIN ERROR] {e}"
            )

            self.speak(
                "I'm sorry, sir. "
                "I was unable to process that request."
            )

            return

        if not response:
            print(
                "[BRAIN] Empty response."
            )
            return

        response = str(
            response
        ).strip()

        # --------------------------------------------------
        # DISPLAY
        # --------------------------------------------------

        print()
        print("================================")
        print("[JARVIS]")
        print(response)
        print("================================")

        # --------------------------------------------------
        # FORMAT FOR SPEECH
        # --------------------------------------------------

        spoken_response = (
            self.speech_formatter.format(
                response
            )
        )

        if not spoken_response:

            print(
                "[TTS] Nothing speakable."
            )

            return

        # --------------------------------------------------
        # SPEAK
        # --------------------------------------------------

        self.speak(
            spoken_response
        )

    # ======================================================
    # SPEAK
    # ======================================================

    def speak(self, text):

        if not text:
            return

        print()
        print(
            f"[TTS] {text}"
        )

        try:

            self.tts.speak(
                text
            )

        except Exception as e:

            print(
                f"[TTS ERROR] {e}"
            )

    # ======================================================
    # RUN
    # ======================================================

    def run(self):

        self.running = True

        print()
        print("================================")
        print("       JARVIS VOICE ONLINE")
        print("================================")
        print()
        print("Speak normally.")
        print("Say 'exit' to shut down.")
        print("Press Ctrl+C to stop.")
        print()

        try:

            while self.running:

                message = self.listen()

                if not message:
                    continue

                self.process(
                    message
                )

        except KeyboardInterrupt:

            print()
            print(
                "[VOICE] Interrupted."
            )

        finally:

            self.stop()

    # ======================================================
    # STOP
    # ======================================================

    def stop(self):

        if not self.running:
            return

        self.running = False

        print(
            "[VOICE] Stopping..."
        )

        try:

            self.tts.stop()

        except Exception:
            pass

        try:

            self.capture.reset()

        except Exception:
            pass

        print(
            "[VOICE] Voice assistant stopped."
        )