"""Severity, plain-language explanation and fix for everything a scan can find."""

from __future__ import annotations

import json
from datetime import datetime
from html import escape
from pathlib import Path

from security.targets import data_dir, write_json

LEVELS = ("high", "medium", "low", "info")

# key: (severity, title, why it matters, how to fix it)
CATALOG = {
    # This PC
    "pc_firewall_off": ("high", "Windows Firewall is off", "Other devices can reach programs on this PC that should be blocked.", "Turn it on in Windows Security > Firewall & network protection."),
    "pc_antivirus_off": ("high", "No active antivirus", "Malware can run without being detected.", "Turn on Microsoft Defender in Windows Security, or install another trusted antivirus."),
    "pc_updates_old": ("medium", "Windows updates are out of date", "Attackers use holes that newer updates already fix.", "Open Settings > Windows Update and install everything."),
    "pc_remote_desktop": ("medium", "Remote Desktop is on", "Anyone who can reach this PC and knows or guesses a password could sign in.", "Turn it off in Settings > System > Remote Desktop if you don't use it."),
    "pc_smb1": ("high", "Old file sharing (SMB 1) is on", "This outdated protocol was used by the WannaCry malware.", "Turn off 'SMB 1.0/CIFS File Sharing Support' in Windows Features."),
    "pc_uac_off": ("high", "Permission prompts (UAC) are off", "Programs can change Windows without asking you.", "Search for 'Change User Account Control settings' and choose the default level."),
    "pc_guest_on": ("medium", "The Guest account is on", "People can use this PC without a password.", "Disable the Guest account."),
    "pc_shares": ("low", "Folders are shared on the network", "Anyone with access to the share can read those files.", "Remove shares you don't need in the folder's Properties > Sharing."),
    "pc_listening": ("info", "Programs accept network connections", "Each one is a possible way in if the firewall allows it.", "Close or uninstall any program in the list that you don't recognise or need."),
    "not_checked": ("info", "Some checks could not run", "The result may be incomplete.", "Run the check again, or look at these settings yourself."),
    # Network services
    "port_telnet": ("high", "Telnet is open", "Passwords are sent unprotected and can be read by others on the network.", "Turn Telnet off and use SSH."),
    "port_ftp": ("medium", "FTP is open", "Passwords and files are usually sent unprotected.", "Use SFTP, or turn FTP off."),
    "port_smb": ("medium", "Windows file sharing is reachable", "File sharing is a common target for ransomware.", "Turn it off if unused, and never expose it to the internet."),
    "smb_unsigned": ("medium", "File sharing doesn't require signing", "Someone on the same network could tamper with connections.", "Require SMB signing in the device's file sharing settings."),
    "smb1": ("high", "Old file sharing (SMB 1) is supported", "This outdated protocol was used by the WannaCry malware.", "Disable SMB 1, or update or replace the device."),
    "port_rdp": ("medium", "Remote Desktop is reachable", "Attackers often guess passwords on this service.", "Turn it off, or allow it only through a VPN."),
    "port_vnc": ("high", "VNC remote control is reachable", "VNC often has weak passwords and little encryption.", "Turn it off, or allow it only through a VPN."),
    "port_database": ("high", "A database is reachable over the network", "Databases can hold sensitive data and shouldn't be reached directly.", "Allow only this device, or the servers that need it, to connect."),
    "port_docker": ("high", "Docker control is reachable", "Unprotected access gives full control of the machine.", "Disable the network port, or require TLS certificates."),
    "port_mqtt": ("medium", "Unencrypted MQTT is open", "Smart home messages may be readable or open to anyone.", "Require a password and use encrypted MQTT."),
    "port_ssh": ("info", "SSH is open", "It is a secure way to sign in, but weak passwords are often guessed.", "Use keys instead of passwords and keep it updated."),
    "port_web": ("info", "A web page is available", "Many devices have a settings page here.", "Make sure it has a strong password and isn't the factory default."),
    "port_other": ("info", "A service is open", "Every open service is a possible way in.", "Turn it off if you don't recognise or need it."),
    "nothing_open": ("info", "No open services found", "Nothing answered on the ports that were checked.", "Nothing to do. A firewall may also be hiding services."),
    "limited_scan": ("info", "Basic check only", "Only common ports were checked, without identifying versions.", "Install Nmap for a more thorough scan."),
    # Websites
    "web_no_https": ("high", "The site works without HTTPS", "Others on the network can read or change what visitors send.", "Get a certificate and redirect every http:// page to https://."),
    "web_bad_certificate": ("high", "The certificate is not valid", "Browsers warn visitors, who can't be sure the site is real.", "Renew or replace the certificate and check it matches the site's name."),
    "web_certificate_expiring": ("medium", "The certificate expires soon", "Visitors will see warnings once it expires.", "Renew it, and turn on automatic renewal."),
    "web_hsts": ("medium", "HTTPS isn't enforced (no HSTS)", "A visitor's first connection can be downgraded to unprotected HTTP.", "Send the header Strict-Transport-Security: max-age=31536000."),
    "web_csp": ("medium", "No Content Security Policy", "If someone injects a script into a page, the browser won't block it.", "Add a Content-Security-Policy header that lists allowed sources."),
    "web_framing": ("medium", "Other sites can embed your pages", "Visitors can be tricked into clicking hidden buttons.", "Send X-Frame-Options: DENY, or frame-ancestors in your CSP."),
    "web_nosniff": ("low", "Browsers may guess file types", "An uploaded file could be run as a script.", "Send the header X-Content-Type-Options: nosniff."),
    "web_referrer": ("low", "No referrer policy", "Full page addresses may be shared with other sites.", "Send Referrer-Policy: strict-origin-when-cross-origin."),
    "web_cookie": ("medium", "Cookies lack protection", "Stolen or leaked cookies can let others act as the visitor.", "Set Secure, HttpOnly and SameSite on login cookies."),
    "web_version": ("low", "The server reveals its software version", "Attackers can look up known holes in that version.", "Hide the version in the server settings and keep it updated."),
    "web_exposed_file": ("high", "A private file is public", "It may contain passwords, source code or settings.", "Remove the file or block access, then change any passwords it held."),
    "web_listing": ("medium", "Folder contents are listed", "Visitors can browse files that weren't meant to be found.", "Turn off directory listing in the web server."),
    "web_redirects": ("info", "The site sends visitors to another address", "Only the address you approved was checked.", "Add the other address as its own target if you own it."),
    # Networks
    "network_devices": ("info", "Devices found on your network", "Any device you don't recognise could be someone else's.", "Say 'scan target' and its number to check one. Change your Wi-Fi password if one is unknown."),
}


