import io
import json
import zipfile

import numpy as np
import pytest

from attachments import library
from attachments.reader import Content, FileProblem
from brain.intent_parser import IntentParser
from creation import browser, cloudflare, documents, phrases, pictures, sound, studio, video, writer
from creation.writer import CreationProblem, Job


class Manager:
    manual_mode = False
    name = "Groq"

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def get_provider_name(self):
        return self.name

    def ask_quietly(self, message, rules):
        self.asked.append(message)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


@pytest.fixture(autouse=True)
def no_google(monkeypatch):
    def refuse(*_, **__):
        raise FileProblem("no Gemini in tests")

    monkeypatch.setattr(library, "generate", refuse)
    monkeypatch.setattr(library, "_get_client", refuse)
    library.clear()
    yield
    library.clear()


def make(message, *answers, messages=(), cancelled=lambda: False):
    command = phrases.parse_command(message)
    assert command, message
    manager = Manager(*answers)
    reply = studio.handle_creation_action(command["action"], command["arguments"], manager, messages, cancelled)
    return reply, manager


def made():
    files = list(studio.folder().glob("*"))
    assert len(files) == 1, files
    return files[0]


# ------------------------------------------------------------
# Understanding
# ------------------------------------------------------------

@pytest.mark.parametrize("message, kind, ending", [
    ("make a presentation about black holes", "slides", "pptx"),
    ("Can you create a 10 slide presentation on climate change?", "slides", "pptx"),
    ("make me a pdf about healthy breakfasts", "document", "pdf"),
    ("write an essay about dogs and save it as a pdf", "document", "pdf"),
    ("write a report on tigers as a word document", "document", "docx"),
    ("april, draw me a dragon in the snow", "image", "png"),
    ("generate an image of a castle as jpg", "image", "jpg"),
    ("make a video about how rainbows form", "video", "mp4"),
    ("make a song about summer", "music", "mp3"),
    ("make an mp3 of a lullaby", "music", "mp3"),
    ("create a podcast about ancient rome", "speech", "mp3"),
    ("make a spreadsheet for my monthly budget", "sheet", "xlsx"),
    ("make a table of planets as csv", "sheet", "csv"),
    ("make a pie chart of energy sources", "chart", "png"),
    ("create an animated gif of a bouncing ball", "animation", "gif"),
    ("make a website for a bakery", "web", "html"),
    ("create a text file with a packing list", "text", "txt"),
    ("turn this document into a presentation", "slides", "pptx"),
    ("save that as a pdf", "document", "pdf"),
    ("make it a pdf", "document", "pdf"),
])
def test_requests_are_understood(message, kind, ending):
    intent = IntentParser().parse(message)
    assert intent.entities.get("action") == "create_media", message
    assert (intent.entities["arguments"]["kind"], intent.entities["arguments"]["format"]) == (kind, ending)


LINE_UP = (
    "Generate me a graphical line up of football team that would be best according to you. The line up should be 4-3-3 and no "
    "let's just say you have to build a line up. Which one would you build and generate an image according to that"
)


@pytest.mark.parametrize("message, kind", [
    (LINE_UP, "image"),
    ("Generate me a graphical line up of the best football team", "image"),
    ("Which team would you build in a 4-3-3? Generate an image of it", "image"),
    ("think of an animal and then draw a picture of it", "image"),
    ("make a visual timeline of world war 2", "image"),
    ("tell me about mars, then make a presentation about it", "slides"),
])
def test_requests_later_in_a_message(message, kind):
    made = IntentParser().parse(message).entities
    assert made.get("action") == "create_media"
    assert made["arguments"]["kind"] == kind and made["arguments"]["request"] == message


def line_up(names=None, formation="4-3-3"):
    names = names or [f"Player {number}" for number in range(1, 12)]
    return json.dumps({"title": "Dream & Team 4-3-3", "formation": formation, "color": "#ffffff", "players": [
        {"name": name, "number": number, "position": "XX"} for number, name in enumerate(names, 1)]})


