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
    JARVIS Voice Interface.

    Pipeline:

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
        IntentParser
            ↓
        CommandRouter
            ↓
        ProviderManager
            ↓
        SpeechFormatter
            ↓
        Piper TTS

    The ProviderManager can be supplied externally so
    the API, GUI and voice system all use the same
    JARVIS brain.
    """

    def __init__(
        self,
        provider_manager=None,
    ):

        print()
        print("============================================================")
        print("[VOICE] Initializing JARVIS voice assistant...")
        print("============================================================")

        # ==================================================
        # SHARED PROVIDER MANAGER
        # ==================================================

        if provider_manager is None:

            print(
                "[VOICE] No ProviderManager supplied."
            )

            print(
                "[VOICE] Creating standalone ProviderManager."
            )

            self.provider_manager = ProviderManager()

        else:

            print(
                "[VOICE] Using shared ProviderManager."
            )

            self.provider_manager = (
                provider_manager
            )

        # ==================================================
        # MICROPHONE
        # ==================================================

        print()
        print("[VOICE] Initializing microphone...")

        self.microphone = MicrophoneManager()

        active = (
            self.microphone.get_active_microphone()
        )

        if active is None:

            raise RuntimeError(
                "No microphone found."
            )

        print(
            f"[MIC] Using: {active['name']}"
        )

        # ==================================================
        # AUDIO
        # ==================================================

        print()
        print("[VOICE] Initializing audio pipeline...")

        self.audio = AudioNormalizer(
            self.microphone
        )

        print(
            "[AUDIO] Audio pipeline ready."
        )

        # ==================================================
        # VAD
        # ==================================================

        print()
        print("[VOICE] Initializing VAD...")

        self.vad = VoiceActivityDetector()

        # ==================================================
        # SPEECH CAPTURE
        # ==================================================

        print()
        print("[VOICE] Initializing speech capture...")

        self.capture = SpeechCapture(
            self.audio,
            self.vad,
        )

        # ==================================================
        # STT
        # ==================================================

        print()
        print("[VOICE] Loading speech recognition...")

        self.stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        # ==================================================
        # TTS
        # ==================================================

        print()
        print("[VOICE] Loading text-to-speech...")

        self.tts = TextToSpeech(
            provider="offline",
            speed=0.85,
            volume=1.0,
        )

        # ==================================================
        # SPEECH FORMATTER
        # ==================================================

        self.speech_formatter = (
            SpeechFormatter()
        )

        # ==================================================
        # COMMAND SYSTEM
        # ==================================================

        print()
        print("[VOICE] Initializing command system...")

        self.intent_parser = IntentParser()

        self.command_router = CommandRouter(
            self.provider_manager
        )

        # ==================================================
        # STATE
        # ==================================================

        self.running = False

        print()
        print("============================================================")
        print("[VOICE] JARVIS voice assistant ready.")
        print("============================================================")
        print()

    # ======================================================
    # LISTEN
    # ======================================================

    def listen(self):

        print()
        print("============================================================")
        print("[VOICE] LISTENING")
        print("============================================================")
        print(
            "[VOICE] Speak now..."
        )

        try:

            speech = self.capture.listen()

        except Exception as e:

            print(
                f"[VOICE ERROR] Speech capture failed: {e}"
            )

            raise

        if speech is None:

            print(
                "[VOICE] Speech capture returned None."
            )

            return None

        if len(speech) == 0:

            print(
                "[VOICE] Speech capture returned empty audio."
            )

            return None

        print(
            f"[VOICE] Captured "
            f"{len(speech)} samples "
            f"({len(speech) / 16000:.2f} seconds)"
        )

        # ==================================================
        # STT
        # ==================================================

        print()
        print(
            "[STT] Transcribing..."
        )

        try:

            text = self.stt.transcribe(
                speech
            )

        except Exception as e:

            print(
                f"[STT ERROR] {e}"
            )

            raise

        if text is None:

            print(
                "[STT] No transcription returned."
            )

            return None

        text = str(
            text
        ).strip()

        if not text:

            print(
                "[STT] Empty transcription."
            )

            return None

        print()
        print("============================================================")
        print("[YOU]")
        print(text)
        print("============================================================")

        return text

    # ======================================================
    # PROCESS
    # ======================================================

    def process(self, message):

        if not message:

            return None

        message = str(
            message
        ).strip()

        if not message:

            return None

        print()
        print("============================================================")
        print("[JARVIS] Processing")
        print(f"[JARVIS] {message}")
        print("============================================================")

        # ==================================================
        # EXIT
        # ==================================================

        if message.lower() in (
            "exit",
            "quit",
            "goodbye jarvis",
            "shutdown jarvis",
        ):

            print(
                "[JARVIS] Shutdown requested."
            )

            response = "Goodbye, sir."

            self.speak(
                response
            )

            self.running = False

            return response

        # ==================================================
        # INTENT
        # ==================================================

        intent = self.intent_parser.parse(
            message
        )

        print(
            f"[INTENT] {intent.intent}"
        )

        # ==================================================
        # COMMAND ROUTER
        # ==================================================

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

        # ==================================================
        # INTERNAL COMMAND
        # ==================================================

        if handled:

            if response:

                response = str(
                    response
                ).strip()

                print()
                print(
                    "[JARVIS COMMAND]"
                )
                print(
                    response
                )

                self.speak(
                    response
                )

                return response

            return None

        # ==================================================
        # NORMAL AI CHAT
        # ==================================================

        print()
        print(
            "[BRAIN] Thinking..."
        )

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

            response = (
                "I'm sorry, sir. "
                "I was unable to process that request."
            )

            self.speak(
                response
            )

            return response

        if response is None:

            print(
                "[BRAIN] Empty response."
            )

            return None

        response = str(
            response
        ).strip()

        if not response:

            return None

        # ==================================================
        # DISPLAY
        # ==================================================

        print()
        print("============================================================")
        print("[JARVIS]")
        print(response)
        print("============================================================")

        # ==================================================
        # FORMAT FOR SPEECH
        # ==================================================

        spoken_response = (
            self.speech_formatter.format(
                response
            )
        )

        if spoken_response:

            self.speak(
                spoken_response
            )

        return response

    # ======================================================
    # SPEAK
    # ======================================================

    def speak(self, text):

        if not text:

            return

        print()
        print(
            f"[TTS] Speaking: {text}"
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
        print("============================================================")
        print("              JARVIS VOICE ONLINE")
        print("============================================================")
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

            # Still reset the capture system even if
            # run() was never started.
            try:

                self.capture.reset()

            except Exception:

                pass

            return

        self.running = False

        print()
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