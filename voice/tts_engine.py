from __future__ import annotations

from pathlib import Path

from voice.tts.offline_provider import OfflineTTS


class TextToSpeech:
    """
    JARVIS Text-to-Speech Manager.

    This is the ONLY layer VoiceAssistant should talk to.

    To change TTS providers later, change the provider setting
    here without modifying VoiceAssistant.

    Current provider:
        offline -> Piper
    """

    # ============================================================
    # DEFAULT CONFIGURATION
    # ============================================================

    DEFAULT_PROVIDER = "offline"

    PROJECT_ROOT = Path(__file__).resolve().parents[1]
    DEFAULT_MODEL = PROJECT_ROOT / "models" / "tts" / "en_US-lessac-high.onnx"

    DEFAULT_SPEED = 0.85
    DEFAULT_VOLUME = 1.0

    # ============================================================
    # INITIALIZATION
    # ============================================================

    def __init__(
        self,
        provider: str = DEFAULT_PROVIDER,
        model_path: str | None = None,
        speed: float = DEFAULT_SPEED,
        volume: float = DEFAULT_VOLUME,
    ) -> None:

        self.provider_name = (
            str(provider)
            .lower()
            .strip()
        )

        self.model_path = (
            str(model_path)
            if model_path
            else str(self.DEFAULT_MODEL)
        )

        self.speed = float(speed)
        self.volume = float(volume)

        self.provider = self._create_provider()

        print()
        print("[TTS] ========================================")
        print("[TTS] TTS Engine Initialized")
        print("[TTS] ========================================")
        print(
            f"[TTS] Provider: "
            f"{self.provider.get_name()}"
        )
        print(
            f"[TTS] Model: "
            f"{self.provider.get_model()}"
        )
        print("[TTS] ========================================")
        print()

    # ============================================================
    # PROVIDER FACTORY
    # ============================================================

    def _create_provider(self):
        """
        Create the selected TTS provider.

        Future providers should be added here.

        Example:

            if self.provider_name == "edge":
                return EdgeTTS(...)

        VoiceAssistant never needs to know about them.
        """

        if self.provider_name == "offline":

            return OfflineTTS(
                model_path=self.model_path,
                length_scale=self.speed,
                volume=self.volume,
            )

        raise ValueError(
            f"Unknown TTS provider: "
            f"{self.provider_name}"
        )

    # ============================================================
    # SYNTHESIZE
    # ============================================================

    def synthesize(
        self,
        text: str,
    ) -> str | None:

        if not text:
            return None

        return self.provider.synthesize(
            text
        )

    # ============================================================
    # PLAY
    # ============================================================

    def play(
        self,
        audio_file: str | None,
    ) -> None:

        if not audio_file:
            return

        self.provider.play(
            audio_file
        )

    # ============================================================
    # CLEANUP
    # ============================================================

    def cleanup(
        self,
        audio_file: str | None,
    ) -> None:

        if not audio_file:
            return

        self.provider.cleanup(
            audio_file
        )

    # ============================================================
    # SPEAK
    # ============================================================

    def speak(
        self,
        text: str,
    ) -> None:

        if not text:
            return

        self.provider.speak(
            text
        )

    # ============================================================
    # BACKGROUND SPEAK
    # ============================================================

    def speak_background(
        self,
        text: str,
    ):

        if not text:
            return None

        speak_background = getattr(
            self.provider,
            "speak_background",
            None,
        )

        if speak_background is None:
            return None

        return speak_background(
            text
        )

    # ============================================================
    # STOP
    # ============================================================

    def stop(self) -> None:

        self.provider.stop()

    # ============================================================
    # PLAYBACK STATUS
    # ============================================================

    def is_playing(self) -> bool:

        method = getattr(
            self.provider,
            "is_playing",
            None,
        )

        if method is None:
            return False

        return bool(
            method()
        )

    # ============================================================
    # PROVIDER INFO
    # ============================================================

    def get_provider(self) -> str:

        return self.provider_name

    def get_model(self) -> str:

        return self.provider.get_model()

    def get_voice(self) -> str:

        method = getattr(
            self.provider,
            "get_voice",
            None,
        )

        if method is None:
            return ""

        return method()

    def get_status(self) -> dict:

        method = getattr(
            self.provider,
            "get_status",
            None,
        )

        if method is not None:
            return method()

        return {
            "provider": self.provider_name,
            "model": self.get_model(),
            "playing": self.is_playing(),
        }