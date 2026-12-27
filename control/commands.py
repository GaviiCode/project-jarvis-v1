"""PC control commands shared by voice, text chat and the terminal."""

from __future__ import annotations

import re

from control import actions
from control.agent import agent, is_enabled, set_enabled
from vision.screen import ScreenProblem

_SCREEN = r"(?:my |the |this )?(?:screen|desktop|monitor|display)"
_PC = r"(?:my |the |this )?(?:pc|computer|laptop|desktop)"


_POINTER = r"(?:the |my |your )?(?:mouse|cursor|pointer|mouse (?:cursor|pointer))"
_LOCAL_FOLDER = r"(?:downloads?|documents?|desktop|pictures|photos|music|videos|recycle bin|this pc|file explorer)"
_CHANGES = {"close": "close", "minimi": "minimize", "maximi": "maximize", "restor": "restore"}
_SHORTCUTS = {
    r"select (?:all|everything)(?: (?:of )?(?:the |this )?text)?": ("ctrl+a",),
    r"(?:select|copy) (?:all|everything)(?: (?:of )?(?:the |this )?text)?(?: and copy(?: it| that)?)?": ("ctrl+a", "ctrl+c"),
    r"copy(?: (?:this|that|it|the selection|the selected text))?": ("ctrl+c",),
    r"paste(?: (?:it|that|this|here|it here))?": ("ctrl+v",),
    r"undo(?: (?:it|that|this))?": ("ctrl+z",),
    r"redo(?: (?:it|that|this))?": ("ctrl+y",),
}
# Words that stand for something other than a window's title.
_NOT_A_TITLE = re.compile(
    r"(?:it|this|that|them|everything|all|here|there|(?:the |this |my |a )?(?:new )?(?:tab|page|browser|file|window|app|"
    r"program|door|next one)|(?:google )?gemini|google|groq(?: cloud)?|ollama|local(?: model)?|mars|flash ?2?|auto)|"
    r".*\b(?:account|provider|model|key|mode)",
    re.IGNORECASE,
)
# In control mode these still go to normal conversation.
_CONVERSATION = re.compile(
    r"(?:what|who|whom|whose|why|when|where|which|how|is|are|am|was|were|does|did|will|has|have|should|"
    r"do (?:i|you|we|they))\b.*|"
    r"(?:what|who|where|how|that|it|there)'?s\b.*|"
    r"(?:i|you|he|she|we|they|it|that|this|there|my|your)(?:'\w+)?\b.*|"
    r"(?:tell|explain|remember|forget|remind|teach|wake|thank|good|nice|great|well done|sorry|hello|hi|hey|bye|never mind)\b.*|"
    r".*\bsleep\b.*|\S*",
    re.IGNORECASE,
)


def _tidy(text: str) -> tuple[str, str]:
    """The sentence without greetings, and again without closing words."""

    original = re.sub(r"\s+", " ", str(text)).strip()
    original = re.sub(r"^(?:(?:hey|okay|ok)\s+)?(?:jarvis|april)\s*[,\-:]?\s+", "", original, flags=re.IGNORECASE)
    original = re.sub(r"^(?:(?:can|could|would) you|please|i want you to)\s+(?:please\s+)?", "", original, flags=re.IGNORECASE)
    return original, re.sub(r"[\s,]+(?:please|for me)$", "", original.rstrip(" .!?"), flags=re.IGNORECASE)


def _is_open(name: str) -> bool:
    if len(name) < 3 or _NOT_A_TITLE.fullmatch(name):
        return False
    try:
        return actions.find_window(name, whole_words=True) is not None
    except (ScreenProblem, OSError):
        return False


def parse_in_control(text: str) -> dict | None:
    """In control mode, take what no other command wanted as a PC task."""

    if not agent.in_control():
        return None
    plain = _tidy(text)[1]
    if _CONVERSATION.fullmatch(plain):
        return None
    return {"action": "pc_task", "arguments": {"goal": plain}, "fallback": True}


