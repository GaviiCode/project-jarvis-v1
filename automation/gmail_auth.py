"""Explicit Gmail OAuth flow with a standards-compliant authorization URL."""

from __future__ import annotations

import json
import secrets
import threading
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from config.gmail_accounts import active_paths


REDIRECT_URI = "http://localhost:3000/oauth2callback"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = (
    "https://www.googleapis.com/auth/gmail.modify "
    "https://www.googleapis.com/auth/gmail.settings.basic"
)


class GmailAuthProcess:
    """Small process-like handle used by the voice reconnect monitor."""

    def __init__(self):
        self.returncode: int | None = None
        self._done = threading.Event()
        threading.Thread(
            target=self._run,
            name="gmail-oauth-flow",
            daemon=True,
        ).start()

    def wait(self) -> int:
        self._done.wait()
        return int(self.returncode or 0)

    def _run(self) -> None:
        try:
            oauth_path, credentials_path = active_paths()
            data = json.loads(oauth_path.read_text(encoding="utf-8"))
            credentials = data.get("installed") or data.get("web")
            if not credentials:
                raise ValueError(
                    "OAuth JSON must contain an 'installed' or 'web' client."
                )

            state = secrets.token_urlsafe(24)
            query = urllib.parse.urlencode(
                {
                    "client_id": credentials["client_id"],
                    "redirect_uri": REDIRECT_URI,
                    "response_type": "code",
                    "scope": SCOPES,
                    "access_type": "offline",
                    "prompt": "consent",
                    "include_granted_scopes": "true",
                    "state": state,
                }
            )
            # Google accepts the v2 authorization endpoint consistently for
            # both installed and web OAuth clients. Some downloaded client
            # JSON files contain the legacy endpoint, which can return a
            # generic 400 page for this local-code flow.
            auth_url = f"{AUTH_URI}?{query}"

            class CallbackHandler(BaseHTTPRequestHandler):
                code: str | None = None
                callback_error: str | None = None

                def do_GET(self):  # noqa: N802
                    parsed = urllib.parse.urlparse(self.path)
                    if parsed.path != "/oauth2callback":
                        self.send_error(404)
                        return
                    params = urllib.parse.parse_qs(parsed.query)
                    if params.get("state", [None])[0] != state:
                        self.callback_error = "OAuth state validation failed."
                    elif params.get("error", [None])[0]:
                        self.callback_error = params["error"][0]
                    else:
                        self.code = params.get("code", [None])[0]
                        if not self.code:
                            self.callback_error = "Google returned no authorization code."
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(
                        b"<html><body><h2>JARVIS Gmail authentication complete.</h2>"
                        b"<p>You can close this window.</p></body></html>"
                    )

                def log_message(self, *_args):
                    return

            server = HTTPServer(("localhost", 3000), CallbackHandler)
            webbrowser.open(auth_url, new=2)
            server.handle_request()
            server.server_close()

            if CallbackHandler.callback_error or not CallbackHandler.code:
                raise RuntimeError(
                    CallbackHandler.callback_error or "No authorization code received."
                )

            token_body = urllib.parse.urlencode(
                {
                    "code": CallbackHandler.code,
                    "client_id": credentials["client_id"],
                    "client_secret": credentials["client_secret"],
                    "redirect_uri": REDIRECT_URI,
                    "grant_type": "authorization_code",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                credentials.get("token_uri", TOKEN_URI),
                data=token_body,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                tokens = json.loads(response.read().decode("utf-8"))
            credentials_path.parent.mkdir(parents=True, exist_ok=True)
            credentials_path.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
            self.returncode = 0
        except Exception:
            self.returncode = 1
        finally:
            self._done.set()


def start_gmail_auth() -> GmailAuthProcess:
    """Open the active account's Google sign-in flow in the default browser."""

    oauth_path, _ = active_paths()
    if not oauth_path.exists():
        raise FileNotFoundError(
            f"Gmail OAuth client file not found: {oauth_path}"
        )
    return GmailAuthProcess()
