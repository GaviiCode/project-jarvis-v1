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
    JARVIS Voice Assistant.

    Pipeline:

        Microphone
            ↓
        Audio
            ↓
        VAD
            ↓
        Speech Capture
            ↓
        Whisper STT
            ↓
        Intent
            ↓
        ProviderManager
            ↓
        LLM STREAM
            ↓
        GUI receives text immediately
            ↓
        Small TTS chunks
            ↓
        Piper synthesis
            ↓
        Ordered playback

    IMPORTANT:

    The LLM does NOT have to finish generating before
    TTS starts.

    As soon as enough useful text is available, it is
    sent to the TTS pipeline.

    The goal is:

        GENERATE → SPEAK
        GENERATE → SPEAK
        GENERATE → SPEAK

    instead of:

        GENERATE EVERYTHING
                ↓
        SPEAK EVERYTHING
    """

    # ======================================================
    # TTS STREAMING SETTINGS
    # ======================================================

    # Minimum amount of text before an early TTS chunk
    # can be released.

    MIN_STREAM_CHARS = 45

    # Target size of an early streaming chunk.

    TARGET_STREAM_CHARS = 60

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
        # PROVIDER
        # ==================================================

        if provider_manager is None:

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
        print(
            "[VOICE] Initializing speech capture..."
        )

        self.capture = SpeechCapture(
            self.audio,
            self.vad,
        )

        # ==================================================
        # STT
        # ==================================================

        print()
        print(
            "[VOICE] Loading speech recognition..."
        )

        self.stt = SpeechToText(
            model_size="base",
            device="cpu",
            compute_type="int8",
        )

        # ==================================================
        # TTS
        # ==================================================

        print()
        print(
            "[VOICE] Loading text-to-speech..."
        )

        self.tts = TextToSpeech(
            provider="offline",
            speed=0.85,
            volume=1.0,
        )

        # ==================================================
        # TTS PIPELINE
        # ==================================================

        self.tts_shutdown = threading.Event()

        # Text waiting to be synthesized.

        self.synthesis_queue = queue.Queue()

        # Audio waiting for ordered playback.

        self.playback_condition = (
            threading.Condition()
        )

        self.pending_audio = {}

        # IDs guarantee that audio plays in the same
        # order that the LLM generated it.

        self.next_speech_id = 0

        self.next_playback_id = 0

        self.playback_finished_id = -1

        # ==================================================
        # SYNTHESIS WORKERS
        # ==================================================

        self.synthesis_workers = []

        # Two workers allow later chunks to be synthesized
        # while an earlier chunk is being prepared.

        for index in range(2):

            worker = threading.Thread(
                target=self._synthesis_worker,
                name=f"JARVIS-TTS-Synthesis-{index}",
                daemon=True,
            )

            worker.start()

            self.synthesis_workers.append(
                worker
            )

        # ==================================================
        # PLAYBACK WORKER
        # ==================================================

        self.playback_thread = threading.Thread(
            target=self._playback_worker,
            name="JARVIS-TTS-Playback",
            daemon=True,
        )

        self.playback_thread.start()

        print(
            "[TTS] Streaming TTS pipeline started."
        )

        # ==================================================
        # FORMATTER
        # ==================================================

        self.speech_formatter = SpeechFormatter()

        # ==================================================
        # COMMAND SYSTEM
        # ==================================================

        print()
        print(
            "[VOICE] Initializing command system..."
        )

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
    # CALLBACK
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
    # TTS SYNTHESIS WORKER
    # ======================================================

    def _synthesis_worker(self):

        print(
            f"[TTS] Synthesis worker ready: "
            f"{threading.current_thread().name}"
        )

        while not self.tts_shutdown.is_set():

            try:

                item = self.synthesis_queue.get(
                    timeout=0.1
                )

            except queue.Empty:

                continue

            if item is None:

                self.synthesis_queue.task_done()

                break

            speech_id, text = item

            audio_file = None

            try:

                print()
                print(
                    f"[TTS] Synthesizing #{speech_id}: "
                    f"{text}"
                )

                audio_file = self.tts.synthesize(
                    text
                )

                with self.playback_condition:

                    self.pending_audio[
                        speech_id
                    ] = audio_file

                    self.playback_condition.notify_all()

            except Exception as e:

                print()
                print(
                    f"[TTS SYNTHESIS ERROR] "
                    f"#{speech_id}: {e}"
                )

                # Even if synthesis fails, mark this
                # ID as completed so later audio doesn't
                # get stuck forever.

                with self.playback_condition:

                    self.pending_audio[
                        speech_id
                    ] = None

                    self.playback_condition.notify_all()

            finally:

                self.synthesis_queue.task_done()

    # ======================================================
    # PLAYBACK WORKER
    # ======================================================

    def _playback_worker(self):

        print(
            "[TTS] Playback worker ready."
        )

        while not self.tts_shutdown.is_set():

            with self.playback_condition:

                while (
                    self.next_playback_id
                    not in self.pending_audio
                    and not self.tts_shutdown.is_set()
                ):

                    self.playback_condition.wait(
                        timeout=0.1
                    )

                if self.tts_shutdown.is_set():

                    break

                current_id = (
                    self.next_playback_id
                )

                audio_file = (
                    self.pending_audio.pop(
                        current_id
                    )
                )

                self.next_playback_id += 1

            # ==================================================
            # PLAY AUDIO
            # ==================================================

            if audio_file:

                try:

                    print()
                    print(
                        f"[TTS] ▶ Playing "
                        f"chunk #{current_id}"
                    )

                    self.tts.play(
                        audio_file
                    )

                except Exception as e:

                    print(
                        f"[TTS PLAYBACK ERROR] "
                        f"#{current_id}: {e}"
                    )

                finally:

                    try:

                        self.tts.cleanup(
                            audio_file
                        )

                    except Exception:
                        pass

            else:

                print(
                    f"[TTS] Chunk #{current_id} "
                    f"contained no audio."
                )

            with self.playback_condition:

                self.playback_finished_id = (
                    current_id
                )

                self.playback_condition.notify_all()

        print(
            "[TTS] Playback worker stopped."
        )

    # ======================================================
    # QUEUE SPEECH
    # ======================================================

    def _queue_speech(
        self,
        text,
    ):

        if not text:
            return None

        text = str(text).strip()

        if not text:
            return None

        # ==================================================
        # FORMAT
        # ==================================================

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
            return None

        # ==================================================
        # ID
        # ==================================================

        speech_id = self.next_speech_id

        self.next_speech_id += 1

        print()
        print(
            f"[TTS] Queueing #{speech_id}: "
            f"{formatted}"
        )

        self.synthesis_queue.put(
            (
                speech_id,
                formatted,
            )
        )

        return speech_id

    # ======================================================
    # STREAMING TTS BUFFER
    # ======================================================

    def _queue_response_speech(
        self,
        speech_buffer,
    ):
        """
        Release text to TTS while the LLM is still
        generating.

        Priority:

        1. Complete sentence
        2. Small natural chunk
        3. Never cut a word

        The old implementation waited for 160 characters.

        That created the large initial delay.

        This implementation starts much earlier.
        """

        remaining = speech_buffer

        while True:

            if not remaining.strip():

                return ""

            # ==================================================
            # 1. LOOK FOR SENTENCE
            # ==================================================

            sentence_end = -1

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

                if position == -1:
                    continue

                end_position = (
                    position + len(marker)
                )

                if (
                    sentence_end == -1
                    or end_position < sentence_end
                ):

                    sentence_end = end_position

            # ==================================================
            # COMPLETE SENTENCE
            # ==================================================

            if sentence_end != -1:

                speech_piece = (
                    remaining[:sentence_end]
                    .strip()
                )

                remaining = (
                    remaining[sentence_end:]
                )

                if speech_piece:

                    self._queue_speech(
                        speech_piece
                    )

                continue

            # ==================================================
            # 2. NOT ENOUGH TEXT YET
            # ==================================================

            clean_text = remaining.strip()

            if len(clean_text) < self.MIN_STREAM_CHARS:

                return remaining

            # ==================================================
            # 3. EARLY STREAMING CHUNK
            # ==================================================

            target = self.TARGET_STREAM_CHARS

            if len(clean_text) < target:

                return remaining

            # ==================================================
            # FIND WORD BOUNDARY
            # ==================================================

            split_at = remaining.rfind(
                " ",
                0,
                target,
            )

            if split_at == -1:

                return remaining

            speech_piece = (
                remaining[:split_at]
                .strip()
            )

            remaining = (
                remaining[split_at:]
            )

            if speech_piece:

                self._queue_speech(
                    speech_piece
                )

            # Continue processing the remainder.

    # ======================================================
    # FINISH TTS SESSION
    # ======================================================

    def _finish_tts_session(
        self,
    ):

        target_id = (
            self.next_speech_id - 1
        )

        if target_id < 0:

            return

        print()
        print(
            f"[TTS] Waiting for final audio "
            f"#{target_id}..."
        )

        with self.playback_condition:

            while (
                self.playback_finished_id
                < target_id
                and not self.tts_shutdown.is_set()
            ):

                self.playback_condition.wait(
                    timeout=0.1
                )

        print(
            "[TTS] Complete response audio finished."
        )

    # ======================================================
    # LISTEN
    # ======================================================

    def listen(self):

        print()
        print("=" * 60)
        print("[VOICE] LISTENING")
        print("=" * 60)

        try:

            speech = self.capture.listen()

        except Exception as e:

            print(
                f"[VOICE ERROR] "
                f"Speech capture failed: {e}"
            )

            raise

        if speech is None:
            return None

        if len(speech) == 0:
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
            return None

        text = str(text).strip()

        if not text:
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

        message = str(message).strip()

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
        print(f"[JARVIS] {message}")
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

                # ==================================================
                # EXTRACT TEXT
                # ==================================================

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

                # ==================================================
                # GUI STREAM
                # ==================================================

                complete_response += text

                self._emit_response_chunk(
                    text
                )

                # ==================================================
                # CONSOLE
                # ==================================================

                print(
                    text,
                    end="",
                    flush=True,
                )

                # ==================================================
                # TTS STREAM
                # ==================================================

                speech_buffer += text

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

            print(
                str(e)
            )

            error_response = (
                "I'm sorry, sir. "
                "I was unable to process "
                "that request."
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
        # FINAL REMAINING TEXT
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
        # WAIT FOR TTS
        # ==================================================

        self._finish_tts_session()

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

        self.running = False

        print()
        print(
            "[VOICE] Stopping microphone..."
        )

        # ==================================================
        # RESET CAPTURE
        # ==================================================

        try:

            self.capture.reset()

        except Exception:
            pass

        # ==================================================
        # CLEAR SYNTHESIS QUEUE
        # ==================================================

        try:

            while True:

                item = (
                    self.synthesis_queue.get_nowait()
                )

                self.synthesis_queue.task_done()

        except queue.Empty:
            pass

        # ==================================================
        # CLEAR PENDING AUDIO
        # ==================================================

        with self.playback_condition:

            files = list(
                self.pending_audio.values()
            )

            self.pending_audio.clear()

            self.playback_condition.notify_all()

        for audio_file in files:

            if audio_file:

                try:

                    self.tts.cleanup(
                        audio_file
                    )

                except Exception:
                    pass

        # ==================================================
        # STOP TTS
        # ==================================================

        try:

            self.tts.stop()

        except Exception:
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

        # ==================================================
        # RESET CAPTURE
        # ==================================================

        try:

            self.capture.reset()

        except Exception:
            pass

        # ==================================================
        # SHUTDOWN TTS
        # ==================================================

        self.tts_shutdown.set()

        # ==================================================
        # WAKE PLAYBACK
        # ==================================================

        with self.playback_condition:

            self.playback_condition.notify_all()

        # ==================================================
        # WAKE SYNTHESIS WORKERS
        # ==================================================

        for _ in self.synthesis_workers:

            try:

                self.synthesis_queue.put_nowait(
                    None
                )

            except Exception:
                pass

        # ==================================================
        # JOIN SYNTHESIS WORKERS
        # ==================================================

        for worker in self.synthesis_workers:

            if worker.is_alive():

                worker.join(
                    timeout=1.0
                )

        # ==================================================
        # JOIN PLAYBACK
        # ==================================================

        if self.playback_thread.is_alive():

            self.playback_thread.join(
                timeout=1.0
            )

        # ==================================================
        # CLEANUP AUDIO
        # ==================================================

        with self.playback_condition:

            files = list(
                self.pending_audio.values()
            )

            self.pending_audio.clear()

        for audio_file in files:

            if audio_file:

                try:

                    self.tts.cleanup(
                        audio_file
                    )

                except Exception:
                    pass

        # ==================================================
        # STOP TTS
        # ==================================================

        try:

            self.tts.stop()

        except Exception:
            pass

        print(
            "[VOICE] Voice system fully stopped."
        )