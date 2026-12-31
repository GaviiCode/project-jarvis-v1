import threading
import time
import unittest

import numpy as np

from voice.clap_detector import ClapDetector, ClapWatcher
from voice.wake_word import WakeWordDetector, calls_by_name, is_wake_call

RATE = 16000
RNG = np.random.default_rng(1)


def silence(seconds):
    return RNG.normal(0, 0.001, int(RATE * seconds)).astype(np.float32)


def hit(peak, decay=0.012, low=1000, high=6000, seconds=0.25):
    """A decaying burst of noise limited to the given pitches."""
    n = int(RATE * seconds)
    spectrum = np.fft.rfft(RNG.normal(size=n))
    pitch = np.fft.rfftfreq(n, 1 / RATE)
    spectrum[(pitch < low) | (pitch > high)] = 0
    sound = np.fft.irfft(spectrum, n) * np.exp(-np.arange(n) / RATE / decay)
    return (sound / np.abs(sound).max() * peak).astype(np.float32)


def detect(*parts, **options):
    audio = np.concatenate(parts + (silence(0.6),))
    detector = ClapDetector(**options)
    results = [detector.process(audio[i:i + 512]) for i in range(0, len(audio), 512)]
    return [r for r in results if r]


class ClapTests(unittest.TestCase):
    def test_loud_clap(self):
        for peak in (0.4, 0.7, 1.0):
            for decay in (0.006, 0.012, 0.022):
                self.assertEqual(detect(silence(1), hit(peak, decay)), ["single"])

    def test_cupped_hands_and_room_echo(self):
        for clap in (hit(0.5, low=500, high=1500), hit(0.5) + hit(0.05, decay=0.1)):
            self.assertEqual(detect(silence(1), clap), ["single"])

    def test_clap_over_a_fan(self):
        self.assertEqual(detect(silence(1) * 15, hit(0.5), silence(0.5) * 15), ["single"])

    def test_a_sharp_sound_that_starts_speech_is_ignored(self):
        speech = hit(0.4, 0.5, 200, 3000, 0.5)
        self.assertEqual(detect(silence(1), hit(0.5), speech), [])

    def test_softer_double_clap(self):
        for gap in (0.0, 0.2, 0.4):
            found = detect(silence(1), hit(0.10), silence(gap), hit(0.08))
            self.assertEqual(found, ["double"])

    def test_double_clap_is_counted_once(self):
        found = detect(silence(1), hit(0.5), silence(0.05), hit(0.5), silence(0.5))
        self.assertEqual(found, ["double"])

    def test_one_soft_clap_is_ignored(self):
        self.assertEqual(detect(silence(1), hit(0.08)), [])

    def test_background_listener_needs_two(self):
        self.assertEqual(detect(silence(1), hit(0.9), allow_single=False), [])
        found = detect(silence(1), hit(0.9), silence(0.2), hit(0.9), allow_single=False)
        self.assertEqual(found, ["double"])

    def test_other_sounds_are_ignored(self):
        beep = 0.5 * np.sin(2 * np.pi * 2000 * np.arange(1600) / RATE).astype(np.float32)
        for sound in (
            hit(0.9, 0.03, 60, 500),  # knock
            hit(0.9, 0.3, 200, 6000, 1),  # crash
            RNG.normal(0, 0.2, RATE).astype(np.float32),  # steady noise
            beep,
        ):
            self.assertEqual(detect(silence(1), sound, silence(0.2), sound), [])


class WakeCallTests(unittest.TestCase):
    def test_calls(self):
        for text in (
            "Wake up.", "Wake up, wake up!", "Hey, wake up please", "April wake up",
            "Wake up April", "Time to wake up!", "Wakey wakey", "Rise and shine, April.",
        ):
            self.assertTrue(is_wake_call(text), text)
            for phrase in ("april", "jarvis wake up"):
                detector = WakeWordDetector(phrase)
                self.assertTrue(detector.detect(text), text)
                self.assertEqual(detector.remove_wake_phrase(text), "", text)

    def test_ordinary_sentences(self):
        for text in (
            "", "I have to wake up early", "Wake me up at seven", "Did he wake up yet",
            "Wake up call at nine", "The sun will rise and shine tomorrow",
        ):
            self.assertFalse(WakeWordDetector("april").detect(text), text)

    def test_the_month_and_talk_about_her_are_not_calls(self):
        for text in (
            "My exam is in April", "We met last April", "April 5th is my birthday",
            "April is the best month", "I told April about it", "Since April it's been hot",
            "It is on April 12", "April was fun",
        ):
            self.assertFalse(WakeWordDetector("april").detect(text), text)
            self.assertFalse(calls_by_name(text), text)

    def test_calls_by_name(self):
        for text in (
            "April", "Jarvis, open Chrome", "Hey April what's the time",
            "What's the time, Jarvis?", "April, is it raining", "Open Chrome, April.",
            "Okay so April, play music", "And April, stop the music",
        ):
            self.assertTrue(calls_by_name(text), text)
        for text in ("", "Open Chrome", "My friend Jarvis likes cars"):
            self.assertFalse(calls_by_name(text), text)
        for text in ("April", "April, open Chrome", "What's the time, April?"):
            self.assertTrue(WakeWordDetector("april").detect(text), text)

    def test_command_after_the_call_is_kept(self):
        detector = WakeWordDetector("april")
        self.assertEqual(
            detector.remove_wake_phrase("April, wake up. What's the time?"),
            "What's the time",
        )
        self.assertEqual(
            detector.remove_wake_phrase("April, wake me up at seven"), "wake me up at seven"
        )


class ClapWatcherTests(unittest.TestCase):
    def test_hears_every_clap_survives_errors_and_stops(self):
        heard, opened, done = [], [], threading.Event()

        class Audio:
            def stream(self):
                opened.append(1)
                if len(opened) == 1:
                    raise OSError("microphone busy")
                for _ in range(3):
                    audio = np.concatenate([silence(1), hit(0.5), silence(1)])
                    for i in range(0, len(audio) - 512, 512):
                        yield audio[i:i + 512]
                done.set()
                while True:
                    time.sleep(0.01)
                    yield np.zeros(512, np.float32)

        watcher = ClapWatcher(Audio, heard.append)
        watcher.start()
        watcher.start()
        self.assertTrue(done.wait(10))
        self.assertEqual(heard, ["single"] * 3)
        self.assertEqual(len(opened), 2)
        watcher.stop()
        time.sleep(0.2)
        names = [t.name for t in threading.enumerate()]
        self.assertNotIn("JARVIS-Clap-Watcher", names)


if __name__ == "__main__":
    unittest.main()
