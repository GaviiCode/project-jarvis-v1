"""Narrated videos: drawn scenes with slow movement, a voice and music."""

from __future__ import annotations

import io
import re
from concurrent.futures import ThreadPoolExecutor
from html import escape

import numpy as np

from creation import browser, pictures, sound
from creation.writer import CreationProblem, Job, ask_json

RATE = 24
FADE = 0.5
MAX_SCENES = 12
PAID_VIDEO_MODELS = ("gemini-omni-1.2-flash",)


def encode(frames, audio: np.ndarray | None, width: int, height: int, rate: int, ending: str) -> bytes:
    """``frames`` are PIL pictures, all of the given even size."""

    import av

    out = io.BytesIO()
    with av.open(out, "w", format=ending) as file:
        stream = file.add_stream("libx264" if ending == "mp4" else "libvpx-vp9", rate=rate)
        stream.width, stream.height, stream.pix_fmt = width, height, "yuv420p"
        stream.options = {"crf": "20", "preset": "veryfast"} if ending == "mp4" else \
            {"crf": "32", "b:v": "0", "deadline": "realtime", "cpu-used": "6", "row-mt": "1"}
        speaker = None
        if audio is not None:
            codec, speed = ("aac", sound.RATE) if ending == "mp4" else ("libopus", 48_000)
            speaker = file.add_stream(codec, rate=speed, layout="stereo")
            speaker.bit_rate = 160_000
        for image in frames:
            file.mux(stream.encode(av.VideoFrame.from_image(image)))
        file.mux(stream.encode(None))
        if speaker is not None:
            sound.add_sound(file, speaker, (np.clip(audio, -1, 1) * 32767).astype("<i2"))
    return out.getvalue()


def _check(data: dict) -> dict:
    scenes = [{"narration": str(scene["narration"]).strip(), "picture": str(scene["picture"]),
               "caption": str(scene.get("caption") or "").strip()} for scene in data["scenes"][:MAX_SCENES]]
    if not scenes or not all(scene["narration"] and scene["picture"] for scene in scenes):
        raise ValueError("an unfinished scene")
    return {"title": str(data["title"]), "music": str(data.get("music") or "calm background music"), "scenes": scenes}


def _caption(words: str, width: int, height: int):
    from PIL import Image

    size = round(min(width, height) * 0.052)
    return Image.open(io.BytesIO(browser.html_to_png(
        f"<body style='margin:0;height:100vh;display:flex;align-items:flex-end;justify-content:center'><div style=\""
        f"font:600 {size}px {browser.FONTS};color:#fff;background:rgba(0,0,0,.62);border-radius:{size // 3}px;"
        f"padding:{size // 3}px {size * 3 // 4}px;margin:0 6% {round(height * 0.06)}px;text-align:center\">{escape(words)}</div></body>",
        width, height, clear=True,
    ))).convert("RGBA")


def _plain_scene(words: str, width: int, height: int) -> bytes:
    """A title card, for a scene that couldn't be drawn."""

    return browser.html_to_png(
        f"<body style=\"margin:0;height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;"
        f"background:linear-gradient(135deg,#12324f,#257de0);color:#fff;font:600 {min(width, height) // 12}px {browser.FONTS}\">"
        f"<div style='padding:8%'>{escape(words)}</div></body>", width, height,
    )


