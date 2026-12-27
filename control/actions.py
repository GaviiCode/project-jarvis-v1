"""Move the mouse, type and switch windows. There is no way to run a command."""

from __future__ import annotations

import ctypes
import re
import time
from collections.abc import Callable
from ctypes import wintypes

from control.safety import element_of, normal_keys, point_of
from vision import screen
from vision.elements import Observation
from vision.screen import ScreenProblem, Window

_KEY_CODES = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21,
    "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    **{f"f{number}": 0x6F + number for number in range(1, 13)},
    **{character: ord(character.upper()) for character in "abcdefghijklmnopqrstuvwxyz0123456789"},
}
_EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28}

_LEFT = (0x0002, 0x0004)
_RIGHT = (0x0008, 0x0010)
_WHEEL, _WHEEL_SIDEWAYS = 0x0800, 0x1000
_SCROLL_AMOUNTS = {"little": 240, "normal": 480, "lot": 1440}
_SHOW_WINDOW = {"minimize": 6, "maximize": 3, "restore": 9}


class Stopped(RuntimeError):
    """The user asked to stop, or moved the mouse."""


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _KeyInput(ctypes.Structure):
    _fields_ = [("code", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _InputUnion(ctypes.Union):
    _fields_ = [("mouse", _MouseInput), ("key", _KeyInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("value", _InputUnion)]


def _send(*events: _Input) -> None:
    array = (_Input * len(events))(*events)
    if ctypes.windll.user32.SendInput(len(events), array, ctypes.sizeof(_Input)) != len(events):
        raise ScreenProblem("Windows blocked me there. That app may be running as administrator.")


def _key(code: int, up: bool) -> _Input:
    flags = (2 if up else 0) | (1 if code in _EXTENDED else 0)
    return _Input(1, _InputUnion(key=_KeyInput(code, 0, flags, 0, 0)))


def _letter(unit: int, up: bool) -> _Input:
    return _Input(1, _InputUnion(key=_KeyInput(0, unit, 4 | (2 if up else 0), 0, 0)))


def _mouse(flags: int, data: int = 0) -> _Input:
    return _Input(0, _InputUnion(mouse=_MouseInput(0, 0, data & 0xFFFFFFFF, flags, 0, 0)))


def cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def _move(point: tuple[int, int]) -> None:
    ctypes.windll.user32.SetCursorPos(*point)
    time.sleep(0.05)


def activate(window: Window) -> None:
    """Bring a window to the front, or fail rather than act on another one."""

    user32 = screen._user32()
    kernel32 = ctypes.windll.kernel32
    if user32.GetForegroundWindow() == window.handle:
        return
    hwnd = wintypes.HWND(window.handle)
    front = user32.GetWindowThreadProcessId(wintypes.HWND(user32.GetForegroundWindow()), None)
    own = kernel32.GetCurrentThreadId()
    attached = bool(front) and front != own and user32.AttachThreadInput(own, front, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(own, front, False)
    for _ in range(10):
        if user32.GetForegroundWindow() == window.handle:
            time.sleep(0.1)
            return
        time.sleep(0.05)
    raise ScreenProblem(f"I couldn't switch to {window.title or 'that window'}. Click on it and try again.")


def find_window(name: str, whole_words: bool = False) -> Window | None:
    """The front window with this name in its title. ``whole_words`` keeps
    "note" from meaning Notepad."""

    wanted = " ".join(re.sub(r"[^\w]+", " ", name.lower()).split())
    if not wanted:
        return None
    for window in screen.open_windows():
        title = " ".join(re.sub(r"[^\w]+", " ", window.title.lower()).split())
        found = f" {wanted} " in f" {title} " if whole_words else wanted in title
        if title and found and not screen.is_own_window(window) and not screen.is_private(window):
            return window
    return None


def _in_front(window: Window) -> bool:
    return screen._user32().GetForegroundWindow() == window.handle


def type_text(text: str, window: Window, check_stop: Callable[[], None]) -> None:
    text = text.replace("\r\n", "\n")
    for start in range(0, len(text), 8):
        check_stop()
        # Another window popping up must not receive the rest.
        if not _in_front(window):
            raise ScreenProblem("Another window came to the front while I was typing, so I stopped.")
        for character in text[start:start + 8]:
            if character in "\n\t":
                code = _KEY_CODES["enter" if character == "\n" else "tab"]
                _send(_key(code, False), _key(code, True))
                continue
            data = character.encode("utf-16-le")
            units = [int.from_bytes(data[index:index + 2], "little") for index in range(0, len(data), 2)]
            _send(*(_letter(unit, up) for unit in units for up in (False, True)))
        time.sleep(0.02)


def press(keys: str) -> None:
    codes = [_KEY_CODES.get(part) for part in normal_keys(keys).split("+")]
    if not codes or None in codes:
        raise ScreenProblem(f"I don't know the key {keys}.")
    try:
        _send(*(_key(code, False) for code in codes))
    finally:
        _send(*(_key(code, True) for code in reversed(codes)))


def _scroll(step: dict, observation: Observation, check_stop: Callable[..., None]) -> None:
    left, top, right, bottom = observation.window.rect
    area = observation.area
    element = element_of(step, observation) if "element" in step else None
    point = (element.center if element else point_of(step, observation)) or (
        (max(left, area[0]) + min(right, area[2])) // 2, (max(top, area[1]) + min(bottom, area[3])) // 2
    )
    direction = step.get("direction", "down")
    wheel = _WHEEL_SIDEWAYS if direction in ("left", "right") else _WHEEL
    sign = 1 if direction in ("up", "right") else -1
    _move(point)
    if step.get("amount") != "end":
        _send(_mouse(wheel, sign * _SCROLL_AMOUNTS[step.get("amount", "normal")]))
        return
    for _ in range(40):
        check_stop(point)
        _send(_mouse(wheel, sign * 1200))
        time.sleep(0.03)


def _change_window(window: Window, change: str) -> str:
    """Close is the same request as the X button, so apps can offer to save."""

    user32 = screen._user32()
    hwnd = wintypes.HWND(window.handle)
    if change == "close":
        sent = user32.PostMessageW(hwnd, 0x0010, 0, 0)
    else:
        sent = user32.ShowWindowAsync(hwnd, _SHOW_WINDOW[change])
    if not sent:
        raise ScreenProblem("Windows blocked me there. That app may be running as administrator.")
    return "asked it to close" if change == "close" else f"{change}d"


def perform(step: dict, observation: Observation, check_stop: Callable[..., None]) -> str:
    """Carry out one step that has already been checked. Returns what happened."""

    action = step["action"]
    check_stop()
    if action in ("click", "double_click", "right_click", "move"):
        element = element_of(step, observation) if "element" in step else None
        point = element.center if element else point_of(step, observation)
        if point is None:
            raise ScreenProblem(f"I couldn't tell where to {'move' if action == 'move' else 'click'}.")
        _move(point)
        if action == "move":
            return "moved"
        down, up = _RIGHT if action == "right_click" else _LEFT
        for _ in range(2 if action == "double_click" else 1):
            _send(_mouse(down), _mouse(up))
        return f"{action.replace('_', '-')}ed"
    if action == "drag":
        start, end = point_of(step, observation), point_of(step, observation, "to_")
        if start is None or end is None:
            raise ScreenProblem("I couldn't tell where to drag.")
        _move(start)
        _send(_mouse(_LEFT[0]))
        try:
            for part in range(1, 11):
                _move((start[0] + (end[0] - start[0]) * part // 10, start[1] + (end[1] - start[1]) * part // 10))
        finally:
            _send(_mouse(_LEFT[1]))
        return "dragged"
    if action == "type":
        type_text(step["text"], observation.window, check_stop)
        return "typed"
    if action == "press":
        if not _in_front(observation.window):
            raise ScreenProblem("Another window came to the front, so I stopped.")
        press(step["keys"])
        return "pressed"
    if action == "scroll":
        _scroll(step, observation, check_stop)
        return "scrolled"
    if action == "window":
        return _change_window(observation.window, step["change"])
    if action == "wait":
        time.sleep(1.5)
        return "waited"
    if action == "focus_window":
        window = find_window(step.get("name", ""))
        if window is None:
            raise ScreenProblem(f"I can't find an open window called {step.get('name', '')}.")
        activate(window)
        return "switched"
    if action == "open_app":
        return _open_app(step.get("name", ""))
    if action == "open_site":
        from automation.web_commands import handle_web_action

        return handle_web_action("open", {"url": step.get("name", "")})
    raise ScreenProblem("I don't know how to do that.")


def _open_app(name: str) -> str:
    """Open an app from the Start menu. Other programs on the PC don't count,
    because some of them, such as logoff, act as soon as they start."""

    from automation import app_launcher

    request = app_launcher._normalise(name)
    if request not in app_launcher.WINDOWS_ALIASES and not app_launcher._find_app(request, True):
        return f"no installed app called {name}"
    return app_launcher.try_launch(name) or f"no installed app called {name}"
