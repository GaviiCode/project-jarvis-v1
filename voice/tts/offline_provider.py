import os
import tempfile
import wave
import winsound

from piper import PiperVoice


class OfflineTTS:

    def __init__(
        self,
        model_path=None,
        length_scale=0.85,
        volume=1.0,
    ):

        if model_path is None:
            model_path = os.path.join(
                "models",
                "tts",
                "en_GB-alan-medium.onnx",
            )

        self.model_path = model_path
        self.length_scale = length_scale
        self.volume = volume

        if not os.path.exists(self.model_path):
            raise FileNotFoundError(
                f"Piper voice model not found:\n"
                f"{self.model_path}"
            )

        print("[TTS] Loading Piper model...")

        # Load Piper ONCE and keep it in memory.
        self.voice = PiperVoice.load(
            self.model_path
        )

        print("[TTS] Offline Piper initialized.")
        print(f"[TTS] Model: {self.model_path}")
        print(
            f"[TTS] Speed scale: "
            f"{self.length_scale}"
        )

    # ======================================================
    # SYNTHESIZE
    # ======================================================

    def synthesize(self, text):

        if not text:
            return None

        text = str(text).strip()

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

            # Piper writes audio chunks through the
            # current installed Python API.
            with wave.open(
                output_file,
                "wb",
            ) as wav_file:

                first_chunk = True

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

            if first_chunk:
                raise RuntimeError(
                    "Piper produced no audio."
                )

            if not os.path.exists(
                output_file
            ):
                raise RuntimeError(
                    "Piper completed successfully "
                    "but no WAV file was created."
                )

            return output_file

        except Exception:

            # Only clean up the file if it was
            # actually created.
            self.cleanup(
                output_file
            )

            raise

    # ======================================================
    # PLAY
    # ======================================================

    def play(self, filename):

        if not filename:
            return

        if not os.path.exists(filename):
            return

        winsound.PlaySound(
            filename,
            winsound.SND_FILENAME,
        )

    # ======================================================
    # CLEANUP
    # ======================================================

    def cleanup(self, filename):

        if not filename:
            return

        try:

            directory = os.path.dirname(
                filename
            )

            if os.path.exists(filename):
                os.remove(filename)

            if (
                directory
                and os.path.isdir(directory)
                and not os.listdir(directory)
            ):
                os.rmdir(directory)

        except Exception as e:

            print(
                f"[TTS] Cleanup warning: {e}"
            )

    # ======================================================
    # LEGACY SPEAK
    # ======================================================

    def speak(self, text):

        filename = None

        try:

            filename = self.synthesize(
                text
            )

            if filename:
                self.play(filename)

        finally:

            self.cleanup(
                filename
            )

    # ======================================================
    # STOP
    # ======================================================

    def stop(self):

        pass

    # ======================================================
    # INFO
    # ======================================================

    def get_name(self):

        return "offline"

    def get_model(self):

        return os.path.basename(
            self.model_path
        )