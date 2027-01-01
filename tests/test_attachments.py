import io
import threading
import time
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from attachments import library, reader
from attachments.reader import Content, FileProblem


@pytest.fixture(autouse=True)
def nothing_attached(monkeypatch):
    library.clear()
    library._resting.clear()
    monkeypatch.setattr(library, "_get_client", lambda: pytest.fail("tests must not reach Gemini"))
    yield
    library.clear()


class Manager:
    manual_mode = False
    provider = "Groq"

    def __init__(self):
        self.asked = []

    def build_system_prompt(self, memory_context=None):
        return "You are April."

    def get_provider_name(self):
        return self.provider

    def ask_quietly(self, message, rules):
        self.asked.append(message)
        return "small answer"


def save(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def zipped(members):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, text in members.items():
            archive.writestr(name, text)
    return output.getvalue()


def picture(size=(300, 200), colour="red", kind="PNG", **options):
    output = io.BytesIO()
    Image.new("RGB", size, colour).save(output, kind, **options)
    return output.getvalue()


def record(path, seconds=2, video=False, sound=True):
    import av

    with av.open(str(path), "w") as target:
        target.metadata["title"] = "Test Tune"
        if video:
            pictures = target.add_stream("mpeg4", rate=10)
            pictures.width, pictures.height = 320, 240
        if sound:
            speaker = target.add_stream("aac" if video else "libmp3lame", rate=44100)
            speaker.layout = "mono"
        if video:
            for i in range(seconds * 10):
                shade = np.full((240, 320, 3), (i * 255 // (seconds * 10), 0, 0), np.uint8)
                target.mux(pictures.encode(av.VideoFrame.from_ndarray(shade, "rgb24")))
            target.mux(pictures.encode(None))
        if sound:
            tone = (np.sin(np.arange(44100 * seconds) / 16) * 9000).astype(np.int16)
            for start in range(0, len(tone) - 1151, 1024 if video else 1152):
                size = 1024 if video else 1152
                frame = av.AudioFrame.from_ndarray(tone[None, start:start + size], "s16", "mono")
                frame.sample_rate, frame.pts = 44100, start
                target.mux(speaker.encode(frame))
            target.mux(speaker.encode(None))
    return path


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
P = "<w:p><w:r><w:t>{}</w:t></w:r></w:p>"


def test_word_text_tables_and_pictures(tmp_path):
    noise = np.random.default_rng(1).integers(0, 255, (200, 200, 3), np.uint8)
    image = io.BytesIO()
    Image.fromarray(noise).save(image, "PNG")
    cells = "".join(f"<w:tc>{P.format(text)}</w:tc>" for text in ("Rent", "900"))
    body = P.format("Hello &amp; welcome") + f"<w:tbl><w:tr>{cells}</w:tr></w:tbl>"
    data = zipped({
        "word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>",
        "word/media/image1.png": image.getvalue(),
        "word/media/bullet.png": picture((8, 8)),
    })
    content = reader.read(save(tmp_path, "a", data), "a.docx")
    assert content.text == "Hello & welcome\nRent | 900"
    assert [part[0] for part in content.parts] == ["image/jpeg"]


def test_powerpoint_slides_are_in_order_with_notes(tmp_path):
    a = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    slide = f"<x {a}><a:p><a:r><a:t>{{}}</a:t></a:r></a:p></x>"
    data = zipped({
        "ppt/presentation.xml": "<x/>",
        "ppt/slides/slide10.xml": slide.format("last"),
        "ppt/slides/slide2.xml": slide.format("first"),
        "ppt/notesSlides/notesSlide2.xml": slide.format("say hi"),
    })
    text = reader.read(save(tmp_path, "a", data), "a.pptx").text
    assert text.index("first") < text.index("say hi") < text.index("last")


def test_excel_sheets(tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    book.active.title = "Budget"
    book.active.append(["Rent", 900])
    book.save(tmp_path / "a.xlsx")
    assert reader.read(tmp_path / "a.xlsx", "a.xlsx").text == "Sheet: Budget\nRent | 900"


def test_open_document_and_epub(tmp_path):
    t = 'xmlns:t="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    odt = zipped({"content.xml": f"<x {t}><t:h>Title</t:h><t:p>One <t:span>two</t:span> three</t:p></x>"})
    assert reader.read(save(tmp_path, "a", odt), "a.odt").text == "Title\nOne two three"

    c = 'xmlns="urn:c"'
    book = zipped({
        "META-INF/container.xml": f'<container {c}><rootfile full-path="O/p.opf"/></container>',
        "O/p.opf": f'<package {c}><item id="b" href="b.html"/><item id="a" href="a.html"/>'
                   '<itemref idref="a"/><itemref idref="b"/></package>',
        "O/a.html": "<p>Chapter one</p>", "O/b.html": "<p>Chapter two</p>",
    })
    assert reader.read(save(tmp_path, "b", book), "b.epub").text == "Chapter one\n\nChapter two"


@pytest.mark.parametrize("name, data, expected", [
    ("a.txt", "héllo".encode(), "héllo"),
    ("a.txt", "héllo".encode("cp1252"), "héllo"),
    ("a.txt", "héllo".encode("utf-16"), "héllo"),
    ("a.ts", b"const a = 1;", "const a = 1;"),
    ("a.unknown", b"plain words", "plain words"),
    ("a.html", b"<title>T</title><script>x()</script><p>Body</p>", "T\nBody"),
    ("a.rtf", rb"{\rtf1{\fonttbl{\f0 Arial;}}\f0 Caf\'e9 \b bold\b0\par next}", "Café bold\nnext"),
    ("a.eml", b"From: a@b.c\nSubject: Hi\n\nSee you", "From: a@b.c\nSubject: Hi\n\nSee you"),
])
def test_text_files(tmp_path, name, data, expected):
    assert reader.read(save(tmp_path, "a", data), name).text == expected


@pytest.mark.parametrize("name, data, words", [
    ("a.txt", b"", "empty"),
    ("a.doc", b"\xd0\xcf\x11\xe0", ".docx"),
    ("a.exe", b"MZ\0\0\0", "don't know how"),
    ("a.png", b"not a picture", "couldn't read"),
    ("a.mp3", b"not a song", "couldn't read"),
    ("a.pdf", b"%PDF-1.4 broken", None),
])
def test_unreadable_files_are_explained(tmp_path, name, data, words):
    if words is None:  # Gemini may still manage a PDF that is damaged.
        assert reader.read(save(tmp_path, "a", data), name).parts
        return
    with pytest.raises(FileProblem, match=words):
        reader.read(save(tmp_path, "a", data), name)


def test_an_archive_that_unpacks_too_large_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "MAX_UNPACKED", 10)
    with pytest.raises(FileProblem, match="far too large"):
        reader.read(save(tmp_path, "a", zipped({"word/document.xml": "x" * 11})), "a.docx")


def test_pdf_keeps_the_pages_themselves(tmp_path):
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.write(tmp_path / "scan.pdf")
    content = reader.read(tmp_path / "scan.pdf", "scan.pdf")
    assert content.text == "" and content.parts[0][0] == "application/pdf"
    writer.encrypt("secret")
    writer.write(tmp_path / "locked.pdf")
    with pytest.raises(FileProblem, match="password"):
        reader.read(tmp_path / "locked.pdf", "locked.pdf")


def test_pictures_are_shrunk(tmp_path):
    (kind, data), = reader.read(save(tmp_path, "a", picture((4000, 1000))), "a.png").parts
    assert kind == "image/jpeg" and Image.open(io.BytesIO(data)).size == (1600, 400)


def test_song(tmp_path):
    content = reader.read(record(tmp_path / "a.mp3"), "a.mp3")
    assert content.kind == "audio" and "Title: Test Tune" in content.text and "0:02" in content.text
    assert content.parts[-1] == ("audio/ogg", content.sound) and content.sound.startswith(b"OggS")


def test_long_recordings_fit(tmp_path, monkeypatch):
    path = record(tmp_path / "a.mp3", seconds=30)
    sound, heard = reader._sound(path, 30, 20_000)
    assert 10 < heard < 15 and len(sound) < 30_000


def test_video_gives_different_pictures_and_sound(tmp_path):
    content = reader.read(record(tmp_path / "a.mp4", 3, video=True), "a.mp4")
    pictures = [part[1] for part in content.parts if part[0] == "image/jpeg"]
    shades = [Image.open(io.BytesIO(data)).getpixel((5, 5))[0] for data in pictures]
    assert content.kind == "video" and len(shades) >= 3 and shades == sorted(set(shades))
    assert content.sound


def test_silent_video(tmp_path):
    content = reader.read(record(tmp_path / "a.mp4", 1, video=True, sound=False), "a.mp4")
    assert "no sound" in content.text and content.sound is None


# ------------------------------------------------------------
# Questions
# ------------------------------------------------------------

def test_which_messages_are_about_the_files(tmp_path):
    assert not library.is_about_files("what is in this picture")
    library.add(save(tmp_path, "a", picture()), "cat.png")
    for message in ("what is in this picture", "summarize the attached document", "April, what song is that song",
                    "who sings this song", "describe the photo I sent", "what did I upload", "is cat.png blurry", "find me a question in the file",
                    "next question from the file", "open the picture", "open cat.png"):
        assert library.is_about_files(message), message
    for message in ("play this song", "play the song Hello", "open Chrome", "open the document", "what's the weather", "April, close that video",
                    "tell me a joke", "delete the text in the file", "remind me about the document", "what is this picture gsk_abcdefghijklmnop"):
        assert not library.is_about_files(message), message


def answers(monkeypatch, replies):
    """replies: model -> text, error, or seconds to hang."""

    calls = []

    def generate_content(model, contents, config):
        calls.append((model, contents))
        reply = replies[model]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, threading.Event):
            reply.wait(5)
            return SimpleNamespace(text="late")
        return SimpleNamespace(text=reply)

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(library, "_get_client", lambda: client)
    monkeypatch.setattr(library, "_models", lambda: list(replies))
    return calls


def problem(code):
    error = RuntimeError("no")
    error.code = code
    return error


def test_an_answer_with_follow_up(tmp_path, monkeypatch):
    calls = answers(monkeypatch, {"a": "A cat."})
    item = library.add(save(tmp_path, "a", picture()), "C:\\x\\cat.png")
    assert item.name == "cat.png" and not item.asked
    assert library.ask("what is this?", Manager()) == "A cat." and item.asked
    library.ask("what colour?", Manager())
    # The user's words are turns of their own, apart from the file.
    turns = [(turn.role, turn.parts[-1].text) for turn in calls[1][1]]
    assert turns[2:] == [("user", "what is this?"), ("model", "A cat."), ("user", "what colour?")]
    library.remove(item.id)
    assert not library._talk and "attach it again" in library.ask("and now?", Manager())


def test_a_hanging_model_is_overtaken(tmp_path, monkeypatch):
    monkeypatch.setattr(library, "NEXT_MODEL_SECONDS", 0.05)
    hang = threading.Event()
    answers(monkeypatch, {"slow": hang, "quick": "Done."})
    library.add(save(tmp_path, "a", picture()), "a.png")
    started = time.monotonic()
    assert library.ask("what?", Manager()) == "Done."
    hang.set()
    assert time.monotonic() - started < 2 and "slow" in library._resting


def test_without_gemini_documents_still_work_but_pictures_say_so(tmp_path, monkeypatch):
    answers(monkeypatch, {"a": problem(429)})
    manager = Manager()
    document = library.add(save(tmp_path, "a", "word " * 9000), "a.txt")
    reply = library.ask("summarize", manager)
    assert reply.startswith("small answer") and "only read the beginning" in reply
    assert len(manager.asked[0]) < 13_000
    image = library.add(save(tmp_path, "b", picture()), "b.png")
    assert "limit is used up" in library.ask("what?", manager, [image])
    assert "limit is used up" in library.ask("what?", manager, [document, image])


def test_a_song_falls_back_to_its_words(monkeypatch):
    answers(monkeypatch, {"a": problem(503)})
    monkeypatch.setattr(library, "_transcribe", lambda sound: "la la la")
    manager = Manager()
    song = library.Attachment("1", "a.mp3", 1, Content("audio", "Title: X", [("audio/ogg", b"x")], b"x"))
    library.ask("what are the lyrics?", manager, [song])
    assert "la la la" in manager.asked[0] and "Title: X" in manager.asked[0]


def test_a_chosen_local_model_keeps_documents_here(tmp_path):
    manager = Manager()
    manager.manual_mode, manager.provider = True, "Ollama"
    library.add(save(tmp_path, "a", "secret plans"), "a.txt")
    assert library.ask("summarize", manager) == "small answer"  # _get_client would fail the test


@pytest.fixture
def opened(monkeypatch):
    names = []
    monkeypatch.setattr(library, "_start", lambda path: names.append(path.name))
    return names


def test_opening_attached_files(tmp_path, monkeypatch, opened):
    answers(monkeypatch, {"a": "What is 2 + 2?"})
    library.add(save(tmp_path, "a", "1. What is 2 + 2?"), "quiz.txt")
    library.add(save(tmp_path, "b", picture()), "cat.png")
    for message, name in (("open the file that i uploaded", "cat.png"), ("Open the document.", "quiz.txt"),
                          ("April, please open the first file", "quiz.txt"), ("open quiz", "quiz.txt"),
                          ("show me the picture", "cat.png"), ("open it", "cat.png")):
        opened.clear()
        assert name in library.ask(message, Manager()) and opened == [name], message
    opened.clear()
    library.ask("open the files", Manager())
    assert opened == ["quiz.txt", "cat.png"]
    opened.clear()
    reply = library.ask("open the document and read me a question", Manager())
    assert opened == ["quiz.txt"] and reply == "I opened quiz.txt. What is 2 + 2?"


@pytest.mark.parametrize("message, left", [
    ("remove this file", ["a.txt", "b.png"]),
    ("April, please delete the file I uploaded.", ["a.txt", "b.png"]),
    ("remove the picture from the attachments", ["a.txt", "c.txt"]),
    ("remove the first file", ["b.png", "c.txt"]),
    ("delete b.png", ["a.txt", "c.txt"]),
    ("remove it", ["a.txt", "b.png"]),
    ("remove the documents", ["b.png"]),
    ("remove all files", []),
    ("clear all attachments", []),
    ("remove everything", []),
])
def test_removing_by_asking(tmp_path, message, left):
    original = save(tmp_path, "original", "text")
    for name, data in (("a.txt", "text"), ("b.png", picture()), ("c.txt", "text")):
        library.add(save(tmp_path, "x", data), name)
    assert library.is_about_files(message)
    reply = library.ask(message, Manager())  # without asking any AI
    assert "I removed" in reply and [item.name for item in library.attached()] == left
    assert original.exists()


def test_what_does_not_remove_files(tmp_path):
    library.add(save(tmp_path, "a", "text"), "a.txt")
    for message in ("remove the file from my desktop", "delete report.docx", "remove the second paragraph",
                    "delete my last reminder", "remove groq key 2", "remove the video", "clear the chat"):
        assert not library.is_about_files(message), message


def test_scripts_are_shown_and_never_run(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(library.os, "startfile", lambda path: started.append("run"), raising=False)
    monkeypatch.setattr(library.subprocess, "Popen", lambda command: started.append(command[0]))
    for name in ("a.bat", "a.py", "a.js", "a.html", "a.ts"):
        library.add(save(tmp_path, "a", "echo hi"), name)
        library.ask("open the file", Manager())
    assert started == ["notepad.exe"] * 5
    library.add(save(tmp_path, "a", zipped({"word/document.xml": f"<x {W}>{P.format('hi')}</x>"})), "a.docm")
    assert "can't open a.docm" in library.ask("open the file", Manager()) and len(started) == 5


def test_copies_are_deleted_with_their_file(tmp_path):
    item = library.add(save(tmp_path, "a", "text"), "con.txt")
    assert item.copy.read_text() == "text" and item.copy.name == "file con.txt"
    library.remove(item.id)
    assert not item.copy.exists()


def test_follow_ups_end_after_a_while(tmp_path, monkeypatch):
    assert not library.is_follow_up("another one")
    library.add(save(tmp_path, "a", "text"), "a.txt")
    assert library.is_follow_up("another one")
    monkeypatch.setattr(library, "FOLLOW_UP_SECONDS", -1)
    assert not library.is_follow_up("another one")


def test_files_are_forgotten_when_idle(tmp_path, monkeypatch):
    library.add(save(tmp_path, "a", "text"), "a.txt")
    monkeypatch.setattr(library, "IDLE_SECONDS", -1)
    assert library.attached() == []


# ------------------------------------------------------------
# The app
# ------------------------------------------------------------

@pytest.fixture(scope="module")
def server():
    from api import server

    return server


@pytest.fixture
def app(server, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(attachments_of(server), "ask", lambda message, manager, files=None, spoken=False:
                        f"[{message}] {[item.name for item in files or library.attached()]}")
    monkeypatch.setattr(server, "handle_text_local_command",
                        lambda message, local: "opened" if message == "open youtube" else None)
    monkeypatch.setattr(server, "handle_text_memory_command", lambda message, local: None)
    monkeypatch.setattr(server, "handle_text_web_command", lambda message, local: None)
    return TestClient(server.app, base_url="http://127.0.0.1:8000")


def attachments_of(server):
    return server.attachments


def test_attaching_asking_and_removing(app):
    sent = app.post("/files", content="hello", headers={"X-File-Name": "caf%C3%A9.txt"}).json()
    assert sent["name"] == "café.txt" and sent["kind"] == "document"
    assert app.get("/files").json()["files"] == [sent]
    ids = [sent["id"]]
    # New files are meant first. Later, commands work again.
    assert "café.txt" in app.post("/chat", json={"message": "open youtube", "files": ids}).text
    library.attached()[0].asked = True
    assert app.post("/chat", json={"message": "open youtube", "files": ids}).text == "opened"
    assert app.post("/chat", json={"message": "", "files": ids}).text.startswith(f"[{library.NO_QUESTION}]")
    assert "café.txt" in app.post("/chat", json={"message": "and then?", "files": ids}).text
    assert app.delete(f"/files/{sent['id']}").json() == {"removed": True}


def test_problems_and_strangers(app, monkeypatch):
    bad = app.post("/files", content=b"MZ\0\0", headers={"X-File-Name": "a.exe"})
    assert bad.status_code == 422 and "a.exe" in bad.json()["detail"]
    monkeypatch.setattr(library, "MAX_FILE_BYTES", 3)
    assert app.post("/files", content=b"long", headers={"X-File-Name": "a.txt"}).status_code == 413
    for call in (app.get("/files", headers={"Origin": "https://evil.example"}),
                 app.post("/files", content="x", headers={"Origin": "https://evil.example"}),
                 app.get("/files", headers={"Host": "192.168.1.5:8000"})):
        assert call.status_code == 403
    assert app.post("/chat", json={"message": ""}).status_code == 400
