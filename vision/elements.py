"""Read the buttons and fields of a window through Windows UI Automation."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from vision import screen
from vision.screen import Rect, ScreenProblem, Window

MAX_ELEMENTS = 150
MAX_SECONDS = 3.0

_KINDS = {
    "ButtonControl": "button", "SplitButtonControl": "button", "HyperlinkControl": "link",
    "EditControl": "field", "DocumentControl": "document", "ComboBoxControl": "dropdown",
    "CheckBoxControl": "checkbox", "RadioButtonControl": "option", "MenuItemControl": "menu item",
    "TabItemControl": "tab", "ListItemControl": "list item", "TreeItemControl": "tree item",
    "DataItemControl": "list item", "SliderControl": "slider", "SpinnerControl": "spinner",
}


@dataclass(frozen=True)
class Element:
    number: int
    kind: str
    name: str
    rect: Rect
    secret: bool = False

    @property
    def center(self) -> tuple[int, int]:
        return (self.rect[0] + self.rect[2]) // 2, (self.rect[1] + self.rect[3]) // 2


@dataclass(frozen=True)
class Observation:
    window: Window
    area: Rect  # the monitor
    elements: tuple[Element, ...]
    focused: Element | None
    image: bytes = b""

    def element(self, number) -> Element | None:
        return next((item for item in self.elements if item.number == number), None)


def _read(control, number: int = 0) -> Element:
    box = control.BoundingRectangle
    kind = _KINDS.get(control.ControlTypeName, control.ControlTypeName.removesuffix("Control").lower())
    secret = bool(control.IsPassword)
    name = " ".join(str(control.Name or "").split())[:80]
    return Element(number, kind, name, (box.left, box.top, box.right, box.bottom), secret)


def read_elements(windows: list[Window], area: Rect) -> tuple[Element, ...]:
    """List what can be used in these windows, within a time limit."""

    import uiautomation as auto

    waiting = deque()
    for window in windows:
        control = auto.ControlFromHandle(window.handle)
        if control:
            waiting.append(control)
    found: list[Element] = []
    deadline = time.monotonic() + MAX_SECONDS
    while waiting and len(found) < MAX_ELEMENTS and time.monotonic() < deadline:
        control = waiting.popleft()
        try:
            if control.ControlTypeName in _KINDS and not control.IsOffscreen and control.IsEnabled:
                item = _read(control, len(found) + 1)
                left, top, right, bottom = item.rect
                x, y = item.center
                if right > left and bottom > top and area[0] <= x < area[2] and area[1] <= y < area[3]:
                    found.append(item)
            waiting.extend(control.GetChildren())
        except Exception:
            continue  # It disappeared while being read.
    return tuple(found)


def read_focus() -> Element | None:
    """The control that would receive typing. Raises when Windows won't say."""

    import uiautomation as auto

    try:
        control = auto.GetFocusedControl()
        return _read(control) if control else None
    except Exception as error:
        raise ScreenProblem("I can't tell which field is selected, so I stopped.") from error


def observe(window: Window | None = None, picture: bool = True) -> Observation:
    """Look at the window in use. Refuses private windows and password fields."""

    windows = screen.open_windows()
    if window is None:
        window = screen.target_window(windows)
    else:
        window = next((item for item in windows if item.handle == window.handle), None)
    if window is None:
        raise ScreenProblem("I can't find an open window to work with.")
    if screen.is_private(window):
        raise ScreenProblem("That window looks private, so I'm not looking at it.")

    focused = read_focus()
    if focused and focused.secret:
        raise ScreenProblem("A password field is selected, so I'm not looking. Finish that part yourself.")
    area = screen.monitor_rect(window)
    # Open menus and dropdowns are separate windows of the same program.
    popups = [item for item in windows[:windows.index(window)]
              if item.pid == window.pid and not screen.is_own_window(item)]
    found = read_elements(popups + [window], area)
    image = screen.capture(area, windows) if picture else b""
    return Observation(window, area, found, focused, image)