def parse_command(text: str, browser_active: bool = False) -> dict | None:
    """Turn a sentence into a PC action, or None if it isn't one.

    ``browser_active`` means the JARVIS browser is in use, so a plain "click",
    "type" or "scroll" belongs to that page. They also go there while PC
    control is off.
    """

    plain_actions = not browser_active and is_enabled()

    original, plain = _tidy(text)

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

    if agent.can_continue() and match(r"continue|keep going|carry on|go on|resume|continue (?:it|that|the task|working)"):
        return action("continue")
    if match(r"(?:release|drop|give (?:me )?(?:back )?|end|exit|stop) ?control(?: (?:back|mode))?|control mode off"
             rf"|(?:release|stop controlling|let go of) {_PC}"):
        return action("release")
    found = match(rf"(?:take|start|enter) (?:over )?control(?: mode)?(?: (?:of|over) (?:{_PC}|{_SCREEN}|{_POINTER}))?(?:,? and (.+))?"
                  rf"|take over {_PC}|control mode(?: on)?")
    if found:
        return action("control", goal=found.group(1) or "")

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
        here = match(r"(click|tap|double[- ]click|right[- ]click)(?: (?:here|there|it|that|this|now))?")
        if here:
            return action("click_here", kind=_click_kind(here.group(1)))
        found = match(r"(click|tap|double[- ]click|right[- ]click)(?: on)?(?: the)? (.+)")
    if found:
        name = re.sub(r"\s+(?:button|link|icon|tab|menu item|menu)$", "", found.group(2), flags=re.IGNORECASE)
        name = name.strip("\"'")
        return action("click", name=name, kind=_click_kind(found.group(1)))

    if plain_actions:
        # "type" keeps the text exactly as it was said.
        found = re.fullmatch(r"type (?!(?:\d+|one|two) \w)(?:out )?(.+)", original, re.IGNORECASE)
        if found:
            return action("type", text=found.group(1).strip("\"'"))
        found = match(rf"(?:keep |continue )?scroll(?:ing)?(?: (up|down|left|right))?(?: (?:{_SCREEN}|the page|the window))?"
                      r"(?: (a (?:bit|little)|a lot|more|further|all the way))?")
        if found:
            amount = {"a bit": "little", "a little": "little", "a lot": "lot", "all the way": "end"}
            return action("scroll", direction=(found.group(1) or "down").lower(),
                          amount=amount.get((found.group(2) or "").lower(), "normal"))
        found = match(r"(?:scroll|go) (?:(?:up|down|all the way|back) )*to the (?:very )?(top|bottom|end)(?: of .+)?")
        if found:
            return action("scroll", direction="up" if found.group(1).lower() == "top" else "down", amount="end")

        found = match(rf"(?:move|put|bring|take|drag) {_POINTER} (?:(?:to|over|in|into|at|on) )?(?:the )?(.+)") or match(
            r"(?:hover|point)(?: (?:over|on|at))(?: the)? (.+)"
        )
        if found:
            place = re.sub(rf"(?: (?:corner|side|edge))?(?: of {_SCREEN})?(?: (?:a (?:bit|little)))?$", "", found.group(1), flags=re.IGNORECASE)
            place = place.lower().replace("center", "middle").replace("centre", "middle")
            if re.fullmatch(r"left|right|up|down|top|bottom|middle|(?:top|bottom|middle) (?:left|right|middle)", place):
                return action("move", place=place)
            name = re.sub(r"\s+(?:button|link|icon|tab|menu item|menu)$", "", found.group(1), flags=re.IGNORECASE)
            return action("click", name=name.strip("\"'"), kind="move")

        found = match(r"(close|minimi[sz]e|maximi[sz]e|restore) (?:(?:this|the|my|the current|that)(?: current)? "
                      r"(?:window|app|program)|(?:the )?(.+?)(?: window| app)?)")
        if found:
            change = next(value for start, value in _CHANGES.items() if found.group(1).lower().startswith(start))
            name = found.group(2) or ""
            if change != "close" and name.lower() in ("it", "this", "that"):
                name = ""
            if not name or _is_open(name):
                return action("window", change=change, name=name)
        found = match(r"(?:switch|change|go)(?: back| over)? to (?:the )?(.+?)(?: window| app)?")
        if found and _is_open(found.group(1)):
            return action("switch", name=found.group(1))
        if match(r"(?:drag|move) (?!and\b).+ (?:to|into|onto|on) .+") and plain.lower().startswith("drag"):
            return action("task", goal=plain)
        for phrase, keys in _SHORTCUTS.items():
            if match(phrase):
                return action("press", keys=list(keys))
        found = match(
            r"(?:press|hit) (?:the )?((?:(?:ctrl|control|alt|shift|win|windows)[ +]+(?:plus )?)*"
            r"(?:[a-z0-9]|f\d{1,2}|enter|return|escape|esc|tab|space|backspace|delete|home|end|"
            r"page up|page down|up|down|left|right))(?: key)?"
        )
        if found:
            keys = re.sub(r"\b(ctrl|control|alt|shift|win|windows)[ +]+(?:plus )?", r"\1+", found.group(1), flags=re.IGNORECASE)
            return action("press", keys=keys)

    # Folders on this PC, which would otherwise be opened as web pages.
    if is_enabled() and match(rf"(?:go to|open)(?: up)? (?:(?:the|my) )?{_LOCAL_FOLDER}(?: folder)?,? and (?:then )?.+"):
        return action("task", goal=plain)

    found = match(r"open (?:up )?(?:the )?(.+?),? and (?:then )?(?:type|write|draw|create|make|calculate|play|change|turn|find|select) .+")
    if found:
        from automation.web_phrases import is_web_target

        if not is_web_target(found.group(1)):
            return action("task", goal=plain)
    return None


