"""PC control rules. Nothing here touches the real mouse, screen or network."""

import io
import json
import threading
import time
from contextlib import nullcontext

import pytest

from brain.intent_parser import IntentParser
from control import actions, agent as agent_module, commands, safety
from control.agent import Agent
from vision import elements, gemini_vision, screen
from vision.elements import Element, Observation
from vision.gemini_vision import VisionProblem
from vision.screen import ScreenProblem, Window

AREA = (0, 0, 2000, 1000)


def window(title="Untitled - Notepad", process="notepad.exe", handle=1):
    return Window(handle, title, process, "Notepad", (0, 0, 1000, 800), 10)


def element(name, kind="button", number=1, rect=(100, 100, 200, 140), secret=False):
    return Element(number, kind, name, rect, secret)


def seen(*items, win=None, focused=None):
    return Observation(win or window(), AREA, tuple(items), focused)


def judge(step, observation):
    return safety.check({"risky": False, **step}, observation).decision


# ---- safety ------------------------------------------------------


@pytest.mark.parametrize("name", [
    "Send", "Post", "Submit", "Delete", "Install", "Uninstall", "Sign out", "I agree", "Accept all",
    "Yes", "OK", "Don't save", "Replace", "Close", "Buy", "",
])
def test_risky_or_unnamed_buttons_ask_first(name):
    assert judge({"action": "click", "element": 1}, seen(element(name))) == "ask"


@pytest.mark.parametrize("name", ["Pay now", "Place your order", "Buy now", "Send money", "Turn off firewall"])
def test_payments_and_protection_are_refused(name):
    assert judge({"action": "click", "element": 1}, seen(element(name))) == "block"


def test_ordinary_button_is_allowed_unless_the_model_flags_it():
    observation = seen(element("Bold"))
    assert judge({"action": "click", "element": 1}, observation) == "allow"
    assert judge({"action": "click", "element": 1, "risky": True}, observation) == "ask"


def test_a_position_is_judged_by_the_button_under_it():
    observation = seen(element("Delete"))
    assert judge({"action": "click", "x": 75, "y": 120}, observation) == "ask"
    assert judge({"action": "click", "x": 75, "y": 120}, seen(element("Pay now"))) == "block"
    assert judge({"action": "click", "x": 900, "y": 900}, observation) == "ask"


def test_private_fields_and_card_numbers_are_never_typed():
    typing = {"action": "type", "text": "hello"}
    assert judge(typing, seen(focused=element("Body", "document"))) == "allow"
    assert judge(typing, seen(focused=element("", "field", secret=True))) == "block"
    for name in ("Password", "Card number", "CVV", "One-time code"):
        assert judge(typing, seen(focused=element(name, "field"))) == "block"
    assert judge(typing, seen()) == "block"
    card = {"action": "type", "text": "4111 1111 1111 1111"}
    assert judge(card, seen(focused=element("Body", "document"))) == "block"


@pytest.mark.parametrize("title, process, focus", [
    ("Command Prompt", "cmd.exe", "Text Area"), ("PowerShell", "windowsterminal.exe", ""),
    ("Run", "explorer.exe", "Open:"), ("Documents", "explorer.exe", "Address Bar"),
    ("main.py - Code", "code.exe", "Terminal 1, powershell"), ("Registry Editor", "regedit.exe", ""),
])
def test_no_typing_where_commands_can_run(title, process, focus):
    observation = seen(win=window(title, process), focused=element(focus, "field"))
    assert judge({"action": "type", "text": "x"}, observation) == "block"
    assert judge({"action": "press", "keys": "enter"}, observation) == "block"


def test_windows_security_windows_are_left_alone():
    observation = seen(element("Bold"), win=window("Windows Security", "applicationframehost.exe"))
    assert judge({"action": "click", "element": 1}, observation) == "block"
    assert judge({"action": "click", "element": 1}, seen(element("Bold"), win=window("", "consent.exe"))) == "block"


