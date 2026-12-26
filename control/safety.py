"""Decide whether a PC action may run, needs a yes, or is refused.

These rules run in code on what Windows reports, so neither the AI model nor
text on the screen can switch them off.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from vision.elements import Element, Observation

ALLOW, ASK, BLOCK = "allow", "ask", "block"


@dataclass(frozen=True)
class Verdict:
    decision: str
    reason: str = ""


OK = Verdict(ALLOW)

_NEVER = re.compile(
    r"\bpay\b|\bpay (?:now|with)|place (?:your |my |the )?order|buy now|complete (?:the |your )?(?:order|purchase|payment)|"
    r"confirm (?:the |your )?(?:order|purchase|payment|transfer)|(?:send|transfer) (?:money|funds|payment)|"
    r"windows security|virus|firewall|real-time protection|tamper protection",
    re.IGNORECASE,
)
_RISKY = re.compile(
    r"\b(?:send|post|publish|tweet|reply|share|submit|delete|remove|erase|clear|empty|format|reset|restore|"
    r"buy|purchase|order|checkout|check out|subscribe|unsubscribe|book|donate|transfer|"
    r"install|uninstall|update|upgrade|run|enable|disable|turn (?:on|off)|apply|"
    r"yes|ok|okay|allow|accept|agree|approve|confirm|continue|proceed|replace|overwrite|discard|"
    r"don'?t save|close|quit|exit|end task|sign ?out|log ?out|log ?off|shut ?down|restart|"
    r"deactivate|block|leave|call|join|permanently|move|rename|cut)\b",
    re.IGNORECASE,
)
_SECRET = re.compile(
    r"passw|passcode|passphrase|\bpin\b|card.?(?:number|no\b|num)|credit.?card|debit.?card|\bcvv|\bcvc|"
    r"security.?code|\bssn\b|social.?security|\biban\b|account.?number|routing|one.?time|\botp\b|"
    r"verification.?code|expir(?:y|ation)|api.?key|secret|recovery.?(?:code|key)",
    re.IGNORECASE,
)
_CARD_NUMBER = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_SAFE_ENTER = re.compile(r"\b(?:search|find|address and search bar|address bar|filter)\b", re.IGNORECASE)

# Typing here can run commands or change protected settings.
_COMMAND_PROCESSES = {
    "cmd.exe", "powershell.exe", "pwsh.exe", "powershell_ise.exe", "windowsterminal.exe", "conhost.exe",
    "openconsole.exe", "wt.exe", "bash.exe", "wsl.exe", "mintty.exe", "regedit.exe", "mmc.exe",
    "python.exe", "taskmgr.exe",
}
_SECURITY_PROCESSES = {"sechealthui.exe", "consent.exe", "credentialuibroker.exe", "lockapp.exe", "logonui.exe"}
_SETTINGS_PROCESSES = {"systemsettings.exe", "control.exe", "taskmgr.exe", "msiexec.exe"}
_EDITORS = {"notepad.exe", "winword.exe", "wordpad.exe", "notepad++.exe", "onenote.exe"}
_BLOCKED_APPS = re.compile(
    r"\b(?:cmd|command prompt|powershell|pwsh|terminal|bash|wsl|ubuntu|regedit|registry|run|"
    r"group policy|windows security|defender)\b", re.IGNORECASE,
)

_BLOCKED_KEYS = {"win+r", "win+x", "win+l", "ctrl+alt+delete", "ctrl+shift+escape"}
_FREE_KEYS = {
    "tab", "shift+tab", "escape", "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
    "ctrl+a", "ctrl+c", "ctrl+f", "ctrl+l", "ctrl+t", "ctrl+z", "ctrl+y", "ctrl+s", "ctrl+home", "ctrl+end",
    "shift+left", "shift+right", "shift+up", "shift+down", "alt+tab", "alt+left", "alt+right", "f5",
}
_KEY_NAMES = {
    "return": "enter", "esc": "escape", "control": "ctrl", "windows": "win", "meta": "win", "super": "win",
    "cmd": "win", "del": "delete", "page up": "pageup", "page down": "pagedown", "spacebar": "space",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right", "option": "alt",
}
_MODIFIERS = ("ctrl", "alt", "shift", "win")


def normal_keys(keys: str) -> str:
    """'Control + S' becomes 'ctrl+s'."""

    parts = [_KEY_NAMES.get(part, part) for part in
             (" ".join(piece.split()) for piece in str(keys).lower().split("+"))]
    modifiers = [name for name in _MODIFIERS if name in parts]
    others = [part for part in parts if part not in _MODIFIERS]
    return "+".join(modifiers + others)


def point_of(step: dict, observation: Observation, prefix: str = "") -> tuple[int, int] | None:
    """Turn 0-1000 picture positions into real pixels."""

    x, y = step.get(f"{prefix}x"), step.get(f"{prefix}y")
    if x is None or y is None:
        return None
    left, top, right, bottom = observation.area
    return (min(left + x * (right - left) // 1000, right - 1),
            min(top + y * (bottom - top) // 1000, bottom - 1))


def element_of(step: dict, observation: Observation) -> Element | None:
    """The control a step acts on, also when it was given as a position."""

    if "element" in step:
        return observation.element(step["element"])
    point = point_of(step, observation)
    if point is None:
        return None
    under = [item for item in observation.elements
             if item.rect[0] <= point[0] < item.rect[2] and item.rect[1] <= point[1] < item.rect[3]]
    return min(
        under, default=None,
        key=lambda item: (item.rect[2] - item.rect[0]) * (item.rect[3] - item.rect[1]),
    )


def _can_run_commands(observation: Observation) -> bool:
    window, focused = observation.window, observation.focused
    if window.process in _COMMAND_PROCESSES:
        return True
    if window.process == "explorer.exe":
        # The Run box, and File Explorer's address bar, both start programs.
        return window.title.lower() == "run" or bool(focused and re.search(r"\baddress\b", focused.name, re.I))
    return bool(focused and re.search(r"\bterminal\b|\bconsole\b", focused.name, re.IGNORECASE))


def _check_name(name: str) -> Verdict:
    if _NEVER.search(name):
        return Verdict(BLOCK, f"I don't use '{name}'. Please do that part yourself.")
    if _RISKY.search(name):
        return Verdict(ASK, f"use '{name}'")
    return OK


def _check_click(step: dict, observation: Observation) -> Verdict:
    element = element_of(step, observation)
    if element is None:
        return Verdict(ASK, "click a spot I can't identify")
    if element.kind in ("field", "document"):
        return OK
    if not element.name:
        return Verdict(ASK, f"click a {element.kind} with no name")
    verdict = _check_name(element.name)
    if verdict.decision != ALLOW or step["action"] == "right_click":
        return verdict
    if observation.window.process in _SETTINGS_PROCESSES and element.kind not in ("list item", "tab", "link"):
        return Verdict(ASK, f"change the setting '{element.name}'")
    if step["action"] == "double_click":
        return Verdict(ASK, f"open '{element.name}'")
    return OK


def _check_enter(observation: Observation) -> Verdict:
    focused = observation.focused
    if focused is None:
        return Verdict(ASK, "press Enter")
    if focused.kind in ("field", "document"):
        if observation.window.process in _EDITORS and focused.kind == "document":
            return OK
        if _SAFE_ENTER.search(focused.name):
            return OK
        return Verdict(ASK, f"press Enter in {observation.window.title or 'this window'}")
    verdict = _check_name(focused.name)
    return verdict if verdict.decision == BLOCK else Verdict(ASK, f"press Enter on '{focused.name or focused.kind}'")


def _check_type(step: dict, observation: Observation) -> Verdict:
    text = step.get("text", "")
    if not text:
        return Verdict(BLOCK, "There was nothing to type.")
    if _can_run_commands(observation):
        return Verdict(BLOCK, "I don't type where commands can run. Please do that part yourself.")
    if _CARD_NUMBER.search(text):
        return Verdict(BLOCK, "That looks like a card or account number, so I won't type it.")
    focused = observation.focused
    if focused is None:
        return Verdict(BLOCK, "No text field is selected. Click one first.")
    if focused.secret or _SECRET.search(focused.name):
        return Verdict(BLOCK, "That field looks private. Please fill it in yourself.")
    if focused.kind not in ("field", "document", "dropdown"):
        return Verdict(ASK, f"type into '{focused.name or observation.window.title}'")
    if "\n" in text or "\t" in text:
        return _check_enter(observation)
    return OK


def _check_press(step: dict, observation: Observation) -> Verdict:
    keys = normal_keys(step.get("keys", ""))
    if not keys:
        return Verdict(BLOCK, "There was no key to press.")
    if keys in _BLOCKED_KEYS or "win" in keys.split("+"):
        return Verdict(BLOCK, f"I don't press {keys}.")
    if _can_run_commands(observation):
        return Verdict(BLOCK, "I don't press keys where commands can run. Please do that part yourself.")
    if keys == "enter":
        return _check_enter(observation)
    focused = observation.focused
    editing = bool(focused and focused.kind in ("field", "document"))
    if keys in _FREE_KEYS or (editing and keys in {"backspace", "delete", "space"}):
        return OK
    return Verdict(ASK, f"press {keys}")


def check(step: dict, observation: Observation) -> Verdict:
    """Judge one step against what is on the screen right now."""

    action = step["action"]
    if observation.window.process in _SECURITY_PROCESSES or re.search(
        r"\bwindows security\b|\buser account control\b", observation.window.title, re.IGNORECASE
    ):
        if action not in ("wait", "done", "ask_user", "focus_window"):
            return Verdict(BLOCK, "That's a Windows security window. Please handle it yourself.")

    if action in ("done", "ask_user", "wait", "scroll"):
        return OK
    if action in ("click", "double_click", "right_click"):
        if observation.window.process in _COMMAND_PROCESSES - {"taskmgr.exe"}:
            return Verdict(BLOCK, "I don't work in windows where commands can run.")
        verdict = _check_click(step, observation)
    elif action == "type":
        verdict = _check_type(step, observation)
    elif action == "press":
        verdict = _check_press(step, observation)
    elif action == "drag":
        verdict = Verdict(ASK, "drag something")
    elif action == "open_app":
        blocked = _BLOCKED_APPS.search(step.get("name", ""))
        verdict = Verdict(BLOCK, f"I don't open {step['name']} by myself.") if blocked else OK
    elif action == "open_site":
        # A plain site is fine. A full address could carry information out.
        name = step.get("name", "")
        plain = re.fullmatch(r"(?:https?://)?[\w .&'-]+/?", name)
        verdict = OK if plain else Verdict(ASK, f"open {name[:80]}")
    elif action == "focus_window":
        verdict = OK
    else:
        return Verdict(BLOCK, "I don't know how to do that.")

    if verdict.decision == ALLOW and step.get("risky"):
        return Verdict(ASK, describe(step, observation))
    return verdict


def describe(step: dict, observation: Observation) -> str:
    """Say what a step does, such as "click 'Save'"."""

    action = step["action"]
    element = element_of(step, observation)
    target = f"'{element.name or element.kind}'" if element else "that spot"
    if action in ("click", "double_click", "right_click"):
        return f"{action.replace('_', '-')} {target}"
    if action == "type":
        text = step.get("text", "")
        return f"type '{text[:60]}{'...' if len(text) > 60 else ''}'"
    if action == "press":
        return f"press {normal_keys(step.get('keys', ''))}"
    if action in ("open_app", "open_site"):
        return f"open {step.get('name', '')}"
    if action == "focus_window":
        return f"switch to {step.get('name', '')}"
    if action == "scroll":
        return f"scroll {step.get('direction', 'down')}"
    return action
