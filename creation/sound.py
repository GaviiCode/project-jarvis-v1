"""Speech and music."""

from __future__ import annotations

import io
import re
import threading
import wave
from pathlib import Path

import numpy as np

from creation.pictures import paid
from creation.writer import CreationProblem, Job, ask, ask_json

RATE = 44_100
SPEECH_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview")
PAID_MUSIC_MODELS = ("lyria-4", "lyria-3.5")
VOICE, OTHER_VOICE = "Kore", "Puck"
PIPER = Path(__file__).resolve().parents[1] / "models" / "tts" / "en_US-lessac-high.onnx"
PART_LENGTH = 2_500

_piper = None
_piper_lock = threading.Lock()


# ------------------------------------------------------------
# Files
# ------------------------------------------------------------

def encode(sound: np.ndarray, ending: str) -> bytes:
    """``sound`` is float, shaped (samples,) or (samples, 2), at 44.1 kHz."""

    import av

    if sound.ndim == 1:
        sound = np.stack([sound, sound], axis=1)
    data = (np.clip(sound, -1, 1) * 32767).astype("<i2")
    out = io.BytesIO()
    if ending == "wav":
        with wave.open(out, "wb") as file:
            file.setnchannels(2)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(data.tobytes())
        return out.getvalue()
    codec = {"mp3": "libmp3lame", "flac": "flac", "ogg": "libopus"}[ending]
    with av.open(out, "w", format=ending) as file:
        stream = file.add_stream(codec, rate=48_000 if ending == "ogg" else RATE, layout="stereo")
        if ending != "flac":
            stream.bit_rate = 192_000
        add_sound(file, stream, data)
    return out.getvalue()


def add_sound(file, stream, data: np.ndarray) -> None:
    import av

    for start in range(0, len(data), RATE):
        part = data[start:start + RATE]
        frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(part.reshape(1, -1)), format="s16", layout="stereo")
        frame.sample_rate, frame.pts = RATE, start
        file.mux(stream.encode(frame))
    file.mux(stream.encode(None))


def decode(data: bytes) -> np.ndarray:
    """Any sound file as float stereo at 44.1 kHz."""

    import av

    parts = []
    with av.open(io.BytesIO(data)) as file:
        change = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        for frame in file.decode(audio=0):
            parts += [one.to_ndarray() for one in change.resample(frame)]
        parts += [one.to_ndarray() for one in change.resample(None)]
    if not parts:
        raise CreationProblem("The sound came back empty. Please try again.")
    return np.concatenate(parts, axis=1).reshape(-1, 2).astype(np.float32) / 32768


# ------------------------------------------------------------
# Speech
# ------------------------------------------------------------

def _split(text: str) -> list[str]:
    parts, now = [], ""
    for sentence in re.split(r"(?<=[.!?。！？।\n])\s+", text.strip()):
        if now and len(now) + len(sentence) > PART_LENGTH:
            parts.append(now)
            now = ""
        now = f"{now} {sentence}".strip()
    return parts + [now] if now else parts


def _google(job: Job, text: str, voice: str) -> np.ndarray | None:
    from google.genai import types

    from attachments.library import _get_client

    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
        http_options=types.HttpOptions(timeout=180_000),
    )
    for model in SPEECH_MODELS:
        job.check()
        try:
            reply = _get_client().models.generate_content(model=model, contents=text, config=config)
            made = reply.candidates[0].content.parts[0].inline_data
            if made.data[:4] == b"RIFF":
                return decode(made.data)
            # Older models send bare samples and name their rate.
            rate = int((re.search(r"rate=(\d+)", made.mime_type or "") or [0, 24000])[1])
            out = io.BytesIO()
            with wave.open(out, "wb") as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(rate)
                file.writeframes(made.data)
            return decode(out.getvalue())
        except Exception as error:
            print(f"[CREATE] {model} can't speak: {type(error).__name__} {getattr(error, 'code', '')}")
    return None


def _offline(text: str) -> np.ndarray:
    global _piper

    if sum(character.isalpha() and ord(character) > 0x24F for character in text) > len(text) / 10:
        raise CreationProblem("Google's voices aren't available right now, and my own voice only speaks English.")
    with _piper_lock:
        if _piper is None:
            if not PIPER.is_file():
                raise CreationProblem("I have no voice to record that with right now. Please try again later.")
            from piper import PiperVoice

            _piper = PiperVoice.load(str(PIPER))
        out = io.BytesIO()
        with wave.open(out, "wb") as file:
            _piper.synthesize_wav(text, file)
    return decode(out.getvalue())