def test_line_up_shows_each_player_once(workers):
    reply, manager = make(LINE_UP + " as svg", line_up(["Same"] * 11), line_up())
    shown = made().read_text(encoding="utf-8")
    assert not workers.requests and len(manager.asked) == 2  # Eleven times the same player was refused.
    assert all(shown.count(f">Player {number}<") == 1 for number in range(1, 12))
    assert "Dream &amp; Team" in shown and shown.count("4-3-3") == 1


def test_line_up_keeps_the_formation_that_was_asked_for():
    from creation import lineup
    team = lineup._check(json.loads(line_up(formation="4-3-3")), "3-5-2")
    assert team["rows"] == [3, 5, 2]
    doubled = json.loads(line_up())
    doubled["players"][10]["number"] = 7
    assert [one["number"] for one in lineup._check(doubled)["players"]] == [str(number) for number in range(1, 12)]
    with pytest.raises(ValueError):
        lineup._check(json.loads(line_up()), "4-4-3")


def test_other_graphics_are_planned_first(workers):
    _, manager = make("make a visual timeline of world war 2", "1939 at 100, 200", RED)
    assert not workers.requests and "1939" in manager.asked[1]


@pytest.mark.parametrize("message", ["draw a rock formation", "make a picture of a football", "design a logo for my football team"])
def test_not_everything_is_a_line_up(message):
    from creation import lineup
    assert not lineup.wanted(message)


@pytest.mark.parametrize("message", [
    "how do i open photoshop and create an image", "why does word crash and make a pdf slow",
    "i went out and made a picture of a bird", "my teacher said we should make a video",
    "write an essay about dogs", "write a song about summer", "make a list of pictures i need", "make a plan for a video",
    "make a video call to mom", "make a playlist", "create a new folder", "draw a conclusion", "how do i make a pdf",
    "play some music", "i want to listen to music", "show me a picture of a cat", "save this page as pdf",
    "make the picture bigger", "create an event tomorrow at 5", "open the document", "summarize this document",
    "give me a report on my emails", "what's in this picture?", "remind me to make a presentation",
])
def test_other_requests_are_left_alone(message):
    assert IntentParser().parse(message).entities.get("action") != "create_media"


def test_a_new_file_from_an_attached_one_is_not_a_question_about_it(tmp_path):
    path = tmp_path / "x"
    path.write_text("Cats sleep a lot.")
    library.add(path, "cats.txt")
    assert not library.is_about_files("turn this document into a presentation")
    assert library.is_about_files("summarize this document")


# ------------------------------------------------------------
# Documents
# ------------------------------------------------------------

MARKDOWN = """# Sea & Sand

Some **bold** and *soft* words with 2 < 3.

1. First
2. Second

Between.

1. Again
   - inside

| Name | Count |
|------|-------|
| Shell | 3 |

```chart
{"type": "line", "title": "Waves", "labels": ["Mon", "Tue"], "series": [{"name": "Height", "values": [1, 2]}]}
```
"""


def test_word_document():
    reply, _ = make("make a word document about the sea", "```markdown\n" + MARKDOWN + "\n```")
    assert made().name == "Sea & Sand.docx" and "Sea & Sand.docx" in reply
    from docx import Document
    document = Document(made())
    assert document.paragraphs[0].text == "Sea & Sand"
    assert [cell.text for cell in document.tables[0].rows[1].cells] == ["Shell", "3"]
    assert len(document.inline_shapes) == 1
    numbers = [p._p.pPr.numPr.numId.val for p in document.paragraphs if p.style.name == "List Number"]
    assert numbers[0] == numbers[1] != numbers[2]  # The second list starts at 1 again.


def test_pdf():
    make("make a pdf about the sea", MARKDOWN)
    from pypdf import PdfReader
    text = PdfReader(made()).pages[0].extract_text()
    assert "Sea & Sand" in text and "2 < 3" in text and "**" not in text


