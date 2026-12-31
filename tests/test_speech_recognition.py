"""Hearing commands: clean audio, whole sentences, and Groq with a local backup."""

import io
import re
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import voice.voice_assistant as va
from config.groq_keys import GroqKeyPool
from voice.audio import Resampler
from voice.speech_capture import SpeechCapture
from voice.stt import CommandTranscriber, SpeechToText
from voice.vad import VoiceActivityDetector

SPEECH = np.full(16000, 0.1, np.float32)


def tone(pitch, rate, seconds=2):
    return np.sin(2 * np.pi * pitch * np.arange(int(rate * seconds)) / rate).astype(np.float32)


def convert(audio, rate, block=None):
    resampler = Resampler(rate)
    block = block or round(rate * 0.032)
    return np.concatenate(
        [resampler.process(audio[i:i + block]) for i in range(0, len(audio), block)]
    )


class ResamplerTests(unittest.TestCase):
    def test_sound_too_high_for_16_khz_is_removed(self):
        for rate in (44100, 48000):
            for pitch in (10000, 12000, 14000):
                level = np.sqrt((convert(tone(pitch, rate), rate)[200:] ** 2).mean())
                self.assertLess(level, 0.707 * 0.01, (rate, pitch))

    def test_speech_pitches_are_kept_without_distortion(self):
        for rate in (8000, 44100, 48000):
            for pitch in (300, 1000, 3000):
                output = convert(tone(pitch, rate), rate)[200:16200]
                spectrum = np.abs(np.fft.rfft(output * np.hanning(len(output)))) ** 2
                near = slice(pitch - 5, pitch + 6)
                rest = spectrum.sum() - spectrum[near].sum()
                self.assertLess(rest, spectrum.sum() * 1e-5, (rate, pitch))
                self.assertAlmostEqual(float(np.sqrt((output**2).mean())), 0.707, 2)

    def test_block_size_makes_no_difference(self):
        audio = np.random.default_rng(0).standard_normal(44100).astype(np.float32)
        whole = convert(audio, 44100, len(audio))
        for block in (7, 441, 1411):
            np.testing.assert_allclose(convert(audio, 44100, block), whole, atol=1e-5)

    def test_length(self):
        for rate in (8000, 44100, 48000):
            self.assertAlmostEqual(len(convert(tone(300, rate), rate)), 32000, delta=60)

    def test_16_khz_is_left_alone(self):
        np.testing.assert_array_equal(convert(SPEECH, 16000), SPEECH)


class ScriptedVad(VoiceActivityDetector):
    """The real start and end rules, with given probabilities."""

    def __init__(self, probabilities):
        self.in_speech = True  # as if left over from a cut-off command
        self.probabilities = iter(probabilities)

    def speech_probability(self, audio):
        return next(self.probabilities)


