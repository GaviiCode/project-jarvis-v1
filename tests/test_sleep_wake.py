"""Sleep and wake: April must always hear, and audibly answer, her name."""

import re
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import voice.voice_assistant as va
from voice.speech_capture import SpeechCapture
from voice.wake_word import WakeWordDetector

SERVER = (Path(__file__).parents[1] / "api" / "server.py").read_text(encoding="utf-8")


def assistant(heard=""):
    a = va.VoiceAssistant.__new__(va.VoiceAssistant)
    a.interrupt_event = threading.Event()
    a.response_cancelled = threading.Event()
    a.interrupt_listener_stop = threading.Event()
    a.tts_shutdown = threading.Event()
    a.interrupt_thread = None
    a.overheard_callback = None
    a.active_microphone = None
    a.stt = SimpleNamespace(transcribe=lambda samples: heard)
    a._stop_audio_now = lambda: None
    return a


class FakeStream:
    """Delivers half a second of audio as soon as it opens."""

    def __init__(self, callback=None, blocksize=512, **_):
        self.callback, self.blocksize = callback, blocksize

    def __enter__(self):
        for _ in range(16):
            self.callback(np.ones((self.blocksize, 1), np.float32), self.blocksize, None, None)

    def __exit__(self, *_):
        return False


class SpeakAndWaitTests(unittest.TestCase):
    def test_an_old_interruption_does_not_mute_the_greeting(self):
        a = assistant()
        a.interrupt_event.set()
        a.response_cancelled.set()
        seen = []
        a._queue_speech = lambda text: seen.append(a.interrupt_event.is_set())
        a._finish_tts_session = lambda: None
        a.speak_and_wait("Good evening")
        self.assertEqual(seen, [False])
        self.assertFalse(a.response_cancelled.is_set())


class OverheardTests(unittest.TestCase):
    def listen(self, a, stop_first=False):
        a.INTERRUPT_START_DELAY = a.OVERHEARD_TAIL_SECONDS = 0
        a.INTERRUPT_TRANSCRIBE_SECONDS = 0
        with patch.object(va.sd, "InputStream", FakeStream):
            a._start_interrupt_listener()
            thread = a.interrupt_thread
            if stop_first:
                a.interrupt_listener_stop.set()
                a.interrupt_thread = None
            thread.join(3)
        self.assertFalse(thread.is_alive())

    def test_wake_phrase_during_the_goodbye_reaches_the_callback(self):
        a, heard = assistant("April wake up"), []
        a.overheard_callback = lambda text: heard.append(text) or True
        self.listen(a)
        self.assertEqual(heard, ["April wake up"])
        self.assertTrue(a.interrupt_event.is_set())

    def test_late_result_wakes_without_muting_the_next_reply(self):
        a, heard = assistant("April"), []
        a.overheard_callback = lambda text: heard.append(text) or True
        self.listen(a, stop_first=True)
        self.assertEqual(heard, ["April"])
        self.assertFalse(a.interrupt_event.is_set())


class CaptureTests(unittest.TestCase):
    def capture(self, results):
        chunks = [np.zeros(512, np.float32)] * len(results)
        feed = iter(results)
        detector = SimpleNamespace(
            SAMPLE_RATE=16000,
            CHUNK_SIZE=512,
            reset=lambda: None,
            process=lambda chunk: dict(
                {"probability": 0, "speech_started": False, "speech_ended": False},
                **next(feed),
            ),
        )
        return SpeechCapture(SimpleNamespace(stream=lambda: iter(chunks)), detector)

    def test_request_ends_a_silent_wait(self):
        self.assertEqual(len(self.capture([{}] * 9).listen(lambda: True)), 0)

    def test_request_never_cuts_off_someone_speaking(self):
        speaking = {"probability": 0.9}
        capture = self.capture(
            [{**speaking, "speech_started": True}, *[speaking] * 5, {"speech_ended": True}]
        )
        self.assertEqual(len(capture.listen(lambda: True)), 7 * 512)


class ServerTests(unittest.TestCase):
    def test_goodbye_cannot_wake_april_through_her_own_speakers(self):
        spoken = re.search(r'^SLEEP_SPEECH = "(.+)"', SERVER, re.M).group(1)
        for phrase in ("april", "jarvis", "jarvis wake up"):
            self.assertFalse(WakeWordDetector(phrase).detect(spoken))

    def test_sleep_button_can_use_the_voice_thread(self):
        body = SERVER.split("def stop_voice():", 1)[1].split("\n@app.", 1)[0]
        self.assertIn("global voice_thread", body)


if __name__ == "__main__":
    unittest.main()
