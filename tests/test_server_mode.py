"""Server mode starts without Windows, sound or speech libraries."""

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from config.server_mode import _wanted

ROOT = Path(__file__).resolve().parents[1]

# Runs in a Python of its own, because the mode is chosen when JARVIS starts.
SCRIPT = r'''
import json, sys
from pathlib import Path

BLOCKED = {"winsound", "winreg", "sounddevice", "torch", "torchaudio",
           "silero_vad", "faster_whisper", "piper", "comtypes", "uiautomation", "mss"}


class Blocker:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in BLOCKED:
            raise ImportError(f"{name} is not on a server")


# mimetypes reads the Windows registry, so it is loaded before the block.
import mimetypes
mimetypes.init()
for name in BLOCKED:
    sys.modules.pop(name, None)
sys.meta_path.insert(0, Blocker())

folder = Path(sys.argv[1])
from memory import long_term, personal
long_term.user_file = lambda: folder / "memory.json"
personal.store_path = lambda: folder / "personal_memory.json"

# Reminders are also saved in Google Calendar. Never in the user's own.
from automation import calendar_auth, google_calendar
saved_online = []


def no_google(*_, **__):
    raise AssertionError("a test tried to use Google Calendar")


google_calendar._run = google_calendar._service = calendar_auth.load_credentials = no_google
google_calendar.insert_reminder = lambda due, message: saved_online.append(message)

# A stand-in for Ollama, so that no test loads a large model.
import ollama, threading, time
from types import SimpleNamespace as Made
calls, loaded = [], threading.Event()


def fake_chat(**request):
    calls.append([threading.current_thread().name, request["model"], request["keep_alive"]])
    loaded.set()
    return Made(message=Made(content="OK"))


ollama.chat = fake_chat
ollama.generate = no_google
ollama.list = lambda: Made(models=[Made(model="llama3.1:8b")])
ollama.ps = lambda: Made(models=[Made(model="llama3.1:8b")] if loaded.is_set() else [])

from voice.voice_assistant import VoiceAssistant
VoiceAssistant.initialize_mcp = lambda self: None

from fastapi.testclient import TestClient
from api import server

result = {}
with TestClient(server.app, base_url="http://127.0.0.1:8000") as client:
    def say(text):
        return client.post("/chat", json={"message": text}).text

    result["health"] = client.get("/health").json()
    result["status"] = client.get("/voice/status").json()
    result["voice"] = [client.post(path).status_code for path in ("/voice/start", "/voice/stop", "/voice/wake")]
    result["reminder"] = say("remind me in 3 hours to call mum")
    result["reminders"] = say("list my reminders")
    result["memory"] = say("remember that my favourite colour is teal")
    result["context"] = server.get_text_chat_memory_context("what is my favourite colour", local=True)
    result["pc"] = say("enable pc control")
    loaded.wait(10)
    result["ollama"] = calls
    result["worker"] = server.voice_thread is not None
server.voice_assistant.shutdown()
result["online"] = saved_online
result["loaded"] = sorted(BLOCKED & set(sys.modules))
print("RESULT" + json.dumps(result))
'''


@pytest.mark.parametrize("value, system, expected", [
    (None, "nt", False), ("", "nt", False), ("0", "nt", False), ("off", "nt", False),
    ("1", "nt", True), (" True ", "nt", True),
    (None, "posix", True), ("0", "posix", True),
])
def test_when_server_mode_is_on(value, system, expected):
    assert _wanted(value, system) is expected


@pytest.fixture(scope="module")
def server_run(tmp_path_factory):
    folder = tmp_path_factory.mktemp("server")
    environment = {
        **os.environ, "JARVIS_SERVER_MODE": "1", "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8",
        "APPDATA": str(folder), "LOCALAPPDATA": str(folder),
    }
    done = subprocess.run(
        [sys.executable, "-c", SCRIPT, str(folder)], cwd=ROOT, env=environment,
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    lines = [line for line in done.stdout.splitlines() if line.startswith("RESULT")]
    assert lines, done.stdout[-3000:] + done.stderr[-3000:]
    return json.loads(lines[0][len("RESULT"):])


def test_it_starts_awake_and_without_sound(server_run):
    health = server_run["health"]
    assert health["status"] == "online"
    assert health["voice"] is False
    assert health["awake"] is True and health["sleeping"] is False
    assert server_run["status"]["available"] is False
    assert server_run["voice"] == [503, 503, 503]
    assert server_run["worker"] is False
    assert server_run["loaded"] == []


def test_reminders_and_memory_work_without_voice(server_run):
    assert server_run["reminder"].startswith("Reminder set for")
    assert "call mum" in server_run["reminders"]
    assert server_run["online"] == ["call mum"]
    assert "ready" not in server_run["memory"]
    assert "teal" in server_run["context"]


def test_the_backup_ai_is_loaded_for_good(server_run):
    assert server_run["ollama"] == [["ollama-keeper", "llama3.1:8b", -1]]


class Stop(Exception):
    pass


@pytest.fixture
def fake_ollama(monkeypatch):
    """Ollama with two installed models. Nothing is really loaded."""

    from providers import ollama_client

    fake = SimpleNamespace(loaded=[], calls=[], down=False)

    def reach():
        if fake.down:
            raise ConnectionError("Ollama is not running")

    def chat(model, keep_alive, **_):
        reach()
        fake.calls.append(("load", model, keep_alive))
        fake.loaded.append(model)
        return SimpleNamespace(message=SimpleNamespace(content="OK"))

    def generate(model, keep_alive):
        reach()
        fake.calls.append(("unload", model, keep_alive))
        fake.loaded.remove(model)

    def models(names):
        reach()
        return SimpleNamespace(models=[SimpleNamespace(model=name) for name in names])

    monkeypatch.setattr(ollama_client, "ollama", SimpleNamespace(
        chat=chat, generate=generate,
        list=lambda: models(["one", "two"]), ps=lambda: models(fake.loaded),
    ))
    fake.client = ollama_client.OllamaClient("one")
    return fake


def keep(fake, *steps):
    """Run keep_loaded(), with one step in place of each wait."""

    steps, waits = iter(steps), []

    def wait(seconds):
        waits.append(seconds)
        step = next(steps, None)
        if step is None:
            raise Stop
        step()

    with pytest.raises(Stop):
        fake.client.keep_loaded(wait)
    return waits


def test_a_loaded_model_is_left_alone_and_a_lost_one_comes_back(fake_ollama):
    waits = keep(fake_ollama, lambda: None, fake_ollama.loaded.clear)
    assert [call[:2] for call in fake_ollama.calls] == [("load", "one"), ("load", "one")]
    assert waits == [60, 60, 60]


def test_it_waits_for_ollama_to_start(fake_ollama):
    fake_ollama.down = True
    waits = keep(fake_ollama, lambda: setattr(fake_ollama, "down", False))
    assert waits == [60, 60] and fake_ollama.loaded == ["one"]


def test_another_model_takes_the_place_of_the_old_one(fake_ollama):
    keep(fake_ollama, lambda: fake_ollama.client.set_model("two"))
    assert fake_ollama.loaded == ["two"]
    assert ("unload", "one", 0) in fake_ollama.calls


def test_a_pc_still_unloads_the_model():
    from providers.ollama_client import OllamaClient
    from providers.provider_manager import ProviderManager

    assert OllamaClient.DEFAULT_KEEP_ALIVE == "30m"
    manager = ProviderManager()
    assert manager.providers["ollama"].get_model() == manager._get_config("ollama", "model")


def test_pc_control_is_refused(server_run):
    assert "running on a server" in server_run["pc"]