def test_presentation():
    make("make a presentation about the sea", json.dumps({"title": "The Sea", "subtitle": "Deep", "slides": [
        {"title": "Waves", "bullets": ["They **move**"], "notes": "Say hello", "chart": {
            "type": "bar", "title": "Size", "labels": ["A"], "series": [{"name": "", "values": [1]}]}},
        {"title": "Data", "bullets": [], "table": [["A", "B"], ["1"]]},
    ]}))
    from pptx import Presentation
    slides = list(Presentation(made()).slides)
    assert [slide.shapes.title.text for slide in slides] == ["The Sea", "Waves", "Data"]
    assert slides[1].placeholders[1].text_frame.text == "They move"
    assert slides[1].notes_slide.notes_text_frame.text == "Say hello"


def test_spreadsheet_keeps_formulas_but_not_dangerous_ones():
    make("make a spreadsheet for my budget", json.dumps({"title": "Budget", "sheets": [{"name": "A/B", "rows": [
        ["Item", "Cost"], ["Rent", 10], ["Total", "=SUM(B2:B2)"], ["Bad", '=WEBSERVICE("http://x")'], ["Worse", "=cmd|'/c calc'!A1"]],
        "formats": ["text", "money"], "chart": {"type": "bar", "title": "T", "label_column": 1, "value_columns": [2], "last_row": 3}}]}))
    from openpyxl import load_workbook
    sheet = load_workbook(made()).active
    assert sheet["B3"].data_type == "f"
    assert sheet["B4"].data_type == sheet["B5"].data_type == "s"
    assert len(sheet._charts) == 1


def test_csv_holds_no_formulas():
    make("make a csv of my costs", json.dumps({"title": "Costs", "sheets": [{"name": "A", "rows": [["a"], ["=cmd|x"], [-5], ["-5 left"]]}]}))
    assert made().read_text(encoding="utf-8-sig").splitlines() == ["a", "'=cmd|x", "-5", "-5 left"]


def test_web_page_can_not_reach_the_internet():
    make("make a website for a bakery", "Here:\n<!DOCTYPE html><html><head><title>Bread</title></head><body>Hi</body></html>")
    assert made().name == "Bread.html" and "default-src 'none'" in made().read_text(encoding="utf-8")


# ------------------------------------------------------------
# Pictures
# ------------------------------------------------------------

def test_drawing_is_cleaned():
    svg = browser.clean_svg(
        'Sure! <svg viewBox="0 0 1 1" onload="x()"><script>bad()</script><image href="file:///c:/a.png"/>'
        '<use href="#ok"/><rect fill="url(http://x/y)" stroke="url(#g)"/></svg>')
    for bad in ("script", "onload", "file:", "http://x"):
        assert bad not in svg
    assert 'href="#ok"' in svg and "url(#g)" in svg


@pytest.mark.parametrize("words, start", [("", b"\x89PNG"), (" as jpg", b"\xff\xd8"), (" as svg", b"<svg")])
def test_picture(words, start):
    make("draw a red square" + words, '<svg viewBox="0 0 1600 900"><rect width="1600" height="900" fill="#f00"/></svg>')
    assert made().read_bytes().startswith(start)
    if not words:
        from PIL import Image
        assert Image.open(made()).convert("RGB").getpixel((800, 450)) == (255, 0, 0)


def test_animation_moves():
    make("make an animated gif of a box for 2 seconds", '<svg viewBox="0 0 1600 900"><rect width="1600" height="900" fill="#fff"/>'
         '<rect width="400" height="900"><animate attributeName="x" from="0" to="1200" dur="2s" repeatCount="indefinite"/></rect></svg>')
    from PIL import Image
    image = Image.open(made())
    assert image.n_frames == 24
    first = image.convert("RGB").getpixel((20, 100))
    image.seek(20)
    assert first != image.convert("RGB").getpixel((20, 100))


