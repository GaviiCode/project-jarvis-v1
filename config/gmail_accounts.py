"""Portable, user-owned Gmail account profiles for JARVIS."""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path


def _config_root() -> Path:
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "JARVIS"
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / "jarvis"
    return Path.home() / ".config" / "jarvis"


def replace_file(temporary: Path, path: Path) -> None:
    """Put a finished temporary file in the place of ``path``, in the same folder.

    Python from the Microsoft Store keeps this folder somewhere else, and
    Windows then refuses to rename by the usual name: "cannot move the file to
    a different disk drive". The file's real name works everywhere.
    """

    real = os.path.realpath(temporary)
    os.replace(real, os.path.join(os.path.dirname(real), Path(path).name))


def _store_path() -> Path:
    return _config_root() / "gmail_accounts.json"


def _slug(value: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return value or "account"


def _load() -> dict:
    path = _store_path()
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {"active": "default", "accounts": {}}


def _save(data: dict) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def account_names() -> list[str]:
    data = _load()
    names = list(data.get("accounts", {}).keys())
    return names or ["default"]


def active_account() -> str:
    return str(_load().get("active") or "default")


def switch_account(name: str) -> str:
    requested = str(name or "").strip()
    if not requested:
        raise ValueError("Tell me which Gmail account to use.")

    data = _load()
    accounts = data.setdefault("accounts", {})
    key = requested if requested in accounts else _slug(requested)
    profile_dir = _config_root() / "gmail" / key
    profile_dir.mkdir(parents=True, exist_ok=True)
    # Reuse the OAuth client definition for additional accounts, while keeping
    # each account's refresh token in its own profile directory.
    legacy_oauth = Path.home() / ".gmail-mcp" / "gcp-oauth.keys.json"
    profile_oauth = profile_dir / "gcp-oauth.keys.json"
    if legacy_oauth.exists() and not profile_oauth.exists():
        shutil.copy2(legacy_oauth, profile_oauth)
    accounts.setdefault(key, {"label": requested})
    data["active"] = key
    _save(data)
    return key


def active_paths() -> tuple[Path, Path]:
    """Return OAuth key and token paths for the selected account profile."""

    account = active_account()
    legacy_dir = Path.home() / ".gmail-mcp"
    if account == "default" and (
        (legacy_dir / "gcp-oauth.keys.json").exists()
        or (legacy_dir / "credentials.json").exists()
    ):
        return (
            legacy_dir / "gcp-oauth.keys.json",
            legacy_dir / "credentials.json",
        )
    profile_dir = _config_root() / "gmail" / _slug(account)
    profile_dir.mkdir(parents=True, exist_ok=True)
    return (
        profile_dir / "gcp-oauth.keys.json",
        profile_dir / "credentials.json",
    )


def clear_active_credentials() -> Path:
    """Remove only the selected account's refresh-token file."""

    _, credentials = active_paths()
    try:
        credentials.unlink()
    except FileNotFoundError:
        pass
    return credentials


def gmail_service():
    """The Gmail API, signed in as the active account."""

    import google_auth_httplib2
    import httplib2
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    oauth_path, credentials_path = active_paths()
    oauth = json.loads(oauth_path.read_text(encoding="utf-8"))
    client = oauth.get("installed") or oauth.get("web") or {}
    token = json.loads(credentials_path.read_text(encoding="utf-8"))
    # An access token that has run out is renewed on the first request.
    credentials = Credentials(
        token=token.get("access_token"),
        refresh_token=token.get("refresh_token"),
        token_uri=client.get("token_uri"),
        client_id=client.get("client_id"),
        client_secret=client.get("client_secret"),
        scopes=token.get("scope", "").split(),
    )
    http = google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=20))
    return build("gmail", "v1", http=http, cache_discovery=False)


def active_email_address() -> str | None:
    """Resolve the email address belonging to the active Gmail token."""

    try:
        profile = gmail_service().users().getProfile(userId="me").execute()
        return str(profile.get("emailAddress") or "").strip() or None
    except Exception as error:
        print(f"[GMAIL] Could not resolve active account address: {error}")
        return None
