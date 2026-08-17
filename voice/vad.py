import torch
from silero_vad import load_silero_vad


class VoiceActivityDetector:

    SAMPLE_RATE = 16000
    CHUNK_SIZE = 512

    SPEECH_START_THRESHOLD = 0.60
    SPEECH_END_THRESHOLD = 0.35

    START_CONFIRMATION_CHUNKS = 2
    END_CONFIRMATION_CHUNKS = 22

    def __init__(self):

        print("[VAD] Loading Silero VAD...")

        self.model = load_silero_vad()

        self.in_speech = False

        self.start_counter = 0
        self.end_counter = 0

        print("[VAD] Silero VAD ready.")

    def speech_probability(self, audio):

        audio = torch.tensor(
            audio,
            dtype=torch.float32,
        )

        if len(audio) != self.CHUNK_SIZE:
            return None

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

        print("[VAD] State reset.")