@pytest.mark.parametrize("data", [
    {"type": "bar", "labels": ["A", "B"], "series": [{"name": "x", "values": [-3, 5]}, {"name": "y", "values": [1, 2]}]},
    {"type": "bar", "labels": ["A long name here", "B"], "series": [{"values": [0, 0]}]},
    {"type": "line", "labels": list("abc"), "series": [{"values": [1e9, 2e9, 3e9]}]},
    {"type": "pie", "labels": ["All"], "series": [{"values": [5]}]},
])
def test_charts_are_valid_drawings(data):
    from xml.etree import ElementTree
    svg = pictures.chart_svg(pictures.check_chart({"title": "A & B", **data}))
    ElementTree.fromstring(svg)
    assert "nan" not in svg


def test_chart_numbers_must_fit_the_labels():
    with pytest.raises(ValueError):
        pictures.check_chart({"labels": ["A", "B"], "series": [{"values": [1]}]})


def attach_picture(tmp_path):
    from PIL import Image
    path = tmp_path / "p"
    Image.new("RGB", (40, 30), "blue").save(path, "PNG")
    return library.add(path, "holiday.png")


def test_attached_picture_is_converted_without_ai(tmp_path):
    attach_picture(tmp_path)
    make("convert this picture to jpg", "never asked")
    assert made().name == "holiday.jpg" and made().read_bytes().startswith(b"\xff\xd8")


def test_changing_a_photo_needs_a_key(tmp_path):
    attach_picture(tmp_path)
    reply, _ = make("turn this photo into a cartoon", "")
    assert "CLOUDFLARE_API_TOKEN" in reply and not studio.folder().exists()


RED = '<svg viewBox="0 0 1 1"><rect width="1" height="1" fill="#f00"/></svg>'


@pytest.fixture
def workers(monkeypatch):
    """Cloudflare, answering with a green picture unless told otherwise."""

    import base64

    import httpx
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (64, 64), (0, 255, 0)).save(out, "JPEG")
    good = httpx.Response(200, json={"result": {"image": base64.b64encode(out.getvalue()).decode()}, "success": True})

    class Workers:
        answers, requests = [], []

        def __call__(self, request):
            self.requests.append((request, request.read()))
            return self.answers.pop(0) if self.answers else good

    fake = Workers()
    fake.answers, fake.requests = [], []
    real = httpx.Client
    monkeypatch.setattr(cloudflare, "keys", lambda: ("a" * 32, "secret"))
    monkeypatch.setattr(cloudflare.httpx, "Client", lambda **options: real(transport=httpx.MockTransport(fake), **options))
    return fake


def test_cloudflare_picture(workers):
    _, manager = make("make a picture of a fox", "A red fox in the snow.")
    request, body = workers.requests[0]
    assert str(request.url).endswith("/" + "a" * 32 + "/ai/run/" + cloudflare.MODEL)
    assert request.headers["authorization"] == "Bearer secret"
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b"A red fox in the snow." in body and b"1344" in body and b"768" in body
    assert made().read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("status, code, words", [
    (429, 3036, "used up"), (401, 10000, "token"), (400, 3030, "filter"), (400, 1, "just now"),
])
def test_cloudflare_refusals_end_in_a_drawing(workers, status, code, words):
    import httpx
    workers.answers = [httpx.Response(status, json={"errors": [{"code": code, "message": "no"}]})]
    reply, _ = make("make a picture of a fox", RED)
    assert words in reply and "drew it myself" in reply and made().exists()


def test_cloudflare_is_tried_twice_when_it_is_down(workers):
    import httpx
    workers.answers = [httpx.Response(503)]
    reply, _ = make("make a picture of a fox", "A fox.")
    assert len(workers.requests) == 2 and "myself" not in reply


@pytest.mark.parametrize("message", ["draw a diagram of a heart", "make a picture of a fox as svg", "make a transparent logo of a fox"])
def test_exact_and_transparent_pictures_are_still_drawn(workers, message):
    make(message, RED)
    assert not workers.requests


def test_cloudflare_changes_a_photo(workers, tmp_path):
    attach_picture(tmp_path)
    make("turn this photo into a cartoon", "")
    assert b"input_image_0" in workers.requests[0][1] and made().name == "holiday changed.png"