def test_keys():
    editing = seen(focused=element("Body", "document"))
    for keys in ("win+r", "Windows + X", "ctrl+alt+del", "win"):
        assert judge({"action": "press", "keys": keys}, editing) == "block"
    for keys in ("alt+f4", "ctrl+w", "shift+delete", "ctrl+enter"):
        assert judge({"action": "press", "keys": keys}, editing) == "ask"
    for keys in ("ctrl+s", "Enter", "delete"):
        assert judge({"action": "press", "keys": keys}, editing) == "allow"
    assert judge({"action": "press", "keys": "delete"}, seen(focused=element("a.txt", "list item"))) == "ask"
    chat = seen(win=window("Friends", "discord.exe"), focused=element("Message", "field"))
    assert judge({"action": "press", "keys": "enter"}, chat) == "ask"
    assert judge({"action": "type", "text": "hi\n"}, chat) == "ask"
    assert judge({"action": "press", "keys": "enter"}, seen(focused=element("Pay now"))) == "block"


def test_opening_apps_and_sites():
    assert judge({"action": "open_app", "name": "Notepad"}, seen()) == "allow"
    for name in ("cmd", "Windows PowerShell", "Terminal", "Registry Editor"):
        assert judge({"action": "open_app", "name": name}, seen()) == "block"
    assert judge({"action": "open_site", "name": "youtube.com"}, seen()) == "allow"
    assert judge({"action": "open_site", "name": "evil.com/?q=secret"}, seen()) == "ask"


def test_open_app_only_starts_start_menu_apps(monkeypatch):
    from automation import app_launcher

    started = []
    monkeypatch.setattr(app_launcher, "_find_app", lambda request, loose=True: None)
    monkeypatch.setattr(app_launcher, "try_launch", lambda name, loose=True: started.append(name))
    assert "no installed app" in actions._open_app("logoff")
    assert started == []


# ---- seeing ------------------------------------------------------


def test_private_and_own_windows():
    assert screen.is_private(window("Vault - Bitwarden", "chrome.exe"))
    assert screen.is_private(window("HDFC Bank - Chrome", "chrome.exe"))
    assert not screen.is_private(window("Embankment photos", "photos.exe"))
    own = window("Lovable App - Google Chrome", "chrome.exe")
    behind = window(handle=2)
    assert screen.target_window([own, behind]) is behind
    assert not screen.is_own_window(window("April 2026 budget", "excel.exe"))


def test_private_areas_are_blacked_out_before_sending():
    from PIL import Image

    picture = screen.to_jpeg((2000, 1000), b"\xff" * (2000 * 1000 * 3), (100, 0, 2100, 1000), [(100, 0, 1100, 1000)])
    image = Image.open(io.BytesIO(picture))
    assert image.width == screen.MAX_WIDTH
    assert max(image.getpixel((300, 300))) < 20
    assert min(image.getpixel((1100, 300))) > 235


def test_password_field_or_private_window_means_no_picture(monkeypatch):
    monkeypatch.setattr(screen, "capture", lambda *a: pytest.fail("a picture was taken"))
    monkeypatch.setattr(screen, "open_windows", lambda: [window()])
    monkeypatch.setattr(elements, "read_focus", lambda: element("", "field", secret=True))
    with pytest.raises(ScreenProblem, match="password"):
        elements.observe()
    monkeypatch.setattr(screen, "open_windows", lambda: [window("My Bank")])
    with pytest.raises(ScreenProblem, match="private"):
        elements.observe()


def test_positions_scale_to_the_right_monitor():
    observation = Observation(window(), (-1920, 0, 0, 1080), (), None)
    assert safety.point_of({"x": 500, "y": 500}, observation) == (-960, 540)
    assert safety.point_of({"x": 1000, "y": 1000}, observation) == (-1, 1079)


@pytest.mark.parametrize("reply", ["", "not json", "[]", '{"action": "run_command"}', '{"action": "click", "x": 5000, "y": 1}'])
def test_malformed_replies_are_refused(reply):
    with pytest.raises(VisionProblem):
        gemini_vision.parse_step(reply)


def test_missing_risk_flag_counts_as_risky():
    assert gemini_vision.parse_step('{"action": "wait"}')["risky"] is True


