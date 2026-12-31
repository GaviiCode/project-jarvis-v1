from __future__ import annotations

import io
import re
import threading
import time
import wave
from pathlib import Path

import numpy as np
from faster_whisper import WhisperModel


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL_DIRECTORY = PROJECT_ROOT / "models" / "stt"


# What Whisper tends to write when it is given noise instead of speech.
STOCK_PHRASES = re.compile(
    r"you|(?:okay |ok )?thank you(?: (?:very|so) much)?(?: for watching)?"
    r"|thanks(?: for watching)?|please subscribe"
    r"|(?:sous titrage|subtitles by|transcription by)\b.*"
)


def _words(text):
    return re.findall(r"\w+", str(text or "").lower())


def spoken_text(segments, vocabulary=None, least_certain=-10.0):
    """Join (text, no_speech_prob, avg_logprob) segments that were really said.

    Whisper invents words for noise: stock phrases, stray punctuation, or the
    vocabulary hint itself. least_certain is the lowest log probability to
    accept; near 0 is certain.
    """

    hints = set(_words(vocabulary))
    kept = []

    for text, no_speech, certainty in segments:
        text = str(text or "").strip()
        words = _words(text)

        invented = (
            not words
            or certainty < least_certain
            or (no_speech > 0.6 and certainty < -0.6)
            or (certainty < -0.6 and STOCK_PHRASES.fullmatch(" ".join(words)))
            # The hint read back as a list. Its last word is often cut off.
            or (len(words) > 3 and hints.issuperset(words[:-1]))
        )

        if invented:
            if text:
                print(f"[STT] Ignored, probably noise: {text}")
        else:
            kept.append(text)

    return " ".join(kept)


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

        text = spoken_text(
            (
                (item.text, item.no_speech_prob, item.avg_logprob)
                for item in segments
            ),
            vocabulary,
        )
        print(f"[STT] Result: {text}")
        return text

    # Whisper's score for English. Clear English sentences score above 0.89.
    # Short or accented ones often score less, so those are only "unsure".
    SURELY_ENGLISH = 0.85
    SURELY_FOREIGN = 0.10
    SURELY_FOREIGN_SHORT = 0.03
    SHORT_CLIP = 16000 * 2.4  # about a second of speech plus the kept silence

    def english_probability(self, audio):
        """How likely the speech is English, from 0 to 1. Stays on this PC."""

        _, _, scores = self.model.detect_language(np.asarray(audio, np.float32))
        return float(dict(scores).get("en", 0.0))

    def is_english(self, audio):
        """True, False, or None when unsure."""

        score = self.english_probability(audio)
        short = len(audio) < self.SHORT_CLIP
        foreign = self.SURELY_FOREIGN_SHORT if short else self.SURELY_FOREIGN
        verdict = (
            True if score >= self.SURELY_ENGLISH
            else False if score < foreign
            else None
        )
        print(f"[STT] English score {score:.2f} ({len(audio) / 16000:.1f} s)")
        return verdict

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

    # Groq reports no_speech_prob as 0 even for pure noise, so certainty has to
    # tell them apart. Measured: speech -0.07 to -0.82, noise down to -1.16.
    LEAST_CERTAIN = -0.9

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

    def transcribe(self, audio, check_language=False):
        """check_language lets Groq name the language, and drops other ones."""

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
                text = self._ask_groq(audio, vocabulary, check_language)
                print(f"[STT] Groq result: {text}")
                return text
            except Exception as error:
                self._skip_groq_until = time.monotonic() + self.RETRY_AFTER
                print(f"[STT] Groq unavailable, using this PC: {type(error).__name__}")

        return (self.backup or self.base).transcribe(audio, vocabulary)

    def _groq_client(self, key):
        from groq import Groq

        return Groq(api_key=key, timeout=self.TIMEOUT, max_retries=0)

    def _ask_groq(self, audio, vocabulary, check_language=False):
        recording = self._wav(audio)
        options = {"prompt": vocabulary} if vocabulary else {}
        if not check_language:
            options["language"] = "en"
        last_error = RuntimeError("No Groq API key can be used right now")

        # Limits are per model, so running out here doesn't affect chat, and
        # the key chosen for chat isn't changed.
        for key in self._key_pool().candidates("normal", self.GROQ_MODEL):
            try:
                result = self._make_client(key.value).audio.transcriptions.create(
                    file=("command.wav", recording),
                    model=self.GROQ_MODEL,
                    temperature=0,
                    response_format="verbose_json",
                    **options,
                )
                language = str(getattr(result, "language", None) or "en").lower()
                if check_language and language not in ("en", "english"):
                    print(f"[STT] Ignored, not English: {language}")
                    return ""
                return self._text(result, vocabulary)
            except Exception as error:
                last_error = error
                if not self._key_pool().report_failure(key, self.GROQ_MODEL, error):
                    raise
        raise last_error

    @classmethod
    def _text(cls, result, vocabulary=None):
        """The recognized words, without ones invented for silence."""

        segments = getattr(result, "segments", None)
        if not segments:
            return spoken_text([(result.text, 0, 0)], vocabulary)

        segments = [
            item if isinstance(item, dict) else vars(item) for item in segments
        ]
        return spoken_text(
            (
                (
                    item.get("text"),
                    item.get("no_speech_prob", 0),
                    item.get("avg_logprob", 0),
                )
                for item in segments
            ),
            vocabulary,
            cls.LEAST_CERTAIN,
        )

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
