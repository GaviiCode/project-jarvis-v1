from __future__ import annotations

import os
import tempfile
import threading
import wave

import winsound

from piper import PiperVoice


class OfflineTTS:
    """
    Offline Piper text-to-speech engine.

    Responsibilities:

        Text
          ↓
        Piper
          ↓
        WAV
          ↓
        Windows playback
    """

    def __init__(
        self,
        model_path: str | None = None,
        length_scale: float = 0.85,
        volume: float = 1.0,
    ):

        # ========================================================
        # MODEL
        # ========================================================

        if model_path is None:

            model_path = os.path.join(
                "models",
                "tts",
                "en_GB-alan-medium.onnx",
            )

        self.model_path = model_path

        self.length_scale = (
            length_scale
        )

        self.volume = volume

        # ========================================================
        # STATE
        # ========================================================

        self.playback_lock = (
            threading.RLock()
        )

        self.synthesis_lock = (
            threading.Lock()
        )

        self.playback_active = False

        self.current_file: str | None = None

        # ========================================================
        # MODEL CHECK
        # ========================================================

        if not os.path.exists(
            self.model_path
        ):

            raise FileNotFoundError(
                "Piper voice model not found:\n"
                f"{self.model_path}"
            )

        # ========================================================
        # LOAD PIPER
        # ========================================================

        print()
        print(
            "[TTS] Loading Piper model..."
        )

        self.voice = PiperVoice.load(
            self.model_path
        )

        print(
            "[TTS] Offline Piper initialized."
        )

        print(
            "[TTS] Model: "
            f"{self.model_path}"
        )

        print(
            "[TTS] Speed scale: "
            f"{self.length_scale}"
        )

        print(
            "[TTS] Volume: "
            f"{self.volume}"
        )

    # ============================================================
    # SYNTHESIZE
    # ============================================================

    def synthesize(
        self,
        text: str,
    ) -> str | None:
        """
        Convert text into a temporary WAV file.
        """

        if text is None:
            return None

        text = str(
            text
        ).strip()

        if not text:
            return None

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

                    for audio_chunk in (
                        self.voice.synthesize(
                            text
                        )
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

            if (
                first_chunk
                or not os.path.exists(
                    output_file
                )
                or os.path.getsize(
                    output_file
                ) <= 0
            ):

                raise RuntimeError(
                    "Piper generated no audio."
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

        if not filename:
            return

        if not os.path.exists(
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
                "[TTS] Playback error: "
                f"{error}"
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
        Synthesize and immediately speak text.
        """

        if text is None:
            return

        text = str(
            text
        ).strip()

        if not text:
            return

        filename = None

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
                "[TTS] Speech error: "
                f"{error}"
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
                "[TTS] Playback stop error: "
                f"{error}"
            )

        finally:

            with self.playback_lock:

                self.playback_active = False

    # ============================================================
    # IS PLAYING
    # ============================================================

    def is_playing(
        self,
    ) -> bool:

        with self.playback_lock:

            return self.playback_active

    # ============================================================
    # CLEANUP
    # ============================================================

    def cleanup(
        self,
        filename: str | None,
    ) -> None:

        if not filename:
            return

        try:

            directory = os.path.dirname(
                filename
            )

            if os.path.exists(
                filename
            ):

                os.remove(
                    filename
                )

            if (
                directory
                and os.path.isdir(
                    directory
                )
                and not os.listdir(
                    directory
                )
            ):

                os.rmdir(
                    directory
                )

        except Exception as error:

            print(
                "[TTS] Cleanup warning: "
                f"{error}"
            )

    # ============================================================
    # INFO
    # ============================================================

    def get_name(self) -> str:

        return "offline"

    def get_model(self) -> str:

        return os.path.basename(
            self.model_path
        )