def _click_kind(said: str) -> str:
    said = said.lower().replace("-", " ")
    return {"double click": "double_click", "right click": "right_click"}.get(said, "click")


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
            "Say 'take control' to have everything you ask done on your PC, or 'disable PC control' to turn it off."
        )
    if name == "disable":
        agent.release_control()
        set_enabled(False)
        return "PC control is off."
    if name == "confirm":
        return agent.confirm(should_stop)
    if name == "decline":
        return agent.decline()
    if name == "stop":
        return agent.stop()
    if name == "control":
        goal = str(arguments.get("goal", ""))
        reply = agent.take_control()
        return agent.start(goal, should_stop) if goal and agent.in_control() else reply
    if name == "release":
        return agent.release_control()
    if name == "continue":
        return agent.resume(should_stop)
    if name == "look":
        return agent.look(str(arguments.get("question", "")), should_stop)
    if name == "task":
        return agent.start(str(arguments.get("goal", "")), should_stop)
    if name == "click":
        return agent.click_named(str(arguments.get("name", "")), arguments.get("kind", "click"), should_stop)
    if name == "click_here":
        return agent.click_here(arguments.get("kind", "click"), should_stop)
    if name == "move":
        return agent.move_cursor(str(arguments.get("place", "")), should_stop)
    if name == "window":
        return agent.change_window(arguments.get("change", ""), str(arguments.get("name", "")), should_stop)
    if name == "switch":
        return agent.single({"action": "focus_window", "name": str(arguments.get("name", ""))}, should_stop=should_stop)
    if name == "type":
        return agent.single({"action": "type", "text": str(arguments.get("text", ""))}, should_stop=should_stop)
    if name == "press":
        keys = arguments.get("keys", "")
        steps = [{"action": "press", "keys": str(item)} for item in (keys if isinstance(keys, list) else [keys])]
        return agent.single(*steps, should_stop=should_stop)
    if name == "scroll":
        step = {"action": "scroll", "direction": arguments.get("direction", "down"),
                "amount": arguments.get("amount", "normal")}
        return agent.single(step, should_stop=should_stop)
    return "I don't know that PC command."