def make_video(job: Job, ending: str) -> tuple[bytes, str]:
    upright = bool(re.search(r"\b(?:vertical|portrait|reels?|shorts|tiktok|phone|status)\b", job.request, re.I))
    seconds = sound.length_in(job.request, 0)
    if job.paid and (0 < seconds <= 15 or re.search(r"\bclip\b", job.request, re.I)):
        made = pictures.paid(
            job, PAID_VIDEO_MODELS, job.request, "output_video", seconds=600,
            response_format={"type": "video", "aspect_ratio": "9:16" if upright else "16:9", "resolution": "720p",
                             "duration": f"{max(3, min(15, seconds or 8))}s"},
        )
        if made:
            if ending != "mp4":
                job.note("Google's videos come as MP4.")
            return made, ""

    width, height = (720, 1280) if upright else (1280, 720)
    seconds = min(seconds or 45, 180)
    plan = ask_json(
        job, 'Plan a narrated video as {"title": "...", "music": "style and mood of quiet background music", "scenes": [{"narration": '
        '"the words spoken", "picture": "...", "caption": "a few words shown on screen"}]}. '
        f"Use {max(2, min(MAX_SCENES, round(seconds / 9)))} scenes and about {round(seconds * 2.4)} spoken words in all. Start with "
        "something that catches the interest, and end well. picture is a full visual description of a "
        f"{'tall' if upright else 'wide'} illustration for an artist who sees only this description: subject, setting, colors, "
        "light. Describe the same style, and recurring characters in the same words, in every scene. No words in the pictures. Keep "
        "the lowest fifth of the picture calm. Write narration and captions in the user's language.", _check,
    )
    scenes = plan["scenes"]

    def draw(scene):
        try:
            return pictures.picture(job, scene["picture"], width, height)
        except CreationProblem:
            job.note("One scene couldn't be drawn, so it shows its title instead.")
            return _plain_scene(scene["caption"] or plan["title"], width, height)

    def music():
        try:
            return sound.compose(job, f"{plan['music']}, quiet, without drums or a busy melody", 30)[0]
        except CreationProblem:
            return None

    with ThreadPoolExecutor(4, thread_name_prefix="create-video") as pool:
        tune = pool.submit(music)
        voices = pool.submit(sound.say_all, job, [(sound.VOICE, scene["narration"]) for scene in scenes])
        drawn = [pool.submit(draw, scene) for scene in scenes]
        # Errors, and the user's "stop", come out here.
        images, spoken, tune = [one.result() for one in drawn], voices.result(), tune.result()
    job.check()
    return _put_together(job, scenes, images, spoken, tune, width, height, ending), plan["title"]


def _put_together(job, scenes, images, spoken, tune, width, height, ending) -> bytes:
    from PIL import Image, ImageOps

    lengths = [len(one) / sound.RATE + FADE * 2 for one in spoken]
    total = sum(lengths) + 1
    audio = np.zeros((int(total * sound.RATE), 2), np.float32)
    begin = 0.0
    for voice, length in zip(spoken, lengths):
        at = int((begin + FADE) * sound.RATE)
        audio[at:at + len(voice)] += voice
        begin += length
    if tune is not None and len(tune):
        loop = np.tile(tune, (len(audio) // len(tune) + 1, 1))[:len(audio)]
        audio += loop * 0.16
    audio = sound.finish(audio, 0.11)

    wide = [ImageOps.fit(Image.open(io.BytesIO(data)).convert("RGB"), (width, height), Image.Resampling.LANCZOS) for data in images]
    captions = [_caption(scene["caption"], width, height) if scene["caption"] else None for scene in scenes]

    def shot(number: int, progress: float):
        # Slowly closer, then slowly away in the next scene.
        zoom = 1 + 0.09 * (progress if number % 2 == 0 else 1 - progress)
        w, h = width / zoom, height / zoom
        x, y = (width - w) / 2, (height - h) / 2
        frame = wide[number].resize((width, height), Image.Resampling.BILINEAR, box=(x, y, x + w, y + h))
        if captions[number] is not None:
            frame.paste(captions[number], (0, 0), captions[number])
        return frame

    def frames():
        begin, last = 0.0, len(scenes) - 1
        black = Image.new("RGB", (width, height))
        for number, length in enumerate(lengths):
            length += 1 if number == last else 0
            first, end = round(begin * RATE), round((begin + length) * RATE)
            for position in range(first, end):
                if position % RATE == 0:
                    job.check()
                time = position / RATE - begin
                frame = shot(number, time / (length + FADE))
                if time < FADE:
                    earlier = black if number == 0 else shot(number - 1, 1)
                    frame = Image.blend(earlier, frame, time / FADE)
                elif number == last and length - time < FADE:
                    frame = Image.blend(black, frame, max(0, (length - time) / FADE))
                yield frame
            begin += length
    return encode(frames(), audio, width, height, RATE, ending)
