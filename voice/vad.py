import torch
from silero_vad import load_silero_vad


class VoiceActivityDetector:

    SAMPLE_RATE = 16000
    CHUNK_SIZE = 512

    SPEECH_START_THRESHOLD = 0.50
    SPEECH_END_THRESHOLD = 0.35

    START_CONFIRMATION_CHUNKS = 2
    # 0.9 seconds, so a short pause doesn't cut a command in half.
    END_CONFIRMATION_CHUNKS = 28

    # Target RMS level each chunk is normalized to before VAD scoring.
    # Tuned so a normal speaking voice on a quiet built-in laptop mic
    # ends up in roughly the same probability range as on a
    # headset/USB mic.
    TARGET_RMS = 0.05

    # Below this raw RMS we treat the chunk as silence/noise floor and
    # skip normalization entirely, so we don't amplify hiss/hum into
    # a false "loud" signal that fools the VAD into firing on noise.
    NOISE_FLOOR_RMS = 0.0008

    # For noticing someone talking over April, where hiss matters more
    # than catching quiet speech.
    INTERRUPTION_NOISE_FLOOR_RMS = 0.0015

    # Cap how much we're willing to amplify a single chunk, so a
    # sudden pop/click near the mic can't get boosted into a huge
    # spike that trips speech_started falsely.
    MAX_GAIN = 15.0

    def __init__(self, noise_floor=NOISE_FLOOR_RMS):

        self.noise_floor = noise_floor

        print("[VAD] Loading Silero VAD...")

        self.model = load_silero_vad()

        self.in_speech = False

        self.start_counter = 0
        self.end_counter = 0

        self._forget_audio = False

        print("[VAD] Silero VAD ready.")

    def _normalize_chunk(self, audio):

        rms = float(torch.sqrt(torch.mean(audio ** 2)))

        if rms < self.noise_floor:
            return audio

        gain = self.TARGET_RMS / rms
        gain = min(gain, self.MAX_GAIN)

        normalized = audio * gain

        return torch.clamp(normalized, -1.0, 1.0)

    def speech_probability(self, audio):

        audio = torch.tensor(
            audio,
            dtype=torch.float32,
        )

        if len(audio) != self.CHUNK_SIZE:
            return None

        if self._forget_audio:

            self._forget_audio = False

            self.model.reset_states()

        audio = self._normalize_chunk(audio)

        with torch.no_grad():

            probability = self.model(
                audio,
                self.SAMPLE_RATE,
            )

        return float(probability)

    def process(self, audio):

        probability = self.speech_probability(audio)

        if probability is None:

            return {
                "probability": 0.0,
                "speech_started": False,
                "speech_ended": False,
            }

        speech_started = False
        speech_ended = False

        # -----------------------------------------
        # CURRENTLY SILENT
        # -----------------------------------------

        if not self.in_speech:

            if probability >= self.SPEECH_START_THRESHOLD:

                self.start_counter += 1

            else:

                self.start_counter = 0

            if (
                self.start_counter
                >= self.START_CONFIRMATION_CHUNKS
            ):

                self.in_speech = True

                self.start_counter = 0
                self.end_counter = 0

                speech_started = True

        # -----------------------------------------
        # CURRENTLY SPEAKING
        # -----------------------------------------

        else:

            if probability < self.SPEECH_END_THRESHOLD:

                self.end_counter += 1

            else:

                self.end_counter = 0

            if (
                self.end_counter
                >= self.END_CONFIRMATION_CHUNKS
            ):

                self.in_speech = False

                self.end_counter = 0
                self.start_counter = 0

                speech_ended = True

        return {
            "probability": probability,
            "speech_started": speech_started,
            "speech_ended": speech_ended,
        }

    def reset(self):

        self.in_speech = False

        self.start_counter = 0
        self.end_counter = 0

        # Done with the next chunk, because reset() can be called from
        # another thread while the model is running.
        self._forget_audio = True