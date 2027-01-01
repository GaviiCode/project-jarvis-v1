"""Making a file when the user asks for one, saving it and opening it."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from attachments import library
from attachments.reader import FileProblem
from config.gmail_accounts import _config_root, replace_file
from creation import documents, pictures, sound, video
from creation.phrases import DEFAULT_FORMATS
from creation.writer import CreationProblem, Job, Stopped

ACTIONS = ("create_media", "open_creation", "set_paid_media")

_NAMES = {
    "document": "document", "slides": "presentation", "sheet": "spreadsheet", "web": "web page", "text": "file",
    "image": "picture", "chart": "chart", "animation": "animation", "speech": "recording", "music": "music", "video": "video",
}
_TOPICS = {
    "document": "a PDF about healthy breakfasts", "slides": "a presentation about the solar system",
    "sheet": "a spreadsheet for my monthly budget", "web": "a web page for a small bakery", "text": "a text file with a packing list",
    "image": "a picture of a castle at sunset", "chart": "a bar chart of the five longest rivers",
    "animation": "an animated GIF of a bouncing ball", "speech": "an audio story about a brave mouse",
    "music": "a calm piano melody", "video": "a video about how rainbows form",
}
_ENDINGS = {
    "document": (".docx", ".pdf", ".md", ".html"), "slides": (".pptx",), "sheet": (".xlsx", ".csv"), "web": (".html",),
    "text": (".txt", ".json", ".xml"), "image": (".png", ".jpg", ".webp", ".svg"), "chart": (".png", ".jpg", ".svg"),
    "animation": (".gif", ".mp4", ".webm"), "speech": (".mp3", ".wav", ".flac", ".ogg"),
    "music": (".mp3", ".wav", ".flac", ".ogg"), "video": (".mp4", ".webm"),
}
# Opening one of these starts nothing but a viewer. The rest is left in its folder.
_OPENED = {ending for endings in _ENDINGS.values() for ending in endings} - {".md", ".json", ".xml"}

PAID_PRICES = "about 3 to 7 US cents for a picture, 10 cents for a song and 7 cents per second of a video clip"

# Two at once would be slow for both.
_working = threading.Lock()


def is_creation_action(action) -> bool:
    return action in ACTIONS


# ------------------------------------------------------------
# Settings and places
# ------------------------------------------------------------

def settings_path() -> Path:
    return _config_root() / "media.json"


def paid_allowed() -> bool:
    try:
        return json.loads(settings_path().read_text(encoding="utf-8")).get("paid") is True
    except (OSError, ValueError, AttributeError):
        return False


def _set_paid(on: bool) -> str:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"paid": on}), encoding="utf-8")
    replace_file(temporary, path)
    if on:
        return (f"Paid media is on. Google charges your Gemini key {PAID_PRICES}, and it only works if that key has billing. "
                "Say 'turn off paid media' to stop.")
    return "Paid media is off. I'll make everything the free way."


def folder() -> Path:
    """Documents\\JARVIS, also when Documents was moved to OneDrive."""

    documents_folder = Path.home() / "Documents"
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            documents_folder = Path(os.path.expandvars(winreg.QueryValueEx(key, "Personal")[0]))
    except (ImportError, OSError):
        pass
    return documents_folder / "JARVIS"


def _save(data: bytes, title: str, ending: str) -> Path:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    name = " ".join(name.split())[:80].strip(" .") or f"JARVIS {datetime.now():%Y-%m-%d %H.%M}"
    if re.fullmatch(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", name, re.I):
        name = "File " + name
    place = folder()
    place.mkdir(parents=True, exist_ok=True)
    for number in range(1, 1000):
        path = place / (f"{name}.{ending}" if number == 1 else f"{name} ({number}).{ending}")
        try:
            # Never over a file that is there already.
            with path.open("xb") as file:
                file.write(data)
            return path
        except FileExistsError:
            continue
    raise CreationProblem("There are too many files with that name already.")


def _browser() -> str:
    """Chrome or Edge. Windows often has no program set for web pages."""

    try:
        import winreg
    except ImportError:
        return ""
    for program in ("chrome.exe", "msedge.exe"):
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                found = winreg.QueryValue(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{program}").strip('"')
            except OSError:
                continue
            if Path(found).is_file():
                return found
    return ""


def _show(path: Path) -> bool:
    try:
        browser = _browser() if path.suffix.lower() in (".html", ".svg") else ""
        if browser:
            subprocess.Popen([browser, path.as_uri()])
            return True
        os.startfile(path)
        return True
    except OSError as error:
        print(f"[CREATE] Could not open it: {type(error).__name__}")
        return False


def _open_made(kind: str) -> str:
    made = [path for path in folder().glob("*") if path.is_file() and path.suffix.lower() in _OPENED
            and (not kind or path.suffix.lower() in _ENDINGS[kind])]
    if not made:
        return f"I haven't made a {_NAMES[kind]} yet." if kind else "I haven't made any files yet."
    newest = max(made, key=lambda path: path.stat().st_mtime)
    return f"I opened {newest.name}." if _show(newest) else f"I couldn't open {newest.name}. It's in {folder()}."


# ------------------------------------------------------------
# Making
# ------------------------------------------------------------

def starting_words(arguments: dict) -> str:
    """Said at once, because the work takes a while. Empty when it doesn't."""

    if arguments.get("topic_missing"):
        return ""
    kind = arguments.get("kind")
    wait = {"video": "This can take a few minutes.", "document": "", "text": ""}.get(kind, "This can take a minute.")
    return f"I'm working on your {_NAMES.get(kind, 'file')}. {wait}".strip()