def test_busy_model_falls_back_once_and_limit_is_explained(monkeypatch):
    class Failure(Exception):
        code = 429

    calls = []

    class Models:
        def generate_content(self, model, **_):
            calls.append(model)
            raise Failure

    client = type("Client", (), {"models": Models()})()
    monkeypatch.setattr(gemini_vision, "_get_client", lambda: client)
    monkeypatch.setattr(gemini_vision, "_models", lambda: ["one", "two"])
    monkeypatch.setattr(gemini_vision, "_resting", {})
    with pytest.raises(VisionProblem, match="free Gemini limit"):
        gemini_vision._ask("hi", b"", "rules")
    assert calls == ["one", "two"]


# ---- the agent ---------------------------------------------------


@pytest.fixture
def pc(monkeypatch):
    """An agent on a pretend PC. ``pc.steps`` is what the model will answer."""

    pc = Agent()
    pc.steps, pc.performed = [], []
    pc.view = seen(element("Bold"), focused=element("Body", "document"))

    def next_step(goal, done, observation):
        step = pc.steps.pop(0) if len(pc.steps) > 1 else pc.steps[0]
        return {"risky": False, **step}

    def perform(step, observation, check_stop):
        check_stop()
        pc.performed.append(step)
        return "ok"

    monkeypatch.setattr(agent_module, "is_enabled", lambda: True)
    monkeypatch.setattr(agent_module, "_log", lambda *a: None)
    monkeypatch.setattr(agent_module, "_windows_access", nullcontext)
    monkeypatch.setattr(agent_module, "SETTLE_SECONDS", 0)
    monkeypatch.setattr(elements, "observe", lambda win=None, picture=True: pc.view)
    monkeypatch.setattr(elements, "read_focus", lambda: pc.view.focused)
    monkeypatch.setattr(gemini_vision, "next_step", next_step)
    monkeypatch.setattr(actions, "activate", lambda win: None)
    monkeypatch.setattr(actions, "cursor", lambda: (0, 0))
    monkeypatch.setattr(actions, "perform", perform)
    return pc


CLICK = {"action": "click", "element": 1}
DONE = {"action": "done", "message": "All set."}


def test_task_runs_to_the_end(pc):
    pc.steps = [CLICK, {"action": "type", "text": "hello"}, DONE]
    assert pc.start("write hello") == "All set."
    assert [step["action"] for step in pc.performed] == ["click", "type"]


def test_risky_step_waits_for_yes_then_continues(pc):
    pc.view = seen(element("Send"))
    pc.steps = [CLICK, DONE]
    assert "Should I?" in pc.start("send it")
    assert pc.performed == [] and pc.has_pending()
    assert pc.confirm() == "All set."
    assert len(pc.performed) == 1
    assert pc.confirm() == "There is nothing to confirm."


def test_yes_is_dropped_when_the_screen_changed(pc):
    for changed in (seen(element("Delete")), seen(element("Send"), win=window("Other"))):
        pc.view = seen(element("Send"))
        pc.steps = [CLICK]
        pc.start("send it")
        pc.view = changed
        assert "screen changed" in pc.confirm()
    assert pc.performed == []


def test_yes_expires_and_no_cancels(pc, monkeypatch):
    pc.view = seen(element("Send"))
    pc.steps = [CLICK]
    pc.start("send it")
    assert pc.decline() == "Okay, I won't." and not pc.has_pending()
    monkeypatch.setattr(agent_module, "CONFIRM_SECONDS", -1)
    pc.start("send it")
    assert not pc.has_pending() and "nothing to confirm" in pc.confirm()
    assert pc.performed == []


def test_step_limit_and_repeats(pc):
    pc.steps = [CLICK]
    assert "same thing" in pc.start("loop")
    pc.performed.clear()
    pc.steps = [{"action": "scroll"}]
    assert "ran out of steps" in pc.start("loop")
    assert len(pc.performed) == agent_module.MAX_STEPS


def test_time_limit(pc, monkeypatch):
    monkeypatch.setattr(agent_module, "MAX_SECONDS", 0)
    pc.steps = [CLICK]
    task = agent_module._Task("x", seconds_left=-1)
    assert "too long" in pc._run(lambda: pc._continue(task))
    assert pc.performed == []


