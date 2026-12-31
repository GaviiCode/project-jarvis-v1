"""Lets the user talk over April to stop her.

While April speaks, the microphone hears three things: her own voice coming
back from the speakers, room noise, and sometimes the user. Each stage removes
one reason for a false stop:

1. EchoCanceller   subtracts April's own voice. The exact audio being played
                   is known, so what is left is everything else.
2. Loudness + VAD  what is left must be loud enough and sound like speech.
3. Whisper         it must contain confidently recognized words, not grunts,
                   and not words April is saying at that moment.
"""

from __future__ import annotations

import difflib
import queue
import re
import threading
import time
import wave
from dataclasses import dataclass

import numpy as np

from voice.interruption_parser import InterruptionParser

RATE = 16000
BLOCK = 512  # 32 ms, the size Silero VAD needs

FILLERS = frozenset(
    "ah aha ahh argh aw eh er erm ha haha hah heh hm hmm huh mhm mm mmm oh ooh "
    "ow oops pff phew psst shh tsk ugh uh uhh um umm whoa woo yawn".split()
)

# What Whisper tends to write when it is given noise or humming.
HALLUCINATIONS = frozenset(
    {
        "you", "thank you", "thanks for watching", "thank you for watching",
        "bye", "bye bye", "subscribe", "please subscribe", "so", "the", "come", "amen",
    }
)


def rms(audio):
    return float(np.sqrt(np.mean(np.square(audio)))) if len(audio) else 0.0