class Speaker:
    """Keeps one voice for a whole file, so it never changes in the middle."""

    def __init__(self, job: Job, voice: str = VOICE):
        self.job, self.voice, self.offline = job, voice, job.stays_local

    def say(self, text: str) -> np.ndarray:
        pieces = []
        for part in _split(text):
            self.job.check()
            made = None if self.offline else _google(self.job, part, self.voice)
            if made is None:
                if not self.offline and pieces:
                    # Starting over sounds better than two different voices.
                    self.offline = True
                    return self.say(text)
                self.offline = True
                made = _offline(part)
            pieces += [made, np.zeros((RATE // 4, 2), np.float32)]
        return np.concatenate(pieces) if pieces else np.zeros((RATE // 4, 2), np.float32)


def say_all(job: Job, lines: list[tuple[str, str]]) -> list[np.ndarray]:
    """Each (voice, text) as sound. Every line falls back together."""

    speakers = {voice: Speaker(job, voice) for voice, _ in lines}
    made = [speakers[voice].say(text) for voice, text in lines]
    if any(one.offline for one in speakers.values()) and not all(one.offline for one in speakers.values()) or (
        len(lines) > 1 and any(one.offline for one in speakers.values()) and not job.stays_local
    ):
        offline = Speaker(job)
        offline.offline = True
        made = [offline.say(text) for _, text in lines]
    if any(one.offline for one in speakers.values()):
        job.note("I used my own offline voice for it.")
    return made


def make_speech(job: Job, ending: str) -> tuple[bytes, str]:
    def check(data):
        lines = [(OTHER_VOICE if line.get("speaker") == 2 else VOICE, str(line["text"]).strip()) for line in data["lines"]]
        lines = [line for line in lines if line[1]]
        if not lines:
            raise ValueError("nothing to say")
        return str(data.get("title") or ""), lines

    title, lines = ask_json(
        job, 'Write what is spoken in the recording the user wants, as {"title": "...", "lines": [{"speaker": 1, "text": "..."}]}. '
        "Use speaker 1 for everything, unless the user wants a conversation or a podcast with two people: then use 1 and 2. "
        "Write only words to be spoken, without headings, sound effects or stage directions. If the user gives the exact "
        "words, or something that already exists, keep them word for word. A podcast lasts about 3 minutes, which is 450 "
        "words, unless the user says otherwise.", check,
    )
    # One request per turn of the same speaker.
    joined: list[tuple[str, str]] = []
    for voice, text in lines:
        if joined and joined[-1][0] == voice:
            joined[-1] = voice, joined[-1][1] + "\n" + text
        else:
            joined.append((voice, text))
    return encode(np.concatenate(say_all(job, joined)), ending), title


# ------------------------------------------------------------
# Music, played by a small synthesizer
# ------------------------------------------------------------

INSTRUMENTS = ("piano", "organ", "strings", "pad", "bass", "guitar", "bell", "flute", "lead")
DRUMS = ("kick", "snare", "hat", "clap")
MAX_SECONDS = 300

_MUSIC = (
    'Compose an instrumental piece, as {"title": "...", "bpm": 96, "beats_per_bar": 4, "patterns": {"A": {"bars": 4, "tracks": '
    '[{"instrument": "piano", "volume": 0.8, "notes": [[beat, pitch, length, loudness], ...]}, {"instrument": "drums", '
    '"volume": 0.7, "notes": [[0, "kick", 1, 1], [1, "snare", 1, 0.8]]}]}}, "order": ["A", "B", "A"]}. '
    "beat counts from 0 at the start of the pattern, pitch is a MIDI number (60 is middle C), length is in beats, and loudness "
    "goes from 0 to 1. Instruments: " + ", ".join(INSTRUMENTS) + ", and drums with " + ", ".join(DRUMS) + ". Write music that "
    "someone would enjoy: a memorable melody in the middle with phrases and rests, a clear key and chord progression, a bass that "
    "follows the chords, and harmony that leaves room for the melody. Vary loudness and rhythm. Use 2 to 4 different "
    "patterns of 4 or 8 bars, and repeat them in order with a beginning, a high point and an ending. It lasts about "
    "{seconds} seconds."
)


def _check_music(data: dict) -> dict:
    bpm = max(40.0, min(220.0, float(data["bpm"])))
    beats = max(2, min(12, int(data.get("beats_per_bar") or 4)))
    patterns = {}
    for name, pattern in data["patterns"].items():
        tracks = []
        for track in pattern["tracks"]:
            instrument = str(track["instrument"]).lower()
            notes = []
            for start, pitch, length, loud in (tuple(note) + (0.8,) * (4 - len(note)) for note in track["notes"]):
                if instrument == "drums":
                    if pitch not in DRUMS:
                        continue
                else:
                    pitch = max(21, min(108, int(pitch)))
                notes.append((max(0.0, float(start)), pitch, max(0.05, min(32.0, float(length))), max(0.0, min(1.0, float(loud)))))
            if instrument != "drums" and instrument not in INSTRUMENTS:
                instrument = "piano"
            tracks.append((instrument, max(0.0, min(1.0, float(track.get("volume", 0.8)))), notes))
        patterns[str(name)] = max(1, min(32, int(pattern["bars"]))), tracks
    order = [str(name) for name in data["order"] if str(name) in patterns]
    if not any(notes for name in order for _, _, notes in patterns[name][1]):
        raise ValueError("no notes")
    return {"title": str(data.get("title") or ""), "bpm": bpm, "beats": beats, "patterns": patterns, "order": order}


def _tone(instrument: str, pitch: int, seconds: float) -> np.ndarray:
    frequency = 440 * 2 ** ((pitch - 69) / 12)
    release = {"piano": 0.25, "strings": 0.5, "pad": 0.9, "bell": 1.5, "guitar": 0.3}.get(instrument, 0.12)
    length = int((seconds + release) * RATE)
    time = np.arange(length) / RATE
    wave_ = np.zeros(length)

    def add(harmonics, decay=0.0, detune=0.0):
        for number, loud in harmonics:
            if frequency * number < 16_000:
                turn = 2 * np.pi * frequency * number * (1 + detune) * time
                wave_[:] += loud * np.sin(turn) * (np.exp(-time * decay * (0.6 + 0.4 * number)) if decay else 1)

    if instrument == "piano":
        add([(1, 1), (2, 0.45), (3, 0.25), (4, 0.14), (5, 0.08), (6, 0.05)], 1.2 + frequency / 500)
        add([(1, 0.3)], 1.2 + frequency / 500, 0.0015)
        attack = 0.004
    elif instrument == "guitar":
        add([(n, 1 / n ** 1.3 * abs(np.sin(n * np.pi * 0.22)) * 1.6) for n in range(1, 11)], 2.0 + frequency / 400)
        attack = 0.003
    elif instrument == "bell":
        add([(1, 1), (2.76, 0.5), (5.4, 0.25), (8.93, 0.1)], 1.6)
        attack = 0.002
    elif instrument == "bass":
        add([(1, 1), (2, 0.45), (3, 0.2), (4, 0.08)], 0.7)
        attack = 0.008
    elif instrument == "organ":
        add([(0.5, 0.35), (1, 1), (2, 0.5), (3, 0.3), (4, 0.2), (6, 0.1)])
        wave_ *= 0.55
        attack = 0.02
    elif instrument in ("strings", "pad"):
        soft = 1.5 if instrument == "strings" else 2.2
        for detune in (-0.004, 0, 0.0045):
            add([(n, 0.4 / n ** soft) for n in range(1, 9)], detune=detune)
        attack = 0.15 if instrument == "strings" else 0.5
    elif instrument == "flute":
        turn = 2 * np.pi * frequency * time + 0.06 * np.sin(2 * np.pi * 5 * time) * np.minimum(1, time * 3)
        wave_ += np.sin(turn) + 0.18 * np.sin(2 * turn) + 0.05 * np.sin(3 * turn)
        wave_ *= 0.8
        attack = 0.05
    else:
        add([(n, 0.7 / n) for n in range(1, 13, 2)])
        attack = 0.01
    shape = np.minimum(1, time / min(attack, max(seconds, 0.02)))
    shape *= np.clip((seconds + release - time) / release, 0, 1) ** 1.5
    return wave_ * shape * 0.25


def _drum(name: str) -> np.ndarray:
    noise = np.random.default_rng(7)
    if name == "kick":
        time = np.arange(int(0.35 * RATE)) / RATE
        return np.sin(2 * np.pi * (48 * time + 9 * (1 - np.exp(-time * 28)) / 2.2)) * np.exp(-time * 11) * 0.9
    time = np.arange(int((0.07 if name == "hat" else 0.22) * RATE)) / RATE
    hiss = noise.uniform(-1, 1, len(time))
    if name == "hat":
        return np.diff(hiss, prepend=0) * np.exp(-time * 70) * 0.22
    if name == "clap":
        return np.diff(hiss, prepend=0) * np.exp(-time * 24) * (1 + np.sign(np.sin(2 * np.pi * 45 * time)) * (time < 0.04)) * 0.3
    return (hiss * np.exp(-time * 22) * 0.35) + np.sin(2 * np.pi * 185 * time) * np.exp(-time * 26) * 0.35


def play(score: dict, stopped=lambda: False) -> np.ndarray:
    beat = 60 / score["bpm"]
    order, total = [], 0.0
    for name in score["order"]:
        long = score["patterns"][name][0] * score["beats"] * beat
        if order and total + long > MAX_SECONDS:
            break
        order.append((name, total))
        total += long
    mix = np.zeros((int((total + 3) * RATE), 2), np.float32)
    places = {"bass": 0.5, "piano": 0.42, "guitar": 0.65, "strings": 0.35, "pad": 0.55, "organ": 0.4, "bell": 0.7,
              "flute": 0.56, "lead": 0.46, "drums": 0.5}
    tones: dict = {}
    for name, begin in order:
        bars, tracks = score["patterns"][name]
        for instrument, volume, notes in tracks:
            if stopped():
                return mix
            right = places[instrument]
            for start, pitch, length, loud in notes:
                if start >= bars * score["beats"]:
                    continue
                key = (instrument, pitch, round(length * beat, 3))
                if key not in tones:
                    tones[key] = (_drum(pitch) if instrument == "drums" else _tone(instrument, pitch, length * beat)).astype(np.float32)
                tone = tones[key]
                at = int((begin + start * beat) * RATE)
                tone = tone[:len(mix) - at]
                loudness = volume * (0.25 + 0.75 * loud)
                mix[at:at + len(tone), 0] += tone * loudness * np.sqrt(1 - right)
                mix[at:at + len(tone), 1] += tone * loudness * np.sqrt(right)
    # A little room around it.
    dry = mix.copy()
    for delay, loud in ((0.031, 0.16), (0.047, 0.13), (0.083, 0.1), (0.131, 0.07), (0.211, 0.05)):
        step = int(delay * RATE)
        mix[step:] += dry[:-step, ::-1] * loud
    return finish(mix)


def finish(mix: np.ndarray, loudness: float = 0.16) -> np.ndarray:
    """An even loudness without harsh peaks."""

    level = float(np.sqrt(np.mean(mix ** 2)))
    if level:
        mix = np.tanh(mix * (loudness / level)) * 0.95
    fade = min(len(mix), RATE // 2)
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return mix.astype(np.float32)


def length_in(request: str, usual: int) -> int:
    """The length in seconds the user asked for."""

    numbers = {"one": 1, "a": 1, "two": 2, "three": 3, "four": 4, "five": 5, "half a": 0.5}
    found = re.search(r"\b(\d+(?:\.\d+)?|half a|one|a|two|three|four|five)[ -]?(seconds?|secs?|minutes?|mins?)\b", request, re.I)
    if not found:
        return usual
    amount = numbers.get(found[1].lower()) or float(found[1])
    return max(3, min(MAX_SECONDS, round(amount * (60 if found[2].lower().startswith("m") else 1))))


def compose(job: Job, about: str, seconds: int) -> tuple[np.ndarray, str]:
    score = ask_json(job, _MUSIC.replace("{seconds}", str(seconds)), _check_music, about)
    return play(score, job.cancelled), score["title"]


def make_music(job: Job, ending: str) -> tuple[bytes, str]:
    made = paid(job, PAID_MUSIC_MODELS, job.request, "output_audio", seconds=300)
    if made:
        return (made if ending == "mp3" and made[:4] != b"RIFF" else encode(decode(made), ending)), ""
    sound, title = compose(job, job.request, length_in(job.request, 60))
    job.check()
    if re.search(r"\b(?:songs?|lyrics|sing\w*|vocals?|rap|lullab\w+|jingle)\b", job.request, re.I):
        job.note("It's instrumental: singing needs Google's paid music model.")
    return encode(sound, ending), title
