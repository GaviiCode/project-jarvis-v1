import json
import threading
from datetime import date, timedelta

import pytest

from brain.intent_parser import IntentParser
from security import commands, findings, scans, targets
from security.targets import TargetError

HOME = {"ip": "192.168.1.20", "prefix": 24, "gateway": "192.168.1.1",
        "router": "AA-BB-CC-00-00-01", "index": 5, "range": "192.168.1.0/24"}
CAFE = {**HOME, "router": "0A-0B-0C-00-00-99"}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(targets, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(findings, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(targets, "resolve", lambda host: {
        "shop.example": ["93.184.216.34"], "client.example": ["93.184.216.40"],
        "meta.example": ["169.254.169.254"],
    }.get(host, [host]))
    monkeypatch.setattr(scans, "manager", scans.ScanManager())
    monkeypatch.setattr(commands, "manager", scans.manager)
    commands._take_pending()
    return tmp_path


def lab(name="Lab", address="10.10.1.5"):
    return targets.add_target(name, "lab", address, True)


def client(starts=0, ends=5):
    day = lambda n: (date.today() + timedelta(days=n)).isoformat()
    return targets.add_target("Acme", "client", "client.example", True, "Contract 7", day(starts), day(ends))


def say(text):
    intent = IntentParser().parse(text)
    assert intent.intent == "local_action", text
    return commands.handle_security_action(intent.entities["action"], intent.entities["arguments"])


# ---- Commands ----

@pytest.mark.parametrize("text,action,number", [
    ("Show my targets", "list", None),
    ("Check my PC", "scan", 0),
    ("April, scan my network", "scan_network", None),
    ("Scan target 2", "scan", 2),
    ("Jarvis, please scan target number twenty one.", "scan", 21),
    ("scan number five", "scan", 5),
    ("Stop the scan", "stop", None),
    ("Scan status", "status", None),
    ("Explain finding three", "explain", 3),
    ("Make a report for target 2", "report", 2),
    ("make a report for my pc", "report", 0),
    ("scan target to", "unclear", None),
    ("scan target", "unclear", None),
    ("scan target 0", "unclear", None),
    ("scan target google.com", "unclear", None),
    ("scan target 2 with --script vuln", "unclear", None),
    ("add target 10.0.0.1", "add_help", None),
])
def test_phrases(text, action, number):
    intent = IntentParser().parse(text)
    assert intent.entities["action"] == f"security_{action}"
    assert intent.entities["arguments"].get("number") == number


@pytest.mark.parametrize("text", [
    "yes", "no", "cancel", "scan this document", "what is a security scan", "scan google.com",
    "check my email", "read my latest email", "remind me in an hour to scan target 2",
    "open youtube", "what are my reminders", "explain quantum physics",
])
def test_other_phrases_are_not_security_commands(text):
    action = IntentParser().parse(text).entities.get("action") or ""
    assert not action.startswith("security_")


def test_voice_cannot_add_targets():
    assert "typing" in say("add target 10.0.0.1")
    assert targets.list_targets() == []


# ---- Target rules ----

def test_permission_must_be_confirmed():
    with pytest.raises(TargetError):
        targets.add_target("Lab", "lab", "10.0.0.1", False)
    with pytest.raises(TargetError):
        targets.add_network("Home", False, HOME)


def test_unknown_target_is_refused():
    assert "no target 9" in say("scan target 9")
    assert not scans.manager.state()["running"]


def test_numbers_are_never_reused():
    assert lab()["number"] == 1
    assert lab("Two", "10.10.1.6")["number"] == 2
    targets.remove_target(2)
    assert lab("Three", "10.10.1.7")["number"] == 3


def test_damaged_list_stops_instead_of_restarting_numbers(store):
    lab()
    (store / "targets.json").write_text("{broken")
    with pytest.raises(TargetError):
        lab("Two", "10.10.1.6")


@pytest.mark.parametrize("address", [
    "-oN out.txt", "10.0.0.1 --script=vuln", "10.0.0.0/8", "10.0.0.1-50", "10.0.0.1,10.0.0.2",
    "10.0.0.999", "a;calc", "$(calc)", "--help", "", "file:///c:/x", "https://user:pass@shop.example",
    "0x7f.1/8", "::1",
])
def test_bad_addresses_are_refused(address):
    with pytest.raises(TargetError):
        targets.add_target("Bad", "lab", address, True)


def test_labs_must_be_private_and_reserved_addresses_are_refused():
    with pytest.raises(TargetError):
        lab(address="8.8.8.8")
    with pytest.raises(TargetError):
        targets.add_target("Meta", "website", "http://meta.example", True)


def test_nmap_command_is_fixed():
    command = scans.nmap_command("nmap", "10.0.0.1")
    assert command[1:-1] == list(scans.NMAP_OPTIONS) and command[-1] == "10.0.0.1"
    for bad in ("-iL x", "10.0.0.1 -A", "10.0.0.0/8", "host.example"):
        with pytest.raises(ValueError):
            scans.nmap_command("nmap", bad)


# ---- Client systems ----

def test_client_needs_reference_and_dates():
    with pytest.raises(TargetError):
        targets.add_target("Acme", "client", "client.example", True, "", "2026-01-01", "2026-02-01")
    with pytest.raises(TargetError):
        targets.add_target("Acme", "client", "client.example", True, "C7", "", "")


@pytest.mark.parametrize("starts,ends", [(-9, -1), (1, 5)])
def test_client_outside_dates_is_refused(starts, ends):
    client(starts, ends)
    assert "Permission for target 1" in say("scan target 1")
    assert not commands.has_pending()
    with pytest.raises(TargetError):
        scans.manager.start(1, True)


def test_client_asks_first(monkeypatch):
    client()
    monkeypatch.setattr(scans, "scan_host", lambda address, cancel: [])
    assert "Say yes or no" in say("scan target 1")
    assert not scans.manager.state()["running"]
    with pytest.raises(TargetError):
        scans.manager.start(1)
    assert say("yes").startswith("Scanning target 1")
    assert scans.manager.wait(5)


def test_client_question_expires_and_other_commands_cancel_it(monkeypatch):
    client()
    say("scan target 1")
    say("show my targets")
    assert IntentParser().parse("yes").intent == "chat"
    say("scan target 1")
    assert say("no") == "Okay, I won't scan it."
    say("scan target 1")
    monkeypatch.setattr(commands.time, "monotonic", lambda: 10**12)
    assert not commands.has_pending()


def test_client_address_change_is_refused(monkeypatch):
    target = client()
    monkeypatch.setattr(targets, "resolve", lambda host: ["93.184.216.99"])
    with pytest.raises(TargetError):
        targets.checked_address(target)


# ---- Networks ----

def test_network_is_tied_to_router():
    home = targets.add_network("Home", True, HOME)
    targets.check_network(home, HOME)
    with pytest.raises(TargetError):
        targets.check_network(home, CAFE)
    device = targets.record_devices(1, [{"address": "192.168.1.7", "mac": "AA-00-00-00-00-07", "name": "TV"}])[0]
    with pytest.raises(TargetError):
        targets.check_network(device, CAFE)


def test_network_size_and_type():
    for bad in ("10.0.0.0/16", "8.8.8.0/24"):
        with pytest.raises(TargetError):
            targets.add_network("Big", True, {**HOME, "range": bad})


def test_large_network_is_narrowed(monkeypatch):
    monkeypatch.setattr(scans, "_powershell", lambda *a: {**HOME, "ip": "10.1.2.3", "prefix": 8})
    assert scans.current_network()["range"] == "10.1.2.0/24"


def test_devices_keep_their_number_and_leave_with_the_network():
    targets.add_network("Home", True, HOME)
    device = {"address": "192.168.1.7", "mac": "AA-00-00-00-00-07", "name": "TV"}
    assert targets.record_devices(1, [device])[0]["number"] == 2
    moved = targets.record_devices(1, [{**device, "address": "192.168.1.9"}])[0]
    assert (moved["number"], moved["address"]) == (2, "192.168.1.9")
    targets.remove_target(1)
    assert targets.list_targets() == []


def test_reused_address_is_not_scanned(monkeypatch):
    monkeypatch.setattr(scans, "_ping", lambda *a: None)
    monkeypatch.setattr(scans, "_powershell", lambda *a: ["bb-00-00-00-00-01"])
    target = {"name": "TV", "address": "192.168.1.7", "mac": "AA-00-00-00-00-07"}
    with pytest.raises(TargetError):
        scans.ScanManager._check_same_device(target, HOME, threading.Event())


# ---- Results ----

def test_nmap_results_are_explained():
    items = scans.parse_nmap(
        "<nmaprun><host><ports>"
        "<port portid='23'><state state='open'/><service name='telnet' product='BusyBox' version='1.0'/></port>"
        "<port portid='2222'><state state='open'/><service name='ssh'/></port>"
        "<port portid='80'><state state='closed'/></port></ports>"
        "<hostscript><script id='smb-protocols' output='NT LM 0.12 (SMBv1) [dangerous]'/></hostscript>"
        "</host></nmaprun>"
    )
    assert [item["key"] for item in items] == ["port_telnet", "port_ssh", "smb1"]
    with pytest.raises(TargetError):
        scans.parse_nmap("")


def test_pc_facts_become_findings():
    keys = {item["key"] for item in scans.pc_findings({
        "firewall": {"value": ["Public"], "Count": 1}, "updates": 90, "remote_desktop": True,
        "smb1": False, "uac": True, "guest": False, "shares": [], "listening": ["svchost (port 135)"],
        "antivirus": [{"name": "Windows Defender", "state": 401664}], "failed": [],
    })}
    assert keys == {"pc_firewall_off", "pc_updates_old", "pc_remote_desktop", "pc_listening", "pc_antivirus_off"}
    assert scans.pc_findings({"firewall": {}, "shares": {}, "listening": {}}) == []
    active = scans.pc_findings({"antivirus": {"name": "Windows Defender", "state": 397568}})
    assert active == []


def test_explain_and_report(monkeypatch, store):
    lab("<script>x</script>")
    monkeypatch.setattr(scans, "scan_host", lambda address, cancel: [
        findings.finding("port_ssh"), findings.finding("port_telnet", "Port 23 <b>"),
    ])
    say("scan target 1")
    assert scans.manager.wait(5)
    assert "1 high" in say("scan status")
    assert "Telnet" in say("explain finding 1")
    assert "no finding 9" in say("explain finding 9")
    assert "saved" in say("make a report for target 1")
    page = next((store / "reports").iterdir()).read_text(encoding="utf-8")
    assert "<script>" not in page and "23 &lt;b&gt;" in page


def test_one_scan_at_a_time_and_cancel(monkeypatch):
    lab()
    monkeypatch.setattr(scans, "scan_host", lambda address, cancel: cancel.wait(5) and [])
    say("scan target 1")
    assert "still checking" in say("scan target 1")
    assert say("stop the scan") == "Stopping the scan."
    assert scans.manager.wait(5)
    assert "cancelled" in say("scan status")
    assert findings.load_result(1) is None


def test_activity_log(store):
    lab()
    say("scan target 9")
    events = [json.loads(line)["event"] for line in (store / "activity.jsonl").read_text().splitlines()]
    assert events == ["target added", "refused"]