def test_moving_the_mouse_or_saying_stop_ends_the_task(pc, monkeypatch):
    places = iter([(0, 0)] + [(500, 0)] * 9)
    monkeypatch.setattr(actions, "cursor", lambda: next(places))
    pc.steps = [CLICK, {"action": "scroll"}]
    assert pc.start("x") == agent_module.STOPPED_MESSAGE
    assert len(pc.performed) == 1
    assert pc.start("x", should_stop=lambda: True) == agent_module.STOPPED_MESSAGE


def test_stop_from_another_thread_and_one_task_at_a_time(pc, monkeypatch):
    monkeypatch.setattr(actions, "perform", lambda *a: time.sleep(0.01) or "ok")
    monkeypatch.setattr(agent_module, "MAX_STEPS", 10_000)
    pc.steps = [{"action": "scroll"}]
    replies = []
    worker = threading.Thread(target=lambda: replies.append(pc._run(
        lambda: pc._continue(agent_module._Task("x", steps_left=10_000)))))
    worker.start()
    while not pc.is_running():
        time.sleep(0.001)
    assert "still working" in pc.start("second")
    pc.stop()
    worker.join(5)
    assert replies == [agent_module.STOPPED_MESSAGE]


def test_nothing_happens_while_switched_off(pc, monkeypatch):
    monkeypatch.setattr(agent_module, "is_enabled", lambda: False)
    monkeypatch.setattr(elements, "observe", lambda *a, **k: pytest.fail("looked while off"))
    assert "PC control is off" in pc.look("what's on my screen")
    assert "PC control is off" in pc.start("x")


def test_click_by_name(pc):
    pc.view = seen(element("Save"), element("Save as", number=2))
    assert pc.click_named("save") == "Clicked Save."
    pc.view = seen(element("Open file"), element("Open folder", number=2))
    assert "Which one?" in pc.click_named("open")


def test_log_never_holds_typed_text(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_module, "LOG_PATH", tmp_path / "log")
    agent_module._log("type", "notepad.exe", "done")
    assert (tmp_path / "log").read_text().split("\t")[1:] == ["type", "notepad.exe", "done\n"]


def test_switch_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_module, "STATE_PATH", tmp_path / "state.json")
    assert not agent_module.is_enabled()
    agent_module.set_enabled(True)
    assert agent_module.is_enabled()
    (tmp_path / "state.json").write_text(json.dumps([]))
    assert not agent_module.is_enabled()


# ---- phrases -----------------------------------------------------


@pytest.mark.parametrize("text, action", [
    ("Jarvis, what's on my screen?", "look"), ("read this error", "look"),
    ("what does this window say", "look"), ("how do I fix the error on my screen", "look"),
    ("on my PC, rename the first photo", "task"), ("use my computer to make a folder", "task"),
    ("open notepad and type hello", "task"), ("enable PC control", "enable"),
    ("turn off pc control", "disable"), ("click Save", "click"), ("type Hello World.", "type"),
    ("scroll down", "scroll"), ("press ctrl s", "press"),
])
def test_phrases(text, action, monkeypatch):
    monkeypatch.setattr(commands, "is_enabled", lambda: True)
    intent = IntentParser().parse(text)
    assert intent.intent == "local_action"
    assert intent.entities["action"] == f"pc_{action}"


@pytest.mark.parametrize("text", [
    "open youtube and search for lofi", "open notepad", "go to sleep", "what is on my calendar",
    "yes", "stop", "tell me about computers", "check my pc", "play thriller", "write a poem about screens",
    "press the attack", "type 2 diabetes explained", "what type of tree is this",
])
def test_other_requests_are_left_alone(text, monkeypatch):
    monkeypatch.setattr(commands, "is_enabled", lambda: True)
    action = IntentParser().parse(text).entities.get("action", "")
    assert not commands.is_pc_action(action)


