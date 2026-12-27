"""Look at the screen, take one checked step, look again."""

from __future__ import annotations

import ctypes
import json
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from control import actions, safety
from control.actions import Stopped
from vision import elements, gemini_vision, screen
from vision.elements import Element, Observation
from vision.gemini_vision import VisionProblem
from vision.screen import ScreenProblem, Window

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
STATE_PATH = DATA_DIR / "pc_control.json"
LOG_PATH = DATA_DIR / "pc_control.log"

MAX_STEPS = 40
MAX_SECONDS = 300
CONFIRM_SECONDS = 60
MOUSE_SLACK = 40
SETTLE_SECONDS = 0.8
CONTROL_IDLE_SECONDS = 300
RESUME_SECONDS = 300
NUDGE_PIXELS = 150

OFF_MESSAGE = (
    "PC control is off. When it's on, I send pictures of your screen to Google's Gemini during a task, "
    "and its free plan may use them to improve Google's products. Say 'enable PC control' to turn it on."
)
STOPPED_MESSAGE = "Okay, I stopped."

_CLICKED = {"click": "Clicked", "double_click": "Double-clicked", "right_click": "Right-clicked", "move": "Pointing at"}


def is_enabled() -> bool:
    try:
        return json.loads(STATE_PATH.read_text("utf-8")).get("enabled") is True
    except (OSError, ValueError, AttributeError):
        return False


def set_enabled(enabled: bool) -> None:
    STATE_PATH.write_text(json.dumps({"enabled": enabled}), "utf-8")


def _log(action: str, app: str, result: str) -> None:
    """Note what was done, never what was typed or seen."""

    try:
        with LOG_PATH.open("a", encoding="utf-8") as file:
            file.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\t{action}\t{app}\t{result}\n")
    except OSError as error:
        print(f"[PC CONTROL] Could not write the log: {error}")


@contextmanager
def _windows_access():
    """Each caller has its own thread, and Windows needs setting up per thread."""

    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        screen.use_real_pixels()
        yield


@dataclass
class _Task:
    goal: str
    steps_left: int = MAX_STEPS
    seconds_left: float = MAX_SECONDS
    done: list[str] = field(default_factory=list)
    recent: list[str] = field(default_factory=list)
    single: bool = False


@dataclass(frozen=True)
class _Pending:
    task: _Task
    step: dict
    window: Window
    target: Element | None
    focused: Element | None
    until: float


def _same(first: Element | None, second: Element | None) -> bool:
    if first is None or second is None:
        return first is second
    return (first.kind, first.name) == (second.kind, second.name) and all(
        abs(one - two) <= 10 for one, two in zip(first.rect, second.rect)
    )


