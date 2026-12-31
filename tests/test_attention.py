"""April answers only what is said to her, without needing her name."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from config.groq_keys import GroqKeyPool
from voice.attention import Attention

SERVER = (Path(__file__).parents[1] / "api" / "server.py").read_text(encoding="utf-8")


class FakeAI:
    def __init__(self, *answers):
        self.answers, self.requests = list(answers), []

    def __call__(self, key):
        return SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=self.create))
        )

    def create(self, **request):
        self.requests.append(request)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, bool):
            answer = json.dumps({"for_assistant": answer})
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=answer))]
        )

    def saw(self, number=-1):
        return json.loads(self.requests[number]["messages"][1]["content"])


class AttentionTests(unittest.TestCase):
    def make(self, *answers, **settings):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = Path(folder.name) / ".env"
        env.write_text("GROQ_API_KEY=a\nGROQ_API_KEY_2=b\n")
        self.now = 1000.0
        self.ai = FakeAI(*answers)
        settings = {"engine": "groq", "only_when_addressed": True, **settings}
        return Attention(
            lambda: settings, self.ai,
            GroqKeyPool(env, Path(folder.name) / "keys.json"), lambda: self.now,
        )

    def test_clear_cases_never_ask_the_ai(self):
        attention = self.make()
        for text in (
            "April, are you coming", "Jarvis open Chrome", "Wake up", "Stop",
            "Go to sleep.", "sleep now", "scan my network",
            "add groq key gsk_abcdefgh12345", "here it is gsk_abcdefgh12345",
        ):
            self.assertTrue(attention.is_for_me(text)[0], text)
        self.assertEqual(self.ai.requests, [])

    def test_the_ai_decides_the_rest(self):
        attention = self.make(True, False)
        self.assertTrue(attention.is_for_me("what's the weather")[0])
        self.assertFalse(attention.is_for_me("are you coming tonight bro")[0])

    def test_a_short_reply_to_her_question(self):
        attention = self.make(False, False)
        attention.spoke("Do you want your updates?")
        self.now += 3600  # there is no time limit
        self.assertTrue(attention.is_for_me("yes please")[0])
        self.assertFalse(attention.is_for_me("he said he would come around nine")[0])
        attention.spoke("Done.")
        self.assertFalse(attention.is_for_me("yes")[0])

    def test_what_the_ai_sees(self):
        attention = self.make(False, True, True)
        attention.is_for_me("did you eat")
        attention.spoke("My secret scan result", private=True)
        history = [{"role": "user", "content": str(n)} for n in range(9)]
        attention.is_for_me("and tomorrow", history)
        before = self.ai.saw()
        self.assertEqual(before["assistant_last_said"], "")
        self.assertEqual([t["text"] for t in before["conversation_with_assistant"]], list("5678"))
        # Neither time nor an ignored sentence may make her stricter.
        self.assertNotIn("did you eat", str(before))
        self.now += 3600
        attention.is_for_me("and tomorrow", history)
        self.assertEqual(self.ai.saw(), before)

    def test_without_the_ai_only_talk_between_people_is_ignored(self):
        attention = self.make(TimeoutError())
        for text in ("Open Chrome", "I'm bored", "It's too loud", "Are you there"):
            self.assertTrue(attention.is_for_me(text)[0], text)
        for text in ("Bro that was crazy", "Are you coming tonight", "Yeah and then she left"):
            self.assertFalse(attention.is_for_me(text)[0], text)
        self.assertEqual(len(self.ai.requests), 1)  # paused after the failure

    def test_the_ai_is_asked_again_after_the_pause(self):
        attention = self.make(TimeoutError(), True)
        self.assertFalse(attention.is_for_me("bro that was crazy")[0])
        self.now += 61
        self.assertTrue(attention.is_for_me("bro that was crazy")[0])

    def test_unusable_answers_fall_back(self):
        for answer in ("", "maybe", "[]", '{"for_assistant": "yes"}', None):
            attention = self.make(answer)
            self.assertTrue(attention.is_for_me("Open Chrome")[0], answer)

    def test_a_used_up_key_tries_the_next(self):
        used_up = Exception("limit")
        used_up.status_code = 429
        attention = self.make(used_up, True)
        self.assertTrue(attention.is_for_me("bro that was crazy")[0])

    def test_a_used_up_limit_does_not_pause_the_ai(self):
        def used_up():
            error = Exception("limit")
            error.status_code = 429
            return error

        attention = self.make(*[used_up() for _ in range(4)])
        self.assertFalse(attention.is_for_me("bro that was crazy")[0])
        self.assertEqual(attention._skip_ai_until, 0)
        self.assertEqual(len(self.ai.requests), 4)  # both keys, both models
        self.assertFalse(attention.is_for_me("bro that was crazy")[0])
        self.assertEqual(len(self.ai.requests), 4)  # all of them are resting

    def test_a_removed_model_uses_the_other_one(self):
        gone = Exception("no such model")
        gone.status_code = 404
        attention = self.make(gone, True)
        self.assertTrue(attention.is_for_me("bro that was crazy")[0])
        self.assertEqual(
            [r["model"] for r in self.ai.requests], list(Attention.MODELS)
        )

    def test_chat_keeps_its_own_limit(self):
        from config.settings import load_config

        groq = load_config()["groq"]
        self.assertNotIn(groq["model"], Attention.MODELS)
        self.assertNotIn(groq["special_model"], Attention.MODELS)

    def test_local_engine_never_contacts_groq(self):
        attention = self.make(engine="local")
        self.assertFalse(attention.is_for_me("bro that was crazy")[0])
        self.assertEqual(self.ai.requests, [])

    def test_switched_off(self):
        attention = self.make(only_when_addressed=False)
        self.assertTrue(attention.is_for_me("bro that was crazy")[0])

    def test_a_waiting_security_question_survives(self):
        from security import commands

        with patch.object(commands, "_pending", None):
            commands._ask(1)
            self.assertTrue(self.make().is_for_me("yes")[0])
            self.assertTrue(commands.has_pending())

    def test_the_server_checks_before_the_name_is_removed(self):
        awake = SERVER.index("Waiting for command...")
        check = SERVER.index("attention.is_for_me(", awake)
        self.assertLess(check, SERVER.index("wake_detector.detect(", awake))
        self.assertLess(check, SERVER.index("voice_assistant.process(", awake))


if __name__ == "__main__":
    unittest.main()
