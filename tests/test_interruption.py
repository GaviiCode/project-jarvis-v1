"""Talking over April stops her; noise, quiet talk and her own voice do not."""

import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import voice.voice_assistant as va
from voice.interruption import (
    BLOCK,
    RATE,
    InterruptionDetector,
    InterruptionListener,
    Settings,
    rms,
)

APRIL = "Black holes form when very massive stars collapse"


def voice(seconds, seed, level):
    """Noise with the rhythm of speech."""

    rng = np.random.default_rng(seed)
    size = int(seconds * RATE)
    rhythm = np.repeat(rng.uniform(0.1, 1, size // 1600 + 1), 1600)[:size]
    audio = rng.standard_normal(size) * rhythm
    return audio * level / rms(audio)


def detector(text="what about tomorrow", confidence=-0.1, **settings):
    # Every audible block counts as speech, so only loudness and text decide.
    return InterruptionDetector(
        lambda block: float(rms(block) > 0.002),
        lambda audio: (text, confidence),
        settings=Settings(**settings),
    )


def play(found, user=None, echo=0.1, delay=3700, seconds=6, late=0):
    """April talks for `seconds`; the user starts after 3. Returns (time, words)."""

    april = voice(seconds, 1, 0.1)
    room = np.zeros(1500)
    room[[0, 400, 1100]] = echo / 0.1, echo * 3, echo * 1.5
    mic = np.random.default_rng(2).standard_normal(len(april) + 2 * RATE) * 0.0005
    heard = np.convolve(april, room)
    mic[delay:delay + len(heard)] += heard
    if user is not None:
        mic[3 * RATE:3 * RATE + len(user)] += user
    mic = mic[late:]  # the microphone opened after April began
    found.april_plays(april, APRIL, -late)
    for at in range(0, len(mic) - BLOCK, BLOCK):
        words = found.feed(mic[at:at + BLOCK].astype(np.float32))
        if words:
            return at / RATE, words
    return None


class TalkingOverAprilTests(unittest.TestCase):
    def test_her_own_voice_is_removed_and_never_stops_her(self):
        found = detector()
        self.assertIsNone(play(found))
        self.assertTrue(found.echo_heard)

    def test_microphone_that_opens_late_still_recognizes_her(self):
        found = detector()
        self.assertIsNone(play(found, late=6000))
        self.assertTrue(found.echo_heard)

    def test_user_as_loud_as_her_echo_stops_her_quickly(self):
        at, words = play(detector(), voice(1.5, 3, 0.1))
        self.assertEqual(words, "what about tomorrow")
        self.assertGreater(at, 3)
        self.assertLess(at, 4)

    def test_works_with_headphones(self):
        found = detector()
        self.assertIsNotNone(play(found, voice(1.5, 3, 0.05), echo=0))
        self.assertFalse(found.echo_heard)

    def test_quiet_talk_is_ignored_but_a_fairly_quiet_stop_is_not(self):
        quiet = voice(1.5, 3, 0.012)
        self.assertIsNone(play(detector(threshold=0.03), quiet, echo=0))
        self.assertIsNotNone(play(detector("stop", threshold=0.018), quiet, echo=0))
        self.assertIsNone(play(detector("stop", threshold=0.06), quiet, echo=0))


class WordTests(unittest.TestCase):
    def check(self, text, confidence=-0.1, talking=True, loud=True, **settings):
        found = detector(**settings)
        if talking:
            found.april_plays(np.zeros(3 * RATE), APRIL, 0)
            found.position = RATE
        return found.is_interruption(text, confidence, loud)

    def test_real_words_count(self):
        for text in ("What about tomorrow?", "no that is wrong", "okay I get it"):
            self.assertTrue(self.check(text), text)

    def test_sounds_and_gibberish_do_not(self):
        for text in ("", "Hmm.", "uh, um", "Thanks for watching!", "...", "you"):
            self.assertFalse(self.check(text), text)
        self.assertFalse(self.check("slaying if musk", -0.7))
        self.assertFalse(self.check("come here " * 12))

    def test_her_own_words_do_not(self):
        for text in ("black holes form", "holes form when very massive"):
            self.assertFalse(self.check(text), text)

    def test_stop_counts_next_to_her_own_words(self):
        self.assertTrue(self.check("massive stars. Stop.", -0.7))

    def test_unsure_words_must_be_heard_twice(self):
        found = detector()
        found.april_plays(np.zeros(3 * RATE), APRIL, 0)
        found.position = RATE
        self.assertFalse(found.is_interruption("what about", -0.4))
        self.assertTrue(found.is_interruption("what about tomorrow", -0.4))

    def test_only_commands_count_while_she_is_working_or_by_setting(self):
        for options in ({"talking": False}, {"any_word": False}, {"loud": False}):
            self.assertFalse(self.check("what about tomorrow", **options))
            self.assertTrue(self.check("April, stop", **options))


class FakeStream:
    """Feeds two seconds of loud sound."""

    def __init__(self, callback=None, blocksize=BLOCK, **_):
        self.callback, self.blocksize = callback, blocksize

    def __enter__(self):
        audio = voice(2, 3, 0.1)
        for at in range(0, len(audio) - BLOCK, BLOCK):
            self.callback(audio[at:at + BLOCK, None], BLOCK, None, None)

    def __exit__(self, *_):
        return False


class AssistantTests(unittest.TestCase):
    def test_words_during_playback_stop_the_assistant(self):
        a = va.VoiceAssistant.__new__(va.VoiceAssistant)
        for name in ("interrupt_event", "response_cancelled",
                     "interrupt_listener_stop", "tts_shutdown"):
            setattr(a, name, threading.Event())
        a.interrupt_thread = a.overheard_callback = None
        stopped = []
        a._stop_audio_now = lambda: stopped.append(True)

        def create():
            listener = InterruptionListener(detector("stop"))
            return listener

        a._create_interrupt_listener = create
        with patch.object(va.sd, "InputStream", FakeStream):
            a._start_interrupt_listener()
            a.interrupt_thread.join(5)
        self.assertTrue(a.interrupt_event.is_set())
        self.assertTrue(a.response_cancelled.is_set())
        self.assertEqual(stopped, [True])

    def test_real_listener_can_be_created(self):
        a = va.VoiceAssistant.__new__(va.VoiceAssistant)
        a.interrupt_vad = SimpleNamespace(
            model=SimpleNamespace(reset_states=lambda: None),
            speech_probability=lambda block: 0.0,
        )
        a.stt, a.active_microphone = None, {"index": 7}
        a.echo_canceller = va.EchoCanceller()
        listener = a._create_interrupt_listener()
        self.assertEqual(listener.device, 7)
        self.assertIs(listener.detector.canceller, a.echo_canceller)


if __name__ == "__main__":
    unittest.main()
