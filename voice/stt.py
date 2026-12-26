from __future__ import annotations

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

    def transcribe(self, audio):
        """Transcribe a 16 kHz mono float32 NumPy array."""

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
