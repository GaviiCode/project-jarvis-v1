"""Pictures, charts and animations."""

from __future__ import annotations

import base64
import io
import math
import re
from html import escape

from config.env_keys import read_key
from creation import browser, cloudflare, lineup
from creation.writer import CreationProblem, Job, ask, ask_json

PAID_IMAGE_MODELS = ("gemini-nano-banana-3", "gemini-3.1-flash-image")
PAID_SECONDS = 180

# These need exact lines and words, which a picture model gets wrong.
_DRAWN = re.compile(r"\b(?:diagrams?|flow ?charts?|mind ?maps?|infographics?|org(?:anization)? charts?|timelines?|"
    r"line[ -]?ups?|tactics?|starting (?:xi|eleven)|family trees?|schedules?|timetables?|brackets?|score ?boards?)\b", re.I)

# Blue, orange, aqua, yellow, magenta, green, violet, red. This order keeps
# neighbours apart for color-blind readers too.
COLORS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
_INK, _QUIET, _GRID = "#191919", "#666666", "#e4e4e4"


# ------------------------------------------------------------
# Google's paid models
# ------------------------------------------------------------

def paid_client(seconds: int = PAID_SECONDS):
    from google import genai
    from google.genai import types

    from attachments.library import _get_client

    _get_client()  # Says what is missing when there is no key.
    return genai.Client(
        api_key=read_key("GEMINI_API_KEY"),
        http_options=types.HttpOptions(api_version="v1beta", timeout=seconds * 1000),
    )


def paid(job: Job, models: tuple[str, ...], wanted: str, output: str, seconds: int = PAID_SECONDS, **options) -> bytes | None:
    """What a paid model made, or None when the free way should be used."""

    if not job.paid or job.stays_local:
        return None
    client = paid_client(seconds)
    for model in models:
        job.check()
        try:
            result = getattr(client.interactions.create(model=model, input=wanted, **options), output)
            if result is not None and result.data:
                print(f"[CREATE] Made by {model}.")
                return base64.b64decode(result.data)
        except Exception as error:
            code = getattr(error, "code", None) or getattr(error, "status_code", None)
            print(f"[CREATE] {model} failed: {type(error).__name__} {code or ''}")
            if code in (401, 402, 403, 429):
                break
    job.check()
    job.note("Google's paid model didn't work, so I made it the free way. It needs billing on your Gemini key.")
    return None


# ------------------------------------------------------------
# Drawing
# ------------------------------------------------------------

_DRAWING = (
    "Draw this as one complete SVG, as a master illustrator and designer would. Use viewBox=\"0 0 {width} {height}\" "
    "and fill all of it{background}. Build rich, recognizable shapes with correct proportions: layered paths, gradients, "
    "light and shadow, highlights, foreground and background. Plan the composition first, so that nothing important is "
    "cut off or overlaps by accident, and keep text inside its box: about 0.6 of the font size per character. Write words "
    "only if the request calls for them, spelled correctly and in the sans-serif font. Define every gradient you use. No "
    "scripts, no external files, no <image>, no foreignObject. Output only the SVG."
)
_ANIMATED = (
    " It must be animated with SMIL (<animate>, <animateTransform>, <animateMotion>) in a smooth loop of exactly "
    "{seconds} seconds: every animation starts at 0s, has dur=\"{seconds}s\" or a whole fraction of it, "
    "repeatCount=\"indefinite\", and ends where it began."
)


def size_for(request: str) -> tuple[int, int]:
    if re.search(r"\b(?:logo|icon|sticker|avatar|profile picture|square|album cover)\b", request, re.I):
        return 1024, 1024
    if re.search(r"\b(?:line[ -]?ups?|formations?|starting (?:xi|eleven)|poster|flyer|portrait|vertical|phone|mobile|story|reels?|shorts|tiktok|book cover|invitation)\b", request, re.I):
        return 1080, 1440
    if re.search(r"\b(?:banner|header)\b", request, re.I):
        return 1600, 600
    return 1600, 900