class CaptureTests(unittest.TestCase):
    def capture(self, probabilities, level=0.1):
        chunks = [np.full(512, level, np.float32) for _ in probabilities]
        audio = SimpleNamespace(stream=lambda: iter(chunks))
        return SpeechCapture(audio, ScriptedVad(probabilities)).listen()

    def test_half_a_second_before_speech_is_kept(self):
        # 40 quiet chunks, 10 of speech, then silence.
        heard = self.capture([0.1] * 40 + [0.9] * 10 + [0.1] * 40)
        self.assertEqual(len(heard) // 512, 16 + 8 + 28)

    def test_a_short_pause_does_not_end_the_command(self):
        pause = [0.1] * 25  # 0.8 seconds
        heard = self.capture([0.9] * 10 + pause + [0.9] * 10 + [0.1] * 40)
        self.assertEqual(len(heard) // 512, 10 + 25 + 10 + 28)

    def test_quiet_speech_is_raised_and_loud_speech_is_not_changed(self):
        script = [0.9] * 10 + [0.1] * 40
        self.assertAlmostEqual(float(self.capture(script, 0.01).max()), 0.1, 4)
        self.assertAlmostEqual(float(self.capture(script, 0.5).max()), 0.5, 4)

    def test_raising_never_clips(self):
        capture = SpeechCapture(None, ScriptedVad([]))
        audio = np.full(5120, 0.01, np.float32)
        audio[100] = 0.8
        self.assertLessEqual(float(capture._raise_level(audio).max()), 0.951)


    def test_a_short_word_is_kept_but_a_noise_is_not(self):
        self.assertGreater(len(self.capture([0.9] * 6 + [0.1] * 40)), 0)
        self.assertEqual(len(self.capture([0.9] * 3 + [0.1] * 40)), 0)  # a click
        self.assertEqual(len(self.capture([0.6] * 20 + [0.1] * 40)), 0)  # a hum


class FakeGroq:
    def __init__(self, *replies):
        self.replies, self.keys, self.requests = list(replies), [], []

    def __call__(self, key):
        self.keys.append(key)
        create = SimpleNamespace(create=self.create)
        return SimpleNamespace(audio=SimpleNamespace(transcriptions=create))

    def create(self, **request):
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def reply(text, silent=0.0, certain=-0.1):
    return SimpleNamespace(
        text=text,
        segments=[{"text": text, "no_speech_prob": silent, "avg_logprob": certain}],
    )


class Rejected(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status_code = status


class TranscriberTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = Path(folder.name) / ".env"
        env.write_text("GROQ_API_KEY=a\nGROQ_API_KEY_2=b\nGROQ_API_KEY_3=c\n")
        self.pool = GroqKeyPool(env, Path(folder.name) / "keys.json")
        self.pool.set_active(self.pool.keys()[1])

    def make(self, groq, engine="groq"):
        self.local = []
        base = SimpleNamespace(
            model_size="base",
            transcribe=lambda audio, words=None: self.local.append(words) or "local",
        )
        settings = lambda: {"engine": engine, "vocabulary": ["April", "Diljit"]}
        return CommandTranscriber(base, settings, groq, self.pool)

    def test_groq_gets_a_wav_and_the_vocabulary(self):
        groq = FakeGroq(reply(" Open Chrome."))
        self.assertEqual(self.make(groq).transcribe(SPEECH), "Open Chrome.")
        request = groq.requests[0]
        self.assertEqual(request["prompt"], "April, Diljit")
        with wave.open(io.BytesIO(request["file"][1])) as wav:
            self.assertEqual((wav.getframerate(), wav.getnframes()), (16000, 16000))
        self.assertEqual(self.local, [])

    def test_a_rejected_key_tries_the_next_without_saving_it(self):
        groq = FakeGroq(Rejected(429), reply("hi"))
        self.assertEqual(self.make(groq).transcribe(SPEECH), "hi")
        self.assertEqual(groq.keys, ["b", "c"])
        self.assertEqual(self.pool.active().value, "b")

    def test_a_timeout_uses_this_pc_and_pauses_groq(self):
        groq = FakeGroq(TimeoutError("timed out"), reply("back"))
        stt = self.make(groq)
        self.assertEqual(stt.transcribe(SPEECH), "local")
        self.assertEqual(stt.transcribe(SPEECH), "local")
        self.assertEqual(groq.keys, ["b"])
        self.assertEqual(self.local, ["April, Diljit"] * 2)
        stt._skip_groq_until = 0
        self.assertEqual(stt.transcribe(SPEECH), "back")

    def test_all_keys_rejected_uses_this_pc(self):
        groq = FakeGroq(*[Rejected(401)] * 3)
        self.assertEqual(self.make(groq).transcribe(SPEECH), "local")
        self.assertEqual(groq.keys, ["b", "c", "a"])

    def test_local_engine_never_contacts_groq(self):
        groq = FakeGroq()
        self.assertEqual(self.make(groq, "local").transcribe(SPEECH), "local")
        self.assertEqual(groq.keys, [])

    def test_unreadable_settings_keep_audio_on_this_pc(self):
        groq = FakeGroq()
        stt = self.make(groq)
        stt._settings = lambda: 1 / 0
        self.assertEqual(stt.transcribe(SPEECH), "local")
        self.assertEqual(groq.keys, [])

    def test_words_invented_for_silence_are_dropped(self):
        groq = FakeGroq(reply("Thank you.", 0.9, -0.9), reply("Stop.", 0.9, -0.2))
        stt = self.make(groq)
        self.assertEqual(stt.transcribe(SPEECH), "")
        self.assertEqual(stt.transcribe(SPEECH), "Stop.")

    def test_words_groq_invented_for_noise_are_dropped(self):
        # Real answers to recordings of noise. Groq gives no_speech_prob 0.
        stt = self.make(FakeGroq())
        hint = "April, Jarvis, Spotify, YouTube, Gmail, Chrome, WhatsApp, VS Code"
        for text, certain in (
            (".", -0.39),
            ("3", -0.98),
            ("Thank you.", -0.95),
            ("Sous-titrage ST' 501", -0.75),
            ("Sotify, YouTube, Gmail, C", -1.16),
            ("April, Jarvis, Spotify, YouTube, Gmail, CQ", -0.22),
        ):
            self.assertEqual(stt._text(reply(text, 0, certain), hint), "", text)

    def test_real_commands_are_kept(self):
        stt = self.make(FakeGroq())
        hint = "April, Jarvis, Spotify, YouTube, Gmail, Chrome, WhatsApp, VS Code"
        for text, certain in (
            ("April", -0.63),
            ("Spotify", -0.59),
            ("Next video", -0.74),
            ("Thank you", -0.59),
            ("Open Spotify, YouTube and Gmail", -0.5),
        ):
            self.assertEqual(stt._text(reply(text, 0, certain), hint), text)

    def test_this_pc_also_drops_invented_words(self):
        stt = SpeechToText.__new__(SpeechToText)
        heard = [
            SimpleNamespace(text=" You", no_speech_prob=0.895, avg_logprob=-0.93),
            SimpleNamespace(text=" next video", no_speech_prob=0.04, avg_logprob=-0.89),
        ]
        stt.model = SimpleNamespace(transcribe=lambda *_, **__: (heard, None))
        self.assertEqual(stt.transcribe(SPEECH), "next video")


class LanguageTests(unittest.TestCase):
    def scored(self, score, seconds=4):
        stt = SpeechToText.__new__(SpeechToText)
        stt.model = SimpleNamespace(
            detect_language=lambda audio: ("pa", 0.9, [("pa", 0.9), ("en", score)])
        )
        return stt.is_english(np.zeros(int(16000 * seconds), np.float32))

    def test_scores(self):
        self.assertIs(self.scored(0.95), True)
        self.assertIsNone(self.scored(0.5))
        self.assertIs(self.scored(0.05), False)
        self.assertIsNone(self.scored(0.05, seconds=2))  # "yes" must not be lost

    def listen(self, english, enabled=True):
        """Return (text, what the command transcriber was asked)."""

        asked = []

        def is_english(audio):
            if isinstance(english, Exception):
                raise english
            return english

        a = va.VoiceAssistant.__new__(va.VoiceAssistant)
        a.capture = SimpleNamespace(listen=lambda *_: SPEECH)
        a.stt = SimpleNamespace(is_english=is_english, transcribe=lambda audio: "April")
        a.command_stt = SimpleNamespace(
            transcribe=lambda audio, **options: asked.append(options) or "hi"
        )
        with patch.object(va, "get_speech_settings", lambda: {"english_only": enabled}):
            self.assertEqual(a.listen(local_only=True), "April")
            foreign = a.last_speech_was_foreign()
            return a.listen(), asked, foreign

    def test_other_languages_are_never_transcribed(self):
        self.assertEqual(self.listen(False), (None, [], True))

    def test_unsure_speech_is_checked_again(self):
        self.assertEqual(self.listen(None), ("hi", [{"check_language": True}], False))

    def test_english_a_failed_check_and_switched_off_work_as_before(self):
        for arguments in ((True,), (OSError("broken"),), (False, False)):
            self.assertEqual(self.listen(*arguments), ("hi", [{}], False))

    def test_groq_names_the_language_only_when_asked(self):
        make = TranscriberTests("setUp")
        make.setUp()
        self.addCleanup(make.doCleanups)
        for language, expected in (("Punjabi", ""), ("English", "hello there")):
            answer = reply("hello there")
            answer.language = language
            groq = FakeGroq(answer, answer)
            stt = make.make(groq)
            self.assertEqual(stt.transcribe(SPEECH, check_language=True), expected)
            self.assertEqual(stt.transcribe(SPEECH), "hello there")
            self.assertNotIn("language", groq.requests[0])
            self.assertEqual(groq.requests[1]["language"], "en")


class PrivacyTests(unittest.TestCase):
    def test_local_only_listening_never_uses_the_command_transcriber(self):
        a = va.VoiceAssistant.__new__(va.VoiceAssistant)
        a.capture = SimpleNamespace(listen=lambda *_: SPEECH)
        a.stt = SimpleNamespace(
            transcribe=lambda audio: "from this pc", is_english=lambda audio: True
        )
        a.command_stt = SimpleNamespace(transcribe=lambda audio: "from groq")
        self.assertEqual(a.listen(local_only=True), "from this pc")
        self.assertEqual(a.listen(), "from groq")

    def test_the_server_sleeps_with_local_listening(self):
        server = (Path(__file__).parents[1] / "api" / "server.py").read_text(encoding="utf-8")
        calls = re.findall(r"voice_assistant\.listen\(\n(.*?)\n +\)", server, re.S)
        self.assertEqual(len(calls), 2)
        self.assertIn("local_only=True", calls[0])
        self.assertNotIn("local_only", calls[1])


if __name__ == "__main__":
    unittest.main()
