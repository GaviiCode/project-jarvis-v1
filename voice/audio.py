
import math
import queue
import threading
import time

import numpy as np
import sounddevice as sd

from voice import devices


class Resampler:
    """Convert a stream of audio blocks from one sample rate to another.

    Removes sound the new rate can't hold; otherwise hiss and hum above
    8 kHz would turn into false tones in the middle of the speech range.
    Remembers the end of each block, so blocks join without clicks.
    """

    def __init__(self, source_rate, target_rate=16000):
        divisor = math.gcd(int(source_rate), int(target_rate))
        self._step = int(source_rate) // divisor
        self._phases = int(target_rate) // divisor
        self._half = half = math.ceil(24 * max(1, source_rate / target_rate))

        # One low-pass filter for each position an output sample can have
        # between two input samples.
        cutoff = 0.94 * min(1, target_rate / source_rate)
        distance = (
            np.arange(1 - half, half + 1)
            - np.arange(self._phases)[:, None] / self._phases
        )
        filters = np.sinc(cutoff * distance) * (
            0.42
            + 0.5 * np.cos(np.pi * distance / half)
            + 0.08 * np.cos(2 * np.pi * distance / half)
        )
        self._filters = (
            filters / filters.sum(axis=1, keepdims=True)
        ).astype(np.float32)

        self._history = np.zeros(half - 1, np.float32)
        self._position = 0  # of the next output, in 1/phases of a sample

    def process(self, audio):
        audio = np.asarray(audio, np.float32)
        if self._step == self._phases:
            return audio

        samples = np.concatenate((self._history, audio))
        usable = len(samples) - 2 * self._half + 1
        positions = np.arange(
            self._position,
            max(0, usable) * self._phases,
            self._step,
        )
        start = positions // self._phases
        windows = samples[start[:, None] + np.arange(2 * self._half)]
        output = (windows * self._filters[positions % self._phases]).sum(axis=1)

        following = self._position + len(positions) * self._step
        used = min(following // self._phases, len(samples))
        self._history = samples[used:]
        self._position = following - used * self._phases
        return output.astype(np.float32)


class AudioNormalizer:

    TARGET_SAMPLE_RATE = 16000
    TARGET_CHANNELS = 1

    # Silero VAD expects exactly 512 samples at 16 kHz.
    VAD_CHUNK_SIZE = 512

    # A working microphone sends sound about 30 times a second.
    LOST_AFTER_SECONDS = 5

    # Some drivers send only zeros after the PC slept. So does a muted
    # microphone, and opening that one again does no harm.
    ONLY_ZEROS_SECONDS = 60

    def __init__(self, microphone_manager):
        self.microphone = microphone_manager

        # Persistent output buffer.
        # This is important because a 44.1 kHz -> 16 kHz
        # conversion does not produce exactly 512 samples
        # for every hardware chunk.
        self._resample_buffer = np.empty(
            0,
            dtype=np.float32,
        )

        self._buffer_lock = threading.Lock()

    def get_device_info(self):
        mic = self.microphone.get_active_microphone()

        if mic is None:
            raise RuntimeError("No microphone is available.")

        info = sd.query_devices(mic["index"])

        if info["max_input_channels"] <= 0:
            raise RuntimeError(
                f"Device '{info['name']}' has no input channels."
            )

        return {
            "index": mic["index"],
            "name": info["name"],
            "sample_rate": int(info["default_samplerate"]),
            "channels": int(info["max_input_channels"]),
        }

    def normalize(self, audio):
        """
        Convert incoming microphone audio to clean mono float32.
        """

        audio = np.asarray(
            audio,
            dtype=np.float32,
        )

        if audio.size == 0:
            return np.empty(
                0,
                dtype=np.float32,
            )

        # Multichannel -> mono
        if audio.ndim > 1:
            audio = np.mean(
                audio,
                axis=1,
            )

        # Remove invalid values.
        audio = np.nan_to_num(
            audio,
            nan=0.0,
            posinf=0.0,
            neginf=0.0,
        )

        return audio.astype(
            np.float32,
            copy=False,
        )

    def _add_to_buffer(self, audio):
        """
        Add resampled audio to the persistent 16 kHz
        buffer and extract complete 512-sample chunks.
        """

        if audio.size == 0:
            return []

        with self._buffer_lock:

            self._resample_buffer = np.concatenate(
                (
                    self._resample_buffer,
                    audio,
                )
            )

            chunks = []

            while (
                len(self._resample_buffer)
                >= self.VAD_CHUNK_SIZE
            ):

                chunk = self._resample_buffer[
                    :self.VAD_CHUNK_SIZE
                ].copy()

                self._resample_buffer = (
                    self._resample_buffer[
                        self.VAD_CHUNK_SIZE:
                    ]
                )

                chunks.append(chunk)

            return chunks

    def stream(self):
        """
        Start a persistent microphone stream.

        The microphone may use any supported native
        sample rate and channel count.

        Output:
            Exactly 512 float32 samples at 16 kHz
            per yielded chunk.

        Raises MicrophoneLost when the microphone stops sending sound. Ends
        when the stream has to be opened again. Callers simply call it again.
        """

        generation = devices.generation()

        audio_queue = queue.Queue(
            maxsize=50
        )

        with devices.microphone_stream(
            lambda: self._stream_options(audio_queue)
        ):

            print(
                "[AUDIO] Persistent microphone "
                "stream started."
            )

            try:

                yield from self._chunks(
                    audio_queue,
                    generation,
                )

            finally:

                with self._buffer_lock:
                    self._resample_buffer = np.empty(
                        0,
                        dtype=np.float32,
                    )

        print(
            "[AUDIO] Microphone stream stopped."
        )

    def _chunks(self, audio_queue, generation):

        last_sound = time.monotonic()

        while generation == devices.generation():

            try:

                chunk = audio_queue.get(
                    timeout=self.LOST_AFTER_SECONDS
                )

            except queue.Empty:

                devices.request_refresh()

                raise devices.MicrophoneLost(
                    "The microphone stopped sending sound. "
                    "Connecting to it again."
                ) from None

            yield chunk

            now = time.monotonic()

            if chunk.any():

                last_sound = now

            elif now - last_sound > self.ONLY_ZEROS_SECONDS:

                print(
                    "[AUDIO] The microphone is completely silent. "
                    "Connecting to it again."
                )

                devices.request_refresh()

    def _stream_options(self, audio_queue):
        """Arguments for a stream that fills audio_queue."""

        info = self.get_device_info()

        device_index = info["index"]
        native_rate = info["sample_rate"]
        channels = max(
            1,
            info["channels"],
        )

        # Use a small native hardware block.
        #
        # 44.1 kHz -> ~32 ms = ~1411 samples
        # 48 kHz   -> ~32 ms = ~1536 samples
        #
        # The persistent buffer handles the conversion
        # into exact 512-sample 16 kHz chunks.
        block_duration = 0.032

        block_size = max(
            1,
            int(
                round(
                    native_rate
                    * block_duration
                )
            ),
        )

        print(
            f"[AUDIO] Device: {info['name']}"
        )

        print(
            f"[AUDIO] Native rate: "
            f"{native_rate} Hz"
        )

        print(
            f"[AUDIO] Native channels: "
            f"{channels}"
        )

        print(
            "[AUDIO] Output: "
            "16000 Hz mono"
        )

        print(
            "[AUDIO] VAD chunk: "
            "512 samples"
        )

        resampler = Resampler(
            native_rate,
            self.TARGET_SAMPLE_RATE,
        )

        def stream_callback(
            indata,
            frames,
            time_info,
            status,
        ):

            if status:
                print(
                    f"[AUDIO] {status}"
                )

            try:

                audio = indata.copy()

                # Native microphone audio
                # -> clean mono.
                audio = self.normalize(
                    audio
                )

                # Native sample rate
                # -> 16 kHz.
                audio = resampler.process(
                    audio
                )

                # Add to persistent buffer.
                chunks = self._add_to_buffer(
                    audio
                )

                # Only produce complete
                # 512-sample chunks.
                for chunk in chunks:

                    try:
                        audio_queue.put_nowait(
                            chunk
                        )

                    except queue.Full:
                        # If processing falls behind,
                        # discard the oldest chunk so
                        # the microphone stays real-time.
                        try:
                            audio_queue.get_nowait()
                        except queue.Empty:
                            pass

                        try:
                            audio_queue.put_nowait(
                                chunk
                            )
                        except queue.Full:
                            pass

            except Exception as error:

                print(
                    f"[AUDIO] Callback error: "
                    f"{error}"
                )

        return dict(
            samplerate=native_rate,
            channels=channels,
            dtype="float32",
            device=device_index,
            blocksize=block_size,
            callback=stream_callback,
        )
