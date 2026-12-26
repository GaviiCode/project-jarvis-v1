"""Security commands shared by voice, text chat and the terminal."""

from __future__ import annotations

import re
import threading
import time

from security import findings, targets
from security.scans import manager
from security.targets import TargetError

CONFIRM_SECONDS = 60

_UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()

_pending_lock = threading.Lock()
_pending: dict | None = None


def parse_number(text: str) -> int | None:
    """Read '12', 'twelve' or 'twenty one'. Return None for anything unclear."""
    text = re.sub(r"[\s-]+", " ", text.strip().lower()).rstrip(".!?")
    if re.fullmatch(r"\d{1,4}", text):
        return int(text)
    words = text.split()
    if len(words) == 1 and words[0] in _UNITS:
        return _UNITS.index(words[0])
    if words and words[0] in _TENS:
        tens = (_TENS.index(words[0]) + 2) * 10
        if len(words) == 1:
            return tens
        if len(words) == 2 and words[1] in _UNITS[1:10]:
            return tens + _UNITS.index(words[1])
    return None


def parse_command(text: str) -> dict | None:
    """Turn a normalized sentence into a security action, or None if it isn't one."""
    text = re.sub(r"\s+", " ", str(text).strip().lower())
    text = re.sub(r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+", "", text)
    text = re.sub(r"^(?:please|can you|could you|would you)\s+", "", text)
    text = re.sub(r"(?:\s+(?:please|now|for me))+$", "", text.rstrip(" .!?")).strip()

    def action(name, number=None):
        return {"action": f"security_{name}", "arguments": {} if number is None else {"number": number}}

    def numbered(name, words):
        number = parse_number(words)
        return action(name, number) if number else action("unclear")

    if has_pending():
        if re.fullmatch(r"(?:yes|yeah|yep|confirm|yes,? (?:scan it|go ahead|please|confirm)|go ahead)", text):
            return action("confirm")
        if re.fullmatch(r"(?:no|nope|cancel|no,? (?:cancel|don'?t|thanks|thank you))", text):
            return action("decline")

    if re.fullmatch(r"(?:show|list|read|what are)(?: me)?(?: all)?(?: my| the)?(?: security| scan)? targets", text):
        return action("list")
    if re.fullmatch(r"(?:add|create|approve|new)(?: an?| this| my)?(?: new)?(?: security| scan)? target\b.*", text):
        return action("add_help")
    if re.fullmatch(
        r"(?:check|scan)(?: (?:my|this|the))? (?:pc|computer|laptop)(?:'s)?(?: security| for (?:weaknesses|problems|security problems))?"
        r"|run a security check(?: on (?:my|this) (?:pc|computer|laptop))?", text,
    ):
        return action("scan", 0)
    if re.fullmatch(r"(?:scan|check)(?: (?:my|the))?(?: home)? (?:network|wi-?fi)(?: for devices)?", text):
        return action("scan_network")
    if re.fullmatch(r"(?:stop|cancel|abort)(?: (?:the|this|my))?(?: security)? scan(?:ning)?", text):
        return action("stop")
    if re.fullmatch(r"(?:(?:what'?s|what is|show|check)(?: me)? (?:the )?)?(?:security )?scan (?:status|results?|progress)|is the scan (?:done|finished)", text):
        return action("status")

    match = re.fullmatch(r"(?:scan|check|test)(?: security)? (?:target|device)(?: number)?\s*(.*)", text)
    if match:
        return numbered("scan", match.group(1))
    match = re.fullmatch(r"scan number\s*(.*)", text)
    if match:
        return numbered("scan", match.group(1))
    match = re.fullmatch(r"(?:explain|tell me about|how do i fix|what is)(?: security)? finding(?: number)?\s*(.*)", text)
    if match:
        return numbered("explain", match.group(1))
    match = re.fullmatch(
        r"(?:make|create|write|save|generate)(?: me)?(?: an?| the)?(?: security)? report (?:for|on|about) "
        r"(?:(?:target|device)(?: number)?\s*(.*)|(?:my|this) (?:pc|computer|laptop))", text,
    )
    if match:
        return action("report", 0) if match.group(1) is None else numbered("report", match.group(1))
    return None


# ------------------------------------------------------------
# "Yes" before a client scan
# ------------------------------------------------------------

def has_pending() -> bool:
    with _pending_lock:
        return _pending is not None and time.monotonic() < _pending["until"]


def _take_pending() -> int | None:
    global _pending
    with _pending_lock:
        pending, _pending = _pending, None
    return pending["number"] if pending and time.monotonic() < pending["until"] else None


def _ask(number: int) -> None:
    global _pending
    with _pending_lock:
        _pending = {"number": number, "until": time.monotonic() + CONFIRM_SECONDS}


# ------------------------------------------------------------
# Actions
# ------------------------------------------------------------

def is_private_command(text: str) -> bool:
    """True when a message and its reply must stay out of the AI's chat history."""
    return parse_command(text) is not None


def is_security_action(action) -> bool:
    return isinstance(action, str) and action.startswith("security_")


def _start(number: int, confirmed: bool = False) -> str:
    target = manager.start(number, confirmed)
    label = "this PC" if number == 0 else f"target {number}, {target['name']}"
    return f"Scanning {label}. Say 'scan status' for the result, or 'stop the scan' to cancel."


def _scan(number: int) -> str:
    if number == 0:
        return _start(0)
    target = targets.get_target(number)
    targets.check_dates(target)
    if target["kind"] == "client":
        _ask(number)
        return f"Target {number} is a client system, {target['name']}. Do you want me to scan it? Say yes or no."
    return _start(number)


def _run(name: str, number: int | None) -> str:
    if name == "confirm":
        pending = _take_pending()
        return _start(pending, True) if pending is not None else "There is nothing to confirm."
    # Any other command drops an unanswered question, so a later "yes" can't start it.
    _take_pending()

    if name == "decline":
        return "Okay, I won't scan it."
    if name == "unclear":
        return "I didn't catch the number. Say it like 'scan target two' or 'explain finding three'."
    if name == "add_help":
        return "For safety, targets can only be added by typing them in the Security panel."
    if name == "list":
        items = targets.list_targets()
        if not items:
            return "You have no targets yet. Add one in the Security panel."
        return "Your targets: " + "; ".join(f"{item['number']}, {item['name']}" for item in items) + "."
    if name == "scan":
        return _scan(number)
    if name == "scan_network":
        networks = [item for item in targets.list_targets() if item["kind"] == "network"]
        if not networks:
            return "Approve your home network in the Security panel first."
        if len(networks) > 1:
            names = "; ".join(f"{item['number']}, {item['name']}" for item in networks)
            return f"You have more than one network. Say 'scan target' and its number: {names}."
        return _start(networks[0]["number"])
    if name == "stop":
        return "Stopping the scan." if manager.stop() else "No scan is running."
    if name == "status":
        state = manager.state()
        if state["running"]:
            return f"I'm still checking {state['name']}."
        if state["message"]:
            return state["message"]
        result = findings.latest_result()
        if result is None:
            return "There are no scan results yet."
        return f"The last check was {result['name']}: {findings.summary(result['findings'])}."
    if name == "explain":
        result = findings.latest_result()
        if result is None:
            return "There are no scan results yet."
        item = next((item for item in result["findings"] if item["number"] == number), None)
        if item is None:
            return f"The last check, {result['name']}, has no finding {number}."
        return (
            f"Finding {number} on {result['name']}: {item['title']}. "
            f"{item['why']} To fix it: {item['fix']}"
        )
    if name == "report":
        result = findings.load_result(number)
        if result is None:
            return "There are no results for that target yet. Scan it first."
        path = findings.write_report(result)
        targets.log("report saved", number)
        return f"The report is saved as {path.name} in the {path.parent} folder."
    return "I don't know that security command."


def handle_security_action(action: str, arguments: dict | None = None) -> str:
    number = (arguments or {}).get("number")
    try:
        return _run(action.removeprefix("security_"), number if isinstance(number, int) else None)
    except TargetError as error:
        targets.log("refused", number if isinstance(number, int) else None, str(error))
        return str(error)