def finding(key: str, detail: str = "") -> dict:
    severity, title, why, fix = CATALOG[key]
    detail = "".join(ch if ch.isprintable() else " " for ch in str(detail))[:600]
    return {"key": key, "severity": severity, "title": title, "why": why, "fix": fix, "detail": detail}


def number_findings(items: list[dict]) -> list[dict]:
    ordered = sorted(items, key=lambda item: LEVELS.index(item["severity"]))
    return [{"number": index, **item} for index, item in enumerate(ordered, 1)]


def summary(findings: list[dict]) -> str:
    counts = [
        f"{sum(item['severity'] == level for item in findings)} {level}"
        for level in LEVELS[:3]
        if any(item["severity"] == level for item in findings)
    ]
    if not counts:
        return "no problems found"
    return ", ".join(counts)


# Target 0 means this PC.
def _result_path(number: int) -> Path:
    folder = data_dir() / "results"
    folder.mkdir(exist_ok=True)
    return folder / f"target-{int(number)}.json"


def save_result(result: dict) -> None:
    write_json(_result_path(result["target"]), result)


def load_result(number: int) -> dict | None:
    try:
        return json.loads(_result_path(number).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def latest_result() -> dict | None:
    files = sorted((data_dir() / "results").glob("target-*.json"),
                   key=lambda path: path.stat().st_mtime_ns)
    return load_result(int(files[-1].stem.split("-")[1])) if files else None


def write_report(result: dict) -> Path:
    colors = {"high": "#b3261e", "medium": "#9a5b00", "low": "#3b5b8c", "info": "#555"}
    rows = "".join(
        f"<section><h2>{item['number']}. {escape(item['title'])} "
        f"<b style='color:{colors[item['severity']]}'>{item['severity']}</b></h2>"
        + (f"<p class=d>{escape(item['detail'])}</p>" if item["detail"] else "")
        + f"<p><b>Why it matters:</b> {escape(item['why'])}</p>"
        f"<p><b>How to fix it:</b> {escape(item['fix'])}</p></section>"
        for item in result["findings"]
    )
    permission = (
        f"<p>Permission: {escape(result['reference'])}</p>" if result.get("reference") else ""
    )
    page = (
        "<!doctype html><html lang=en><meta charset=utf-8><title>Security report</title>"
        "<style>body{font:16px/1.5 system-ui;max-width:760px;margin:40px auto;padding:0 20px;color:#222}"
        "h2{font-size:18px;margin-bottom:4px}section{border-top:1px solid #ddd;padding:12px 0}"
        ".d{font-family:monospace;overflow-wrap:anywhere}</style>"
        f"<h1>Security report: {escape(result['name'])}</h1>"
        f"<p>{escape(result['address'])}<br>Checked {escape(result['finished'])}<br>"
        f"Result: {escape(summary(result['findings']))}</p>{permission}{rows}"
        "<p>This was an automated check. It can miss problems.</p></html>"
    )
    folder = data_dir() / "reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"target-{int(result['target'])}-{datetime.now():%Y%m%d-%H%M%S}.html"
    path.write_text(page, encoding="utf-8")
    return path
