"""April must keep working for days, awake or asleep, whatever the PC does."""

import importlib.util
import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import voice.voice_assistant as va
from voice import devices
from voice.audio import AudioNormalizer
from voice.clap_detector import ClapWatcher

SPEC = importlib.util.spec_from_file_location(
    "keep_running", Path(__file__).parents[1] / "scripts" / "keep_running.py"
)
keep_running = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(keep_running)


@pytest.fixture
def driver(monkeypatch):
    """A sound driver whose streams can die, like after the PC slept."""

    state = SimpleNamespace(alive=True, level=0.1, open=0, opened=0, refreshes=0, fail=0)

    class Stream:
        def __init__(self, callback, blocksize, channels, **_):
            if state.fail:
                state.fail -= 1
                raise OSError("no such device")
            self.callback, self.shape = callback, (blocksize, channels)
            self.done = threading.Event()

        def __enter__(self):
            state.open += 1
            state.opened += 1
            self.working = state.alive
            threading.Thread(target=self.run, daemon=True).start()

        def run(self):
            while not self.done.wait(0.005):
                if self.working and state.alive:
                    self.callback(np.full(self.shape, state.level, np.float32), self.shape[0], None, None)

        def abort(self):
            self.done.set()

        def __exit__(self, *_):
            self.done.set()
            state.open -= 1

    def initialize():
        assert state.open == 0, "PortAudio crashes when it restarts with open streams"
        state.refreshes += 1
        state.alive = True

    monkeypatch.setattr(devices.sd, "InputStream", Stream)
    monkeypatch.setattr(devices.sd, "_terminate", lambda: None)
    monkeypatch.setattr(devices.sd, "_initialize", initialize)
    monkeypatch.setattr(devices, "_stale", False)
    monkeypatch.setattr(devices, "_open", 0)
    monkeypatch.setattr(AudioNormalizer, "LOST_AFTER_SECONDS", 0.2)
    monkeypatch.setattr(AudioNormalizer, "get_device_info", lambda self: {
        "index": 0, "name": "Test", "sample_rate": 16000, "channels": 1,
    })
    return state


def test_a_dead_microphone_is_noticed_and_connected_again(driver):
    audio = AudioNormalizer(None)
    stream = audio.stream()
    assert next(stream).any()
    driver.alive = False
    with pytest.raises(devices.MicrophoneLost):
        while True:
            next(stream)
    assert driver.open == 0
    again = audio.stream()
    assert next(again).any()
    assert driver.refreshes == 1
    again.close()


def test_two_listeners_recover_together(driver):
    """While April sleeps, words and claps each have their own stream."""

    seconds = {"words": 0.0, "claps": 0.0}
    stop = threading.Event()

    def listen(name):
        while not stop.is_set():
            try:
                for _ in AudioNormalizer(None).stream():
                    seconds[name] = time.monotonic()
                    if stop.is_set():
                        return
            except Exception:
                stop.wait(0.05)

    threads = [threading.Thread(target=listen, args=(name,)) for name in seconds]
    for thread in threads:
        thread.start()
    try:
        for _ in range(3):
            time.sleep(0.2)
            driver.alive = False
            driver.fail = 2
            deadline = time.monotonic() + 10
            died = time.monotonic()
            while min(seconds.values()) <= died + 0.1 and time.monotonic() < deadline:
                time.sleep(0.02)
            assert min(seconds.values()) > died + 0.1
        assert driver.refreshes >= 3
    finally:
        stop.set()
        for thread in threads:
            thread.join(5)
    assert driver.open == 0


def test_a_microphone_that_sends_only_zeros_is_opened_again(driver, monkeypatch):
    monkeypatch.setattr(AudioNormalizer, "ONLY_ZEROS_SECONDS", 0.1)
    driver.level = 0.0
    assert not any(chunk.any() for chunk in AudioNormalizer(None).stream())
    driver.level = 0.1
    stream = AudioNormalizer(None).stream()
    assert next(stream).any() and driver.refreshes == 1
    stream.close()


def test_claps_are_heard_again_after_the_microphone_was_lost(driver):
    watcher = ClapWatcher(lambda: AudioNormalizer(None), lambda kind: None)
    watcher.start()
    try:
        time.sleep(0.1)
        driver.alive = False
        deadline = time.monotonic() + 8
        while driver.opened < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert driver.opened >= 2 and driver.alive
    finally:
        watcher.stop()