def _draw(job: Job, what: str, width: int, height: int, clear: bool = False, seconds: int = 0) -> str:
    instructions = _DRAWING.format(
        width=width, height=height, background=", with a transparent background" if clear else ", background included"
    ) + (_ANIMATED.format(seconds=seconds) if seconds else "")
    for _ in range(2):
        try:
            return browser.clean_svg(ask(job, instructions, what))
        except ValueError:
            continue
    raise CreationProblem("The AI couldn't draw that. Please describe it a little differently.")


def picture(job: Job, what: str, width: int, height: int, clear: bool = False) -> bytes:
    """A PNG or JPEG of what was described."""

    ratio = min(("1:1", "3:4", "4:3", "9:16", "16:9"), key=lambda name: abs(
        math.log(int(name.split(":")[0]) / int(name.split(":")[1]) * height / width)))
    made = paid(job, PAID_IMAGE_MODELS, what, "output_image",
                response_format={"type": "image", "aspect_ratio": ratio, "mime_type": "image/png"})
    if made:
        return made
    if not clear and not _DRAWN.search(job.request) and cloudflare.available(job):
        made, why = cloudflare.picture(job, what, width, height)
        if made:
            return made
        job.note(f"{why}, so I drew it myself.")
    return browser.svg_to_png(_draw(job, what, width, height, clear), width, height, clear)


def _save_as(data: bytes, ending: str) -> bytes:
    from PIL import Image

    if ending == "png" and data.startswith(b"\x89PNG"):
        return data
    image = Image.open(io.BytesIO(data))
    out = io.BytesIO()
    if ending in ("jpg", "pdf") and image.mode != "RGB":
        image = image.convert("RGBA")
        white = Image.new("RGB", image.size, "white")
        white.paste(image, mask=image.getchannel("A"))
        image = white
    image.save(out, {"jpg": "JPEG"}.get(ending, ending.upper()), **({"quality": 92} if ending in ("jpg", "webp") else {}))
    return out.getvalue()


def make_image(job: Job, ending: str) -> tuple[bytes, str]:
    if lineup.wanted(job.request):
        try:
            team = lineup.plan(job)
        except CreationProblem:
            print("[CREATE] No usable line-up, drawing it freely.")
        else:
            svg = lineup.svg(team)
            return (svg.encode("utf-8") if ending == "svg" else
                    _save_as(browser.svg_to_png(svg, lineup.WIDTH, lineup.HEIGHT), ending)), team["title"]
    width, height = size_for(job.request)
    clear = bool(re.search(r"\btransparent\b", job.request, re.I)) and ending != "jpg"
    what = job.request
    back = job.files or job.context and re.search(r"\b(?:this|that|it|them|above)\b", what, re.I)
    exact = _DRAWN.search(job.request)
    if back or not exact and ending != "svg" and not clear and cloudflare.available(job):
        # The artist needs to know what "this" is, and a picture model likes details in English.
        try:
            what = ask(job, "Describe in English, in under 120 words, the picture the user wants, for an artist who knows nothing "
                            "else: subject, setting, style, light and colors. Keep every wish of the user. It is a photo unless "
                            "they want something else. Put words to be shown in the picture in quotation marks.")
        except CreationProblem:
            if back:
                raise
    if exact:
        # Settled first, because names and numbers matter more here than beauty.
        what = ask(
            job, "Decide exactly what this graphic shows, for a designer who adds nothing of their own. If the user leaves a "
            "choice to you, make it, with well-known facts. List every word and name to be shown, and where each one goes as x "
            f"and y on a canvas {width} wide and {height} high, far enough apart that no labels touch. Check that the count is "
            "right and nothing appears twice.",
        )
    if ending == "svg":
        return _draw(job, what, width, height, clear).encode("utf-8"), ""
    return _save_as(picture(job, what, width, height, clear), ending), ""


def convert_image(job: Job, item, ending: str) -> bytes:
    from PIL import Image, ImageOps

    if item.copy is None:
        raise CreationProblem(f"I don't have {item.name} any more. Please attach it again.")
    try:
        if item.copy.suffix.lower() in (".heic", ".heif"):
            raise OSError("phone picture")
        image = ImageOps.exif_transpose(Image.open(item.copy))
        out = io.BytesIO()
        image.save(out, "PNG")
        return _save_as(out.getvalue(), ending)
    except OSError:
        kept = next((part for part in item.content.parts if isinstance(part, tuple) and part[0].startswith("image/")), None)
        if kept is None:
            raise CreationProblem(f"I couldn't convert {item.name}.") from None
        return _save_as(kept[1], ending)