def _title(request: str) -> str:
    """A name from the request, for what has no title of its own."""

    about = re.search(r"\b(?:of|about|for|on|showing|with)\s+(.+)", request, re.I)
    words = about[1] if about else re.sub(r"^.*?\b(?:draw|paint|sketch|make|create|generate|design)\s+(?:me\s+)?", "", request, flags=re.I)
    words = re.sub(r"\s+(?:as|in|and save it)\s+(?:an?\s+)?\w+(?:\s+(?:file|format))?[.!?]*$", "", words, flags=re.I)
    words = " ".join(words.split()[:9]).strip(" .!?,")
    return words[:1].upper() + words[1:]


def _files_for(arguments: dict, files: list) -> list:
    """The attached files the request is about."""

    source, request = arguments.get("source"), arguments["request"]
    if source == "picture":
        return [item for item in files if item.content.kind == "image"][-1:]
    if not files:
        return []
    meant = library._INSIDE.search(request) or library._ABOUT.search(request) or any(
        item.name.lower() in request.lower() for item in files)
    return files if source == "file" or meant else []


def _make(job: Job, kind: str, ending: str, source: str) -> tuple[bytes, str]:
    if job.files and all(item.content.kind == "image" for item in job.files):
        if source == "picture" and re.search(
            rf"\b(?:as|in|into|to)\s+(?:an?\s+)?(?:{ending}|jpeg)(?:\s+(?:file|image|picture|format))?\s*[.!?]*$", job.request, re.I
        ):
            return pictures.convert_image(job, job.files[-1], ending), Path(job.files[-1].name).stem
        if source == "picture":
            return pictures.edit_image(job, job.files[-1], ending), Path(job.files[-1].name).stem + " changed"
        if source == "file" and ending in ("pdf", "png", "jpg", "webp"):
            return pictures.convert_image(job, job.files[-1], ending), Path(job.files[-1].name).stem
    if kind == "image":
        return pictures.make_image(job, ending), ""
    if kind == "animation":
        return pictures.make_animation(job, ending), ""
    return {
        "document": documents.make_document, "slides": documents.make_slides, "sheet": documents.make_sheet,
        "web": documents.make_web, "text": documents.make_text, "chart": pictures.make_chart,
        "speech": sound.make_speech, "music": sound.make_music, "video": video.make_video,
    }[kind](job, ending)


def conversation(messages: list[dict]) -> str:
    """The whole recent conversation, because an answer may have to be saved in full."""

    return "\n\n".join(f"{'User' if one['role'] == 'user' else 'You'}: {one['content']}" for one in messages[-8:])


def handle_creation_action(action: str, arguments, manager, messages=(), cancelled=lambda: False) -> str:
    """Always returns something to say."""

    arguments = arguments if isinstance(arguments, dict) else {}
    try:
        if action == "set_paid_media":
            return _set_paid(bool(arguments.get("on")))
        if action == "open_creation":
            if arguments.get("folder"):
                folder().mkdir(parents=True, exist_ok=True)
                return "Here are the files I made." if _show(folder()) else f"They are in {folder()}."
            return _open_made(arguments.get("kind") or "")
        return _create(arguments, manager, list(messages), cancelled)
    except Stopped:
        return "Okay, I stopped making it."
    except (CreationProblem, FileProblem) as problem:
        return str(problem)
    except OSError as error:
        print(f"[CREATE] {type(error).__name__}: {error}")
        return f"I couldn't save the file in {folder()}. Is the disk full or the folder locked?"
    except Exception as error:
        print(f"[CREATE] Failed: {type(error).__name__}: {error}")
        return "Something went wrong while I was making that. Please try again."


def _create(arguments: dict, manager, messages: list, cancelled) -> str:
    kind, request = arguments["kind"], arguments["request"]
    ending = arguments.get("format") or DEFAULT_FORMATS[kind]
    source = arguments.get("source", "")
    if arguments.get("topic_missing"):
        return f"Sure. Tell me what it should be about, like: make {_TOPICS[kind]}."

    attached = library.attached()
    files = _files_for(arguments, attached)
    if source == "picture" and not files:
        return "Attach the picture first, then tell me what to change."
    if source == "file" and not files:
        return "I don't have that file. Attach it first, then ask again."
    if source == "any" and not files and not messages:
        files = attached
        if not files:
            return "I don't have anything to save yet. Ask me for it first, or attach a file."

    if not _working.acquire(blocking=False):
        return "I'm still making the last one. Ask me again when it's done."
    try:
        # Earlier messages only go along when the request points back to them.
        back = not files and (source == "any" or re.search(
            r"\b(?:this|that|it|them|these|those|above|our (?:chat|conversation)|same|you (?:said|told|wrote|gave))\b", request, re.I))
        job = Job(request, manager, conversation(messages) if back else "", files, cancelled, paid_allowed())
        print(f"[CREATE] Making: {kind} as {ending}")
        data, title = _make(job, kind, ending, source)
        job.check()
        path = _save(data, title or _title(request), ending)
    finally:
        _working.release()

    opened = path.suffix.lower() in _OPENED and _show(path)
    reply = f"Your {_NAMES[kind]} is ready{' and open' if opened else ''}. I saved it as {path.name} in the JARVIS folder in Documents."
    return " ".join([reply, *job.notes])