def test_speech_that_was_thrown_away_does_not_block_april():
    a = va.VoiceAssistant.__new__(va.VoiceAssistant)
    a.interrupt_event, a.tts_shutdown = threading.Event(), threading.Event()
    a.speaking = threading.Event()
    a.synthesis_queue = queue.Queue()
    a.playback_condition = threading.Condition()
    a.pending_audio, a.spoken_texts = {}, {}
    # Two chunks were queued, and an interruption swallowed both.
    a.next_speech_id, a.next_playback_id, a.playback_finished_id = 2, 0, -1
    a._stop_interrupt_listener = lambda: None
    playback = threading.Thread(target=a._playback_worker, daemon=True)
    playback.start()
    waiting = threading.Thread(target=a._finish_tts_session, daemon=True)
    waiting.start()
    waiting.join(5)
    a.tts_shutdown.set()
    playback.join(5)
    assert not waiting.is_alive() and a.playback_finished_id == 1


def test_the_voice_worker_is_started_again_after_an_error(monkeypatch):
    from api import server

    runs = []

    def worker():
        runs.append(1)
        if len(runs) == 3:
            server.voice_stop_event.set()

    monkeypatch.setattr(server, "voice_worker", worker)
    monkeypatch.setattr(server, "VOICE_RESTART_SECONDS", 0.01)
    monkeypatch.setattr(server, "voice_thread", None)
    server.voice_stop_event.clear()
    try:
        server.run_voice()
    finally:
        server.voice_stop_event.clear()
    assert len(runs) == 3


def test_a_stuck_sound_driver_shows_in_the_health_check(monkeypatch):
    from api import server

    assert server.health()["status"] == "online"
    monkeypatch.setattr(devices, "_busy_since", time.monotonic() - 100)
    with pytest.raises(server.HTTPException):
        server.health()


@pytest.fixture
def backend(monkeypatch, tmp_path):
    """Runs main() with a fake backend that follows a list of outcomes."""

    monkeypatch.setattr(keep_running, "LOG", tmp_path / "run" / "restarts.log")
    monkeypatch.setattr(keep_running, "prepare_windows", lambda: None)
    monkeypatch.setattr(keep_running.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(keep_running.sys, "argv", ["keep_running.py", "api.server:app"])
    started = []

    def run(*outcomes):
        outcomes = iter(outcomes)
        monkeypatch.setattr(keep_running.subprocess, "Popen",
                            lambda command, cwd, env: started.append(dict(env)))
        monkeypatch.setattr(keep_running, "watch", lambda process, url: next(outcomes))
        assert keep_running.main() == 0
        return started

    return run


def test_the_backend_is_started_again_and_stays_asleep(backend):
    started = backend((0xC0000005, False), (None, True), (0, True))
    assert [env.get("JARVIS_START_ASLEEP") for env in started] == [None, "1", ""]
    assert "0xc0000005" in keep_running.LOG.read_text(encoding="utf-8")


def test_closing_the_window_is_not_a_crash(backend):
    assert len(backend((keep_running.CLOSED_BY_USER, True))) == 1


def test_a_frozen_backend_is_ended_but_a_slow_start_is_not(monkeypatch):
    class Process:
        killed = False

        def wait(self, timeout=None):
            if self.killed:
                return 1
            raise keep_running.subprocess.TimeoutExpired("backend", timeout)

        def kill(self):
            self.killed = True

    answers = iter([None] * 20 + [{"awake": False}] + [None] * 7 + [{"awake": False}] + [None] * 8)
    monkeypatch.setattr(keep_running, "ask_health", lambda url: next(answers))
    process = Process()
    assert keep_running.watch(process, "url") == (None, False)
    assert process.killed and next(answers, "used up") == "used up"


def test_health_is_read_over_http():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" else 503)
            self.end_headers()
            self.wfile.write(json.dumps({"awake": False}).encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        assert keep_running.ask_health(url + "/health") == {"awake": False}
        assert keep_running.ask_health(url + "/broken") is None
    finally:
        server.shutdown()
        server.server_close()