def test_browser_keeps_plain_clicks_while_it_is_in_use(monkeypatch):
    assert commands.parse_command("click Save") is None  # PC control is off
    monkeypatch.setattr(commands, "is_enabled", lambda: True)
    assert commands.parse_command("click Save", browser_active=True) is None
    assert commands.parse_command("scroll down", browser_active=True) is None
    assert commands.parse_command("click Save on my screen", browser_active=True)["action"] == "pc_click"


def test_exact_text_and_keys(monkeypatch):
    monkeypatch.setattr(commands, "is_enabled", lambda: True)
    assert commands.parse_command("type Hello World.")["arguments"] == {"text": "Hello World."}
    assert commands.parse_command("press control shift s")["arguments"] == {"keys": "control+shift+s"}


def test_another_command_drops_an_open_question(monkeypatch):
    agent = commands.agent
    pending = agent_module._Pending(agent_module._Task("x"), CLICK, window(), None, None, time.monotonic() + 60)
    monkeypatch.setattr(agent, "_pending", pending)
    assert IntentParser().parse("yes").entities["action"] == "pc_confirm"
    IntentParser().parse("open youtube")
    assert not agent.has_pending()


def test_only_the_local_app_can_control_the_pc():
    from starlette.requests import Request

    from api.server import is_local_gui

    def allowed(**headers):
        raw = [(key.encode(), value.encode()) for key, value in headers.items()]
        return is_local_gui(Request({"type": "http", "headers": raw}))

    assert allowed(host="127.0.0.1:8000", origin="http://localhost:8080")
    assert allowed(host="localhost:8000")
    assert not allowed(host="evil.com", origin="http://localhost:8080")
    assert not allowed(host="127.0.0.1:8000", origin="https://evil.com")

# ---- cursor, scrolling, windows, dragging -------------------------


def test_moving_the_cursor_and_scrolling_need_no_question():
    observation = seen(element("Delete"))
    assert judge({"action": "move", "element": 1}, observation) == "allow"
    assert judge({"action": "scroll", "direction": "left", "amount": "lot"}, observation) == "allow"
    secure = seen(element("Bold"), win=window("Windows Security"))
    assert judge({"action": "move", "element": 1}, secure) == "block"


def test_closing_asks_unless_the_owner_said_so():
    close = {"action": "window", "change": "close", "risky": False}
    assert safety.check(close, seen()).decision == "ask"
    assert safety.check(close, seen(), "close everything").decision == "ask"
    assert safety.check(close, seen(), direct=True).decision == "allow"
    assert judge({"action": "window", "change": "minimize"}, seen()) == "allow"
    desktop = Window(1, "Program Manager", "explorer.exe", "Progman", AREA)
    assert safety.check(close, seen(win=desktop), direct=True).decision == "block"


@pytest.mark.parametrize("name, goal, hidden, decision", [
    ("Holiday.jpg", "", False, "allow"), ("Holiday.jpg", "", True, "ask"),
    ("bill.pdf", "open bill", True, "ask"), ("bill.pdf.exe", "open bill.pdf.exe", False, "ask"),
    ("Budget", "open the budget", True, "allow"), ("Budget", "open the newest file", True, "ask"),
    ("Setup", "double click setup", True, "ask"), ("tool.exe", "tool.exe", False, "ask"),
    ("run.bat", "", False, "ask"), ("Delete", "delete", False, "ask"), ("Pay now", "pay now", False, "block"),
])
def test_double_click(name, goal, hidden, decision, monkeypatch):
    monkeypatch.setattr(safety, "_extensions_hidden", lambda: hidden)
    step = {"action": "double_click", "element": 1, "risky": False}
    assert safety.check(step, seen(element(name, "list item")), goal).decision == decision


def test_dragging():
    drag = {"action": "drag", "x": 75, "y": 120, "to_x": 275, "to_y": 120, "risky": False}

    def result(first, second, process="paint.exe", goal=""):
        items = [element(first), element(second, number=2, rect=(500, 100, 600, 140))]
        return safety.check(drag, seen(*items, win=window("x", process)), goal).decision

    assert result("Card one", "Column two") == "allow"
    assert result("Card one", "Recycle Bin", goal="drag card one to recycle bin") == "ask"
    assert result("Card one", "Delete") == "ask"
    assert result("Notes", "Archive", "explorer.exe") == "ask"
    assert result("Notes", "Archive", "explorer.exe", "drag notes to archive") == "allow"
    assert result("a", "b", "cmd.exe") == "block"
    assert result("Volume", "Track", "systemsettings.exe") == "ask"
    assert safety.check(drag, seen(element("Card one"))).decision == "ask"


