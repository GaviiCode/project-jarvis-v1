"""Turn a file the user attached into text and small media the AI can take in.

Everything is read on this PC. Pictures, sound and video are shrunk here, so
that even a long recording fits in one request.
"""

from __future__ import annotations

import io
import re
import time
import zipfile
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
from pathlib import Path
from xml.etree import ElementTree

MAX_TEXT = 400_000
MAX_UNPACKED = 200_000_000
MAX_PDF_BYTES = 9_000_000
MAX_PDF_PAGES = 900
MAX_AUDIO_BYTES = 9_000_000
MAX_VIDEO_SOUND_BYTES = 5_000_000
LEAST_BITRATE, MOST_BITRATE = 12_000, 64_000
PICTURE_SIZE, FRAME_SIZE = 1600, 768
MAX_FRAMES = 24
FRAME_SECONDS = 60
MAX_DOCUMENT_PICTURES = 8

IMAGES = {".png", ".jpg", ".jpeg", ".jfif", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".ico", ".avif"}
PHONE_IMAGES = {".heic": "image/heic", ".heif": "image/heif"}
MEDIA = {
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wma", ".aiff", ".aif", ".amr", ".mka",
    ".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ts", ".mts",
}
OLD_OFFICE = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}


class FileProblem(RuntimeError):
    """Something the user should hear, such as 'That PDF is locked with a password.'"""


@dataclass
class Content:
    kind: str  # "image", "audio", "video" or "document"
    text: str = ""
    # What to send: text, or (type, bytes) for media.
    parts: list[str | tuple[str, bytes]] = field(default_factory=list)
    # Speech can still be turned into text when the media can't be sent.
    sound: bytes | None = None
    note: str = ""


def read(path: Path, name: str) -> Content:
    """Raises FileProblem when nothing useful can be read."""

    if path.stat().st_size == 0:
        raise FileProblem(f"{name} is empty.")
    try:
        content = _read(path, name)
    except FileProblem:
        raise
    except Exception as error:
        print(f"[FILES] Could not read a file: {type(error).__name__}: {error}")
        raise FileProblem(f"I couldn't read {name}. It may be damaged or not really that type of file.") from None
    if len(content.text) > MAX_TEXT:
        content.text = content.text[:MAX_TEXT]
        content.note = "It is very long, so only the first part was read."
    return content


def _read(path: Path, name: str) -> Content:
    ending = Path(name).suffix.lower()
    with path.open("rb") as file:
        start = file.read(4096)

    if start.startswith(b"%PDF"):
        return _pdf(path, name)
    if ending in OLD_OFFICE:
        raise FileProblem(
            f"{name} is in an old Office format I can't read. Save it as {OLD_OFFICE[ending]} or PDF and attach that."
        )
    if ending in PHONE_IMAGES:
        if path.stat().st_size > MAX_PDF_BYTES:
            raise FileProblem(f"{name} is too large. Save it as a JPEG and attach that.")
        return Content("image", parts=[(PHONE_IMAGES[ending], path.read_bytes())])
    if ending in IMAGES:
        return _picture(path)
    # ".ts" is also TypeScript, which is text.
    if ending in MEDIA and not (ending == ".ts" and _decode(start) is not None):
        return _media(path, name)
    if zipfile.is_zipfile(path):
        return _zipped(path, name, ending)

    data = path.read_bytes() if path.stat().st_size <= MAX_TEXT * 4 else None
    if data is None:
        with path.open("rb") as file:
            data = file.read(MAX_TEXT * 4)
    text = _decode(data)
    if text is None:
        raise FileProblem(f"I don't know how to read {name}.")
    if start.startswith(b"{\\rtf"):
        text = _rtf(text)
    elif ending in (".html", ".htm", ".xhtml"):
        text = _html(text)
    elif ending == ".eml":
        text = _email(data)
    return _document(text, name)


def _document(text: str, name: str, pictures=()) -> Content:
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text and not pictures:
        raise FileProblem(f"I couldn't find any text in {name}.")
    return Content("document", text, [("image/jpeg", picture) for picture in pictures])


# ------------------------------------------------------------
# Text
# ------------------------------------------------------------

def _decode(data: bytes) -> str | None:
    """The text, or None if this isn't text."""

    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    if b"\0" in data:
        return None
    try:
        # The end may have been cut in the middle of a character.
        return data.decode("utf-8-sig", "strict")
    except UnicodeDecodeError as error:
        if error.reason == "unexpected end of data":
            return data[:error.start].decode("utf-8-sig")
    odd = sum(byte < 32 and byte not in b"\t\n\r\f\x1b" for byte in data)
    return None if odd > len(data) / 100 else data.decode("cp1252", "replace")


