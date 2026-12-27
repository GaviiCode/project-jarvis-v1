from collections import deque

import numpy as np


class SpeechCapture:
    """
    Captures one complete speech segment using the VAD.

    Flow:
        silence
            ↓
        speech starts
            ↓
        collect audio
            ↓
        speech ends
            ↓
        return complete audio
    """

    # Quiet speech is raised to this level before it is transcribed.
    SPEECH_LEVEL = 0.1
    MAX_GAIN = 20.0

    # A click, cough or hum can start a capture, but only a voice keeps going.
    # Even a quick "stop" has about 9 chunks (0.3 seconds) of clear speech.
    VOICE_PROBABILITY = 0.5
    CLEAR_VOICE_PROBABILITY = 0.8
    MIN_VOICE_CHUNKS = 5

    def __init__(
        self,
        audio,
        detector,
        pre_speech_chunks=16,
        max_speech_seconds=15,
    ):
        self.audio = audio
        self.detector = detector

        self.pre_speech_chunks = pre_speech_chunks
        self.max_speech_seconds = max_speech_seconds

        self.sample_rate = detector.SAMPLE_RATE
        self.chunk_size = detector.CHUNK_SIZE

        self.max_chunks = int(
            max_speech_seconds
            * self.sample_rate
            / self.chunk_size
        )

    def listen(self, should_abort=None, must_abort=None):
        """
        Wait for speech and capture one complete utterance.

        should_abort is checked while nobody is speaking. When it returns
        True the wait ends early and an empty array is returned.

        must_abort does the same, even while a sound is being captured.

        Returns:
            numpy.ndarray containing 16 kHz mono audio.
        """

        print("[CAPTURE] Waiting for speech...")

        # Nothing from the previous command may affect this one.
        self.detector.reset()

        buffer = []
        pre_buffer = []

        capturing = False
        speech_chunks = 0
        probabilities = deque(
            maxlen=self.max_chunks + self.pre_speech_chunks + 1
        )

        for chunk in self.audio.stream():

            # Silero requires exactly 512 samples.
            if len(chunk) != self.chunk_size:
                continue

            if must_abort is not None and must_abort():

                self.detector.reset()

                return np.empty(
                    0,
                    dtype=np.float32,
                )

            result = self.detector.process(chunk)

            probability = result["probability"]

            probabilities.append(probability)

            # -----------------------------------------
            # WAITING FOR SPEECH
            # -----------------------------------------

            if not capturing:

                if (
                    should_abort is not None
                    and not result["speech_started"]
                    and should_abort()
                ):
                    break

                pre_buffer.append(chunk.copy())

                if len(pre_buffer) > self.pre_speech_chunks:
                    pre_buffer.pop(0)

                if result["speech_started"]:

                    print(
                        f"[CAPTURE] Speech detected "
                        f"(probability={probability:.3f})"
                    )

                    capturing = True

                    # Preserve a small amount of audio
                    # before speech detection.
                    buffer.extend(pre_buffer)

                    pre_buffer.clear()

                    speech_chunks = 0

                    continue

            # -----------------------------------------
            # CAPTURING SPEECH
            # -----------------------------------------

            if capturing:

                buffer.append(chunk.copy())

                speech_chunks += 1

                if result["speech_ended"]:

                    print(
                        f"[CAPTURE] Speech ended "
                        f"(probability={probability:.3f})"
                    )

                    break

                # Safety limit
                if speech_chunks >= self.max_chunks:

                    print(
                        "[CAPTURE] Maximum speech duration reached."
                    )

                    break

        if not buffer:

            return np.empty(
                0,
                dtype=np.float32,
            )

        if not self._has_voice(list(probabilities)[-len(buffer):]):

            print("[CAPTURE] Ignored a sound that wasn't speech.")

            return np.empty(
                0,
                dtype=np.float32,
            )

        audio = np.concatenate(buffer)

        audio = np.asarray(
            audio,
            dtype=np.float32,
        )

        print(
            f"[CAPTURE] Captured "
            f"{len(audio)} samples "
            f"({len(audio) / self.sample_rate:.2f} seconds)"
        )

        return self._raise_level(audio)

    def _has_voice(self, probabilities):
        voiced = [
            item for item in probabilities if item >= self.VOICE_PROBABILITY
        ]

        return (
            len(voiced) >= self.MIN_VOICE_CHUNKS
            and max(voiced) >= self.CLEAR_VOICE_PROBABILITY
        )

    def _raise_level(self, audio):
        """Make quiet speech louder, without ever clipping it."""

        chunks = audio[: len(audio) // self.chunk_size * self.chunk_size]

        level = np.percentile(
            np.sqrt((chunks.reshape(-1, self.chunk_size) ** 2).mean(axis=1)),
            90,
        )

        peak = np.abs(audio).max()

        if level <= 0:
            return audio

        gain = min(
            self.SPEECH_LEVEL / level,
            self.MAX_GAIN,
            0.95 / peak,
        )

        return audio * np.float32(max(1.0, gain))

    def reset(self):
        """Reset the underlying VAD state."""
        self.detector.reset()