def test_paste_only_when_asked_and_never_into_private_fields():
    paste = {"action": "press", "keys": "ctrl+v", "risky": False}
    body, secret = seen(focused=element("Body", "document")), seen(focused=element("Password", "field"))
    assert safety.check(paste, body, direct=True).decision == "allow"
    assert safety.check(paste, body).decision == "ask"
    assert safety.check(paste, secret, direct=True).decision == "block"


@pytest.mark.parametrize("reply", [
    {"action": "window", "risky": False}, {"action": "window", "change": "explode"},
    {"action": "scroll", "direction": "sideways"}, {"action": "scroll", "amount": ["lot"]},
])
def test_unknown_choices_are_refused(reply):
    with pytest.raises(VisionProblem):
        gemini_vision.parse_step(json.dumps(reply))


def test_the_model_cannot_give_raw_pixels():
    assert "at" not in gemini_vision.parse_step('{"action": "click", "at": [5, 5], "risky": false}')


def test_only_the_desktop_showing():
    desktop = Window(1, "Program Manager", "explorer.exe", "Progman", AREA)
    assert screen.target_window([desktop]) is desktop
    assert screen.target_window([desktop, window(handle=2)]).handle == 2


def test_scroll_wheel(monkeypatch):
    sent = []
    monkeypatch.setattr(actions, "_mouse", lambda flags, data=0: (flags, data))
    monkeypatch.setattr(actions, "_send", lambda *events: sent.extend(events))
    monkeypatch.setattr(actions, "_move", lambda point: None)
    monkeypatch.setattr(actions.time, "sleep", lambda seconds: None)
    for step in ({}, {"direction": "right", "amount": "little"}, {"direction": "left", "amount": "lot"}):
        actions.perform({"action": "scroll", **step}, seen(), lambda *a: None)
    assert sent == [(0x0800, -480), (0x1000, 240), (0x1000, -1440)]

    def stop(point=None):
        if point:
            raise actions.Stopped

    with pytest.raises(actions.Stopped):
        actions.perform({"action": "scroll", "amount": "end"}, seen(), stop)
    assert len(sent) == 3


def test_cursor_and_window_commands(pc, monkeypatch):
    monkeypatch.setattr(actions, "cursor", lambda: (100, 100))
    pc.move_cursor("left")
    pc.move_cursor("top right")
    pc.move_cursor("middle")
    assert [step["at"] for step in pc.performed] == [(0, 100), (1900, 50), (1000, 500)]
    assert pc.change_window("close") == "Done."
    monkeypatch.setattr(actions, "find_window", lambda name, whole_words=False: None)
    assert "can't find" in pc.change_window("close", "paint")
    pc.view = seen(element("Send"))
    monkeypatch.setattr(actions, "cursor", lambda: (150, 120))
    assert "'Send'" in pc.click_here("click")
    pc.view = seen(element("Save"))
    assert pc.click_named("save", "move") == "Pointing at Save."


# ---- control mode and carrying on ---------------------------------


@pytest.fixture
def control(monkeypatch):
    monkeypatch.setattr(commands, "is_enabled", lambda: True)
    monkeypatch.setattr(agent_module, "is_enabled", lambda: True)
    monkeypatch.setattr(commands.agent, "_control_until", None)
    return commands.agent