def read_wav(filename):
    """Read a 16-bit WAV as 16 kHz mono float32."""

    with wave.open(str(filename), "rb") as wav:
        rate = wav.getframerate()
        audio = np.frombuffer(wav.readframes(wav.getnframes()), np.int16)
        audio = audio.reshape(-1, wav.getnchannels()).mean(axis=1) / 32768.0

    if rate == RATE or not len(audio):
        return audio.astype(np.float32)

    size = int(len(audio) * RATE / rate)
    spectrum = np.fft.rfft(audio)
    out = np.zeros(size // 2 + 1, complex)
    keep = min(len(out), len(spectrum))
    out[:keep] = spectrum[:keep]
    return (np.fft.irfft(out, size) * size / len(audio)).astype(np.float32)


class EchoCanceller:
    """Learns how April's audio sounds by the time it reaches the microphone.

    A least-squares fit over the last few seconds, repeated while she talks.
    The user's voice is unrelated to April's, so it survives the subtraction.
    What was learned about the room is kept between answers.
    """

    TAPS = 3072  # 192 ms of room echo
    WINDOW = int(3.6 * RATE)

    def __init__(self):
        self.room = np.zeros(self.TAPS)

    def fit(self, mic, played, steps):
        """mic and played are aligned; played has TAPS extra samples in front."""

        size = 1 << int(np.ceil(np.log2(len(played) + self.TAPS)))
        spectrum = np.fft.rfft(played, size)

        def echo(room):
            return np.fft.irfft(spectrum * np.fft.rfft(room, size), size)[
                self.TAPS:len(played)
            ]

        def match(signal):
            padded = np.concatenate((np.zeros(self.TAPS), signal))
            return np.fft.irfft(spectrum.conj() * np.fft.rfft(padded, size), size)[
                : self.TAPS
            ]

        # Conjugate gradient, starting from what is already known.
        keep = 1e-3 * float(np.sum(played ** 2)) + 1e-6
        change = np.zeros(self.TAPS)
        residual = match(mic - echo(self.room))
        direction, power = residual.copy(), residual @ residual
        for _ in range(steps):
            if power < 1e-12:
                break
            applied = match(echo(direction)) + keep * direction
            step = power / (direction @ applied)
            change += step * direction
            residual -= step * applied
            power, old = residual @ residual, power
            direction = residual + power / old * direction
        self.room = self.room + change

    def echo(self, played):
        """April's echo for the last BLOCK samples of TAPS + BLOCK samples."""

        size = 4096
        return np.fft.irfft(np.fft.rfft(played, size) * np.fft.rfft(self.room, size), size)[
            self.TAPS:self.TAPS + BLOCK
        ]


def find_delay(mic, played, max_delay):
    """Return (delay in samples, confidence) of `played` inside `mic`."""

    size = 1 << int(np.ceil(np.log2(len(mic) + len(played))))
    cross = np.fft.rfft(mic, size) * np.fft.rfft(played, size).conj()
    cross /= np.abs(cross) ** 0.8 + 1e-9
    cross[: int(150 * size / RATE)] = 0
    match = np.abs(np.fft.irfft(cross, size)[:max_delay])
    peak = int(match.argmax())
    return peak, float(match[peak] / (np.sqrt(np.mean(match ** 2)) + 1e-12))


@dataclass
class Settings:
    any_word: bool = True  # False: only commands such as "stop" count
    threshold: float = 0.015  # loudness (RMS, 0-1) that counts as talking to April


@dataclass
class _Played:
    audio: np.ndarray
    words: list
    start: int
    aligned: bool = False


class InterruptionDetector:
    """Decides, from microphone blocks, whether the user interrupted April."""

    # Speech needed before Whisper is asked: 6 of the last 25 blocks (~0.2 s).
    MIN_SPEECH_BLOCKS = 6
    RECENT_BLOCKS = 25
    SPEECH_PROBABILITY = 0.6
    CHECK_EVERY_BLOCKS = 10
    MAX_CLIP_BLOCKS = 94

    # Clear words score about -0.2, babble and grunts -0.55 or worse.
    # Below SURE, the same new word must be heard twice in a row.
    MIN_CONFIDENCE = -0.5
    SURE = -0.3
    # A command like "stop" is unmistakable, so it may be less clear.
    MIN_COMMAND_CONFIDENCE = -0.9

    # Quiet speech may still stop April, but only with an actual command.
    COMMAND_LOUDNESS = 0.5

    # Leftover echo is at most about this share of the echo that was removed.
    ECHO_LEAK = 0.3

    # Measured: April's leftovers score 0.4-0.7, a user talking over her -0.4-0.35.
    MAX_RESEMBLANCE = 0.35
    REFIT_BLOCKS = 24

    MARGIN = 160
    EARLIEST = int(0.05 * RATE)
    MAX_DELAY = int(0.95 * RATE)
    ALIGN_AFTER = int(0.7 * RATE)
    ALIGN_GIVE_UP = int(1.4 * RATE)
    ALIGN_CONFIDENCE = 9.0

    def __init__(self, speech_probability, recognize, canceller=None, settings=None):
        """
        speech_probability(block) -> 0..1
        recognize(audio) -> (text, confidence), confidence as a log probability
        """

        self.speech_probability = speech_probability
        self.recognize = recognize
        self.canceller = canceller or EchoCanceller()
        self.settings = settings or Settings()
        self.lock = threading.Lock()
        self.played = []
        self.echo_heard = True
        self.mic = np.zeros(0, np.float32)
        self.mic_start = 0  # position of self.mic[0]
        self.position = 0  # next sample to analyse
        self.reference = np.zeros(EchoCanceller.TAPS)  # April, aligned to the mic
        self.reference_start = -EchoCanceller.TAPS
        self.since_fit = 0
        self.blocks = []  # (clean audio, loud, soft, removed echo)
        self.since_check = self.CHECK_EVERY_BLOCKS
        self.echo_level = 0.0
        self.heard = ""
        self.unsure = set()
        self.only_april_until = 0  # block count, see _clip
        self.count = 0
        self.level = 0.0

    # -- April's side ----------------------------------------------------

    def april_plays(self, audio, text, start):
        """Tell the detector that April starts `audio` at mic sample `start`."""

        words = InterruptionParser.normalize(text).split()
        with self.lock:
            self.played.append(_Played(audio, words, int(start)))

    def _april_words(self):
        """Words April has said in the last few seconds, or None if silent."""

        words, active = [], False
        for item in self.played:
            seconds = len(item.audio) / RATE
            into = (self.position - item.start) / RATE
            if into < 0 or into > seconds + 4:
                continue
            if into < seconds + 1:
                active = True
            per_second = len(item.words) / max(seconds, 0.1)
            first = max(0, int((into - 4) * per_second) - 3)
            words += item.words[first:int((into + 0.5) * per_second) + 3]
        return words if active else None

    # -- Microphone side -------------------------------------------------

    def feed(self, block):
        """Add 512 samples. Returns the words that interrupted April, or None."""

        self.mic = np.concatenate((self.mic, block))
        result = None
        while result is None and self._ready():
            result = self._analyse()
        keep = self.position - EchoCanceller.WINDOW
        if keep > self.mic_start:
            self.mic = self.mic[keep - self.mic_start:]
            self.mic_start = keep
            first = keep - EchoCanceller.TAPS
            self.reference = self.reference[first - self.reference_start:]
            self.reference_start = first
        return result

    def _ready(self):
        available = self.mic_start + len(self.mic)
        if available < self.position + BLOCK:
            return False
        with self.lock:
            waiting = [item for item in self.played if not item.aligned]
        for item in waiting:
            if self.position + BLOCK <= item.start:
                continue
            if not self._align(item, available):
                return False
        return True

    def _align(self, item, available):
        """Find when April's audio really reached the microphone."""

        waited = available - max(item.start, 0)
        if waited < self.ALIGN_AFTER:
            return False

        begin = max(item.start - self.EARLIEST, self.mic_start)
        mic = self.mic[begin - self.mic_start:]
        # The microphone may have opened after April began.
        skipped = max(0, begin - item.start)
        audio = item.audio[skipped:skipped + len(mic)]
        margin, confidence = 0, 0.0
        if np.any(self.canceller.room):
            # Compare with how she sounds in this room: exact to the sample.
            expected = np.convolve(audio, self.canceller.room)[: len(mic)]
            delay, confidence = find_delay(mic, expected, self.MAX_DELAY)
        if confidence < self.ALIGN_CONFIDENCE:
            margin = self.MARGIN
            delay, confidence = find_delay(mic, audio, self.MAX_DELAY)

        if confidence < self.ALIGN_CONFIDENCE:
            if self.echo_heard and waited < self.ALIGN_GIVE_UP:
                return False
            self.echo_heard = False  # headphones, or the volume is very low
        else:
            self.echo_heard = True
            self._place(item.audio, begin - skipped + delay - margin)
            self._learn(available, steps=25)

        item.aligned = True
        return True

    def _april_audio(self, start, end):
        """April's aligned audio between two microphone positions."""

        missing = end - self.reference_start - len(self.reference)
        if missing > 0:
            self.reference = np.concatenate((self.reference, np.zeros(missing)))
        return self.reference[start - self.reference_start:end - self.reference_start]

    def _place(self, audio, start):
        cut = max(0, self.reference_start - start)
        audio, start = audio[cut:], start + cut
        self._april_audio(start, start + len(audio))[:] += audio

    def _learn(self, end, steps=8):
        """Update the echo model from the last few seconds up to `end`."""

        self.since_fit = 0
        start = max(self.mic_start, end - EchoCanceller.WINDOW)
        played = self._april_audio(start - EchoCanceller.TAPS, end)
        if np.any(played):
            self.canceller.fit(
                self.mic[start - self.mic_start:end - self.mic_start], played, steps
            )

    def _analyse(self):
        start, end = self.position, self.position + BLOCK
        self.since_fit += 1
        if self.since_fit >= self.REFIT_BLOCKS:
            self._learn(end)

        mic = self.mic[start - self.mic_start:end - self.mic_start]
        played = self._april_audio(start - EchoCanceller.TAPS, end)
        echo = self.canceller.echo(played) if np.any(played) else np.zeros(BLOCK)
        clean = (mic - echo).astype(np.float32)
        self.position = end

        self.echo_level = max(rms(echo), 0.8 * self.echo_level)
        self.level = level = rms(clean)
        speech = self.speech_probability(clean) >= self.SPEECH_PROBABILITY
        audible = speech and level >= self.ECHO_LEAK * self.echo_level
        threshold = self.settings.threshold
        self.blocks.append(
            (
                clean,
                audible and level >= threshold,
                audible and level >= threshold * self.COMMAND_LOUDNESS,
                echo,
            )
        )
        del self.blocks[: -self.MAX_CLIP_BLOCKS]
        self.since_check += 1
        self.count += 1
        if self.since_check < self.CHECK_EVERY_BLOCKS:
            return None

        recent = self.blocks[-self.RECENT_BLOCKS:]
        loud = sum(block[1] for block in recent) >= self.MIN_SPEECH_BLOCKS
        if not loud and sum(block[2] for block in recent) < self.MIN_SPEECH_BLOCKS:
            return None
        # A finished phrase needs no second opinion once it has gone quiet.
        if not any(block[2] for block in recent[-self.CHECK_EVERY_BLOCKS:]):
            return None

        if self._resembles_april(recent) > self.MAX_RESEMBLANCE:
            self.since_check -= 3
            self.only_april_until = self.count
            return None

        self.since_check = 0
        self.heard, confidence = self.recognize(self._clip())
        if self.is_interruption(self.heard, confidence, loud):
            return self.heard
        return None

    def _resembles_april(self, blocks):
        """How closely what is left still follows April's voice, 0 to 1.

        Poorly removed echo rises and falls together with the echo itself, in
        the same frequency bands. Somebody else's speech does not.
        """

        def shape(index):
            audio = np.array([block[index] for block in blocks])
            power = np.abs(np.fft.rfft(audio * np.hanning(BLOCK), axis=1)) ** 2
            bands = np.add.reduceat(power[:, :160], np.arange(4, 160, 8), axis=1)
            return bands ** 0.25

        left, april = shape(0), shape(3)
        # Compare changes over time only: all voices share the same average.
        left, april = left - left.mean(axis=0), april - april.mean(axis=0)
        size = np.sqrt(np.sum(left ** 2) * np.sum(april ** 2))
        return float(np.sum(left * april) / size) if size > 1e-9 else 0.0

    def _clip(self):
        """The current phrase, starting shortly before its first sound."""

        first, quiet = len(self.blocks) - 1, 0
        for index in range(len(self.blocks) - 1, -1, -1):
            if self.blocks[index][2]:
                first, quiet = index, 0
            else:
                quiet += 1
                if quiet > 20:
                    break
        # Leave out April's own leftovers from just before the user began.
        april = len(self.blocks) - (self.count - self.only_april_until) - 10
        first = max(0, first - 10, april)
        return np.concatenate([block[0] for block in self.blocks[first:]])

    # -- Decision --------------------------------------------------------

    def is_interruption(self, text, confidence=0.0, loud=True):
        april = self._april_words()
        heard = InterruptionParser.normalize(text)
        words = heard.split()
        if not words or heard in HALLUCINATIONS:
            return False
        if len(words) > 6 and len(set(words)) * 3 < len(words):
            return False  # Whisper got stuck repeating itself on noise

        if confidence < self.MIN_COMMAND_CONFIDENCE:
            self.unsure = set()
            return False

        # "April, stop" also counts next to leftovers of April's own sentence.
        new = [w for w in words if not self._said_by_april(w, april or [])]
        for part in [*re.split(r"[.?!]+", text), " ".join(new)]:
            part = InterruptionParser.normalize(part)
            if InterruptionParser.is_interruption(part) and set(new) & set(part.split()):
                return True

        # While she is thinking or working, not talking, only a command counts.
        if april is None or not loud or not self.settings.any_word:
            return False

        real = {w for w in new if w not in FILLERS and w.isalpha() and len(w) > 1}
        repeated = self.unsure & real
        self.unsure = real
        return (
            bool(real)
            and len(new) * 2 >= len(words)
            and confidence >= self.MIN_CONFIDENCE
            and (confidence >= self.SURE or bool(repeated))
        )

    @staticmethod
    def _said_by_april(word, april):
        return word in april or bool(
            len(word) > 3 and difflib.get_close_matches(word, april, 1, 0.75)
        )


class InterruptionListener:
    """Runs a detector on the live microphone while April answers."""

    def __init__(self, detector, device=None):
        self.detector = detector
        self.device = device
        self.queue = queue.Queue()
        self.lock = threading.Lock()
        self.captured = 0
        self.opened_at = None  # when microphone sample 0 was recorded
        self.early = []

    def april_plays(self, audio, text):
        """Call right before playback starts."""

        now = time.monotonic()
        with self.lock:
            if self.opened_at is None:
                self.early.append((audio, text, now))
                return
            self._register(audio, text, now)

    def _register(self, audio, text, now):
        self.detector.april_plays(audio, text, (now - self.opened_at) * RATE)

    def _callback(self, indata, frames, _time, _status):
        now = time.monotonic()
        with self.lock:
            self.captured += frames
            opened = now - self.captured / RATE
            # Late callbacks only ever make this too large.
            if self.opened_at is None or opened < self.opened_at:
                self.opened_at = opened
            for item in self.early:
                self._register(*item)
            self.early.clear()
        self.queue.put(np.array(indata[:, 0], dtype=np.float32))

    def run(self, active, on_block=None):
        """Listen while active(). Returns the interrupting words, or None."""

        from voice.devices import microphone_stream

        with microphone_stream(lambda: dict(
            samplerate=RATE,
            channels=1,
            dtype="float32",
            blocksize=BLOCK,
            device=self.device,
            callback=self._callback,
        )):
            while active():
                try:
                    block = self.queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                heard = self.detector.feed(block)
                if on_block:
                    on_block(self.detector)
                if heard and active():
                    return heard
        return None