class Agent:
    def __init__(self):
        self._busy = threading.Lock()
        self._stop = threading.Event()
        self._pending: _Pending | None = None
        self._pending_lock = threading.Lock()
        self._cursor: tuple[int, int] | None = None
        self._should_stop: Callable[[], bool] | None = None
        self._control_until: float | None = None
        self._unfinished: tuple[_Task, float] | None = None

    # ---- state -------------------------------------------------

    def is_running(self) -> bool:
        return self._busy.locked()

    def has_pending(self) -> bool:
        with self._pending_lock:
            return self._pending is not None and time.monotonic() < self._pending.until

    def in_control(self) -> bool:
        """True while anything that isn't another command counts as a PC task."""

        return self._control_until is not None and is_enabled() and (
            self.is_running() or time.monotonic() < self._control_until
        )

    def take_control(self) -> str:
        if not is_enabled():
            return OFF_MESSAGE
        self._control_until = time.monotonic() + CONTROL_IDLE_SECONDS
        return "I have control. Tell me what to do on your PC, and say 'release control' when you're done."

    def release_control(self) -> str:
        had_control = self.in_control()
        self._control_until = None
        self._unfinished = None
        self.stop()
        return "Okay, I've let go of your PC." if had_control else "I wasn't in control of your PC."

    def can_continue(self) -> bool:
        return self._unfinished is not None and time.monotonic() < self._unfinished[1]

    def _keep(self, task: _Task) -> None:
        self._unfinished = (task, time.monotonic() + RESUME_SECONDS)

    def forget_question(self) -> None:
        """Drop an unanswered question, so a later "yes" can't mean this one."""

        self._take_pending()

    def _take_pending(self) -> _Pending | None:
        with self._pending_lock:
            pending, self._pending = self._pending, None
        return pending if pending and time.monotonic() < pending.until else None

    def stop(self) -> str:
        had_question = self._take_pending() is not None
        self._unfinished = None
        if self.is_running():
            self._stop.set()
            return STOPPED_MESSAGE
        return STOPPED_MESSAGE if had_question else "I'm not doing anything on your PC."

    def _check_stop(self, expected: tuple[int, int] | None = None) -> None:
        """``expected`` is where a step in progress has just put the cursor."""

        if self._stop.is_set() or (self._should_stop and self._should_stop()):
            raise Stopped
        expected = expected or self._cursor
        if expected is not None:
            x, y = actions.cursor()
            if abs(x - expected[0]) > MOUSE_SLACK or abs(y - expected[1]) > MOUSE_SLACK:
                raise Stopped

    def _watch_hotkey(self, finished: threading.Event) -> None:
        """Ctrl+Alt+Q stops everything, whatever window is in front."""

        pressed = ctypes.windll.user32.GetAsyncKeyState
        while not finished.wait(0.03):
            if all(pressed(code) & 0x8000 for code in (0x11, 0x12, ord("Q"))):
                self._stop.set()
                return

    # ---- commands ----------------------------------------------

    def _run(self, work: Callable[[], str], should_stop=None) -> str:
        if not is_enabled():
            return OFF_MESSAGE
        if not self._busy.acquire(blocking=False):
            return "I'm still working on your PC. Say 'stop' to cancel that."
        finished = threading.Event()
        try:
            self._stop.clear()
            self._cursor = None
            self._should_stop = should_stop
            threading.Thread(target=self._watch_hotkey, args=(finished,), daemon=True).start()
            with _windows_access():
                return work()
        except Stopped:
            return STOPPED_MESSAGE
        except (ScreenProblem, VisionProblem) as error:
            return str(error)
        except Exception as error:
            print(f"[PC CONTROL] {type(error).__name__}: {error}")
            return "Something went wrong while I was using your PC, so I stopped."
        finally:
            finished.set()
            self._should_stop = None
            if self._control_until is not None:
                self._control_until = max(self._control_until, time.monotonic() + CONTROL_IDLE_SECONDS)
            self._busy.release()

    def look(self, question: str, should_stop=None) -> str:
        self._take_pending()

        def work():
            observation = elements.observe()
            _log("look", observation.window.process, "sent")
            reply = gemini_vision.answer(question, observation)
            self._check_stop()
            return reply

        return self._run(work, should_stop)

    def start(self, goal: str, should_stop=None) -> str:
        self._take_pending()
        self._unfinished = None
        return self._run(lambda: self._continue(_Task(goal)), should_stop)

    def resume(self, should_stop=None) -> str:
        """Carry on with a task that ran out of steps or needed the user."""

        if not self.can_continue():
            return "There is nothing to continue."
        self._take_pending()
        (task, _), self._unfinished = self._unfinished, None
        task.steps_left, task.seconds_left, task.recent = MAX_STEPS, MAX_SECONDS, []
        return self._run(lambda: self._continue(task), should_stop)

    def single(self, *steps: dict, should_stop=None) -> str:
        """Exactly what the user named, such as 'press ctrl s'."""

        self._take_pending()

        def work():
            for step in steps:
                observation = elements.observe(picture=False)
                reply = self._take_step(_Task("", single=True), {"risky": False, **step}, observation)
                if reply:
                    return reply
            return "Done."

        return self._run(work, should_stop)

    def click_here(self, action: str, should_stop=None) -> str:
        """Click wherever the user has put the cursor."""

        self._take_pending()

        def work():
            step = {"action": action, "at": actions.cursor(), "risky": False}
            observation = elements.observe(picture=False)
            return self._take_step(_Task("", single=True), step, observation) or "Done."

        return self._run(work, should_stop)

    def move_cursor(self, place: str, should_stop=None) -> str:
        """Nudge the cursor ('left'), or send it to a part of the screen ('top right')."""

        self._take_pending()

        def work():
            observation = elements.observe(picture=False)
            left, top, right, bottom = observation.area
            words = place.split()
            if len(words) == 1 and words[0] in ("left", "right", "up", "down"):
                x, y = actions.cursor()
                x += {"left": -NUDGE_PIXELS, "right": NUDGE_PIXELS}.get(words[0], 0)
                y += {"up": -NUDGE_PIXELS, "down": NUDGE_PIXELS}.get(words[0], 0)
            else:
                across = 5 if "left" in words else 95 if "right" in words else 50
                down = 5 if "top" in words else 95 if "bottom" in words else 50
                x = left + (right - left) * across // 100
                y = top + (bottom - top) * down // 100
            at = (min(max(x, left), right - 1), min(max(y, top), bottom - 1))
            step = {"action": "move", "at": at, "risky": False}
            return self._take_step(_Task("", single=True), step, observation) or "Done."

        return self._run(work, should_stop)

    def change_window(self, change: str, name: str = "", should_stop=None) -> str:
        """Close, minimize, maximize or restore the window in use, or a named one."""

        self._take_pending()

        def work():
            window = actions.find_window(name, whole_words=True) if name else None
            if name and window is None:
                return f"I can't find an open window called {name}."
            observation = elements.observe(window, picture=False)
            step = {"action": "window", "change": change, "risky": False}
            return self._take_step(_Task("", single=True), step, observation) or "Done."

        return self._run(work, should_stop)

    def click_named(self, name: str, action: str = "click", should_stop=None) -> str:
        """Use a control by name. Falls back to looking for it in the picture."""

        self._take_pending()

        def work():
            observation = elements.observe(picture=False)
            wanted = name.lower().strip()
            matches = [item for item in observation.elements if item.name.lower() == wanted]
            matches = matches or [item for item in observation.elements if wanted in item.name.lower()]
            if len(matches) > 1:
                names = ", ".join(dict.fromkeys(item.name for item in matches[:4]))
                return f"I can see {len(matches)} matches: {names}. Which one? Say more of its name or where it is."
            if not matches:
                wish = (f"Move the cursor to '{name}' without clicking" if action == "move"
                        else f"{action.replace('_', '-').capitalize()} '{name}' once")
                return self._continue(_Task(f"{wish}, then you are done.", steps_left=3))
            step = {"action": action, "element": matches[0].number, "risky": False}
            return self._take_step(_Task(name, single=True), step, observation) or (
                f"{_CLICKED[action]} {matches[0].name}."
            )

        return self._run(work, should_stop)

    def confirm(self, should_stop=None) -> str:
        pending = self._take_pending()
        if pending is None:
            return "There is nothing to confirm."

        def work():
            actions.activate(pending.window)
            observation = elements.observe(pending.window, picture=False)
            step = dict(pending.step)
            changed = (observation.window.title, observation.window.rect) != (pending.window.title, pending.window.rect)
            if pending.target is not None:
                match = next((item for item in observation.elements if _same(item, pending.target)), None)
                changed = changed or match is None
                if match:
                    for key in ("element", "x", "y", "at"):
                        step.pop(key, None)
                    step["element"] = match.number
            if step["action"] in ("type", "press"):
                changed = changed or not _same(observation.focused, pending.focused)
            if changed:
                _log(step["action"], pending.window.process, "dropped, screen changed")
                return "The screen changed since I asked, so I didn't do it. Please ask me again."
            verdict = safety.check(step, observation, pending.task.goal, pending.task.single)
            if verdict.decision == safety.BLOCK:
                return verdict.reason
            self._do(pending.task, step, observation)
            return "Done." if pending.task.single else self._continue(pending.task)

        return self._run(work, should_stop)

    def decline(self) -> str:
        self._take_pending()
        return "Okay, I won't."

    # ---- the loop ----------------------------------------------

    def _continue(self, task: _Task) -> str:
        started = time.monotonic()
        try:
            while task.steps_left > 0:
                if time.monotonic() - started > task.seconds_left:
                    self._keep(task)
                    return "That was taking too long, so I stopped. Say 'continue' to let me carry on."
                task.steps_left -= 1
                self._check_stop()
                observation = elements.observe()
                _log("look", observation.window.process, "sent")
                step = gemini_vision.next_step(task.goal, task.done, observation)
                self._check_stop()
                if step["action"] == "done":
                    return step.get("message") or "Done."
                if step["action"] == "ask_user":
                    self._keep(task)
                    return f"{step.get('message') or 'I need your help with the next part.'} Then say 'continue'."
                signature = json.dumps(step, sort_keys=True) + observation.window.title
                task.recent = (task.recent + [signature])[-3:]
                if step["action"] not in ("scroll", "wait") and task.recent.count(signature) == 3:
                    return "I kept trying the same thing without getting anywhere, so I stopped."
                question = self._take_step(task, step, observation)
                if question:
                    return question
            self._keep(task)
            return "I ran out of steps before finishing. Check how far I got, then say 'continue'."
        finally:
            task.seconds_left -= time.monotonic() - started

    def _take_step(self, task: _Task, step: dict, observation: Observation) -> str | None:
        """Do a step, or return the question or refusal to say instead."""

        if step["action"] in ("click", "double_click", "right_click", "drag", "type", "press", "scroll", "move"):
            actions.activate(observation.window)
            # Judge typing by the field that is selected at this moment.
            observation = replace(observation, focused=elements.read_focus())
            if "element" in step and observation.element(step["element"]) is None:
                task.done.append(f"control {step['element']} does not exist; choose again")
                return "I can't find that button any more." if task.single else None
        verdict = safety.check(step, observation, task.goal, task.single)
        if verdict.decision == safety.BLOCK:
            _log(step["action"], observation.window.process, "refused")
            return verdict.reason
        if verdict.decision == safety.ASK:
            with self._pending_lock:
                self._pending = _Pending(
                    task, step, observation.window, safety.element_of(step, observation),
                    observation.focused, time.monotonic() + CONFIRM_SECONDS,
                )
            _log(step["action"], observation.window.process, "asked")
            place = observation.window.title[:60] or observation.window.process
            return f"I'm about to {verdict.reason} in {place}. Should I? Say yes or no."
        self._do(task, step, observation)
        return None

    def _do(self, task: _Task, step: dict, observation: Observation) -> None:
        result = actions.perform(step, observation, self._check_stop)
        self._cursor = actions.cursor()
        _log(step["action"], observation.window.process, "done")
        task.done.append(f"{safety.describe(step, observation)}: {result}")
        time.sleep(2.0 if step["action"] in ("open_app", "open_site") else SETTLE_SECONDS)


agent = Agent()
