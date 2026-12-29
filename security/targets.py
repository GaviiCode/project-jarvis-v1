"""Numbered list of approved security targets, and the rules for scanning them."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import threading
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from config.gmail_accounts import replace_file

KINDS = {
    "lab": "practice lab",
    "website": "my website",
    "client": "client system",
    "network": "home network",
    "device": "network device",
}
MAX_NETWORK_ADDRESSES = 256

_lock = threading.RLock()


class TargetError(ValueError):
    """A target or scan was refused. The message is safe to show the user."""


def data_dir() -> Path:
    if os.name == "nt" and os.environ.get("APPDATA"):
        root = Path(os.environ["APPDATA"]) / "JARVIS" / "security"
    else:
        root = Path.home() / ".config" / "jarvis" / "security"
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_json(path: Path, value) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2), encoding="utf-8")
    replace_file(temporary, path)


def log(event: str, number: int | None = None, detail: str = "") -> None:
    entry = {"time": datetime.now().isoformat(timespec="seconds"), "event": event}
    if number is not None:
        entry["target"] = number
    if detail:
        entry["detail"] = detail
    with _lock, open(data_dir() / "activity.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps(entry) + "\n")


def _load() -> dict:
    path = data_dir() / "targets.json"
    if not path.exists():
        return {"next_number": 1, "targets": []}
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
        store["next_number"], store["targets"]
        return store
    except (OSError, ValueError, KeyError, TypeError) as error:
        # Starting over would hand out old numbers again, so stop instead.
        raise TargetError(f"The target list could not be read: {path}") from error


def _append(store: dict, target: dict) -> dict:
    target = {"number": store["next_number"], **target}
    store["next_number"] += 1
    store["targets"].append(target)
    return target


def _save(store: dict) -> None:
    write_json(data_dir() / "targets.json", store)


def list_targets() -> list[dict]:
    with _lock:
        return _load()["targets"]


def get_target(number: int) -> dict:
    for target in list_targets():
        if target["number"] == number:
            return target
    raise TargetError(f"There is no target {number}. Say 'show my targets' to hear the list.")


def remove_target(number: int) -> None:
    with _lock:
        store = _load()
        target = get_target(number)
        # Devices were approved through their network, so they go with it.
        store["targets"] = [
            item for item in store["targets"]
            if item["number"] != number and item.get("network") != number
        ]
        _save(store)
    log("target removed", number, target["name"])


# ------------------------------------------------------------
# Addresses
# ------------------------------------------------------------

def is_url(address: str) -> bool:
    return address.lower().startswith(("http://", "https://"))


def host_of(address: str) -> str:
    return (urlsplit(address).hostname or "") if is_url(address) else address


def clean_address(address: str) -> str:
    """Accept one website, host name or IPv4 address. Refuse anything else."""
    address = str(address).strip()

    if "://" in address:
        try:
            parts = urlsplit(address)
            parts.port
        except ValueError:
            raise TargetError("That web address is not valid.") from None
        if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
            raise TargetError("Web addresses must start with http:// or https://.")
        if parts.username or parts.password:
            raise TargetError("Leave user names and passwords out of the address.")
        clean_address(parts.hostname)
        return f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path or '/'}"

    if re.fullmatch(r"[\d.]+", address):
        try:
            return str(ipaddress.IPv4Address(address))
        except ValueError:
            raise TargetError("That IP address is not valid.") from None

    label = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    if (
        len(address) > 253
        or not re.fullmatch(rf"{label}(?:\.{label})*", address)
        # A numeric ending means a mistyped IP address or a range such as 10.0.0.1-50.
        or address.rsplit(".", 1)[-1][0].isdigit()
    ):
        raise TargetError("Enter one website, host name or IPv4 address.")
    return address.lower()


def resolve(host: str) -> list[str]:
    try:
        found = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        raise TargetError(f"The address {host} could not be found.") from None
    return sorted({item[4][0] for item in found})


def _check_addresses(kind: str, addresses: list[str]) -> None:
    for text in addresses:
        address = ipaddress.IPv4Address(text)
        if (
            address.is_link_local or address.is_multicast
            or address.is_unspecified or address == ipaddress.IPv4Address("255.255.255.255")
        ):
            raise TargetError(f"{text} is a reserved address and cannot be scanned.")
        if kind == "lab" and not (address.is_private or address.is_loopback):
            raise TargetError(
                f"{text} is a public address. Practice lab machines use private ones."
            )


# ------------------------------------------------------------
# Adding targets
# ------------------------------------------------------------

def _clean_name(name: str) -> str:
    name = re.sub(r"\s+", " ", str(name)).strip()
    if not name or len(name) > 60 or not name.isprintable():
        raise TargetError("Give the target a name of up to 60 characters.")
    return name


def _day(value: str, label: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise TargetError(f"Enter a valid {label} date.") from None


def add_target(
    name: str,
    kind: str,
    address: str,
    permission: bool,
    reference: str = "",
    starts: str = "",
    ends: str = "",
) -> dict:
    if permission is not True:
        raise TargetError("Confirm that you own this target or have permission to test it.")
    if kind not in ("lab", "website", "client"):
        raise TargetError("Choose a practice lab, website or client system.")

    target = {"name": _clean_name(name), "kind": kind, "address": clean_address(address)}
    if kind == "website" and not is_url(target["address"]):
        raise TargetError("Start your website's address with https:// or http://.")
    if kind == "client":
        reference = re.sub(r"\s+", " ", str(reference)).strip()[:200]
        if not reference:
            raise TargetError("Enter the contract or email that gives you permission.")
        first, last = _day(starts, "start"), _day(ends, "end")
        if last < first:
            raise TargetError("The end date is before the start date.")
        target.update(reference=reference, starts=first.isoformat(), ends=last.isoformat())

    addresses = resolve(host_of(target["address"]))
    _check_addresses(kind, addresses)
    if kind == "client" and not is_url(target["address"]):
        target["approved_ips"] = addresses

    target["added"] = datetime.now().isoformat(timespec="seconds")
    with _lock:
        store = _load()
        if any(item["address"] == target["address"] for item in store["targets"]):
            raise TargetError("That address is already on your target list.")
        target = _append(store, target)
        _save(store)
    log("target added", target["number"], f"{kind}: {target['name']}, permission confirmed")
    return target


def add_network(name: str, permission: bool, current: dict) -> dict:
    """Approve the network this PC is on. `current` comes from scans.current_network()."""
    if permission is not True:
        raise TargetError("Confirm that this is your own network.")
    network = ipaddress.IPv4Network(current["range"])
    if not network.is_private or network.num_addresses > MAX_NETWORK_ADDRESSES:
        raise TargetError("Only private networks of up to 256 addresses can be approved.")
    with _lock:
        store = _load()
        if any(item.get("router") == current["router"] and item["kind"] == "network"
               for item in store["targets"]):
            raise TargetError("This network is already on your target list.")
        target = _append(store, {
            "name": _clean_name(name),
            "kind": "network",
            "address": str(network),
            "router": current["router"],
            "added": datetime.now().isoformat(timespec="seconds"),
        })
        _save(store)
    log("target added", target["number"], f"network: {target['name']}, ownership confirmed")
    return target


def record_devices(network_number: int, devices: list[dict]) -> list[dict]:
    """Number the devices found on an approved network. Known devices keep their number."""
    recorded = []
    with _lock:
        store = _load()
        if not any(item["number"] == network_number for item in store["targets"]):
            return []
        for device in devices:
            known = next((
                item for item in store["targets"]
                if item.get("network") == network_number and item.get("mac") == device["mac"]
            ), None)
            if known:
                known["address"] = device["address"]
            else:
                known = _append(store, {
                    "name": _clean_name(device["name"][:60]),
                    "kind": "device",
                    "address": device["address"],
                    "mac": device["mac"],
                    "network": network_number,
                    "added": datetime.now().isoformat(timespec="seconds"),
                })
            recorded.append(known)
        _save(store)
    return recorded


# ------------------------------------------------------------
# Permission check, run again immediately before every scan
# ------------------------------------------------------------

def check_dates(target: dict, today: date | None = None) -> None:
    if target["kind"] != "client":
        return
    today = today or date.today()
    if today < date.fromisoformat(target["starts"]):
        raise TargetError(f"Permission for target {target['number']} starts on {target['starts']}.")
    if today > date.fromisoformat(target["ends"]):
        raise TargetError(f"Permission for target {target['number']} ended on {target['ends']}.")


def check_network(target: dict, current: dict) -> None:
    network = target if target["kind"] == "network" else get_target(target["network"])
    if current["router"] != network["router"]:
        raise TargetError(f"This PC is not connected to {network['name']} now, so nothing was scanned.")
    if target["kind"] == "device" and (
        ipaddress.IPv4Address(target["address"]) not in ipaddress.IPv4Network(network["address"])
    ):
        raise TargetError("That device is outside your approved network.")


def checked_address(target: dict) -> str:
    """Look the target up again and return the exact IP address that may be scanned."""
    addresses = resolve(host_of(target["address"]))
    _check_addresses(target["kind"], addresses)
    approved = target.get("approved_ips")
    if approved is not None:
        addresses = [item for item in addresses if item in approved]
        if not addresses:
            raise TargetError(
                "This client's address has changed since you added it. "
                "Check your permission covers it, then add it again."
            )
    return addresses[0]