def test_cloudflare_account_is_looked_up(workers, monkeypatch):
    import httpx
    monkeypatch.setattr(cloudflare, "keys", lambda: ("", "only-token"))
    monkeypatch.setattr(cloudflare, "_found_account", {})
    workers.answers = [httpx.Response(200, json={"result": [{"id": "b" * 32}]})]
    make("make a picture of a fox", "A fox.")
    assert "b" * 32 in str(workers.requests[1][0].url)


def test_cloudflare_is_not_used_with_ollama(workers):
    manager = Manager("x")
    manager.manual_mode, manager.name = True, "Ollama"
    assert not cloudflare.available(Job("x", manager))


# ------------------------------------------------------------
# Sound and video
# ------------------------------------------------------------

SCORE = json.dumps({"title": "Calm", "bpm": 120, "patterns": {"A": {"bars": 1, "tracks": [
    {"instrument": "piano", "notes": [[0, 60, 1, 0.8], [1, 64, 1]]},
    {"instrument": "drums", "notes": [[0, "kick", 1, 1], [2, "cowbell", 1, 1]]}]}}, "order": ["A", "A", "missing"]})


@pytest.mark.parametrize("ending", ["mp3", "wav", "flac", "ogg"])
def test_music(ending):
    make(f"compose a calm melody as {ending}", SCORE)
    assert made().name == f"Calm.{ending}"
    heard = sound.decode(made().read_bytes())
    assert 6 < len(heard) / sound.RATE < 8 and 0.05 < np.abs(heard).max() <= 1.05


def test_speech_keeps_one_voice_when_google_gives_up(monkeypatch):
    tone = np.ones((sound.RATE, 2), np.float32) * 0.1
    google = iter([tone, None])
    spoken = []
    monkeypatch.setattr(sound, "_google", lambda *_: next(google))
    monkeypatch.setattr(sound, "_offline", lambda text: spoken.append(text) or tone)
    reply, _ = make("make a podcast about cats", json.dumps({"title": "Cats", "lines": [
        {"speaker": 1, "text": "Hello."}, {"speaker": 2, "text": "Hi."}]}))
    assert spoken[-2:] == ["Hello.", "Hi."] and "offline voice" in reply


def test_video(monkeypatch):
    monkeypatch.setattr(sound, "_google", lambda *_: np.ones((sound.RATE, 2), np.float32) * 0.1)
    plan = json.dumps({"title": "Two", "music": "calm", "scenes": [
        {"narration": "One.", "picture": "red", "caption": "Hello & welcome"}, {"narration": "Two.", "picture": "blue"}]})
    monkeypatch.setattr(video, "ask_json", lambda job, words, check, about="": check(json.loads(plan)))
    monkeypatch.setattr(sound, "compose", lambda *_: (np.zeros((1000, 2), np.float32), ""))
    make("make a video about colors", '<svg viewBox="0 0 1280 720"><rect width="1280" height="720" fill="#f00"/></svg>')
    import av
    with av.open(str(made())) as file:
        assert {stream.type for stream in file.streams} == {"video", "audio"}
        assert 5 < file.duration / 1_000_000 < 7


# ------------------------------------------------------------
# Saving, money and stopping
# ------------------------------------------------------------

def test_nothing_is_overwritten():
    first = studio._save(b"1", "a: b?", "txt")
    second = studio._save(b"2", "a: b?", "txt")
    assert first.read_bytes() == b"1" and second.name == "a b (2).txt"
    assert studio._save(b"3", "CON", "txt").name == "File CON.txt"


def test_an_earlier_answer_is_saved_in_full():
    messages = [{"role": "user", "content": "a poem"}, {"role": "assistant", "content": "Roses " * 500 + "end"}]
    _, manager = make("save that as a pdf", "# Roses\n\nRed.", messages=messages)
    assert "Roses end" in manager.asked[0]


def test_unrelated_requests_do_not_send_the_conversation():
    _, manager = make("make a text file about cats", "Cats.", messages=[{"role": "user", "content": "my secret"}])
    assert "my secret" not in manager.asked[0]


def test_nothing_to_save_and_no_topic():
    assert "anything to save" in make("save that as a pdf", "")[0]
    assert "what it should be about" in make("make a video", "")[0]


