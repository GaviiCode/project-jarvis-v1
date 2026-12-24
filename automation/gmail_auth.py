"""Explicit Gmail OAuth launcher for the auto-auth MCP server."""

from __future__ import annotations

import os
import subprocess

from config.gmail_accounts import active_paths


PACKAGE = "@gongrzhe/server-gmail-autoauth-mcp"


def start_gmail_auth() -> subprocess.Popen:
    """Start the MCP server's documented auth flow in a separate process."""

    oauth_path, credentials_path = active_paths()
    if not oauth_path.exists():
        raise FileNotFoundError(
            f"Gmail OAuth client file not found: {oauth_path}"
        )

    environment = os.environ.copy()
    environment["GMAIL_OAUTH_PATH"] = str(oauth_path)
    environment["GMAIL_CREDENTIALS_PATH"] = str(credentials_path)
    npx = "npx.cmd" if os.name == "nt" else "npx"
    return subprocess.Popen(
        [npx, "-y", PACKAGE, "auth"],
        cwd=str(oauth_path.parent),
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=(
            subprocess.CREATE_NEW_PROCESS_GROUP
            if os.name == "nt"
            else 0
        ),
    )
