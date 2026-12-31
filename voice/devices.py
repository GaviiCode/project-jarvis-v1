"""Opens and closes microphone streams safely, for as long as April runs.

PortAudio reads the list of sound devices once, at startup, and must not be
used by two threads at the same time. After the PC slept or a microphone was
unplugged, the list is out of date, and it can only be read again while no
stream is open.
"""

import threading
import time
from contextlib import contextmanager

import sounddevice as sd


class MicrophoneLost(RuntimeError):
    """The microphone stopped sending sound."""


# How long a refresh waits for the other streams to end.
REFRESH_WAIT_SECONDS = 3

_changed = threading.Condition(threading.RLock())
_open = 0
_stale = False
_generation = 0
_busy_since = None


def generation():
    """Changes when every long-running stream has to end and open again."""

    return _generation


def request_refresh():
    """Read the device list again before the next stream opens."""

    global _stale, _generation
    with _changed:
        _stale = True
        _generation += 1


def busy_seconds():
    """How long the sound driver has been working on one request."""

    since = _busy_since
    return 0.0 if since is None else time.monotonic() - since


@contextmanager
def _using_driver():
    global _busy_since
    with _changed:
        outer, _busy_since = _busy_since, _busy_since or time.monotonic()
        try:
            yield
        finally:
            _busy_since = outer


def _refresh():
    global _stale
    if not _stale:
        return
    if _changed.wait_for(lambda: _open == 0, REFRESH_WAIT_SECONDS) and _stale:
        with _using_driver():
            sd._terminate()
            sd._initialize()
        print("[AUDIO] Sound devices were read again.")
    # If a stream stayed open, try with the old list. Failing asks again.
    _stale = False


@contextmanager
def microphone_stream(options):
    """Run an sd.InputStream. options() returns its arguments.

    options is a function, because device numbers can change in a refresh.
    """

    global _open
    with _changed:
        _refresh()
        with _using_driver():
            try:
                stream = sd.InputStream(**options())
                stream.__enter__()
            except Exception:
                request_refresh()
                raise
        _open += 1

    try:
        yield stream
    finally:
        with _changed:
            try:
                with _using_driver():
                    # Unlike stop(), abort() doesn't wait for a dead device.
                    getattr(stream, "abort", lambda: None)()
                    stream.__exit__(None, None, None)
            finally:
                _open -= 1
                _changed.notify_all()


def find_microphone(manager):
    """The current microphone of a MicrophoneManager, or None."""

    with _changed:
        try:
            return manager.get_active_microphone()
        except Exception as error:
            print(f"[MIC] Could not look for the microphone: {error}")
            return None
