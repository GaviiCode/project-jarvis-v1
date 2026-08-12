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
        print(f"[TTS] Speed scale: {self.length_scale}")

    def speak(self, text):

        if not text:
            return

        text = str(text).strip()

        if not text:
            return

        print(f"[TTS] Speaking: {text}")

        with tempfile.TemporaryDirectory() as temp_dir:

            output_file = os.path.join(
                temp_dir,
                "jarvis_output.wav",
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

            self._play_audio(output_file)

    def _play_audio(self, filename):

        winsound.PlaySound(
            filename,
            winsound.SND_FILENAME,
        )

    def stop(self):
        pass

    def get_name(self):
        return "offline"

    def get_model(self):
        return os.path.basename(
            self.model_path
        )