def test_control_mode_takes_only_what_nothing_else_wanted(control):
    parser = IntentParser()
    assert parser.parse("fill in this form").intent == "chat"
    assert "I have control" in commands.handle_pc_action("pc_control", {"goal": ""})
    for text in ("fill in this form", "can you save this file please", "do this for me"):
        assert parser.parse(text).entities["action"] == "pc_task", text
    for text in ("thanks", "okay", "why is the sky blue", "go to sleep", "tell me a joke", "do you like tea",
                 "my name is Sam", "I think that's great", "what's the time"):
        assert parser.parse(text).intent == "chat", text
    assert parser.parse("switch to gemini").intent == "switch_provider"
    assert parser.parse("open notepad").entities["action"] == "launch_application"
    commands.handle_pc_action("pc_release")
    assert parser.parse("fill in this form").intent == "chat"


def test_control_mode_ends_when_idle_or_switched_off(control, monkeypatch):
    control.take_control()
    assert control.in_control()
    control._control_until = time.monotonic() - 1
    assert not control.in_control()
    control.take_control()
    monkeypatch.setattr(agent_module, "is_enabled", lambda: False)
    assert not control.in_control()
    control.release_control()
    assert "PC control is off" in control.take_control()
    assert control._control_until is None


def test_stop_keeps_control_mode(pc):
    pc.take_control()
    pc.stop()
    assert pc.in_control()


def test_control_mode_is_only_for_the_local_app(control, monkeypatch):
    from api import server

    control.take_control()
    monkeypatch.setattr(server, "handle_pc_action", lambda *a: "did it")
    assert server.handle_text_local_command("fill in this form", local=True) == "did it"
    assert server.handle_text_local_command("fill in this form") is None
    assert "Only the JARVIS app" in server.handle_text_local_command("scroll down")


def test_continue_after_running_out_of_steps(pc, monkeypatch):
    pc.steps = [{"action": "scroll"}]
    assert "say 'continue'" in pc.start("long job")
    monkeypatch.setattr(commands, "agent", pc)
    assert commands.parse_command("continue")["action"] == "pc_continue"
    pc.steps = [CLICK, DONE]
    assert pc.resume() == "All set."
    assert not pc.can_continue() and commands.parse_command("continue") is None
    pc.steps = [{"action": "ask_user", "message": "Sign in first."}]
    assert pc.start("x") == "Sign in first. Then say 'continue'."
    pc.stop()
    assert not pc.can_continue()


@pytest.mark.parametrize("text, action, arguments", [
    ("move the mouse to the save button", "click", {"name": "save", "kind": "move"}),
    ("move the cursor to the top right corner of the screen", "move", {"place": "top right"}),
    ("double click the recycle bin", "click", {"name": "recycle bin", "kind": "double_click"}),
    ("right click", "click_here", {"kind": "right_click"}),
    ("scroll to the top", "scroll", {"direction": "up", "amount": "end"}),
    ("scroll left a bit", "scroll", {"direction": "left", "amount": "little"}),
    ("close this window", "window", {"change": "close", "name": ""}),
    ("minimise it", "window", {"change": "minimize", "name": ""}),
    ("close Notepad", "window", {"change": "close", "name": "Notepad"}),
    ("switch to Notepad", "switch", {"name": "Notepad"}),
    ("select all the text and copy it", "press", {"keys": ["ctrl+a", "ctrl+c"]}),
    ("go to the downloads folder and open the newest file", "task",
     {"goal": "go to the downloads folder and open the newest file"}),
    ("take control of my computer and open paint", "control", {"goal": "open paint"}),
    ("release control", "release", {}),
])
def test_new_phrases(text, action, arguments, control, monkeypatch):
    monkeypatch.setattr(actions, "find_window", lambda name, whole_words=False: name == "Notepad" or None)
    entities = IntentParser().parse(text).entities
    assert (entities["action"], entities["arguments"]) == (f"pc_{action}", arguments)


@pytest.mark.parametrize("text", ["close the tab", "close it", "switch to chess", "switch to gemini", "continue"])
def test_near_misses(text, control, monkeypatch):
    monkeypatch.setattr(actions, "find_window", lambda name, whole_words=False: "chess" not in name or None)
    assert commands.parse_command(text) is None


def test_whole_word_window_names(monkeypatch):
    monkeypatch.setattr(screen, "open_windows", lambda: [window()])
    assert actions.find_window("note") and actions.find_window("notepad", whole_words=True)
    assert actions.find_window("note", whole_words=True) is None
