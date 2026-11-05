from __future__ import annotations

import os
import re
import tempfile
import threading
import wave
from pathlib import Path

import winsound
from piper import PiperVoice


class OfflineTTS:
    """
    JARVIS Offline Text-to-Speech
    =============================

    Piper-based offline TTS.

    Features:
        - Easy voice/model configuration
        - Automatic contraction normalization
        - Thread-safe synthesis
        - Interruptible Windows playback
        - Temporary WAV management
        - Background speech
    """

    # ============================================================
    # EASY VOICE CONFIGURATION
    # ============================================================
    #
    # CHANGE THE VOICE HERE.
    #
    # Example:
    #
    #   "en_US-lessac-high"
    #   "en_GB-alan-medium"
    #
    # The matching .onnx and .onnx.json files must exist
    # inside:
    #
    #   models/tts/
    #
    # ============================================================

    VOICE_NAME = "en_US-lessac-high"

    PROJECT_ROOT = Path(__file__).resolve().parents[2]
    MODEL_PATH = PROJECT_ROOT / "models" / "tts" / f"{VOICE_NAME}.onnx"

    # ============================================================
    # DEFAULT AUDIO SETTINGS
    # ============================================================

    DEFAULT_LENGTH_SCALE = 0.90
    DEFAULT_VOLUME = 1.0

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        model_path: str | None = None,
        length_scale: float = DEFAULT_LENGTH_SCALE,
        volume: float = DEFAULT_VOLUME,
    ) -> None:

        # --------------------------------------------------------
        # Resolve model path
        # --------------------------------------------------------

        if model_path is None:
            model_path = str(self.MODEL_PATH)

        self.model_path = os.path.abspath(
            model_path
        )

        self.length_scale = float(
            length_scale
        )

        self.volume = float(
            volume
        )

        # --------------------------------------------------------
        # Internal state
        # --------------------------------------------------------

        self.playback_lock = threading.RLock()

        self.synthesis_lock = threading.Lock()

        self.playback_active = False

        self.current_file: str | None = None

        # --------------------------------------------------------
        # Validate model
        # --------------------------------------------------------

        self._validate_model()

        # --------------------------------------------------------
        # Load Piper
        # --------------------------------------------------------

        self._load_voice()

    # ============================================================
    # MODEL VALIDATION
    # ============================================================

    def _validate_model(self) -> None:
        """
        Verify that the Piper model and configuration exist.
        """

        model_file = Path(
            self.model_path
        )

        config_file = Path(
            f"{self.model_path}.json"
        )

        if not model_file.is_file():

            raise FileNotFoundError(
                "\n"
                "============================================\n"
                "JARVIS TTS MODEL NOT FOUND\n"
                "============================================\n"
                f"Expected:\n"
                f"{self.model_path}\n"
                "\n"
                f"Expected voice:\n"
                f"{self.VOICE_NAME}\n"
                "============================================"
            )

        if not config_file.is_file():

            raise FileNotFoundError(
                "\n"
                "============================================\n"
                "PIPER VOICE CONFIGURATION NOT FOUND\n"
                "============================================\n"
                f"Expected:\n"
                f"{config_file}\n"
                "\n"
                "Make sure both files exist:\n"
                f"{Path(self.model_path).name}\n"
                f"{Path(self.model_path).name}.json\n"
                "============================================"
            )

    # ============================================================
    # LOAD VOICE
    # ============================================================

    def _load_voice(self) -> None:
        """
        Load Piper voice into memory.
        """

        print()
        print(
            "[TTS] ========================================"
        )
        print(
            "[TTS] Initializing offline voice"
        )
        print(
            "[TTS] ========================================"
        )

        print(
            "[TTS] Engine: Piper"
        )

        print(
            f"[TTS] Voice: {self.VOICE_NAME}"
        )

        print(
            f"[TTS] Model: {self.model_path}"
        )

        print(
            f"[TTS] Length scale: {self.length_scale}"
        )

        print(
            f"[TTS] Volume: {self.volume}"
        )

        print(
            "[TTS] Loading model..."
        )

        try:

            self.voice = PiperVoice.load(
                self.model_path
            )

        except Exception as error:

            raise RuntimeError(
                f"Failed to load Piper voice "
                f"'{self.VOICE_NAME}'."
            ) from error

        print(
            "[TTS] Piper model loaded successfully."
        )

        print(
            "[TTS] Offline TTS ready."
        )

        print(
            "[TTS] ========================================"
        )
        print()

    # ============================================================
    # TEXT NORMALIZATION
    # ============================================================

    @staticmethod
    def normalize_text(
        text: str,
    ) -> str:
        """
        Normalize text before sending it to Piper.

        This expands common English contractions so Piper
        doesn't pronounce them unnaturally.

        Examples:

            I'm       -> I am
            I'd       -> I would
            I'll      -> I will
            I've      -> I have

            you're    -> you are
            you'd     -> you would
            you'll    -> you will
            you've    -> you have

            can't     -> cannot
            won't     -> will not
            don't     -> do not
            isn't     -> is not
        """

        if not text:
            return ""

        text = str(
            text
        ).strip()

        if not text:
            return ""

        # --------------------------------------------------------
        # Normalize curly apostrophes
        # --------------------------------------------------------

        text = (
            text
            .replace("â€™", "'")
            .replace("â€˜", "'")
        )

        # --------------------------------------------------------
        # Contraction replacements
        # --------------------------------------------------------

        contractions = [

            # ----------------------------------------------------
            # BE
            # ----------------------------------------------------

            (r"\bi'm\b", "I am"),
            (r"\byou're\b", "you are"),
            (r"\bhe's\b", "he is"),
            (r"\bshe's\b", "she is"),
            (r"\bit's\b", "it is"),
            (r"\bwe're\b", "we are"),
            (r"\bthey're\b", "they are"),

            # ----------------------------------------------------
            # HAVE
            # ----------------------------------------------------

            (r"\bi've\b", "I have"),
            (r"\byou've\b", "you have"),
            (r"\bwe've\b", "we have"),
            (r"\bthey've\b", "they have"),

            # ----------------------------------------------------
            # WILL
            # ----------------------------------------------------

            (r"\bi'll\b", "I will"),
            (r"\byou'll\b", "you will"),
            (r"\bhe'll\b", "he will"),
            (r"\bshe'll\b", "she will"),
            (r"\bit'll\b", "it will"),
            (r"\bwe'll\b", "we will"),
            (r"\bthey'll\b", "they will"),

            # ----------------------------------------------------
            # WOULD
            # ----------------------------------------------------

            (r"\bi'd\b", "I would"),
            (r"\byou'd\b", "you would"),
            (r"\bhe'd\b", "he would"),
            (r"\bshe'd\b", "she would"),
            (r"\bwe'd\b", "we would"),
            (r"\bthey'd\b", "they would"),

            # ----------------------------------------------------
            # NEGATIVE
            # ----------------------------------------------------

            (r"\bcan't\b", "cannot"),
            (r"\bwon't\b", "will not"),
            (r"\bdon't\b", "do not"),
            (r"\bdoesn't\b", "does not"),
            (r"\bdidn't\b", "did not"),

            (r"\bisn't\b", "is not"),
            (r"\baren't\b", "are not"),

            (r"\bwasn't\b", "was not"),
            (r"\bweren't\b", "were not"),

            (r"\bhaven't\b", "have not"),
            (r"\bhasn't\b", "has not"),
            (r"\bhadn't\b", "had not"),

            (r"\bshouldn't\b", "should not"),
            (r"\bcouldn't\b", "could not"),
            (r"\bwouldn't\b", "would not"),

            (r"\bmustn't\b", "must not"),
            (r"\bneedn't\b", "need not"),
        ]

        # --------------------------------------------------------
        # Apply replacements
        # --------------------------------------------------------

        for pattern, replacement in contractions:

            text = re.sub(
                pattern,
                replacement,
                text,
                flags=re.IGNORECASE,
            )

        # --------------------------------------------------------
        # Remove excessive whitespace
        # --------------------------------------------------------

        text = re.sub(
            r"\s+",
            " ",
            text,
        ).strip()

        return text

    # ============================================================
    # SYNTHESIZE
    # ============================================================

    def synthesize(
        self,
        text: str,
    ) -> str | None:
        """
        Convert text into a temporary WAV file.

        Text is normalized before Piper synthesis.
        """

        if text is None:
            return None

        text = str(
            text
        ).strip()

        if not text:
            return None

        # --------------------------------------------------------
        # Normalize contractions
        # --------------------------------------------------------

        original_text = text

        text = self.normalize_text(
            text
        )

        if original_text != text:

            print(
                "[TTS] Text normalized:"
            )

            print(
                f"[TTS]   Original: {original_text}"
            )

            print(
                f"[TTS]   Piper:   {text}"
            )

        # --------------------------------------------------------
        # Create temporary directory
        # --------------------------------------------------------

        temp_dir = tempfile.mkdtemp(
            prefix="jarvis_tts_"
        )

        output_file = os.path.join(
            temp_dir,
            "speech.wav",
        )

        print(
            f"[TTS] Synthesizing: {text}"
        )

        try:

            with self.synthesis_lock:

                first_chunk = True

                with wave.open(
                    output_file,
                    "wb",
                ) as wav_file:

                    # ------------------------------------------------
                    # Piper synthesis
                    # ------------------------------------------------

                    for audio_chunk in self.voice.synthesize(
                        text
                    ):

                        if first_chunk:

                            wav_file.setnchannels(
                                audio_chunk.sample_channels
                            )

                            wav_file.setsampwidth(
                                audio_chunk.sample_width
                            )

                            wav_file.setframerate(
                                audio_chunk.sample_rate
                            )

                            first_chunk = False

                        wav_file.writeframes(
                            audio_chunk.audio_int16_bytes
                        )

            # --------------------------------------------------------
            # Validate generated audio
            # --------------------------------------------------------

            if first_chunk:

                raise RuntimeError(
                    "Piper generated no audio."
                )

            if not os.path.isfile(
                output_file
            ):

                raise RuntimeError(
                    "Piper WAV file was not created."
                )

            if os.path.getsize(
                output_file
            ) <= 0:

                raise RuntimeError(
                    "Piper generated an empty WAV file."
                )

            return output_file

        except Exception:

            self.cleanup(
                output_file
            )

            raise

    # ============================================================
    # PLAY
    # ============================================================

    def play(
        self,
        filename: str | None,
    ) -> None:
        """
        Play a generated WAV file synchronously.
        """

        if not filename:
            return

        if not os.path.isfile(
            filename
        ):
            return

        with self.playback_lock:

            self.playback_active = True

            self.current_file = filename

        print(
            f"[TTS] Playing: {filename}"
        )

        try:

            winsound.PlaySound(
                filename,
                winsound.SND_FILENAME,
            )

        except Exception as error:

            print(
                "[TTS] Playback error:"
                f" {error}"
            )

        finally:

            with self.playback_lock:

                self.playback_active = False

                self.current_file = None

    # ============================================================
    # SPEAK
    # ============================================================

    def speak(
        self,
        text: str,
    ) -> None:
        """
        Synthesize and immediately play speech.
        """

        if text is None:
            return

        text = str(
            text
        ).strip()

        if not text:
            return

        filename: str | None = None

        try:

            filename = self.synthesize(
                text
            )

            if filename:

                self.play(
                    filename
                )

        except Exception as error:

            print(
                "[TTS] Speech error:"
                f" {error}"
            )

        finally:

            self.cleanup(
                filename
            )

    # ============================================================
    # SPEAK BACKGROUND
    # ============================================================

    def speak_background(
        self,
        text: str,
    ) -> threading.Thread | None:
        """
        Speak without blocking the caller.
        """

        if text is None:
            return None

        text = str(
            text
        ).strip()

        if not text:
            return None

        thread = threading.Thread(
            target=self.speak,
            args=(text,),
            name="JARVIS-TTS",
            daemon=True,
        )

        thread.start()

        return thread

    # ============================================================
    # STOP
    # ============================================================

    def stop(self) -> None:
        """
        Immediately stop current Windows playback.
        """

        with self.playback_lock:

            was_playing = (
                self.playback_active
            )

        if not was_playing:
            return

        print(
            "[TTS] Stopping playback..."
        )

        try:

            winsound.PlaySound(
                None,
                winsound.SND_PURGE,
            )

        except Exception as error:

            print(
                "[TTS] Playback stop error:"
                f" {error}"
            )

        finally:

            with self.playback_lock:

                self.playback_active = False

                self.current_file = None

    # ============================================================
    # IS PLAYING
    # ============================================================

    def is_playing(
        self,
    ) -> bool:
        """
        Return True while Piper audio is playing.
        """

        with self.playback_lock:

            return self.playback_active

    # ============================================================
    # CLEANUP
    # ============================================================

    def cleanup(
        self,
        filename: str | None,
    ) -> None:
        """
        Remove temporary WAV file and its directory.
        """

        if not filename:
            return

        try:

            file_path = Path(
                filename
            )

            directory = (
                file_path.parent
            )

            if file_path.is_file():

                file_path.unlink()

            if (
                directory.exists()
                and directory.is_dir()
                and not any(
                    directory.iterdir()
                )
            ):

                directory.rmdir()

        except Exception as error:

            print(
                "[TTS] Cleanup warning:"
                f" {error}"
            )

    # ============================================================
    # INFO
    # ============================================================

    def get_name(
        self,
    ) -> str:

        return "offline"

    def get_model(
        self,
    ) -> str:

        return Path(
            self.model_path
        ).name

    # ============================================================
    # VOICE INFO
    # ============================================================

    def get_voice(
        self,
    ) -> str:

        return self.VOICE_NAME

    # ============================================================
    # STATUS
    # ============================================================

    def get_status(
        self,
    ) -> dict:

        with self.playback_lock:

            return {
                "engine": "Piper",
                "voice": self.VOICE_NAME,
                "model": self.get_model(),
                "model_path": self.model_path,
                "length_scale": self.length_scale,
                "volume": self.volume,
                "playing": self.playback_active,
            }