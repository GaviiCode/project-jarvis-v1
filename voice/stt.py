from __future__ import annotations

import io
import threading
import time
import wave
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_DIRECTORY = PROJECT_ROOT / "models" / "stt"


class SpeechToText:
    """
    Speech-to-text layer for April.

    Input:
        16 kHz mono float32 NumPy audio

    Output:
        Recognized text

    The model cache is stored inside the project so that April can be
    moved to another Windows computer together with its downloaded model.
    """

    def __init__(
        self,
        model_size="base",
        device="cpu",
        compute_type="int8",
        download_root=None,
        local_files_only=False,
    ):
        self.model_size = str(model_size)
        self.device = str(device)
        self.compute_type = str(compute_type)
        self.download_root = Path(download_root) if download_root else DEFAULT_MODEL_DIRECTORY
        self.download_root = self.download_root.resolve()
        self.download_root.mkdir(parents=True, exist_ok=True)
        self.local_files_only = bool(local_files_only)

        print("[STT] Loading Whisper model...")
        print(f"[STT] Model: {self.model_size}")
        print(f"[STT] Device: {self.device}")
        print(f"[STT] Compute type: {self.compute_type}")
        print(f"[STT] Model cache: {self.download_root}")

        try:
            self.model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
                download_root=str(self.download_root),
                local_files_only=self.local_files_only,
            )
        except Exception as error:
            if self.local_files_only:
                raise RuntimeError(
                    "April's local Whisper model is missing or incomplete. "
                    "Run setup.ps1 from the April project folder while connected "
                    "to the internet, then start the wake listener again."
                ) from error
            raise

        print("[STT] Whisper model ready.")

    def transcribe(self, audio, vocabulary=None):
        """Transcribe a 16 kHz mono float32 NumPy array.

        vocabulary is a hint with names and words that are likely to be said.
        """

        if audio is None:
            return ""

        audio = np.asarray(audio, dtype=np.float32)

        if audio.size == 0:
            return ""

        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)

        audio = np.nan_to_num(
            audio,
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )

        print(f"[STT] Transcribing {len(audio)} samples...")

        segments, info = self.model.transcribe(
            audio,
            language="en",
            beam_size=5,
            vad_filter=False,
            hotwords=vocabulary,
        )

        text_parts = []
        for segment in segments:
            text = segment.text.strip()
            if text:
                text_parts.append(text)

        text = " ".join(text_parts).strip()
        print(f"[STT] Result: {text}")
        return text

    def recognize_quickly(self, audio, expected=None):
        """Return (text, confidence) for a short clip, faster than transcribe().

        confidence is Whisper's average log probability: near 0 is certain.
        `expected` is a hint with words that are likely to be said.
        """

        segments, _ = self.model.transcribe(
            np.asarray(audio, dtype=np.float32),
            language="en",
            beam_size=1,
            temperature=0.0,
            condition_on_previous_text=False,
            without_timestamps=True,
            vad_filter=False,
            hotwords=expected,
            max_new_tokens=32,
        )
        segments = [item for item in segments if item.no_speech_prob < 0.6]
        if not segments:
            return "", -10.0
        return (
            " ".join(item.text.strip() for item in segments),
            min(item.avg_logprob for item in segments),
        )


class CommandTranscriber:
    """Turn commands into text with Groq's large Whisper model.

    Falls back to a model on this PC when Groq can't be used. Only commands
    belong here: standby listening must use SpeechToText, which never sends
    audio anywhere.
    """

    GROQ_MODEL = "whisper-large-v3-turbo"
    BACKUP_MODEL = "small.en"
    TIMEOUT = 6

    # After a failure, don't make every command wait for Groq again.
    RETRY_AFTER = 60

    def __init__(self, base, settings=None, make_client=None, pool=None):
        if settings is None:
            from config.settings import get_speech_settings as settings

        self.base = base
        self.backup = None
        self._settings = settings
        self._make_client = make_client or self._groq_client
        self._skip_groq_until = 0.0
        self._pool = pool

    def _key_pool(self):
        if self._pool is None:
            from config.groq_keys import pool

            self._pool = pool
        return self._pool

    def load_backup(self):
        """Load the better local model without delaying startup."""

        threading.Thread(
            target=self._load_backup,
            name="JARVIS-STT-Backup",
            daemon=True,
        ).start()

    def _load_backup(self):
        try:
            self.backup = SpeechToText(self.BACKUP_MODEL, local_files_only=True)
        except Exception:
            print(
                f"[STT] {self.BACKUP_MODEL} is not installed, so the backup is "
                f"{self.base.model_size}. Run scripts\\download_models.py to add it."
            )

    def transcribe(self, audio):
        audio = np.asarray(audio, dtype=np.float32)
        if audio.size == 0:
            return ""

        try:
            settings = self._settings()
        except Exception as error:
            print(f"[STT] Speech settings unreadable, staying local: {error}")
            settings = {"engine": "local", "vocabulary": []}

        vocabulary = ", ".join(settings["vocabulary"]) or None

        if (
            settings["engine"] == "groq"
            and time.monotonic() >= self._skip_groq_until
        ):
            try:
                text = self._ask_groq(audio, vocabulary)
                print(f"[STT] Groq result: {text}")
                return text
            except Exception as error:
                self._skip_groq_until = time.monotonic() + self.RETRY_AFTER
                print(f"[STT] Groq unavailable, using this PC: {type(error).__name__}")

        return (self.backup or self.base).transcribe(audio, vocabulary)

    def _groq_client(self, key):
        from groq import Groq

        return Groq(api_key=key, timeout=self.TIMEOUT, max_retries=0)

    def _ask_groq(self, audio, vocabulary):
        recording = self._wav(audio)
        options = {"prompt": vocabulary} if vocabulary else {}
        last_error = RuntimeError("No Groq API key can be used right now")

        # Limits are per model, so running out here doesn't affect chat, and
        # the key chosen for chat isn't changed.
        for key in self._key_pool().candidates("normal", self.GROQ_MODEL):
            try:
                result = self._make_client(key.value).audio.transcriptions.create(
                    file=("command.wav", recording),
                    model=self.GROQ_MODEL,
                    language="en",
                    temperature=0,
                    response_format="verbose_json",
                    **options,
                )
                return self._text(result)
            except Exception as error:
                last_error = error
                if not self._key_pool().report_failure(key, self.GROQ_MODEL, error):
                    raise
        raise last_error

    @staticmethod
    def _text(result):
        """The recognized words, without ones invented for silence."""

        segments = getattr(result, "segments", None)
        if not segments:
            return str(result.text or "").strip()

        words = []
        for segment in segments:
            if not isinstance(segment, dict):
                segment = vars(segment)
            silent = (
                segment.get("no_speech_prob", 0) > 0.6
                and segment.get("avg_logprob", 0) < -0.6
            )
            if not silent:
                words.append(str(segment.get("text", "")).strip())
        return " ".join(words).strip()

    @staticmethod
    def _wav(audio):
        samples = np.clip(np.nan_to_num(audio), -1.0, 1.0)
        file = io.BytesIO()
        with wave.open(file, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes((samples * 32767).astype("<i2").tobytes())
        return file.getvalue()