def test_stopping_saves_nothing():
    assert "stopped" in make("make a text file about cats", "Cats.", cancelled=lambda: True)[0]
    assert not studio.folder().exists()


def test_paid_models_are_off_until_asked_for(monkeypatch):
    monkeypatch.setattr(pictures, "paid_client", lambda *_: pytest.fail("this would cost money"))
    make("draw a red square", '<svg viewBox="0 0 1 1"></svg>')
    assert not studio.paid_allowed()
    assert "cents" in make("turn on paid media", "")[0] and studio.paid_allowed()
    make("turn off paid media", "")
    assert not studio.paid_allowed()


def test_paid_picture_and_falling_back(monkeypatch):
    import base64
    from types import SimpleNamespace as Made

    calls = []

    class Client:
        answer = b"\x89PNG paid"

        @property
        def interactions(self):
            return self

        def create(self, **options):
            calls.append(options)
            if self.answer is None:
                raise RuntimeError("no billing")
            return Made(output_image=Made(data=base64.b64encode(self.answer).decode()))

    client = Client()
    monkeypatch.setattr(pictures, "paid_client", lambda *_: client)
    job = Job("draw a cat", Manager('<svg viewBox="0 0 1 1"></svg>'), paid=True)
    assert pictures.picture(job, "a cat", 1600, 900) == b"\x89PNG paid"
    assert calls[0]["response_format"]["aspect_ratio"] == "16:9"
    Client.answer = None
    assert pictures.picture(job, "a cat", 160, 90).startswith(b"\x89PNG") and job.notes


def test_ollama_users_stay_on_this_pc(monkeypatch):
    manager = Manager("Cats.")
    manager.manual_mode, manager.name = True, "Ollama"
    job = Job("x", manager, paid=True)
    monkeypatch.setattr(pictures, "paid_client", lambda *_: pytest.fail("sent to Google"))
    monkeypatch.setattr(library, "generate", lambda *_, **__: pytest.fail("sent to Google"))
    assert writer.ask(job, "Write") == "Cats."
    assert pictures.paid(job, ("m",), "x", "output_image") is None
    assert sound.Speaker(job).offline


def test_garbled_answers_are_reported():
    assert "garbled" in make("make a spreadsheet of cats", "no json here")[0]


def test_chat_streams_the_result_and_refuses_other_computers(monkeypatch):
    from fastapi.testclient import TestClient

    from api import server

    monkeypatch.setattr(server, "provider_manager", Manager("Cats."))
    client = TestClient(server.app, base_url="http://127.0.0.1:8000")
    reply = client.post("/chat", json={"message": "make a text file about cats"}).text
    assert reply.startswith("I'm working on your file.") and "is ready" in reply
    assert made().read_text(encoding="utf-8") == "Cats.\n"
    other = client.post("/chat", json={"message": "make a text file about dogs"}, headers={"Origin": "https://evil.example"}).text
    assert "Only the JARVIS app" in other and len(list(studio.folder().glob("*"))) == 1


@pytest.mark.parametrize("stopped", [False, True])
def test_by_voice(stopped):
    import threading
    from types import SimpleNamespace

    from voice.voice_assistant import VoiceAssistant

    april = VoiceAssistant.__new__(VoiceAssistant)
    said, interrupted = [], []
    april.intent_parser, april.provider_manager = IntentParser(), Manager("Cats.")
    april.interrupt_event = threading.Event()
    april.conversation_memory = SimpleNamespace(get_messages=list)
    april._emit_response_chunk = lambda text: None
    april._finish_tts_session = lambda: None
    april._handle_interruption = lambda: interrupted.append(True)

    def speak(text):
        said.append(text)
        if stopped:
            april.interrupt_event.set()

    april._queue_speech = speak
    reply = april._process_internal("make a text file about cats")
    assert said[0] == "I'm working on your file."
    if stopped:
        assert reply is None and interrupted and not studio.folder().exists()
    else:
        assert "is ready" in reply and made().exists()
