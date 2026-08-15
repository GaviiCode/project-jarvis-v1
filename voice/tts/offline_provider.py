import os
import subprocess
import tempfile
import winsound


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

        command = [
            "python",
            "-m",
            "piper",
            "--model",
            self.model_path,
            "--output_file",
            output_file,
            "--length_scale",
            str(self.length_scale),
            "--volume",
            str(self.volume),
        ]

        try:

            process = subprocess.run(
                command,
                input=text,
                text=True,
                capture_output=True,
            )

            if process.returncode != 0:

                error = (
                    process.stderr.strip()
                    or process.stdout.strip()
                    or "Unknown Piper error."
                )

                raise RuntimeError(
                    f"Piper TTS failed:\n{error}"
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

        # Playback remains synchronous for now.
        # The VoiceAssistant controls when playback
        # begins and ends.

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