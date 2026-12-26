"""PC control commands shared by voice, text chat and the terminal."""

from __future__ import annotations

import re

from control.agent import agent, is_enabled, set_enabled

_SCREEN = r"(?:my |the |this )?(?:screen|desktop|monitor|display)"
_PC = r"(?:my |the |this )?(?:pc|computer|laptop|desktop)"


def parse_command(text: str, browser_active: bool = False) -> dict | None:
    """Turn a sentence into a PC action, or None if it isn't one.

    ``browser_active`` means the JARVIS browser is in use, so a plain "click",
    "type" or "scroll" belongs to that page. They also go there while PC
    control is off.
    """

    plain_actions = not browser_active and is_enabled()

    original = re.sub(r"\s+", " ", str(text)).strip()
    original = re.sub(r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+", "", original, flags=re.IGNORECASE)
    original = re.sub(r"^(?:(?:can|could|would) you|please)\s+(?:please\s+)?", "", original, flags=re.IGNORECASE)
    plain = re.sub(r"[\s,]+(?:please|for me)$", "", original.rstrip(" .!?"), flags=re.IGNORECASE)

    def match(pattern):
        return re.fullmatch(pattern, plain, re.IGNORECASE)

    def action(name, /, **arguments):
        return {"action": f"pc_{name}", "arguments": arguments}

    if agent.has_pending():
        if match(r"(?:yes|yeah|yep|confirm|go ahead|do it)(?:,? (?:please|go ahead|do it))?"):
            return action("confirm")
        if match(r"(?:no|nope|cancel|don'?t|stop)(?:,? (?:cancel|don'?t|thanks|thank you))?"):
            return action("decline")
    if (agent.is_running() or agent.has_pending()) and match(
        r"(?:stop|cancel|abort)(?: (?:it|that|now|the task|working|controlling my pc))?"
    ):
        return action("stop")

    found = match(rf"(enable|turn on|allow|disable|turn off) (?:{_PC}|screen) (?:control|access)")
    if found:
        return action("enable" if found.group(1).lower() in ("enable", "turn on", "allow") else "disable")

    if match(rf"(?:what'?s|what is|what do you see|what can you see|describe|read|look at|see)(?: (?:on|at))? {_SCREEN}(?: right now)?"
             rf"|(?:look at|check) {_SCREEN} and .+"
             r"|(?:what does|read) (?:this|that) (?:window|error|message|dialog|popup|pop-up)(?: (?:say|mean))?"
             r"|(?:what'?s|what is|explain) (?:this|that) (?:error|window|dialog|popup|pop-up)(?: (?:on .+|about|mean))?"
             rf"|(?:what|which|where|how|who|is|are|does) .+ on {_SCREEN}"):
        return action("look", question=plain)

    found = match(rf"(?:on|using|with) {_PC},? (.+)") or match(
        rf"(?:use|control|operate) {_PC} (?:to|and) (.+)"
    )
    if found:
        return action("task", goal=found.group(1))

    found = match(rf"(click|tap|double[- ]click|right[- ]click)(?: on)?(?: the)? (.+?)(?: on {_SCREEN}| in (?:this|the) window)")
    if found is None and plain_actions:
        found = match(r"(click|tap|double[- ]click|right[- ]click)(?: on)?(?: the)? (.+)")
    if found:
        name = re.sub(r"\s+(?:button|link|icon|tab|menu item|menu)$", "", found.group(2), flags=re.IGNORECASE)
        name = name.strip("\"'")
        if found.group(1).lower() in ("click", "tap"):
            return action("click", name=name)
        return action("task", goal=f"{found.group(1)} '{name}' once, then you are done.")

    if plain_actions:
        # "type" keeps the text exactly as it was said.
        found = re.fullmatch(r"type (?!(?:\d+|one|two) \w)(?:out )?(.+)", original, re.IGNORECASE)
        if found:
            return action("type", text=found.group(1).strip("\"'"))
        found = match(rf"scroll(?: (up|down))?(?: (?:a (?:bit|little)|{_SCREEN}|the page|the window))?")
        if found:
            return action("scroll", direction=(found.group(1) or "down").lower())
        found = match(
            r"(?:press|hit) (?:the )?((?:(?:ctrl|control|alt|shift|win|windows)[ +]+(?:plus )?)*"
            r"(?:[a-z0-9]|f\d{1,2}|enter|return|escape|esc|tab|space|backspace|delete|home|end|"
            r"page up|page down|up|down|left|right))(?: key)?"
        )
        if found:
            keys = re.sub(r"\b(ctrl|control|alt|shift|win|windows)[ +]+(?:plus )?", r"\1+", found.group(1), flags=re.IGNORECASE)
            return action("press", keys=keys)

    found = match(r"open (?:up )?(?:the )?(.+?),? and (?:then )?(?:type|write|draw|create|make|calculate|play|change|turn|find|select) .+")
    if found:
        from automation.web_phrases import is_web_target

        if not is_web_target(found.group(1)):
            return action("task", goal=plain)
    return None


def is_pc_action(action) -> bool:
    return isinstance(action, str) and action.startswith("pc_")


def _forget_other_questions() -> None:
    """A "yes" after this must not answer an older browser or scan question."""

    from automation.browser_control import controller
    from security import commands as security_commands

    if security_commands.has_pending():
        security_commands.handle_security_action("security_decline")
    if controller.has_pending():
        controller.decline()


def handle_pc_action(action: str, arguments: dict | None = None, should_stop=None) -> str:
    """Run a PC command and return the sentence to say."""

    arguments = arguments if isinstance(arguments, dict) else {}
    name = action.removeprefix("pc_")
    _forget_other_questions()
    if name == "enable":
        set_enabled(True)
        return (
            "PC control is on. I'll ask before anything risky. To stop me, say 'stop', press Control Alt Q, "
            "or move the mouse. Pictures of your screen go to Google's Gemini during a task. "
            "Say 'disable PC control' to turn it off."
        )
    if name == "disable":
        agent.stop()
        set_enabled(False)
        return "PC control is off."
    if name == "confirm":
        return agent.confirm(should_stop)
    if name == "decline":
        return agent.decline()
    if name == "stop":
        return agent.stop()
    if name == "look":
        return agent.look(str(arguments.get("question", "")), should_stop)
    if name == "task":
        return agent.start(str(arguments.get("goal", "")), should_stop)
    if name == "click":
        return agent.click_named(str(arguments.get("name", "")), should_stop)
    if name == "type":
        return agent.single({"action": "type", "text": str(arguments.get("text", ""))}, should_stop)
    if name == "press":
        return agent.single({"action": "press", "keys": str(arguments.get("keys", ""))}, should_stop)
    if name == "scroll":
        return agent.single({"action": "scroll", "direction": arguments.get("direction", "down")}, should_stop)
    return "I don't know that PC command."
