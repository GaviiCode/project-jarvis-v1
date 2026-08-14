import queue
import threading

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

    Voice pipeline:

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
        ProviderManager.stream()
            ↓
        ┌─────────────────────┐
        │                     │
        ↓                     ↓
    GUI callback          TTS queue
                              ↓
                           Piper
                              ↓
                       speech finished
                              ↓
                       microphone resumes

    LLM generation and TTS playback are independent.

    The microphone does NOT restart until the complete
    current TTS queue has finished speaking.
    """

    def __init__(
        self,
        provider_manager=None,
        response_callback=None,
    ):

        print()
        print("=" * 60)
        print("[VOICE] Initializing JARVIS voice assistant...")
        print("=" * 60)

        # ==================================================
        # PROVIDER MANAGER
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

            self.provider_manager = provider_manager

        # ==================================================
        # RESPONSE CALLBACK
        # ==================================================

        self.response_callback = response_callback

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
        # TTS QUEUE
        # ==================================================

        self.tts_queue = queue.Queue()

        self.tts_shutdown = threading.Event()

        self.tts_thread = threading.Thread(
            target=self._tts_worker,
            name="JARVIS-TTS-Worker",
            daemon=True,
        )

        self.tts_thread.start()

        print(
            "[TTS] Background TTS worker started."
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

        self.processing = False

        self.shutdown_requested = False

        print()
        print("=" * 60)
        print("[VOICE] JARVIS voice assistant ready.")
        print("=" * 60)
        print()

    # ======================================================
    # RESPONSE CALLBACK
    # ======================================================

    def set_response_callback(
        self,
        callback,
    ):

        self.response_callback = callback

    # ======================================================
    # EMIT RESPONSE
    # ======================================================

    def _emit_response_chunk(
        self,
        chunk,
    ):

        if not chunk:

            return

        if self.response_callback is None:

            return

        try:

            self.response_callback(
                str(chunk)
            )

        except Exception as e:

            print(
                f"[VOICE CALLBACK ERROR] {e}"
            )

    # ======================================================
    # TTS WORKER
    # ======================================================

    def _tts_worker(self):

        print(
            "[TTS] Worker ready."
        )

        while not self.tts_shutdown.is_set():

            try:

                item = self.tts_queue.get(
                    timeout=0.1
                )

            except queue.Empty:

                continue

            # ------------------------------------------------
            # SHUTDOWN SENTINEL
            # ------------------------------------------------

            if item is None:

                self.tts_queue.task_done()

                break

            text, completion_event = item

            try:

                if text:

                    print()
                    print(
                        f"[TTS] Speaking: {text}"
                    )

                    self.tts.speak(
                        text
                    )

            except Exception as e:

                print(
                    f"[TTS ERROR] {e}"
                )

            finally:

                if completion_event is not None:

                    completion_event.set()

                self.tts_queue.task_done()

        print(
            "[TTS] Worker stopped."
        )

    # ======================================================
    # QUEUE SPEECH
    # ======================================================

    def _queue_speech(
        self,
        text,
        completion_event=None,
    ):

        if not text:

            return

        text = str(
            text
        ).strip()

        if not text:

            return

        try:

            formatted = (
                self.speech_formatter.format(
                    text
                )
            )

        except Exception as e:

            print(
                f"[TTS FORMAT ERROR] {e}"
            )

            formatted = text

        if not formatted:

            return

        self.tts_queue.put(
            (
                formatted,
                completion_event,
            )
        )

    # ======================================================
    # QUEUE RESPONSE SENTENCES
    # ======================================================

    def _queue_response_speech(
        self,
        speech_buffer,
    ):

        queued_text = ""

        remaining = speech_buffer

        while True:

            sentence_end = -1

            # Find the earliest sentence boundary.
            boundaries = (
                ". ",
                "? ",
                "! ",
                ".\n",
                "?\n",
                "!\n",
            )

            for marker in boundaries:

                position = remaining.find(
                    marker
                )

                if position != -1:

                    end_position = (
                        position
                        + len(marker)
                    )

                    if (
                        sentence_end == -1
                        or end_position
                        < sentence_end
                    ):

                        sentence_end = end_position

            # ------------------------------------------------
            # No complete sentence yet.
            # ------------------------------------------------

            if sentence_end == -1:

                # Don't create extremely tiny
                # utterances.
                if len(remaining) < 160:

                    break

                # If the model hasn't generated
                # punctuation, find a safe word boundary.
                split_at = remaining.rfind(
                    " ",
                    0,
                    160,
                )

                if split_at == -1:

                    break

                sentence_end = split_at + 1

            # ------------------------------------------------
            # Extract speech piece.
            # ------------------------------------------------

            speech_piece = (
                remaining[
                    :sentence_end
                ]
            ).strip()

            remaining = (
                remaining[
                    sentence_end:
                ]
            )

            if speech_piece:

                self._queue_speech(
                    speech_piece
                )

                queued_text += (
                    speech_piece
                    + " "
                )

        return remaining

    # ======================================================
    # WAIT FOR ALL SPEECH
    # ======================================================

    def _finish_tts_session(
        self,
    ):

        """
        Add a sentinel item to the TTS queue and wait
        for everything before it to finish.

        This is the critical synchronization step.

        The microphone cannot restart until the previous
        JARVIS response has completely finished speaking.
        """

        completion_event = (
            threading.Event()
        )

        self.tts_queue.put(
            (
                None,
                completion_event,
            )
        )

        completion_event.wait()

    # ======================================================
    # LISTEN
    # ======================================================

    def listen(self):

        print()
        print("=" * 60)
        print("[VOICE] LISTENING")
        print("=" * 60)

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
        print("[STT] Transcribing...")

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
        print("=" * 60)
        print("[YOU]")
        print(text)
        print("=" * 60)

        return text

    # ======================================================
    # PROCESS
    # ======================================================

    def process(
        self,
        message,
    ):

        if not message:

            return None

        message = str(
            message
        ).strip()

        if not message:

            return None

        self.processing = True

        try:

            return self._process_internal(
                message
            )

        finally:

            self.processing = False

    # ======================================================
    # INTERNAL PROCESS
    # ======================================================

    def _process_internal(
        self,
        message,
    ):

        print()
        print("=" * 60)
        print("[JARVIS] Processing")
        print(
            f"[JARVIS] {message}"
        )
        print("=" * 60)

        # ==================================================
        # EXIT
        # ==================================================

        if message.lower() in (
            "exit",
            "quit",
            "goodbye jarvis",
            "shutdown jarvis",
        ):

            response = "Goodbye, sir."

            self._emit_response_chunk(
                response
            )

            self._queue_speech(
                response
            )

            self._finish_tts_session()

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

            handled, command_response = (
                self.command_router.process(
                    intent
                )
            )

        except Exception as e:

            print(
                f"[COMMAND ERROR] {e}"
            )

            handled = False
            command_response = None

        # ==================================================
        # INTERNAL COMMAND
        # ==================================================

        if handled:

            if command_response:

                response = str(
                    command_response
                ).strip()

                self._emit_response_chunk(
                    response
                )

                self._queue_speech(
                    response
                )

                # Wait until the complete command
                # has actually been spoken.
                self._finish_tts_session()

                return response

            return None

        # ==================================================
        # NORMAL AI STREAM
        # ==================================================

        print()
        print(
            "[BRAIN] Streaming response..."
        )

        complete_response = ""

        speech_buffer = ""

        try:

            for chunk in self.provider_manager.stream(
                message
            ):

                if chunk is None:

                    continue

                # ------------------------------------------------
                # NORMALIZE
                # ------------------------------------------------

                if isinstance(
                    chunk,
                    str,
                ):

                    text = chunk

                else:

                    text = getattr(
                        chunk,
                        "text",
                        None,
                    )

                if not text:

                    continue

                text = str(text)

                # ------------------------------------------------
                # GUI STREAM
                # ------------------------------------------------

                complete_response += text

                self._emit_response_chunk(
                    text
                )

                # ------------------------------------------------
                # CONSOLE
                # ------------------------------------------------

                print(
                    text,
                    end="",
                    flush=True,
                )

                # ------------------------------------------------
                # TTS BUFFER
                # ------------------------------------------------

                speech_buffer += text

                # ------------------------------------------------
                # MOVE COMPLETED SENTENCES TO TTS
                # ------------------------------------------------

                speech_buffer = (
                    self._queue_response_speech(
                        speech_buffer
                    )
                )

            print()

        except Exception as e:

            print()
            print(
                "[BRAIN ERROR]"
            )
            print(str(e))

            error_response = (
                "I'm sorry, sir. "
                "I was unable to process that request."
            )

            self._emit_response_chunk(
                error_response
            )

            self._queue_speech(
                error_response
            )

            self._finish_tts_session()

            return error_response

        # ==================================================
        # QUEUE REMAINING TEXT
        # ==================================================

        remaining = speech_buffer.strip()

        if remaining:

            self._queue_speech(
                remaining
            )

        # ==================================================
        # FINAL RESPONSE
        # ==================================================

        response = (
            complete_response.strip()
        )

        if not response:

            print(
                "[BRAIN] Empty response."
            )

            return None

        print()
        print("=" * 60)
        print("[JARVIS] Complete response:")
        print(response)
        print("=" * 60)

        # ==================================================
        # WAIT FOR ALL PIPER AUDIO
        # ==================================================

        print()
        print(
            "[TTS] Waiting for response audio to finish..."
        )

        self._finish_tts_session()

        print(
            "[TTS] Response audio finished."
        )

        return response

    # ======================================================
    # SPEAK
    # ======================================================

    def speak(
        self,
        text,
    ):

        self._queue_speech(
            text
        )

    # ======================================================
    # RUN
    # ======================================================

    def run(self):

        self.running = True

        print()
        print("=" * 60)
        print("              JARVIS VOICE ONLINE")
        print("=" * 60)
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

            self.shutdown()

    # ======================================================
    # STOP
    # ======================================================

    def stop(self):

        """
        Stop microphone activity.

        Used when the user presses the GUI stop button
        or puts JARVIS to sleep.

        The TTS worker itself remains available.
        """

        self.running = False

        print()
        print(
            "[VOICE] Stopping microphone..."
        )

        try:

            self.capture.reset()

        except Exception:

            pass

        try:

            self.tts.stop()

        except Exception:

            pass

        # Clear queued speech so a stopped/sleeping JARVIS
        # doesn't keep speaking old queued responses.

        try:

            while True:

                item = (
                    self.tts_queue.get_nowait()
                )

                self.tts_queue.task_done()

                if item is None:

                    break

        except queue.Empty:

            pass

        print(
            "[VOICE] Microphone stopped."
        )

    # ======================================================
    # SHUTDOWN
    # ======================================================

    def shutdown(self):

        if self.shutdown_requested:

            return

        self.shutdown_requested = True

        self.running = False

        print()
        print(
            "[VOICE] Fully shutting down..."
        )

        try:

            self.capture.reset()

        except Exception:

            pass

        try:

            self.tts.stop()

        except Exception:

            pass

        self.tts_shutdown.set()

        try:

            self.tts_queue.put_nowait(
                None
            )

        except Exception:

            pass

        if (
            self.tts_thread
            and self.tts_thread.is_alive()
        ):

            try:

                self.tts_thread.join(
                    timeout=2.0
                )

            except Exception:

                pass

        print(
            "[VOICE] Voice system fully stopped."
        )