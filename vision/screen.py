"""Find the window in use and take a picture of the monitor it is on.

Pictures stay in memory. Windows that look private are blacked out, and nothing
is captured at all when the window in use is private.
"""

from __future__ import annotations

import ctypes
import io
import os
import re
from ctypes import wintypes
from dataclasses import dataclass

from config.settings import load_config

MAX_WIDTH = 1440

DEFAULT_PRIVATE_WINDOWS = (
    "bitwarden", "1password", "keepass", "lastpass", "dashlane", "proton pass", "nordpass",
    "enpass", "password", "bank", "netbanking", "paypal", "authenticator", "incognito",
    "inprivate", "private browsing",
)

# The JARVIS window itself: the user types there, but means the window behind it.
_OWN_TITLE = re.compile(r"^(?:lovable app|(?:project )?(?:jarvis|april)\b(?! \d))", re.IGNORECASE)
_OWN_HOSTS = {"python.exe", "pythonw.exe", "chrome.exe", "msedge.exe", "brave.exe", "firefox.exe",
              "cmd.exe", "windowsterminal.exe", "conhost.exe", "openconsole.exe", "electron.exe"}

Rect = tuple[int, int, int, int]  # left, top, right, bottom in real pixels


class ScreenProblem(RuntimeError):
    """Something the user should hear, such as 'that window looks private'."""


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    process: str
    class_name: str
    rect: Rect
    pid: int = 0


def _user32():
    if os.name != "nt":
        raise ScreenProblem("Seeing and controlling the screen only works on Windows.")
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.MonitorFromRect.restype = wintypes.HMONITOR
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    return user32


def use_real_pixels() -> None:
    """Make this thread see true pixel positions on scaled displays."""

    _user32().SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))


def _process_name(pid: int) -> str:
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    process = kernel32.OpenProcess(0x1000, False, pid)
    if not process:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size)):
            return ""
        return os.path.basename(path.value).lower()
    finally:
        kernel32.CloseHandle(process)


def read_window(handle: int) -> Window:
    user32 = _user32()
    hwnd = wintypes.HWND(handle)
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title, 512)
    class_name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, class_name, 256)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    rect = wintypes.RECT()
    # The visible frame, without the invisible resize border.
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)):
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return Window(
        handle, title.value, _process_name(pid.value), class_name.value,
        (rect.left, rect.top, rect.right, rect.bottom), pid.value,
    )


def open_windows() -> list[Window]:
    """Visible top-level windows, front to back."""

    user32 = _user32()
    handles = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(callback(lambda handle, _: handles.append(handle) or True), 0)
    found = []
    for handle in handles:
        hwnd = wintypes.HWND(handle)
        cloaked = wintypes.DWORD()
        ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) and not cloaked.value:
            window = read_window(handle)
            if window.rect[2] - window.rect[0] > 1 and window.rect[3] - window.rect[1] > 1:
                found.append(window)
    return found


def is_own_window(window: Window) -> bool:
    return bool(_OWN_TITLE.match(window.title)) and window.process in _OWN_HOSTS


def private_words() -> tuple[str, ...]:
    try:
        words = load_config().get("control", {}).get("private_windows")
    except (OSError, ValueError, AttributeError):
        words = None
    extra = tuple(str(word) for word in words if str(word).strip()) if isinstance(words, list) else ()
    return DEFAULT_PRIVATE_WINDOWS + extra


def is_private(window: Window) -> bool:
    text = f"{window.title} {window.process}"
    return any(re.search(rf"\b{re.escape(word)}", text, re.IGNORECASE) for word in private_words())


def target_window(windows: list[Window] | None = None) -> Window | None:
    """The window the user means: the front one that isn't JARVIS. When there
    is none, the desktop itself."""

    windows = open_windows() if windows is None else windows
    for window in windows:
        if (
            window.title
            and window.class_name not in {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW"}
            and window.process != "textinputhost.exe"
            and not is_own_window(window)
        ):
            return window
    return next((window for window in windows if window.class_name == "Progman"), None)


def monitor_rect(window: Window | None) -> Rect:
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32 = _user32()
    rect = wintypes.RECT(*(window.rect if window else (0, 0, 1, 1)))
    monitor = wintypes.HMONITOR(user32.MonitorFromRect(ctypes.byref(rect), 2))
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise ScreenProblem("I can't find your screen. It may be locked.")
    area = info.monitor
    return area.left, area.top, area.right, area.bottom


def _shows_through(window: Window) -> bool:
    """True when some part of the window isn't covered by others."""

    user32 = _user32()
    left, top, right, bottom = window.rect
    for row in range(16):
        for column in range(16):
            point = wintypes.POINT(
                left + (right - left) * (2 * column + 1) // 32,
                top + (bottom - top) * (2 * row + 1) // 32,
            )
            if user32.GetAncestor(user32.WindowFromPoint(point), 2) == window.handle:
                return True
    return False


def to_jpeg(size: tuple[int, int], rgb: bytes, area: Rect, hidden: list[Rect]) -> bytes:
    """Black out the hidden areas, shrink the picture and compress it."""

    from PIL import Image, ImageDraw

    image = Image.frombytes("RGB", size, rgb)
    draw = ImageDraw.Draw(image)
    for left, top, right, bottom in hidden:
        box = (left - area[0], top - area[1], right - area[0], bottom - area[1])
        if box[2] > 0 and box[3] > 0 and box[0] < size[0] and box[1] < size[1]:
            draw.rectangle(box, fill="black")
    if image.width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)))
    output = io.BytesIO()
    image.save(output, "JPEG", quality=80)
    return output.getvalue()


def capture(area: Rect, windows: list[Window]) -> bytes:
    """Take a picture of one monitor as JPEG, with private windows blacked out."""

    import mss

    def hidden_now(current):
        return [window.rect for window in current if is_private(window) and _shows_through(window)]

    hidden = hidden_now(windows)
    try:
        with mss.MSS() as grabber:
            shot = grabber.grab({
                "left": area[0], "top": area[1],
                "width": area[2] - area[0], "height": area[3] - area[1],
            })
    except Exception as error:
        raise ScreenProblem("I can't see the screen right now. It may be locked.") from error
    # A private window may have opened while the picture was taken.
    hidden += hidden_now(open_windows())
    return to_jpeg(shot.size, shot.rgb, area, hidden)
