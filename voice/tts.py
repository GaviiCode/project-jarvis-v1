import os

from voice.tts.offline_provider import OfflineTTS


class TextToSpeech:
    """
    Universal JARVIS Text-to-Speech interface.

    Current provider:
        Offline Piper

    Future providers:
        ElevenLabs
        Other TTS engines
    """

    def __init__(
        self,
        provider="offline",
        model_path=None,
    ):
        self.provider_name = provider.lower().strip()

        if self.provider_name == "offline":

            if model_path is None:
                model_path = os.path.join(
                    "models",
                    "tts",
                    "en_GB-alan-medium.onnx",
                )

            self.provider = OfflineTTS(
                model_path=model_path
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

    def speak(self, text):
        """
        Speak text using the active TTS provider.
        """

        if not text:
            return

        self.provider.speak(text)

    def stop(self):
        """
        Stop current speech if supported.
        """

        self.provider.stop()

    def get_provider(self):
        return self.provider_name

    def get_model(self):
        return self.provider.get_model()