"""Recognize a clap, or a double clap, in 16 kHz microphone audio.

A clap starts almost instantly, is mostly high-pitched and dies away within
a tenth of a second. Speech lasts longer; knocks and thuds are low-pitched.
"""

import threading
import time
from collections import deque

import numpy as np


class ClapDetector:

    SAMPLE_RATE = 16000
    FRAME = 64  # 4 ms

    BEFORE = 12  # 48 ms that must be quiet before the hit
    AFTER = 30  # 120 ms in which it must die away

    # A lone sound has to be loud. Two matching ones may be softer, because
    # the rhythm already makes a mistake unlikely.
    SINGLE_PEAK = 0.12
    DOUBLE_PEAK = 0.05

    # How much of the hit may remain after 80 ms (room echo), how much of it
    # must be above PITCH (cupped hands sound lower), and how much may have
    # been there just before it.
    REMAINS = 0.35
    PITCH = 600
    HIGH_SHARE = 0.5
    BEFORE_SHARE = 0.3

    # Seconds between the two claps, and the calm needed before a lone one.
    DOUBLE_GAP = (0.12, 0.80)
    CALM_BEFORE_SINGLE = 0.60

    # Quiet needed after a lone clap. Speech carries on; a clap does not.
    CALM_AFTER_SINGLE = 0.35

    def __init__(self, allow_single=True):
        self.allow_single = allow_single
        self.reset()

    def reset(self):
        self._rest = np.empty(0, np.float32)
        self._frames = deque(maxlen=self.BEFORE + 1 + self.AFTER)
        self._index = 0
        self._counted_at = -self.AFTER - 1  # frame index of the last clap
        self._last_clap = None  # (frame index, peak)
        self._waiting = False  # a lone clap awaiting its quiet
        self._noise = deque(maxlen=250)  # (frame index, peak) of other sounds
        self.rejected = None  # why the last sharp sound was not a clap

    def process(self, chunk):
        """Add audio; return "single", "double" or None."""

        audio = np.concatenate((self._rest, np.asarray(chunk, np.float32)))
        whole = len(audio) // self.FRAME * self.FRAME
        self._rest = audio[whole:]
        found = None

        for frame in audio[:whole].reshape(-1, self.FRAME):
            self._frames.append(frame)
            self._index += 1
            if len(self._frames) == self._frames.maxlen:
                found = self._check() or found

        return found

    def _check(self):
        """Decide whether the frame in the middle of the window is a clap."""

        now = self._index - self.AFTER
        seconds = self.FRAME / self.SAMPLE_RATE
        peak = float(np.abs(self._frames[self.BEFORE]).max())
        since = None if self._last_clap is None else now - self._last_clap[0]

        # Still part of the clap that was just counted.
        if now - self._counted_at <= self.AFTER:
            return None

        if peak >= self.DOUBLE_PEAK:
            if self._is_clap():
                return self._count_clap(now)
            self._noise.append((now, peak))
            # Something other than an echo followed, so it was not a clap.
            if since is not None and peak > 0.3 * self._last_clap[1]:
                self._last_clap, self._waiting = None, False

        if self._waiting and since * seconds >= self.CALM_AFTER_SINGLE:
            self._waiting = False
            return "single"
        return None

    def _count_clap(self, now):
        seconds = self.FRAME / self.SAMPLE_RATE
        window = np.concatenate(list(self._frames)[self.BEFORE:self.BEFORE + 4])
        peak = float(np.abs(window).max())
        self._counted_at = now
        previous, self._last_clap = self._last_clap, (now, peak)
        self._waiting = False

        if previous:
            gap = (now - previous[0]) * seconds
            alike = max(peak, previous[1]) < 4 * min(peak, previous[1])
            if self.DOUBLE_GAP[0] <= gap <= self.DOUBLE_GAP[1] and alike:
                self._last_clap = None
                return "double"

        # Quieter background sound, such as a fan or music, is fine.
        calm = not any(
            (now - index) * seconds < self.CALM_BEFORE_SINGLE
            and loud > 0.3 * peak
            for index, loud in self._noise
        )
        self._waiting = (
            self.allow_single and calm and peak >= self.SINGLE_PEAK
        )
        return None

    def _is_clap(self):
        frames = np.stack(self._frames)
        level = np.sqrt((frames**2).mean(axis=1))
        hit = level[self.BEFORE:self.BEFORE + 4].max()

        if level[:self.BEFORE - 1].max() > self.BEFORE_SHARE * hit:
            return False  # did not start suddenly
        if level[-10:].mean() > self.REMAINS * hit:
            self.rejected = "it lasted too long"
            return False

        burst = frames[self.BEFORE:self.BEFORE + 4].ravel()
        power = np.abs(np.fft.rfft(burst * np.hanning(len(burst)))) ** 2
        pitch = np.fft.rfftfreq(len(burst), 1 / self.SAMPLE_RATE)
        total = power.sum()
        if total <= 0 or power[pitch >= self.PITCH].sum() < self.HIGH_SHARE * total:
            self.rejected = "it was too low-pitched, like a knock"
            return False

        # A beep or whistle puts nearly everything into one pitch.
        return power.max() < 0.5 * total


class ClapWatcher:
    """Listen for claps on a microphone stream of its own.

    The speech listener is deaf while it transcribes a noise and while April
    talks. This one runs without gaps from start() to stop().
    """

    def __init__(self, make_audio, on_clap, allow_single=True):
        self._make_audio = make_audio
        self._on_clap = on_clap
        self._allow_single = allow_single
        self._lock = threading.Lock()
        self._stop = None

    def start(self):
        """Start listening; does nothing if already listening."""
        with self._lock:
            if self._stop is None:
                self._stop = threading.Event()
                threading.Thread(
                    target=self._run,
                    args=(self._stop,),
                    name="JARVIS-Clap-Watcher",
                    daemon=True,
                ).start()

    def stop(self):
        with self._lock:
            if self._stop is not None:
                self._stop.set()
                self._stop = None

    def _run(self, stop):
        while not stop.is_set():
            try:
                self._listen(stop)
            except Exception as error:
                print(f"[CLAP] Microphone problem, trying again: {error}")
                stop.wait(1)

    def _listen(self, stop):
        detector = ClapDetector(self._allow_single)
        explained = 0.0
        for chunk in self._make_audio().stream():
            if stop.is_set():
                return
            kind = detector.process(chunk)
            if kind:
                print(f"[CLAP] Heard a {kind} clap")
                self._on_clap(kind)
            elif detector.rejected and time.monotonic() - explained > 2:
                print(f"[CLAP] Ignored a sharp sound: {detector.rejected}")
                explained = time.monotonic()
            detector.rejected = None