def _html(text: str) -> str:
    from automation.page_reader import WebPageParser, clean_text

    parser = WebPageParser()
    parser.feed(text)
    return "\n".join(part for part in map(clean_text, parser.text_parts) if part)


def _rtf(text: str) -> str:
    # Groups that hold settings or pictures rather than what was written.
    hidden = re.compile(
        r"\{\\(?:\*|fonttbl|colortbl|stylesheet|info|pict|themedata|listtable|header|footer)"
    )
    result, position = [], 0
    while found := hidden.search(text, position):
        result.append(text[position:found.start()])
        depth, position = 0, found.start()
        for brace in re.compile(r"\\.|[{}]", re.S).finditer(text, found.start()):
            depth += {"{": 1, "}": -1}.get(brace.group(), 0)
            position = brace.end()
            if depth == 0:
                break
    text = "".join(result) + text[position:]
    text = re.sub(r"\\u(-?\d+) ?(?:\\'[0-9a-f]{2}|\?)?", lambda m: chr(int(m[1]) % 65536), text)
    text = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m[1]).decode("cp1252", "replace"), text)
    text = re.sub(r"[\r\n]", "", text)
    text = re.sub(r"\\(?:par|line|row)\b ?", "\n", text)
    text = re.sub(r"\\(?:tab|cell)\b ?", "\t", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = re.sub(r"(?<!\\)[{}]", "", text)
    return re.sub(r"\\([\\{}])", r"\1", text)


def _email(data: bytes) -> str:
    message = BytesParser(policy=policy.default).parsebytes(data)
    lines = [f"{name}: {message[name]}" for name in ("From", "To", "Date", "Subject") if message[name]]
    body = message.get_body(("plain", "html"))
    if body is not None:
        text = body.get_content()
        lines += ["", _html(text) if body.get_content_type() == "text/html" else text]
    attached = [part.get_filename() or "unnamed" for part in message.iter_attachments()]
    if attached:
        lines += ["", "Attachments: " + ", ".join(attached)]
    return "\n".join(lines)


# ------------------------------------------------------------
# Office documents, which are zip files
# ------------------------------------------------------------

def _zipped(path: Path, name: str, ending: str) -> Content:
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if sum(member.file_size for member in members) > MAX_UNPACKED:
            raise FileProblem(f"{name} unpacks to something far too large to read.")
        names = [member.filename for member in members]

        if "word/document.xml" in names:
            return _document(_xml_text(archive, "word/document.xml"), name, _pictures(archive, "word/media/"))
        if "ppt/presentation.xml" in names:
            return _document(_slides(archive, names), name, _pictures(archive, "ppt/media/"))
        if "xl/workbook.xml" in names:
            return _document(_sheets(path), name)
        if any(member.flag_bits & 1 for member in members):
            raise FileProblem(f"{name} is locked with a password.")
        if "META-INF/container.xml" in names:
            return _document(_book(archive), name)
        if "content.xml" in names:
            return _document(_xml_text(archive, "content.xml"), name, _pictures(archive, "Pictures/"))
        return _document(
            f"This is an archive holding {len(names)} items. Only their names were read:\n" + "\n".join(names), name
        )


def _xml_text(archive: zipfile.ZipFile, member: str) -> str:
    """The words of a Word, PowerPoint or OpenDocument part, one paragraph per line."""

    pieces: list[str] = []

    def walk(element) -> None:
        tag = element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""
        # Fallback repeats a text box for old programs; the others were deleted.
        if tag in ("Fallback", "delText", "instrText", "tracked-changes"):
            return
        office = "opendocument" in str(element.tag)
        if tag == "tr" or tag == "table-row":
            cells = []
            for cell in element:
                start = len(pieces)
                walk(cell)
                cells.append(" ".join("".join(pieces[start:]).split()))
                del pieces[start:]
            pieces.append(" | ".join(cells).strip(" |") + "\n")
            return
        if tag in ("tab", "br", "cr", "line-break", "s"):
            pieces.append({"tab": "\t", "s": " "}.get(tag, "\n"))
        if (tag == "t" or office) and element.text:
            pieces.append(element.text)
        for child in element:
            walk(child)
            if office and child.tail:
                pieces.append(child.tail)
        if tag in ("p", "h"):
            pieces.append("\n")

    walk(ElementTree.fromstring(archive.read(member)))
    return "".join(pieces)


def _slides(archive: zipfile.ZipFile, names: list[str]) -> str:
    def numbered(folder: str) -> dict[int, str]:
        found = ((re.fullmatch(rf"ppt/{folder}/[a-zA-Z]+(\d+)\.xml", name), name) for name in names)
        return {int(match[1]): name for match, name in found if match}

    notes = numbered("notesSlides")
    lines = []
    for number, member in sorted(numbered("slides").items()):
        lines.append(f"Slide {number}\n{_xml_text(archive, member).strip()}")
        if number in notes:
            lines.append(f"Notes: {_xml_text(archive, notes[number]).strip()}")
    return "\n\n".join(lines)


def _sheets(path: Path) -> str:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    lines, length = [], 0
    try:
        for sheet in workbook.worksheets:
            lines.append(f"\nSheet: {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                if any(value is not None for value in row):
                    lines.append(" | ".join("" if value is None else str(value) for value in row).rstrip(" |"))
                    length += len(lines[-1])
                    if length > MAX_TEXT:
                        return "\n".join(lines)
    finally:
        workbook.close()
    return "\n".join(lines)


def _book(archive: zipfile.ZipFile) -> str:
    """An EPUB's chapters, in reading order."""

    container = ElementTree.fromstring(archive.read("META-INF/container.xml"))
    package = next(item.get("full-path") for item in container.iter() if item.tag.endswith("}rootfile"))
    folder = package.rpartition("/")[0]
    items, order = {}, []
    for item in ElementTree.fromstring(archive.read(package)).iter():
        if str(item.tag).endswith("}item"):
            items[item.get("id")] = item.get("href")
        elif str(item.tag).endswith("}itemref"):
            order.append(item.get("idref"))
    chapters = []
    for key in order:
        member = f"{folder}/{items[key]}" if folder else items[key]
        chapters.append(_html(archive.read(member).decode("utf-8", "replace")))
    return "\n\n".join(chapters)


def _pictures(archive: zipfile.ZipFile, folder: str) -> list[bytes]:
    """The first pictures in a document. Tiny ones are bullets and logos."""

    from PIL import Image

    found = []
    for member in archive.infolist():
        if len(found) == MAX_DOCUMENT_PICTURES:
            break
        if (
            member.filename.startswith(folder)
            and Path(member.filename).suffix.lower() in IMAGES
            and member.file_size > 8000
        ):
            try:
                with Image.open(io.BytesIO(archive.read(member))) as image:
                    found.append(_jpeg(image, 1024))
            except Exception:
                continue
    return found


# ------------------------------------------------------------
# PDF
# ------------------------------------------------------------

def _pdf(path: Path, name: str) -> Content:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    text, pages, problem = "", 0, None
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise FileProblem(f"{name} is locked with a password.")
        pages = len(reader.pages)
        pieces, length = [], 0
        for number, page in enumerate(reader.pages, 1):
            pieces.append(f"Page {number}\n{(page.extract_text() or '').strip()}")
            length += len(pieces[-1])
            if length > MAX_TEXT:
                break
        # Page numbers alone are not text: that is a scan.
        if length > len(pieces) * 30:
            text = "\n\n".join(pieces)
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        print(f"[FILES] No text from the PDF: {type(error).__name__}")
        problem = error

    # The PDF itself also shows scans, charts and layout.
    parts = []
    if path.stat().st_size <= MAX_PDF_BYTES and pages <= MAX_PDF_PAGES:
        parts = [("application/pdf", path.read_bytes())]
    if not text and not parts:
        raise FileProblem(
            f"I couldn't read {name}." if problem else
            f"{name} is a large scan without any text I can read. Attach fewer pages at a time."
        )
    note = "" if parts else "It is too large to look at, so only its text was read, not its pictures."
    return Content("document", text, parts, note=note)


# ------------------------------------------------------------
# Pictures
# ------------------------------------------------------------

def _jpeg(image, size: int) -> bytes:
    from PIL import Image

    if image.mode in ("RGBA", "LA", "P", "PA"):
        # Transparent areas would otherwise turn black.
        image = image.convert("RGBA")
        white = Image.new("RGBA", image.size, "white")
        white.alpha_composite(image)
        image = white
    image = image.convert("RGB")
    image.thumbnail((size, size))
    output = io.BytesIO()
    image.save(output, "JPEG", quality=85)
    return output.getvalue()


def _picture(path: Path) -> Content:
    from PIL import Image, ImageOps

    with Image.open(path) as image:
        frames = getattr(image, "n_frames", 1)
        if frames == 1:
            return Content("image", parts=[("image/jpeg", _jpeg(ImageOps.exif_transpose(image), PICTURE_SIZE))])
        # An animation, or a scan with several pages.
        shown = sorted({round(i * (frames - 1) / 5) for i in range(6)})
        parts: list = [f"{len(shown)} of its {frames} frames or pages, in order:"]
        for number in shown:
            image.seek(number)
            parts.append(("image/jpeg", _jpeg(image.copy(), 1024)))
        return Content("image", parts=parts)


# ------------------------------------------------------------
# Sound and video
# ------------------------------------------------------------

def _clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{rest:02}" if minutes >= 60 else f"{minutes}:{rest:02}"


def _media(path: Path, name: str) -> Content:
    import av

    with av.open(str(path), metadata_errors="replace") as container:
        # An album cover counts as a video stream, but isn't a video.
        covers = av.stream.Disposition.attached_pic
        video = next((s for s in container.streams.video if not s.disposition & covers), None)
        cover = next((s for s in container.streams.video if s.disposition & covers), None)
        audio = next(iter(container.streams.audio), None)
        if video is None and audio is None:
            raise FileProblem(f"There is no sound or picture in {name}.")

        duration = float(container.duration or 0) / av.time_base
        tags = {**(audio.metadata if audio else {}), **container.metadata}
        wanted = ("title", "artist", "album", "album_artist", "composer", "genre", "date", "track", "lyrics", "comment")
        facts = [f"Length: {_clock(round(duration))}"] if duration else []
        facts += [
            f"{key.replace('_', ' ').capitalize()}: {str(value)[:3000]}"
            for key, value in tags.items() if key.lower().split("-")[0] in wanted and str(value).strip()
        ]
        parts: list = []
        if video is not None:
            parts += _frames(container, video, duration)
        elif cover is not None:
            picture = next(iter(container.decode(cover)), None)
            if picture is not None:
                parts += ["The cover picture stored in the file:", ("image/jpeg", _jpeg(picture.to_image(), FRAME_SIZE))]

    sound, note = None, ""
    if audio is not None:
        limit = MAX_AUDIO_BYTES if video is None else MAX_VIDEO_SOUND_BYTES
        sound, heard = _sound(path, duration, limit)
        if sound:
            parts += ["Its sound:", ("audio/ogg", sound)]
            if duration - heard > 5:
                note = f"It is very long, so only the first {_clock(heard)} of its sound was heard."
    elif video is not None:
        facts.append("It has no sound.")
    if not any(isinstance(part, tuple) for part in parts):
        raise FileProblem(f"I couldn't play {name}.")
    return Content("video" if video is not None else "audio", "\n".join(facts), parts, sound, note)


def _sound(path: Path, duration: float, limit: int) -> tuple[bytes | None, float]:
    """The sound as small mono Opus, and how many seconds of it fit."""

    import av

    bitrate = MOST_BITRATE
    if duration:
        bitrate = int(max(LEAST_BITRATE, min(MOST_BITRATE, limit * 8 * 0.9 / duration)))
    longest = limit * 8 * 0.9 / bitrate
    output, heard = io.BytesIO(), 0.0
    with av.open(str(path), metadata_errors="replace") as source, av.open(output, "w", format="ogg") as target:
        stream = target.add_stream("libopus", rate=48000)
        stream.layout = "mono"
        stream.bit_rate = bitrate
        resampler = av.AudioResampler("s16", "mono", 48000)
        samples = 0

        def keep(frames) -> None:
            nonlocal samples
            for frame in frames:
                frame.pts = samples
                samples += frame.samples
                target.mux(stream.encode(frame))

        try:
            for frame in source.decode(source.streams.audio[0]):
                # Files joined from pieces have times that jump.
                frame.pts = None
                keep(resampler.resample(frame))
                if samples / 48000 >= longest:
                    break
        except av.FFmpegError as error:
            print(f"[FILES] The sound ends early: {type(error).__name__}")
        if not samples:
            return None, 0.0
        keep(resampler.resample(None))
        target.mux(stream.encode(None))
        heard = samples / 48000
    return output.getvalue(), heard


def _frames(container, stream, duration: float) -> list:
    """Pictures spread evenly over the video, each with its time."""

    import av

    stream.thread_type = "AUTO"
    count = max(1, min(MAX_FRAMES, int(duration) + 1)) if duration else 1
    moments = [duration * (i + 0.5) / count for i in range(count)]
    until = time.monotonic() + FRAME_SECONDS
    parts: list = [f"{count} pictures from the video, with their times:"]
    last = None
    for moment in moments:
        picture = None
        try:
            if moment:
                container.seek(int(moment * av.time_base))
            for frame in container.decode(stream):
                picture = frame
                # A slow file gives the nearest earlier picture instead.
                if frame.time is None or frame.time >= moment - 0.05 or time.monotonic() > until:
                    break
        except av.FFmpegError:
            pass
        if picture is None or picture.time is not None and picture.time == last:
            continue
        last = picture.time
        image = picture.to_image()
        if getattr(picture, "rotation", 0):
            image = image.rotate(picture.rotation, expand=True)
        parts += [_clock(picture.time if picture.time is not None else moment), ("image/jpeg", _jpeg(image, FRAME_SIZE))]
    return parts if len(parts) > 1 else []
