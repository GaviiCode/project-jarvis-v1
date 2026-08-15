import os

from voice.tts.offline_provider import OfflineTTS


class TextToSpeech:

    def __init__(
        self,
        provider="offline",
        model_path=None,
        speed=0.85,
        volume=1.0,
    ):

        self.provider_name = (
            provider.lower().strip()
        )

        if self.provider_name == "offline":

            if model_path is None:

                model_path = os.path.join(
                    "models",
                    "tts",
                    "en_GB-alan-medium.onnx",
                )

            self.provider = OfflineTTS(
                model_path=model_path,
                length_scale=speed,
                volume=volume,
            )

        else:

            raise ValueError(
                f"Unknown TTS provider: "
                f"{provider}"
            )

        print(
            f"[TTS] Provider: "
            f"{self.provider.get_name()}"
        )

        print(
            f"[TTS] Model: "
            f"{self.provider.get_model()}"
        )

    # ======================================================
    # SYNTHESIZE
    # ======================================================

    def synthesize(self, text):

        if not text:
            return None

        return self.provider.synthesize(
            text
        )

    # ======================================================
    # PLAY
    # ======================================================

    def play(self, audio_file):

        if not audio_file:
            return

        self.provider.play(
            audio_file
        )

    # ======================================================
    # CLEANUP
    # ======================================================

    def cleanup(self, audio_file):

        if not audio_file:
            return

        self.provider.cleanup(
            audio_file
        )

    # ======================================================
    # LEGACY SPEAK
    # ======================================================

    def speak(self, text):

        if not text:
            return

        self.provider.speak(
            text
        )

    # ======================================================
    # STOP
    # ======================================================

    def stop(self):

        self.provider.stop()

    # ======================================================
    # INFO
    # ======================================================

    def get_provider(self):

        return self.provider_name

    def get_model(self):

        return self.provider.get_model()