def edit_image(job: Job, item, ending: str) -> bytes:
    """Change an attached picture."""

    kept = next((part for part in item.content.parts if isinstance(part, tuple) and part[0].startswith("image/")), None)
    if kept is None:
        raise CreationProblem(f"{item.name} isn't a picture I can change.")
    if job.stays_local:
        raise CreationProblem("Changing a photo needs an online model. Switch to automatic mode first.")
    if not job.paid:
        if not cloudflare.available(job):
            raise CreationProblem(
                "To change photos I need a free Cloudflare token. Add CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN to the .env file."
            )
        from PIL import Image

        made, why = cloudflare.picture(job, job.request, *Image.open(io.BytesIO(kept[1])).size, original=kept[1])
        if made is None:
            raise CreationProblem(f"{why}.")
        return _save_as(made, ending)
    wanted = [{"type": "text", "text": job.request},
              {"type": "image", "mime_type": kept[0], "data": base64.b64encode(kept[1]).decode()}]
    made = paid(job, PAID_IMAGE_MODELS, wanted, "output_image",
                response_format={"type": "image", "mime_type": "image/png"})
    if made is None:
        raise CreationProblem("Google's picture model didn't change the photo. It needs billing on your Gemini key.")
    return _save_as(made, ending)


def make_animation(job: Job, ending: str) -> bytes:
    from PIL import Image

    from creation import video

    found = re.search(r"\b(\d{1,2})[ -]?(?:seconds?|secs?)\b", job.request, re.I)
    seconds = max(2, min(10, int(found[1]))) if found else 4
    width, height = size_for(job.request)
    svg = _draw(job, job.request, width, height, seconds=seconds)
    scale = (480 if ending == "gif" else 1080) / max(width, height)
    width, height = round(width * scale / 2) * 2, round(height * scale / 2) * 2
    rate = 12 if ending == "gif" else 24
    frames = browser.svg_to_frames(svg, width, height, seconds, rate, job.cancelled)
    job.check()
    images = [Image.open(io.BytesIO(frame)).convert("RGB") for frame in frames]
    if ending != "gif":
        return video.encode(iter(images), None, width, height, rate, ending)
    # One set of colors for all frames, or flat areas would flicker.
    sample = Image.new("RGB", (width, height * 3))
    for row, image in enumerate((images[0], images[len(images) // 3], images[2 * len(images) // 3])):
        sample.paste(image, (0, row * height))
    colors = sample.quantize(255)
    images = [image.quantize(palette=colors, dither=Image.Dither.NONE) for image in images]
    out = io.BytesIO()
    images[0].save(out, "GIF", save_all=True, append_images=images[1:], duration=round(1000 / rate), loop=0)
    return out.getvalue()


# ------------------------------------------------------------
# Charts, drawn from numbers so that they are exact
# ------------------------------------------------------------

CHART_SHAPE = (
    '{"type": "bar" | "line" | "pie", "title": "...", "labels": ["..."], "series": [{"name": "...", "values": [1, 2]}], '
    '"unit": "what the numbers are, such as % or million people", "note": "source or remark, or empty"}. '
    "Use line for change over time, pie only for up to 6 parts of one whole, otherwise bar. At most 8 series and 40 "
    "labels, and every series has one number per label. Never mix different units in one chart."
)


def check_chart(data: dict) -> dict:
    labels = [str(label) for label in data["labels"]][:40]
    series = []
    for one in data["series"][:8]:
        values = [float(value) for value in one["values"][:len(labels)]]
        if len(values) != len(labels) or not all(map(math.isfinite, values)):
            raise ValueError("numbers and labels don't match")
        series.append({"name": str(one.get("name") or ""), "values": values})
    if not labels or not series:
        raise ValueError("an empty chart")
    kind = data.get("type") if data.get("type") in ("bar", "line", "pie") else "bar"
    if kind == "pie" and (len(labels) > 6 or len(series) > 1 or min(series[0]["values"]) < 0 or not sum(series[0]["values"])):
        kind = "bar"
    if kind == "line" and len(labels) < 2:
        kind = "bar"
    return {"type": kind, "title": str(data.get("title") or ""), "labels": labels, "series": series,
            "unit": str(data.get("unit") or ""), "note": str(data.get("note") or "")}


def _number(value: float) -> str:
    for size, letter in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e4, "K")):
        if abs(value) >= size:
            return f"{value / (1e3 if letter == 'K' else size):.3g}{letter}"
    return f"{value:,.0f}" if value == int(value) else f"{value:,.4g}"


def _ticks(low: float, high: float) -> list[float]:
    low, high = min(0.0, low), max(0.0, high)
    high = high if high > low else low + 1
    rough = (high - low) / 5
    power = 10 ** math.floor(math.log10(rough))
    step = next(size * power for size in (1, 2, 2.5, 5, 10) if size * power >= rough * 0.999)
    return [round(number * step, 12) for number in range(math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9) + 1)]


