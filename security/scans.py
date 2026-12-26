"""Read-only checks. Nothing here attacks, signs in, or changes a target."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time
import xml.etree.ElementTree as ElementTree
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from security import targets
from security.findings import finding, number_findings, save_result, summary
from security.targets import TargetError

MAX_SCAN_SECONDS = 20 * 60
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
THIS_PC = {"number": 0, "name": "This PC", "kind": "pc", "address": "this PC"}

# Fixed options: a normal connection scan of common ports at a gentle speed. The
# scripts only read what a service already announces. None signs in or attacks.
NMAP_OPTIONS = (
    "-sT", "-Pn", "-n", "-sV", "--version-light", "-T3", "--max-rate", "100",
    "--top-ports", "1000", "--host-timeout", "15m",
    "--script", "http-title,smb-protocols,smb2-security-mode", "-oX", "-",
)

COMMON_PORTS = (
    21, 22, 23, 25, 53, 80, 110, 135, 139, 143, 443, 445, 554, 631, 1433, 1883, 2375,
    3306, 3389, 5000, 5432, 5900, 6379, 8000, 8080, 8443, 8883, 9100, 9200, 27017,
)

PORT_FINDINGS = {
    21: "port_ftp", 22: "port_ssh", 23: "port_telnet", 139: "port_smb", 445: "port_smb",
    80: "port_web", 443: "port_web", 8000: "port_web", 8080: "port_web", 8443: "port_web",
    1433: "port_database", 3306: "port_database", 5432: "port_database",
    6379: "port_database", 9200: "port_database", 27017: "port_database",
    1883: "port_mqtt", 2375: "port_docker", 3389: "port_rdp",
    5900: "port_vnc", 5901: "port_vnc",
}
SERVICE_FINDINGS = {
    "telnet": "port_telnet", "ftp": "port_ftp", "ssh": "port_ssh", "http": "port_web",
    "https": "port_web", "vnc": "port_vnc", "ms-wbt-server": "port_rdp",
    "mysql": "port_database", "postgresql": "port_database", "mongodb": "port_database",
    "redis": "port_database", "ms-sql-s": "port_database", "mqtt": "port_mqtt",
    "docker": "port_docker",
}

# Path -> pattern that proves the real file was returned, not a generic page.
PRIVATE_FILES = {
    "/.git/HEAD": rb"^(ref: refs/|[0-9a-f]{40}\s*$)",
    "/.env": rb"(?m)^[A-Z][A-Z0-9_]{2,}=",
    "/wp-config.php.bak": rb"DB_PASSWORD",
    "/phpinfo.php": rb"<title>.*phpinfo\(\)",
    "/server-status": rb"Apache Server Status",
}


class ScanCancelled(Exception):
    pass


# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------

def _run(command: list[str], cancel: threading.Event, seconds: float) -> str:
    """Run a fixed command without a shell. Stop it on cancel or timeout."""
    process = subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
    )
    end = time.monotonic() + seconds
    try:
        while True:
            try:
                output, _ = process.communicate(timeout=0.3)
                return output.decode("utf-8", "replace")
            except subprocess.TimeoutExpired:
                if cancel.is_set():
                    raise ScanCancelled from None
                if time.monotonic() > end:
                    raise TargetError("The scan took too long and was stopped.") from None
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()


def _powershell(script: str, cancel: threading.Event, seconds: float = 90):
    program = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    )
    script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8;$ProgressPreference='SilentlyContinue';" + script
    output = _run([str(program), "-NoProfile", "-NonInteractive", "-Command", script], cancel, seconds)
    try:
        return json.loads(output)
    except ValueError:
        raise TargetError("Windows did not return the information needed.") from None


def find_nmap() -> str | None:
    found = shutil.which("nmap")
    if found:
        return found
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        path = Path(os.environ.get(variable, "")) / "Nmap" / "nmap.exe"
        if path.is_file():
            return str(path)
    return None


# ------------------------------------------------------------
# This PC
# ------------------------------------------------------------

_PC_SCRIPT = r"""
$r=@{}; $failed=@()
function Try-Check($name,$code){ try { $script:r[$name]=& $code } catch { $script:failed+=$name } }
$ErrorActionPreference='Stop'
Try-Check firewall { @(Get-NetFirewallProfile | Where-Object { "$($_.Enabled)" -ne 'True' } | ForEach-Object { "$($_.Name)" }) }
Try-Check antivirus { @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | ForEach-Object { @{name=$_.displayName;state=$_.productState} }) }
Try-Check updates { $d=(Get-HotFix | Where-Object InstalledOn | Sort-Object InstalledOn | Select-Object -Last 1).InstalledOn; [int]((Get-Date)-$d).TotalDays }
Try-Check remote_desktop { (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server').fDenyTSConnections -eq 0 }
Try-Check smb1 { Test-Path "$env:SystemRoot\System32\drivers\mrxsmb10.sys" }
Try-Check uac { (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System').EnableLUA -eq 1 }
Try-Check guest { [bool](Get-CimInstance Win32_UserAccount -Filter "LocalAccount=True" | Where-Object { $_.SID -like '*-501' -and -not $_.Disabled }) }
Try-Check shares { @(Get-CimInstance Win32_Share | Where-Object { $_.Type -eq 0 } | ForEach-Object { "$($_.Name)" }) }
Try-Check listening { @(Get-NetTCPConnection -State Listen | Where-Object { $_.LocalAddress -notin '127.0.0.1','::1' } | ForEach-Object { $p=Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue; "$($p.ProcessName) (port $($_.LocalPort))" } | Sort-Object -Unique) }
$r['failed']=$failed
$r | ConvertTo-Json -Depth 4 -Compress
"""


def _as_list(value) -> list:
    # Windows PowerShell writes an empty list as {}.
    if value is None or value == {}:
        return []
    # Windows PowerShell can wrap arrays as {"value": [...], "Count": n}.
    if isinstance(value, dict) and set(value) == {"value", "Count"}:
        value = value["value"]
    return value if isinstance(value, list) else [value]


def pc_findings(facts: dict) -> list[dict]:
    items = []
    failed = [name.replace("_", " ") for name in _as_list(facts.get("failed"))]

    off = _as_list(facts.get("firewall"))
    if off:
        items.append(finding("pc_firewall_off", "Off for: " + ", ".join(off)))

    if "antivirus" in facts:
        # The second byte of productState is 0x10 or 0x11 while protection is on.
        active = [
            item["name"] for item in _as_list(facts["antivirus"])
            if (int(item["state"]) >> 12) & 0xF == 1
        ]
        if not active:
            items.append(finding("pc_antivirus_off"))

    if isinstance(facts.get("updates"), int) and facts["updates"] > 45:
        items.append(finding("pc_updates_old", f"Last update: {facts['updates']} days ago"))
    for name, bad, key in (
        ("remote_desktop", True, "pc_remote_desktop"), ("smb1", True, "pc_smb1"),
        ("uac", False, "pc_uac_off"), ("guest", True, "pc_guest_on"),
    ):
        if facts.get(name) is bad:
            items.append(finding(key))

    for name, key in (("shares", "pc_shares"), ("listening", "pc_listening")):
        values = _as_list(facts.get(name))
        if values:
            items.append(finding(key, ", ".join(values)))
    if failed:
        items.append(finding("not_checked", ", ".join(failed)))
    return items


def scan_pc(cancel: threading.Event) -> list[dict]:
    if os.name != "nt":
        raise TargetError("The PC check only works on Windows.")
    return pc_findings(_powershell(_PC_SCRIPT, cancel, 180))


# ------------------------------------------------------------
# Home network
# ------------------------------------------------------------

_NETWORK_SCRIPT = r"""
$ErrorActionPreference='Stop'
$route=Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Where-Object NextHop -ne '0.0.0.0' | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
$ip=Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex | Select-Object -First 1
$null=Test-Connection -ComputerName $route.NextHop -Count 1 -Quiet
$mac=(Get-NetNeighbor -IPAddress $route.NextHop -InterfaceIndex $route.InterfaceIndex).LinkLayerAddress
@{ip=$ip.IPAddress;prefix=[int]$ip.PrefixLength;gateway=$route.NextHop;router="$mac";index=[int]$route.InterfaceIndex} | ConvertTo-Json -Compress
"""


def current_network(cancel: threading.Event | None = None) -> dict:
    facts = _powershell(_NETWORK_SCRIPT, cancel or threading.Event(), 30)
    router = str(facts.get("router", "")).upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}-){5}[0-9A-F]{2}", router) or router == "00-00-00-00-00-00":
        raise TargetError("Your router could not be identified. Connect to your home network and try again.")
    network = ipaddress.ip_interface(f"{facts['ip']}/{max(24, int(facts['prefix']))}").network
    if not network.is_private:
        raise TargetError("This PC is not on a private network.")
    return {**facts, "router": router, "range": str(network)}


def _ping(address: str, cancel: threading.Event) -> None:
    if not cancel.is_set():
        try:
            _run(["ping", "-n", "1", "-w", "600", address], cancel, 5)
        except (ScanCancelled, TargetError):
            pass


def _device_name(address: str) -> str:
    try:
        return socket.gethostbyaddr(address)[0].split(".")[0]
    except OSError:
        return ""


def scan_network(target: dict, current: dict, cancel: threading.Event) -> list[dict]:
    network = ipaddress.IPv4Network(target["address"])
    if ipaddress.IPv4Address(current["ip"]) not in network:
        raise TargetError("This PC's address is outside your approved network.")

    # Pings fill Windows' own list of nearby devices, including ones that don't reply.
    with ThreadPoolExecutor(24) as pool:
        list(pool.map(lambda ip: _ping(str(ip), cancel), network.hosts()))
    if cancel.is_set():
        raise ScanCancelled

    rows = _as_list(_powershell(
        f"ConvertTo-Json -Compress @(Get-NetNeighbor -AddressFamily IPv4 -InterfaceIndex {int(current['index'])}"
        " | Where-Object { $_.State -notin 'Unreachable','Incomplete' }"
        " | ForEach-Object { @{address=$_.IPAddress;mac=\"$($_.LinkLayerAddress)\"} })",
        cancel, 60,
    ))
    devices = {}
    for row in rows:
        mac = str(row["mac"]).upper()
        address = ipaddress.IPv4Address(row["address"])
        # An odd first byte means a broadcast or group address, not a device.
        if (
            address not in network or address == network.broadcast_address
            or not re.fullmatch(r"(?:[0-9A-F]{2}-){5}[0-9A-F]{2}", mac)
            or int(mac[:2], 16) & 1 or mac == "00-00-00-00-00-00"
        ):
            continue
        devices[mac] = {"address": str(address), "mac": mac}

    found = sorted(devices.values(), key=lambda item: ipaddress.IPv4Address(item["address"]))
    pool = ThreadPoolExecutor(16)
    names = [pool.submit(_device_name, item["address"]) for item in found]
    end = time.monotonic() + 8
    for item, future in zip(found, names):
        try:
            name = future.result(timeout=max(0.01, end - time.monotonic()))
        except Exception:
            name = ""
        name = re.sub(r"[^\w .-]", "", name)
        if item["address"] == current["gateway"]:
            name = name or "Router"
        item["name"] = name or f"Device {item['address']}"
    pool.shutdown(wait=False, cancel_futures=True)

    recorded = targets.record_devices(target["number"], found)
    if not recorded:
        return []
    return [finding("network_devices", "; ".join(
        f"target {item['number']}: {item['name']} ({item['address']})" for item in recorded
    ))]


# ------------------------------------------------------------
# One device or server
# ------------------------------------------------------------

def nmap_command(program: str, address: str) -> list[str]:
    # Only a plain IPv4 address can get through, so it can never become an option.
    return [program, *NMAP_OPTIONS, str(ipaddress.IPv4Address(address))]


def _port_finding(port: int, service: str = "", version: str = "") -> dict:
    key = SERVICE_FINDINGS.get(service) or PORT_FINDINGS.get(port, "port_other")
    detail = f"Port {port}" + (f", {service}" if service else "") + (f": {version}" if version else "")
    return finding(key, detail)


def parse_nmap(text: str) -> list[dict]:
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        raise TargetError("Nmap did not finish, so there are no results.") from None
    host = root.find("host")
    if host is not None and host.get("timedout") == "true":
        raise TargetError("The target answered too slowly, so the scan was stopped.")

    items = []
    for port in root.iterfind("host/ports/port"):
        state = port.find("state")
        if state is None or state.get("state") != "open":
            continue
        service = port.find("service")
        service = service.attrib if service is not None else {}
        version = " ".join(filter(None, (service.get("product"), service.get("version"))))
        items.append(_port_finding(int(port.get("portid")), service.get("name", ""), version))

    for script in root.iterfind("host/hostscript/script"):
        output = script.get("output", "")
        if script.get("id") == "smb-protocols" and re.search(r"SMBv1|NT LM 0\.12", output):
            items.append(finding("smb1"))
        if script.get("id") == "smb2-security-mode" and "not required" in output:
            items.append(finding("smb_unsigned"))
    return items


def _open(address: str, port: int, cancel: threading.Event) -> bool:
    if cancel.is_set():
        return False
    try:
        with socket.create_connection((address, port), timeout=1.5):
            return True
    except OSError:
        return False


def scan_host(address: str, cancel: threading.Event) -> list[dict]:
    program = find_nmap()
    if program:
        items = parse_nmap(_run(nmap_command(program, address), cancel, MAX_SCAN_SECONDS))
    else:
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda port: _open(address, port, cancel), COMMON_PORTS))
        if cancel.is_set():
            raise ScanCancelled
        items = [_port_finding(port) for port, is_open in zip(COMMON_PORTS, results) if is_open]
        items.append(finding("limited_scan"))
    if not any(item["key"].startswith("port_") for item in items):
        items.append(finding("nothing_open"))
    return items


# ------------------------------------------------------------
# Website
# ------------------------------------------------------------

def _certificate_findings(host: str, port: int) -> list[dict]:
    try:
        with socket.create_connection((host, port), timeout=10) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as secure:
                expires = ssl.cert_time_to_seconds(secure.getpeercert()["notAfter"])
    except ssl.SSLCertVerificationError as error:
        return [finding("web_bad_certificate", error.verify_message)]
    except (OSError, KeyError):
        return []
    days = int((expires - datetime.now(timezone.utc).timestamp()) / 86400)
    return [finding("web_certificate_expiring", f"{days} days left")] if days < 21 else []


def _get(client: httpx.Client, url: str) -> tuple[httpx.Response, bytes]:
    """Fetch at most 64 KB and never follow a redirect."""
    with client.stream("GET", url) as response:
        body = b""
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > 65536:
                break
        return response, body


def _follow(client: httpx.Client, url: str) -> tuple[httpx.Response, bytes, str]:
    """Follow redirects only while they stay on the approved host."""
    host = urlsplit(url).hostname
    for _ in range(4):
        response, body = _get(client, url)
        location = response.headers.get("location")
        if not (300 <= response.status_code < 400 and location):
            return response, body, ""
        following = urljoin(url, location)
        if urlsplit(following).hostname != host or urlsplit(following).scheme not in ("http", "https"):
            return response, body, following
        url = following
    return response, body, ""


def scan_website(url: str, cancel: threading.Event) -> list[dict]:
    parts = urlsplit(url)
    items: list[dict] = []
    if parts.scheme == "https":
        items += _certificate_findings(parts.hostname, parts.port or 443)

    # An invalid certificate is already reported, so keep checking the rest.
    with httpx.Client(
        verify=False, timeout=15, follow_redirects=False, trust_env=False,
        headers={"User-Agent": "APRIL-security-check"},
    ) as client:
        def stop_if_cancelled():
            if cancel.is_set():
                raise ScanCancelled

        try:
            response, body, elsewhere = _follow(client, url)
        except httpx.HTTPError:
            raise TargetError("The website did not answer.") from None
        stop_if_cancelled()

        if elsewhere:
            items.append(finding("web_redirects", elsewhere))

        if response.url.scheme == "http":
            items.append(finding("web_no_https"))
        elif parts.port in (None, 443):
            try:
                plain, _, away = _follow(client, f"http://{parts.hostname}/")
                if plain.url.scheme == "http" and not away.startswith("https://") and plain.status_code < 400:
                    items.append(finding("web_no_https", "http:// pages don't redirect to https://"))
            except httpx.HTTPError:
                pass
        stop_if_cancelled()

        if not elsewhere:
            headers = response.headers
            policy = headers.get("content-security-policy", "")
            if response.url.scheme == "https" and "strict-transport-security" not in headers:
                items.append(finding("web_hsts"))
            if not policy:
                items.append(finding("web_csp"))
            if "x-frame-options" not in headers and "frame-ancestors" not in policy:
                items.append(finding("web_framing"))
            if headers.get("x-content-type-options", "").lower() != "nosniff":
                items.append(finding("web_nosniff"))
            if "referrer-policy" not in headers:
                items.append(finding("web_referrer"))
            versions = [
                headers[name] for name in ("server", "x-powered-by")
                if re.search(r"\d", headers.get(name, ""))
            ]
            if versions:
                items.append(finding("web_version", ", ".join(versions)))
            weak = []
            for cookie in headers.get_list("set-cookie"):
                flags = {part.strip().split("=")[0].lower() for part in cookie.split(";")[1:]}
                if missing := [f for f in ("Secure", "HttpOnly", "SameSite") if f.lower() not in flags]:
                    weak.append(f"{cookie.split('=')[0].strip()} (no {', '.join(missing)})")
            if weak:
                items.append(finding("web_cookie", "; ".join(weak)))
            if re.search(rb"<title>\s*Index of /", body, re.I):
                items.append(finding("web_listing"))

            root = f"{response.url.scheme}://{response.url.netloc.decode()}"
            exposed = []
            for path, proof in PRIVATE_FILES.items():
                stop_if_cancelled()
                try:
                    file, content = _get(client, root + path)
                except httpx.HTTPError:
                    continue
                # Only the path is kept. The file's contents are never saved.
                if file.status_code == 200 and re.search(proof, content, re.I if b"<" in proof else 0):
                    exposed.append(path)
                cancel.wait(0.3)
            if exposed:
                items.append(finding("web_exposed_file", ", ".join(exposed)))
    return items


# ------------------------------------------------------------
# One background scan at a time
# ------------------------------------------------------------

class ScanManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._state = {"running": False, "target": None, "name": "", "started": "", "message": ""}

    def state(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self, number: int, confirmed: bool = False) -> dict:
        target = THIS_PC if number == 0 else targets.get_target(number)
        targets.check_dates(target)
        if target["kind"] == "client" and confirmed is not True:
            raise TargetError(f"Confirm the scan of client target {number} first.")
        with self._lock:
            if self._state["running"]:
                raise TargetError(f"I'm still checking {self._state['name']}. Say 'stop the scan' to cancel it.")
            self._cancel = threading.Event()
            self._state = {
                "running": True, "target": number, "name": target["name"],
                "started": datetime.now().isoformat(timespec="seconds"), "message": "Checking",
            }
            self._thread = threading.Thread(
                target=self._work, args=(target, self._cancel), name="security-scan", daemon=True,
            )
        targets.log("scan started", number)
        self._thread.start()
        return target

    def stop(self) -> bool:
        with self._lock:
            if not self._state["running"]:
                return False
            self._state["message"] = "Stopping"
            self._cancel.set()
            return True

    def wait(self, seconds: float) -> bool:
        if self._thread:
            self._thread.join(seconds)
        return not self.state()["running"]

    def _scan(self, target: dict, cancel: threading.Event) -> list[dict]:
        if target["kind"] == "pc":
            return scan_pc(cancel)
        if target["kind"] in ("network", "device"):
            current = current_network(cancel)
            targets.check_network(target, current)
            if target["kind"] == "network":
                return scan_network(target, current, cancel)
            self._check_same_device(target, current, cancel)
            return scan_host(target["address"], cancel)
        address = targets.checked_address(target)
        if targets.is_url(target["address"]):
            return scan_website(target["address"], cancel)
        return scan_host(address, cancel)

    @staticmethod
    def _check_same_device(target: dict, current: dict, cancel: threading.Event) -> None:
        """Routers reuse addresses, so make sure this is still the same device."""
        _ping(target["address"], cancel)
        rows = _as_list(_powershell(
            f"ConvertTo-Json -Compress @(Get-NetNeighbor -InterfaceIndex {int(current['index'])}"
            f" -IPAddress '{ipaddress.IPv4Address(target['address'])}' -ErrorAction SilentlyContinue"
            " | ForEach-Object { \"$($_.LinkLayerAddress)\" })", cancel, 30,
        ))
        if target["mac"] not in [str(row).upper() for row in rows]:
            raise TargetError(
                f"{target['name']} is not at its last known address. Say 'scan my network' to find it again."
            )

    def _work(self, target: dict, cancel: threading.Event) -> None:
        number = target["number"]
        try:
            items = number_findings(self._scan(target, cancel))
            if cancel.is_set():
                raise ScanCancelled
            save_result({
                "target": number, "name": target["name"], "address": target["address"],
                "reference": target.get("reference", ""),
                "finished": datetime.now().strftime("%Y-%m-%d %H:%M"), "findings": items,
            })
            message = f"Finished checking {target['name']}: {summary(items)}."
        except ScanCancelled:
            message = f"The check of {target['name']} was cancelled."
        except TargetError as error:
            message = str(error)
        except Exception as error:
            print(f"[SECURITY] Scan failed: {type(error).__name__}")
            message = f"The check of {target['name']} failed."
        try:
            targets.log("scan ended", number, message)
        except OSError:
            pass
        with self._lock:
            self._state.update(running=False, message=message)


manager = ScanManager()
