import queue
import re
import threading
import time
import wave

import numpy as np
import sounddevice as sd
import winsound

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
        CommandRouter / ProviderManager
            ↓
        LLM STREAM
            ↓
        GUI callback
            ↓
        FAST TTS STREAM
            ↓
        Piper
            ↓
        Ordered playback

    INTERRUPTION:

        While JARVIS is speaking, a separate short-lived
        microphone listener watches for deliberate commands.

        "Jarvis"
        "Stop"
        "Jarvis stop"
        "Stop Jarvis"

        immediately stop playback.

    Normal/long speech is ignored.
    """

    # ======================================================
    # FAST TTS
    # ======================================================

    FIRST_TTS_WORDS = 4
    MIN_FIRST_TTS_WORDS = 3

    FOLLOWUP_MIN_WORDS = 8
    FOLLOWUP_TARGET_WORDS = 12

    # ======================================================
    # INTERRUPTION
    # ======================================================

    INTERRUPT_WORDS = {
        "jarvis",
        "stop",
    }

    MAX_INTERRUPT_WORDS = 5

    INTERRUPT_SAMPLE_RATE = 16000
    INTERRUPT_CHANNELS = 1
    INTERRUPT_BLOCK_SIZE = 512

    # Whisper gets a small rolling amount of audio.
    INTERRUPT_TRANSCRIBE_SECONDS = 0.60

    # Give the speaker/microphone a tiny settling period.
    INTERRUPT_START_DELAY = 0.35

    # ======================================================
    # INIT
    # ======================================================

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
        # CALLBACK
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

        self.active_microphone = active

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

        self.speech_formatter = SpeechFormatter()

        # ==================================================
        # TTS THREAD CONTROL
        # ==================================================

        self.tts_shutdown = threading.Event()

        self.synthesis_queue = queue.Queue()

        self.playback_condition = (
            threading.Condition()
        )

        self.pending_audio = {}

        # ==================================================
        # AUDIO ORDER
        # ==================================================

        self.next_speech_id = 0

        self.next_playback_id = 0

        self.playback_finished_id = -1

        # ==================================================
        # RESPONSE STATE
        # ==================================================

        self.running = False

        self.processing = False

        self.shutdown_requested = False

        self.speaking = threading.Event()

        # Set when user says "Jarvis" / "stop".
        self.interrupt_event = threading.Event()

        # Prevent additional generated chunks from entering TTS.
        self.response_cancelled = threading.Event()

        # ==================================================
        # INTERRUPTION LISTENER
        # ==================================================

        self.interrupt_listener_stop = (
            threading.Event()
        )

        self.interrupt_thread = None

        # ==================================================
        # STREAMING STATE
        # ==================================================

        self.stream_tts_started = False

        # ==================================================
        # SYNTHESIS WORKERS
        # ==================================================

        self.synthesis_workers = []

        for index in range(2):

            worker = threading.Thread(
                target=self._synthesis_worker,
                name=(
                    f"JARVIS-TTS-Synthesis-{index}"
                ),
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
        # READY
        # ==================================================

        print()
        print("=" * 60)
        print(
            "[VOICE] JARVIS voice assistant ready."
        )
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
    # GUI RESPONSE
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

        except Exception as error:

            print(
                f"[VOICE CALLBACK ERROR] "
                f"{error}"
            )

    # ======================================================
    # INTERRUPTION COMMAND FILTER
    # ======================================================

    @classmethod
    def _is_interrupt_command(
        cls,
        text,
    ):
        """
        Only accept short interruption commands.

        ACCEPT:

            jarvis
            stop
            jarvis stop
            stop jarvis

        REJECT:

            "hey jarvis can you tell me..."
            "I was talking about Jarvis..."
            long/random conversations
        """

        if not text:
            return False

        text = str(text).lower().strip()

        text = re.sub(
            r"[^a-zA-Z0-9\s]",
            " ",
            text,
        )

        text = re.sub(
            r"\s+",
            " ",
            text,
        ).strip()

        if not text:
            return False

        words = text.split()

        if len(words) > cls.MAX_INTERRUPT_WORDS:
            return False

        return any(
            word in cls.INTERRUPT_WORDS
            for word in words
        )

    # ======================================================
    # MICROPHONE DEVICE
    # ======================================================

    def _get_interrupt_device(self):

        active = self.active_microphone

        if not isinstance(
            active,
            dict,
        ):

            return None

        if "index" in active:

            return active["index"]

        if "device" in active:

            return active["device"]

        return None

    # ======================================================
    # INTERRUPTION LISTENER
    # ======================================================

    def _interrupt_listener_worker(
        self,
    ):

        print(
            "[INTERRUPT] Listener started."
        )

        audio_buffer = []

        started_at = (
            time.monotonic()
        )

        last_transcription = (
            time.monotonic()
        )

        device = (
            self._get_interrupt_device()
        )

        def callback(
            indata,
            frames,
            callback_time,
            status,
        ):

            if (
                self.interrupt_listener_stop
                .is_set()
            ):

                raise sd.CallbackStop

            audio_buffer.append(
                np.asarray(
                    indata[:, 0],
                    dtype=np.float32,
                ).copy()
            )

        try:

            with sd.InputStream(
                samplerate=(
                    self.INTERRUPT_SAMPLE_RATE
                ),
                channels=(
                    self.INTERRUPT_CHANNELS
                ),
                dtype="float32",
                blocksize=(
                    self.INTERRUPT_BLOCK_SIZE
                ),
                device=device,
                callback=callback,
            ):

                while (
                    not self.interrupt_listener_stop
                    .is_set()
                    and not self.tts_shutdown.is_set()
                    and not self.interrupt_event.is_set()
                ):

                    time.sleep(0.05)

                    # Give audio playback time to begin.
                    if (
                        time.monotonic()
                        - started_at
                        < self.INTERRUPT_START_DELAY
                    ):

                        continue

                    # Don't transcribe constantly.
                    if (
                        time.monotonic()
                        - last_transcription
                        < self.INTERRUPT_TRANSCRIBE_SECONDS
                    ):

                        continue

                    if not audio_buffer:

                        continue

                    samples = np.concatenate(
                        audio_buffer
                    )

                    audio_buffer.clear()

                    last_transcription = (
                        time.monotonic()
                    )

                    # Too little audio.
                    if len(samples) < 2400:

                        continue

                    try:

                        text = (
                            self.stt.transcribe(
                                samples
                            )
                        )

                    except Exception as error:

                        print(
                            "[INTERRUPT STT ERROR] "
                            f"{error}"
                        )

                        continue

                    if not text:

                        continue

                    text = (
                        str(text)
                        .strip()
                    )

                    print(
                        f"[INTERRUPT] Heard: "
                        f"{text}"
                    )

                    if self._is_interrupt_command(
                        text
                    ):

                        print()
                        print(
                            "=" * 60
                        )
                        print(
                            "[INTERRUPT] "
                            "🛑 INTERRUPTION DETECTED"
                        )
                        print(
                            "=" * 60
                        )

                        self.interrupt_event.set()

                        self.response_cancelled.set()

                        # Immediately kill current Windows audio.
                        self._stop_audio_now()

                        break

        except Exception as error:

            print(
                "[INTERRUPT] Listener error: "
                f"{error}"
            )

        finally:

            print(
                "[INTERRUPT] Listener exited."
            )

    # ======================================================
    # START INTERRUPTION LISTENER
    # ======================================================

    def _start_interrupt_listener(
        self,
    ):

        if (
            self.interrupt_thread
            and self.interrupt_thread.is_alive()
        ):

            return

        self.interrupt_event.clear()

        self.interrupt_listener_stop.clear()

        self.interrupt_thread = (
            threading.Thread(
                target=(
                    self._interrupt_listener_worker
                ),
                name="JARVIS-Interrupt-Listener",
                daemon=True,
            )
        )

        self.interrupt_thread.start()

    # ======================================================
    # STOP INTERRUPTION LISTENER
    # ======================================================

    def _stop_interrupt_listener(
        self,
    ):

        self.interrupt_listener_stop.set()

        thread = self.interrupt_thread

        if (
            thread
            and thread.is_alive()
        ):

            thread.join(
                timeout=0.5
            )

        self.interrupt_thread = None

    # ======================================================
    # IMMEDIATE AUDIO STOP
    # ======================================================

    def _stop_audio_now(
        self,
    ):

        try:

            winsound.PlaySound(
                None,
                winsound.SND_PURGE,
            )

        except Exception as error:

            print(
                "[TTS] Audio stop warning: "
                f"{error}"
            )

        # TextToSpeech.stop() is also called in case a
        # future provider implements its own stop mechanism.

        try:

            self.tts.stop()

        except Exception:

            pass

    # ======================================================
    # CLEAR TTS QUEUES
    # ======================================================

    def _clear_tts_queues(
        self,
    ):

        # --------------------------------------------------
        # SYNTHESIS QUEUE
        # --------------------------------------------------

        while True:

            try:

                self.synthesis_queue.get_nowait()

                self.synthesis_queue.task_done()

            except queue.Empty:

                break

        # --------------------------------------------------
        # PENDING AUDIO
        # --------------------------------------------------

        with self.playback_condition:

            files = list(
                self.pending_audio.values()
            )

            self.pending_audio.clear()

            self.playback_condition.notify_all()

        # --------------------------------------------------
        # CLEANUP
        # --------------------------------------------------

        for audio_file in files:

            if not audio_file:

                continue

            try:

                self.tts.cleanup(
                    audio_file
                )

            except Exception:

                pass

    # ======================================================
    # HANDLE INTERRUPTION
    # ======================================================

    def _handle_interruption(
        self,
    ):

        if not self.interrupt_event.is_set():

            return False

        print()
        print("=" * 60)
        print(
            "[VOICE] JARVIS RESPONSE INTERRUPTED"
        )
        print("=" * 60)

        self.response_cancelled.set()

        # Stop speaker immediately.
        self._stop_audio_now()

        # Stop microphone interruption worker.
        self._stop_interrupt_listener()

        # Throw away future audio.
        self._clear_tts_queues()

        self.speaking.clear()

        with self.playback_condition:

            self.playback_finished_id = (
                self.next_speech_id - 1
            )

            self.playback_condition.notify_all()

        print(
            "[VOICE] Ready for next command."
        )

        return True

    # ======================================================
    # SYNTHESIS WORKER
    # ======================================================

    def _synthesis_worker(
        self,
    ):

        print(
            "[TTS] Synthesis worker ready: "
            f"{threading.current_thread().name}"
        )

        while not self.tts_shutdown.is_set():

            try:

                item = (
                    self.synthesis_queue.get(
                        timeout=0.1
                    )
                )

            except queue.Empty:

                continue

            if item is None:

                self.synthesis_queue.task_done()

                break

            speech_id, text = item

            audio_file = None

            try:

                if self.interrupt_event.is_set():

                    continue

                print()
                print(
                    f"[TTS] Synthesizing "
                    f"#{speech_id}: "
                    f"{text}"
                )

                audio_file = (
                    self.tts.synthesize(
                        text
                    )
                )

                if (
                    self.interrupt_event.is_set()
                ):

                    if audio_file:

                        try:

                            self.tts.cleanup(
                                audio_file
                            )

                        except Exception:

                            pass

                    continue

                with self.playback_condition:

                    self.pending_audio[
                        speech_id
                    ] = audio_file

                    self.playback_condition.notify_all()

            except Exception as error:

                print()
                print(
                    "[TTS SYNTHESIS ERROR] "
                    f"#{speech_id}: "
                    f"{error}"
                )

                with self.playback_condition:

                    self.pending_audio[
                        speech_id
                    ] = None

                    self.playback_condition.notify_all()

            finally:

                self.synthesis_queue.task_done()

    # ======================================================
    # WAV DURATION
    # ======================================================

    @staticmethod
    def _wav_duration(
        filename,
    ):

        try:

            with wave.open(
                filename,
                "rb",
            ) as wav:

                frames = wav.getnframes()

                rate = wav.getframerate()

                if rate <= 0:

                    return 0.0

                return (
                    frames / float(rate)
                )

        except Exception:

            return 0.0

    # ======================================================
    # PLAYBACK WORKER
    # ======================================================

    def _playback_worker(
        self,
    ):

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
                        timeout=0.05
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

            if (
                self.interrupt_event.is_set()
            ):

                if audio_file:

                    try:

                        self.tts.cleanup(
                            audio_file
                        )

                    except Exception:

                        pass

                continue

            if audio_file:

                self.speaking.set()

                self._start_interrupt_listener()

                duration = (
                    self._wav_duration(
                        audio_file
                    )
                )

                try:

                    print()
                    print(
                        f"[TTS] ▶ Playing "
                        f"chunk #{current_id}"
                    )

                    # NON-BLOCKING playback.
                    #
                    # This is the critical difference from:
                    #
                    # winsound.PlaySound(filename, SND_FILENAME)
                    #
                    winsound.PlaySound(
                        audio_file,
                        winsound.SND_FILENAME
                        | winsound.SND_ASYNC,
                    )

                    # Wait for the WAV to finish, but remain
                    # interruptible the entire time.

                    deadline = (
                        time.monotonic()
                        + duration
                        + 0.05
                    )

                    while (
                        time.monotonic()
                        < deadline
                    ):

                        if (
                            self.interrupt_event.is_set()
                        ):

                            self._stop_audio_now()

                            break

                        time.sleep(
                            0.01
                        )

                except Exception as error:

                    print(
                        "[TTS PLAYBACK ERROR] "
                        f"#{current_id}: "
                        f"{error}"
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
                    "contained no audio."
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

        try:

            formatted = (
                self.speech_formatter.format(
                    text
                )
            )

        except Exception as error:

            print(
                f"[TTS FORMAT ERROR] "
                f"{error}"
            )

            formatted = text

        if not formatted:

            return None

        speech_id = (
            self.next_speech_id
        )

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
    # WORD HELPERS
    # ======================================================

    @staticmethod
    def _word_matches(
        text,
    ):

        return list(
            re.finditer(
                r"\S+",
                text,
            )
        )

    # ======================================================
    # FIRST CHUNK
    # ======================================================

    def _extract_first_tts_chunk(
        self,
        text,
    ):

        matches = (
            self._word_matches(
                text
            )
        )

        if (
            len(matches)
            < self.FIRST_TTS_WORDS
        ):

            return None, text

        end = (
            matches[
                self.FIRST_TTS_WORDS - 1
            ].end()
        )

        return (
            text[:end].strip(),
            text[end:],
        )

    # ======================================================
    # SENTENCE
    # ======================================================

    def _extract_sentence(
        self,
        text,
    ):

        boundaries = (
            ". ",
            "? ",
            "! ",
            ".\n",
            "?\n",
            "!\n",
        )

        sentence_end = -1

        for marker in boundaries:

            position = (
                text.find(
                    marker
                )
            )

            if position == -1:

                continue

            end_position = (
                position
                + len(marker)
            )

            if (
                sentence_end == -1
                or end_position
                < sentence_end
            ):

                sentence_end = (
                    end_position
                )

        if sentence_end == -1:

            return None, text

        return (
            text[
                :sentence_end
            ].strip(),

            text[
                sentence_end:
            ],
        )

    # ======================================================
    # WORD CHUNK
    # ======================================================

    def _extract_word_chunk(
        self,
        text,
    ):

        matches = (
            self._word_matches(
                text
            )
        )

        if (
            len(matches)
            < self.FOLLOWUP_MIN_WORDS
        ):

            return None, text

        if (
            len(matches)
            <= self.FOLLOWUP_TARGET_WORDS - 1
        ):

            return None, text

        end = (
            matches[
                self.FOLLOWUP_TARGET_WORDS - 1
            ].end()
        )

        return (
            text[:end].strip(),
            text[end:],
        )

    # ======================================================
    # STREAMING TTS
    # ======================================================

    def _queue_response_speech(
        self,
        speech_buffer,
    ):

        remaining = speech_buffer

        while True:

            if (
                self.interrupt_event.is_set()
            ):

                return ""

            if not remaining.strip():

                return ""

            # --------------------------------------------------
            # FIRST CHUNK
            # --------------------------------------------------

            if not self.stream_tts_started:

                matches = (
                    self._word_matches(
                        remaining
                    )
                )

                if (
                    len(matches)
                    < self.MIN_FIRST_TTS_WORDS
                ):

                    return remaining

                if (
                    len(matches)
                    >= self.FIRST_TTS_WORDS
                ):

                    speech_piece, new_remaining = (
                        self._extract_first_tts_chunk(
                            remaining
                        )
                    )

                    if speech_piece:

                        print()
                        print(
                            "[TTS] ⚡ Fast first chunk:"
                        )
                        print(
                            speech_piece
                        )

                        self._queue_speech(
                            speech_piece
                        )

                        self.stream_tts_started = (
                            True
                        )

                        remaining = (
                            new_remaining
                        )

                        continue

                return remaining

            # --------------------------------------------------
            # SENTENCE
            # --------------------------------------------------

            speech_piece, new_remaining = (
                self._extract_sentence(
                    remaining
                )
            )

            if speech_piece:

                self._queue_speech(
                    speech_piece
                )

                remaining = (
                    new_remaining
                )

                continue

            # --------------------------------------------------
            # NATURAL WORD CHUNK
            # --------------------------------------------------

            speech_piece, new_remaining = (
                self._extract_word_chunk(
                    remaining
                )
            )

            if speech_piece:

                self._queue_speech(
                    speech_piece
                )

                remaining = (
                    new_remaining
                )

                continue

            return remaining

    # ======================================================
    # FINISH TTS
    # ======================================================

    def _finish_tts_session(
        self,
    ):

        target_id = (
            self.next_speech_id - 1
        )

        if target_id < 0:

            return

        if (
            self.interrupt_event.is_set()
        ):

            self._handle_interruption()

            return

        print()
        print(
            "[TTS] Waiting for final audio "
            f"#{target_id}..."
        )

        with self.playback_condition:

            while (
                self.playback_finished_id
                < target_id
                and not self.tts_shutdown.is_set()
                and not self.interrupt_event.is_set()
            ):

                self.playback_condition.wait(
                    timeout=0.05
                )

        if (
            self.interrupt_event.is_set()
        ):

            self._handle_interruption()

        else:

            self._stop_interrupt_listener()

            self.speaking.clear()

            print(
                "[TTS] Complete response audio finished."
            )

    # ======================================================
    # LISTEN
    # ======================================================

    def listen(
        self,
    ):

        print()
        print("=" * 60)
        print("[VOICE] LISTENING")
        print("=" * 60)

        try:

            speech = (
                self.capture.listen()
            )

        except Exception as error:

            print(
                "[VOICE ERROR] "
                "Speech capture failed: "
                f"{error}"
            )

            raise

        if speech is None:

            return None

        if len(speech) == 0:

            return None

        print(
            "[VOICE] Captured "
            f"{len(speech)} samples "
            f"({len(speech) / 16000:.2f} seconds)"
        )

        print()
        print(
            "[STT] Transcribing..."
        )

        try:

            text = (
                self.stt.transcribe(
                    speech
                )
            )

        except Exception as error:

            print(
                f"[STT ERROR] {error}"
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

        message = (
            str(message)
            .strip()
        )

        if not message:

            return None

        self.processing = True

        self.interrupt_event.clear()

        self.response_cancelled.clear()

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

            response = (
                "Goodbye, sir."
            )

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

        intent = (
            self.intent_parser.parse(
                message
            )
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

        except Exception as error:

            print(
                f"[COMMAND ERROR] "
                f"{error}"
            )

            handled = False

            command_response = None

        # ==================================================
        # INTERNAL COMMAND
        # ==================================================

        if handled:

            if command_response:

                response = (
                    str(
                        command_response
                    ).strip()
                )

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
        # AI STREAM
        # ==================================================

        print()
        print(
            "[BRAIN] Streaming response..."
        )

        complete_response = ""

        speech_buffer = ""

        self.stream_tts_started = False

        try:

            for chunk in (
                self.provider_manager.stream(
                    message
                )
            ):

                # User interrupted.
                if (
                    self.response_cancelled.is_set()
                ):

                    print()
                    print(
                        "[BRAIN] "
                        "Generation ignored after interruption."
                    )

                    break

                if chunk is None:

                    continue

                # --------------------------------------------------
                # EXTRACT TEXT
                # --------------------------------------------------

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

                # --------------------------------------------------
                # GUI
                # --------------------------------------------------

                complete_response += text

                self._emit_response_chunk(
                    text
                )

                # --------------------------------------------------
                # CONSOLE
                # --------------------------------------------------

                print(
                    text,
                    end="",
                    flush=True,
                )

                # --------------------------------------------------
                # TTS
                # --------------------------------------------------

                speech_buffer += text

                speech_buffer = (
                    self._queue_response_speech(
                        speech_buffer
                    )
                )

            print()

        except Exception as error:

            print()
            print(
                "[BRAIN ERROR]"
            )

            print(
                str(error)
            )

            if (
                self.interrupt_event.is_set()
            ):

                self._handle_interruption()

                return None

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
        # INTERRUPTION
        # ==================================================

        if (
            self.interrupt_event.is_set()
        ):

            self._handle_interruption()

            return None

        # ==================================================
        # FINAL TTS TEXT
        # ==================================================

        remaining = (
            speech_buffer.strip()
        )

        if remaining:

            self._queue_speech(
                remaining
            )

        # ==================================================
        # FINAL RESPONSE
        # ==================================================

        response = (
            complete_response
            .strip()
        )

        if not response:

            print(
                "[BRAIN] Empty response."
            )

            return None

        print()
        print("=" * 60)
        print(
            "[JARVIS] Complete response:"
        )
        print(
            response
        )
        print("=" * 60)

        # ==================================================
        # WAIT FOR AUDIO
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

    def run(
        self,
    ):

        self.running = True

        print()
        print("=" * 60)
        print(
            "              JARVIS VOICE ONLINE"
        )
        print("=" * 60)
        print()

        try:

            while self.running:

                message = (
                    self.listen()
                )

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

    def stop(
        self,
    ):

        self.running = False

        print()
        print(
            "[VOICE] Stopping microphone..."
        )

        self.interrupt_event.set()

        self.response_cancelled.set()

        self._stop_interrupt_listener()

        self._stop_audio_now()

        self._clear_tts_queues()

        try:

            self.capture.reset()

        except Exception:

            pass

        self.speaking.clear()

        print(
            "[VOICE] Microphone stopped."
        )

    # ======================================================
    # SHUTDOWN
    # ======================================================

    def shutdown(
        self,
    ):

        if self.shutdown_requested:

            return

        self.shutdown_requested = True

        self.running = False

        print()
        print(
            "[VOICE] Fully shutting down..."
        )

        self.interrupt_event.set()

        self.response_cancelled.set()

        self._stop_interrupt_listener()

        self._stop_audio_now()

        try:

            self.capture.reset()

        except Exception:

            pass

        self.tts_shutdown.set()

        with self.playback_condition:

            self.playback_condition.notify_all()

        for _ in self.synthesis_workers:

            try:

                self.synthesis_queue.put_nowait(
                    None
                )

            except Exception:

                pass

        for worker in self.synthesis_workers:

            if worker.is_alive():

                worker.join(
                    timeout=1.0
                )

        if (
            self.playback_thread.is_alive()
        ):

            self.playback_thread.join(
                timeout=1.0
            )

        self._clear_tts_queues()

        try:

            self.tts.stop()

        except Exception:

            pass

        print(
            "[VOICE] Voice system fully stopped."
        )