import numpy as np
import torch


class SpeechDetector:
    """
    Silero VAD wrapper for JARVIS.

    Expects normalized audio:
        - float32
        - mono
        - 16000 Hz

    The AudioNormalizer handles microphone-specific
    sample rates and channel layouts before audio
    reaches this class.
    """

    SAMPLE_RATE = 16000
    CHUNK_SIZE = 512

    def __init__(
        self,
        threshold=0.5,
        speech_start_chunks=2,
        silence_end_chunks=8,
    ):
        self.threshold = threshold
        self.speech_start_chunks = speech_start_chunks
        self.silence_end_chunks = silence_end_chunks

        print("[VAD] Loading Silero VAD...")

        from silero_vad import load_silero_vad

        self.model = load_silero_vad()

        self.model.reset_states()

        self.speech_count = 0
        self.silence_count = 0
        self.in_speech = False

        print("[VAD] Silero VAD ready.")

    def reset(self):
        """Reset VAD state."""
        self.model.reset_states()

        self.speech_count = 0
        self.silence_count = 0
        self.in_speech = False

    def probability(self, audio):
        """
        Return speech probability for one audio chunk.

        Audio must contain exactly 512 samples at 16 kHz.
        """

        audio = np.asarray(
            audio,
            dtype=np.float32,
        ).flatten()

        if len(audio) != self.CHUNK_SIZE:
            raise ValueError(
                f"VAD requires exactly "
                f"{self.CHUNK_SIZE} samples, "
                f"got {len(audio)}"
            )

        audio = np.nan_to_num(
            audio,
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )

        tensor = torch.from_numpy(audio)

        with torch.no_grad():
            probability = self.model(
                tensor,
                self.SAMPLE_RATE,
            )

        return float(probability)

    def process(self, audio):
        """
        Process one normalized audio chunk.

        Returns:
            probability: float
            is_speech: bool
            speech_started: bool
            speech_ended: bool
        """

        probability = self.probability(audio)

        speech = probability >= self.threshold

        speech_started = False
        speech_ended = False

        if speech:

            self.speech_count += 1
            self.silence_count = 0

            if (
                not self.in_speech
                and self.speech_count
                >= self.speech_start_chunks
            ):
                self.in_speech = True
                speech_started = True

        else:

            self.silence_count += 1
            self.speech_count = 0

            if (
                self.in_speech
                and self.silence_count
                >= self.silence_end_chunks
            ):
                self.in_speech = False
                speech_ended = True

        return {
            "probability": probability,
            "is_speech": self.in_speech,
            "speech_started": speech_started,
            "speech_ended": speech_ended,
        }