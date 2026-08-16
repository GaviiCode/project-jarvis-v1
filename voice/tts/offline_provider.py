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

        # ====================================================
        # MODEL PATH
        # ====================================================

        if model_path is None:

            model_path = os.path.join(
                "models",
                "tts",
                "en_GB-alan-medium.onnx",
            )

        self.model_path = model_path

        self.length_scale = length_scale

        self.volume = volume

        # ====================================================
        # VERIFY MODEL
        # ====================================================

        if not os.path.exists(
            self.model_path
        ):

            raise FileNotFoundError(
                "Piper voice model not found:\n"
                f"{self.model_path}"
            )

        # ====================================================
        # LOAD PIPER ONCE
        #
        # IMPORTANT:
        # Piper must stay loaded in memory.
        #
        # DO NOT launch:
        # python -m piper
        #
        # for every sentence.
        # ====================================================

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
            f"[TTS] Model: "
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

    # ========================================================
    # SYNTHESIZE
    # ========================================================

    def synthesize(self, text):

        if text is None:
            return None

        text = str(text).strip()

        if not text:
            return None

        # ====================================================
        # TEMPORARY AUDIO DIRECTORY
        # ====================================================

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

            first_chunk = True

            # =================================================
            # USE THE ALREADY LOADED PIPER MODEL
            # =================================================

            with wave.open(
                output_file,
                "wb",
            ) as wav_file:

                for audio_chunk in (
                    self.voice.synthesize(text)
                ):

                    # -----------------------------------------
                    # WAV FORMAT
                    # -----------------------------------------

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

                    # -----------------------------------------
                    # AUDIO DATA
                    # -----------------------------------------

                    wav_file.writeframes(
                        audio_chunk.audio_int16_bytes
                    )

            # =================================================
            # VERIFY OUTPUT
            # =================================================

            if (
                first_chunk
                or not os.path.exists(output_file)
                or os.path.getsize(output_file) <= 0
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

    # ========================================================
    # PLAY
    # ========================================================

    def play(self, filename):

        if not filename:
            return

        if not os.path.exists(
            filename
        ):
            return

        print(
            f"[TTS] Playing: {filename}"
        )

        winsound.PlaySound(
            filename,
            winsound.SND_FILENAME,
        )

    # ========================================================
    # CLEANUP
    # ========================================================

    def cleanup(self, filename):

        if not filename:
            return

        try:

            directory = os.path.dirname(
                filename
            )

            # -----------------------------------------------
            # Delete WAV
            # -----------------------------------------------

            if os.path.exists(
                filename
            ):

                os.remove(
                    filename
                )

            # -----------------------------------------------
            # Delete temporary directory
            # -----------------------------------------------

            if (
                directory
                and os.path.isdir(directory)
                and not os.listdir(directory)
            ):

                os.rmdir(
                    directory
                )

        except Exception as error:

            print(
                "[TTS] Cleanup warning: "
                f"{error}"
            )

    # ========================================================
    # SPEAK
    # ========================================================

    def speak(self, text):

        filename = None

        try:

            filename = self.synthesize(
                text
            )

            if filename:

                self.play(
                    filename
                )

        finally:

            self.cleanup(
                filename
            )

    # ========================================================
    # STOP
    # ========================================================

    def stop(self):

        # ----------------------------------------------------
        # Intentionally empty.
        #
        # The VoiceAssistant controls response/TTS lifecycle.
        # We do not terminate Piper here.
        # ----------------------------------------------------

        pass

    # ========================================================
    # PROVIDER INFO
    # ========================================================

    def get_name(self):

        return "offline"

    def get_model(self):

        return os.path.basename(
            self.model_path
        )