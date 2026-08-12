from faster_whisper import WhisperModel
import numpy as np


class SpeechToText:
    """
    Speech-to-text layer for JARVIS.

    Input:
        16 kHz mono float32 NumPy audio

    Output:
        Recognized text
    """

    def __init__(
        self,
        model_size="base",
        device="cpu",
        compute_type="int8",
    ):
        print("[STT] Loading Whisper model...")
        print(f"[STT] Model: {model_size}")
        print(f"[STT] Device: {device}")
        print(f"[STT] Compute type: {compute_type}")

        self.model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type,
        )

        print("[STT] Whisper model ready.")

    def transcribe(self, audio):
        """
        Transcribe a 16 kHz mono float32 NumPy array.
        """

        if audio is None:
            return ""

        audio = np.asarray(audio, dtype=np.float32)

        if audio.size == 0:
            return ""

        # Make sure the audio is one-dimensional.
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)

        # Remove invalid values.
        audio = np.nan_to_num(
            audio,
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )

        print(
            f"[STT] Transcribing "
            f"{len(audio)} samples..."
        )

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