def chart_svg(chart: dict, width: int = 1600, height: int = 900) -> str:
    parts = []

    def text(x, y, words, size=24, color=_QUIET, anchor="start", weight=400):
        parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
                     f'font-weight="{weight}">{escape(str(words))}</text>')

    def short(words, room):
        return words if len(words) <= room else words[:max(1, room - 1)] + "…"

    labels, series = chart["labels"], chart["series"]
    text(80, 84, short(chart["title"], 74), 40, _INK, weight=600)
    if chart["unit"]:
        text(80, 124, chart["unit"])
    if chart["note"]:
        text(80, height - 28, short(chart["note"], 130), 20)
    top = 170

    if chart["type"] == "pie":
        values, total = series[0]["values"], sum(series[0]["values"])
        cx, cy, radius, angle = 520, 500, 300, -math.pi / 2
        for number, value in enumerate(values):
            turn = min(value / total, 0.99999) * 2 * math.pi
            x1, y1, x2, y2 = (cx + radius * math.cos(angle), cy + radius * math.sin(angle),
                              cx + radius * math.cos(angle + turn), cy + radius * math.sin(angle + turn))
            parts.append(f'<path d="M{cx},{cy}L{x1:.1f},{y1:.1f}A{radius},{radius} 0 {int(turn > math.pi)} 1 {x2:.1f},{y2:.1f}Z" '
                         f'fill="{COLORS[number]}" stroke="#ffffff" stroke-width="4"/>')
            angle += turn
            row = cy - len(values) * 32 + number * 64
            parts.append(f'<rect x="920" y="{row}" width="28" height="28" rx="4" fill="{COLORS[number]}"/>')
            text(964, row + 23, short(labels[number], 24), 28, _INK)
            text(1520, row + 23, f"{value / total:.1%}", 28, _INK, "end", 600)
        return _chart(parts, width, height)

    if len(series) > 1:
        x = 80
        for number, one in enumerate(series):
            room = 50 + len(short(one["name"], 24)) * 14 + 30
            if x + room > width - 80:
                x, top = 80, top + 40
            parts.append(f'<rect x="{x}" y="{top - 18}" width="22" height="22" rx="4" fill="{COLORS[number]}"/>')
            text(x + 32, top + 2, short(one["name"], 24), 24, _INK)
            x += room
        top += 50

    everything = [value for one in series for value in one["values"]]
    ticks = _ticks(min(everything), max(everything))
    low, high = ticks[0], ticks[-1]
    longest = max(map(len, labels))
    bottom = height - (70 if chart["note"] else 40)

    # Long names read best beside level bars.
    if chart["type"] == "bar" and len(series) == 1 and (longest > 10 or len(labels) > 12):
        left = 110 + min(longest, 30) * 13
        right, row = width - 170, (bottom - top) / len(labels)
        size = max(13, min(24, row * 0.62))
        place = lambda value: left + (value - low) / (high - low) * (right - left)
        thick = min(30, row * 0.66)
        for number, (label, value) in enumerate(zip(labels, series[0]["values"])):
            middle = top + row * (number + 0.5)
            start, end = sorted((place(0), place(value)))
            parts.append(f'<rect x="{start:.1f}" y="{middle - thick / 2:.1f}" width="{max(1, end - start):.1f}" '
                         f'height="{thick:.1f}" rx="4" fill="{COLORS[0]}"/>')
            text(left - 16, middle + size * 0.35, short(label, 30), size, _INK, "end")
            text(end + 10, middle + size * 0.35, _number(value), size, _INK)
        parts.append(f'<path d="M{place(0):.1f},{top}V{bottom}" stroke="#bbbbbb"/>')
        return _chart(parts, width, height)

    slanted = longest * 13 * len(labels) > (width - 300)
    bottom -= (40 + min(longest, 18) * 7) if slanted else 40
    left, right = 190, width - (200 if chart["type"] == "line" else 80)
    place = lambda value: bottom - (value - low) / (high - low) * (bottom - top)
    for tick in ticks:
        parts.append(f'<path d="M{left},{place(tick):.1f}H{right}" stroke="{"#bbbbbb" if tick == 0 else _GRID}"/>')
        text(left - 16, place(tick) + 8, _number(tick), 22, anchor="end")
    line = chart["type"] == "line"
    slot = (right - left) / (len(labels) - 1 if line else len(labels))
    across = lambda number: left + slot * (number if line else number + 0.5)
    every = max(1, math.ceil(len(labels) / 24))
    for number, label in enumerate(labels):
        if number % every:
            continue
        x = across(number)
        if slanted:
            parts.append(f'<g transform="rotate(-35 {x:.1f} {bottom + 30})">')
            text(x, bottom + 34, short(label, 18), 20, _INK, "end")
            parts.append("</g>")
        else:
            text(x, bottom + 36, label, 22, _INK, "middle")
    if line:
        ends = []
        for number, one in enumerate(series):
            points = [(across(n), place(value)) for n, value in enumerate(one["values"])]
            parts.append('<path d="M' + "L".join(f"{x:.1f},{y:.1f}" for x, y in points) +
                         f'" fill="none" stroke="{COLORS[number]}" stroke-width="4" stroke-linejoin="round" stroke-linecap="round"/>')
            x, y = points[-1]
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="{COLORS[number]}" stroke="#fff" stroke-width="3"/>')
            ends.append((y, one["values"][-1]))
        # Numbers that would cover each other are left to the axis.
        for y, value in ends:
            if all(other is value or abs(y - at) > 28 for at, other in ends):
                text(right + 20, y + 8, _number(value), 24, _INK, weight=600)
    else:
        thick = min(48, slot * 0.72 / len(series))
        for which, one in enumerate(series):
            for number, value in enumerate(one["values"]):
                x = across(number) + (which - len(series) / 2) * thick
                y, base = place(value), place(0)
                parts.append(f'<rect x="{x + 1:.1f}" y="{min(y, base):.1f}" width="{max(1, thick - 2):.1f}" '
                             f'height="{max(1, abs(base - y)):.1f}" rx="4" fill="{COLORS[which]}"/>')
                if len(series) == 1:
                    text(x + thick / 2, (y - 12) if value >= 0 else y + 28, _number(value), 22, _INK, "middle")
    return _chart(parts, width, height)


def _chart(parts: list[str], width: int, height: int) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="#ffffff"/>{"".join(parts)}</svg>')


def chart_png(chart: dict) -> bytes:
    return browser.svg_to_png(chart_svg(chart), 1600, 900)


def make_chart(job: Job, ending: str) -> tuple[bytes, str]:
    chart = ask_json(
        job, "Give the data for the chart the user wants, as " + CHART_SHAPE + " Use the user's own numbers when "
        "they give any, exactly. Otherwise use only well-known figures, and say in the note which year they are for "
        "and that they are approximate.", check_chart,
    )
    svg = chart_svg(chart)
    data = svg.encode("utf-8") if ending == "svg" else _save_as(browser.svg_to_png(svg, 1600, 900), ending)
    if chart["note"]:
        job.note(chart["note"])
    return data, chart["title"]
