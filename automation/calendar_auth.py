"""Google sign-in for the calendar of the active Gmail account.

It reuses that account's OAuth client but keeps its own token, so connecting
or disconnecting the calendar never touches the Gmail sign-in.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from config.gmail_accounts import active_paths, replace_file

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
SIGN_IN_SECONDS = 300

_sign_in_lock = threading.Lock()
_token_lock = threading.Lock()


class CalendarProblem(Exception):
    """Something to tell the user, in words they can act on."""


class NotConnected(CalendarProblem):
    pass


def token_path() -> Path:
    return active_paths()[1].with_name("calendar-token.json")


def is_connected() -> bool:
    return token_path().is_file()


def _save(path: Path, credentials) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(credentials.to_json(), encoding="utf-8")
    replace_file(temporary, path)


def load_credentials():
    """The saved sign-in, renewed when needed."""

    from google.auth.exceptions import RefreshError, TransportError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = token_path()
    with _token_lock:
        try:
            credentials = Credentials.from_authorized_user_info(
                json.loads(path.read_text(encoding="utf-8")), SCOPES
            )
        except FileNotFoundError:
            raise NotConnected("Your calendar isn't connected yet. Say 'connect my calendar' to sign in.") from None
        except (OSError, ValueError):
            raise NotConnected("I can't read the calendar sign-in. Say 'connect my calendar' to sign in again.") from None
        if not credentials.valid:
            try:
                credentials.refresh(Request())
            except RefreshError:
                raise NotConnected(
                    "The calendar sign-in has expired. Say 'connect my calendar' to sign in again."
                ) from None
            except TransportError:
                raise CalendarProblem("I couldn't reach Google. Check the internet connection and try again.") from None
            _save(path, credentials)
    return credentials


def connect(on_done=None) -> str:
    """Open Google's sign-in in the browser. ``on_done`` gets the outcome as a sentence."""

    oauth_path, _ = active_paths()
    if not oauth_path.is_file():
        return f"I need your Google OAuth client file first. Put it at {oauth_path}, then say 'connect my calendar' again."
    if not _sign_in_lock.acquire(blocking=False):
        return "The Google sign-in is already open in your browser."
    # The account may be switched while the sign-in page is open.
    path = token_path()

    def run():
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow

            flow = InstalledAppFlow.from_client_secrets_file(str(oauth_path), SCOPES)
            credentials = flow.run_local_server(
                port=0,
                authorization_prompt_message="",
                success_message="April's calendar sign-in is complete. You can close this window.",
                timeout_seconds=SIGN_IN_SECONDS,
                access_type="offline",
                prompt="consent",
            )
            with _token_lock:
                _save(path, credentials)
            outcome = "Your calendar is connected."
        except Exception as error:
            print(f"[CALENDAR] Sign-in failed: {type(error).__name__}")
            outcome = "The calendar sign-in didn't finish. Say 'connect my calendar' to try again."
        finally:
            _sign_in_lock.release()
        if on_done:
            on_done(outcome)

    threading.Thread(target=run, name="calendar-sign-in", daemon=True).start()
    return "Google sign-in is opening in your browser. Approve calendar access there."


def disconnect() -> bool:
    """Forget the active account's calendar sign-in on this PC."""

    try:
        token_path().unlink()
        return True
    except FileNotFoundError:
        return False
