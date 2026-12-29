"""What April knows about the user's life: plans, people, preferences, and past talks.

Kept in the user's own folder, never in the project, because the project is
shared on GitHub. ``memory.learner`` fills it, and ``memory.checkins`` picks
what April asks about.
"""

from __future__ import annotations

import json
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from config.gmail_accounts import _config_root, replace_file
from config.groq_keys import hide_groq_keys

KINDS = ("plan", "goal", "person", "preference", "fact")
MAX_MEMORIES = 500
MAX_DAYS = 365
MAX_TURNS = 60
# A reply this long after a question still counts as its answer.
ANSWER_TIME = timedelta(minutes=15)
CONTEXT_CHARS = 3500

_lock = threading.RLock()

_SECRET = re.compile(
    r"\b(?:passwords?|passcodes?|passphrases?|pin (?:code|number|is)|api[ -]?keys?|access tokens?|secret keys?|"
    r"cvv|cvc|card numbers?|one[- ]time codes?|otp|verification codes?|recovery codes?|seed phrases?|"
    r"social security|passport numbers?|aadhaar)\b|"
    r"\b(?:gsk_|sk-|ghp_|AIza)[\w-]{8,}|(?:\d[ -]?){12,}",
    re.IGNORECASE,
)
_DAY_NAME = re.compile(
    r"\b(?:today|tonight|tomorrow|yesterday|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b|\d", re.IGNORECASE,
)
_COMMON = frozenset(
    "a about am an and any anything are as at be been but by can could did do does for from get go going had has have "
    "he her him his how i if in is it its just know like me my not of on or our out please remember said say she should "
    "so some tell than that the their them then there they thing this to today tomorrow up us user want was we were "
    "what when where which who why will with would yes you your yesterday april jarvis talk talked".split()
)


def store_path() -> Path:
    return _config_root() / "personal_memory.json"


def _empty() -> dict:
    return {
        "learning": True, "asking": True, "next_id": 1, "erased": 0,
        "memories": [], "days": {}, "turns": [], "questions": [], "last_question": None,
        "small_talk_at": None,
    }


def _load() -> dict:
    path = store_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except FileNotFoundError:
        return _empty()
    except ValueError:
        # Kept, so that a damaged file can still be rescued by hand.
        replace_file(path, path.with_suffix(".damaged"))
        print("[MEMORY] The personal memory file was damaged. It was set aside and a new one started.")
        return _empty()
    empty = _empty()
    return empty | {
        key: value for key, value in data.items()
        if key not in empty or empty[key] is None or isinstance(value, type(empty[key]))
    }


def _save(data: dict) -> None:
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    replace_file(temporary, path)


def has_secret(text: str) -> bool:
    return hide_groq_keys(text) != text or _SECRET.search(text) is not None


def words(text: str) -> set[str]:
    """The words that say what a sentence is about."""

    found = re.findall(r"[^\W_]+", str(text).lower().replace("’", "'").replace("'s", ""))
    return {word[:-1] if len(word) > 3 and word.endswith("s") else word for word in found if word not in _COMMON}


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


# ------------------------------------------------------------
# Settings
# ------------------------------------------------------------

def settings() -> dict:
    with _lock:
        data = _load()
    return {"learning": data["learning"], "asking": data["asking"]}


def set_learning(on: bool) -> None:
    with _lock:
        data = _load()
        data["learning"] = on
        if not on:
            data["turns"] = []
            data["erased"] += 1
        _save(data)


def set_asking(on: bool) -> None:
    with _lock:
        data = _load()
        data["asking"] = on
        _save(data)


# ------------------------------------------------------------
# Conversation waiting to be learned from
# ------------------------------------------------------------

def record(message: str, reply: str | None, now: datetime | None = None) -> None:
    """Keep one turn of ordinary conversation for the learner. Never raises."""

    now = now or datetime.now()
    try:
        with _lock:
            data = _load()
            asked = _open_question(data, now)
            data["last_question"] = None
            if data["learning"] and not has_secret(message):
                reply = str(reply or "")
                data["turns"].append({
                    "at": now.isoformat(timespec="seconds"),
                    "user": str(message)[:1000],
                    "april": "" if has_secret(reply) else reply[:300],
                    "asked": asked,
                })
                data["turns"] = data["turns"][-MAX_TURNS:]
            elif not asked:
                return
            _save(data)
    except Exception as error:
        print(f"[MEMORY] Could not keep that conversation: {type(error).__name__}")


def waiting() -> dict:
    """What the learner needs: the turns, and a number that changes when memories are erased."""

    with _lock:
        data = _load()
    return {"turns": data["turns"], "memories": data["memories"], "erased": data["erased"], "days": data["days"]}


def drop_turns(count: int, erased: int) -> None:
    with _lock:
        data = _load()
        if data["erased"] == erased:
            data["turns"] = data["turns"][count:]
            _save(data)


# ------------------------------------------------------------
# Changing memories
# ------------------------------------------------------------

def _clean(item, now: datetime) -> dict | None:
    """The usable fields of a memory the AI wrote, or None."""

    if not isinstance(item, dict):
        return None
    text = " ".join(str(item.get("text") or "").split())[:300]
    if not text or has_secret(text):
        return None
    kind = item.get("kind") if item.get("kind") in KINDS else "fact"
    about = _day(item.get("date"))
    question = " ".join(str(item.get("question") or "").split())[:200]
    if not question.endswith("?") or has_secret(question):
        question = ""
    if about:
        # "Tomorrow" would mean another day by the time this is read again.
        text = re.sub(r"\b(?:today|tonight|tomorrow)\b", f"on {about.isoformat()}", text, flags=re.IGNORECASE)
    if about and kind == "plan" and not question:
        plan = re.match(r"The user (?:has|have|is having|will have|has got) (?:an?|their|the) ([^,.;]+)", text)
        name = re.split(r"\s+(?:on|at|in|this|next|with|and|to)\b", plan[1])[0] if plan else ""
        if name and not _DAY_NAME.search(name):
            question = f"How did your {name} go?"
    before = " ".join(str(item.get("before") or "").split())[:200]
    if not before.endswith("?") or has_secret(before) or _DAY_NAME.search(before):
        before = ""
    if not before:
        # The AI often leaves it out: "How did your meeting go?" says enough.
        plan = re.fullmatch(r"How (?:did|was|were) ((?:your|the) .+?)(?: go)?\?", question)
        before = f"Are you ready for {plan[1]}?" if plan and not _DAY_NAME.search(plan[1]) else ""
    if about is None or kind != "plan":
        before = ""
    ask_on = _day(item.get("ask_on"))
    if question:
        # "How did it go?" makes no sense before it happened.
        earliest = max(about, now.date()) if about else now.date()
        ask_on = max(ask_on or earliest, earliest + timedelta(days=1))
    return {
        "text": text, "kind": kind, "date": about.isoformat() if about else None,
        "before": before, "question": question, "ask_on": ask_on.isoformat() if question else None,
        "sensitive": item.get("sensitive") is not False,
    }


def learn(answer: dict, shown: set[int], count: int, erased: int, now: datetime | None = None) -> bool:
    """Save what the AI found in the first ``count`` turns.

    ``shown`` are the memories the AI saw, so it can't change others.
    Nothing is saved if the user erased or forgot something meanwhile.
    """

    now = now or datetime.now()

    def items(name):
        value = answer.get(name)
        return value if isinstance(value, list) else []

    def ids(name):
        return {value for value in items(name) if isinstance(value, int) and value in shown}

    with _lock:
        data = _load()
        if data["erased"] != erased or not data["learning"]:
            return False
        by_id = {memory["id"]: memory for memory in data["memories"]}
        for item in items("update"):
            memory = by_id.get(item.get("id")) if isinstance(item, dict) and item.get("id") in shown else None
            fields = _clean({**memory, **item}, now) if memory else None
            if fields:
                if fields["question"] != memory["question"]:
                    memory["times_asked"], memory["asked_at"] = 0, None
                if fields["date"] != memory["date"]:
                    memory["before_asked"] = False
                memory.update(fields, open=True)
        for number in ids("close"):
            if number in by_id:
                by_id[number]["open"] = False
        for number in ids("asked"):
            if number in by_id:
                _count_question(data, by_id[number], now)
        known = {frozenset(words(memory["text"])) for memory in data["memories"]}
        for item in items("add")[:10]:
            fields = _clean(item, now)
            if fields is None or frozenset(words(fields["text"])) in known:
                continue
            known.add(frozenset(words(fields["text"])))
            data["memories"].append({
                "id": data["next_id"], **fields, "said_at": now.isoformat(timespec="seconds"),
                "times_asked": 0, "asked_at": None, "open": True,
            })
            data["next_id"] += 1
        # The oldest go first, and finished ones before open ones.
        extra = len(data["memories"]) - MAX_MEMORIES
        if extra > 0:
            gone = {id(memory) for memory in sorted(data["memories"], key=lambda memory: memory["open"])[:extra]}
            data["memories"] = [memory for memory in data["memories"] if id(memory) not in gone]

        summary = " ".join(str(answer.get("summary") or "").split())[:700]
        if summary and not has_secret(summary):
            day = data["turns"][count - 1]["at"][:10] if 0 < count <= len(data["turns"]) else now.date().isoformat()
            data["days"][day] = summary
            data["days"] = dict(sorted(data["days"].items())[-MAX_DAYS:])
        data["turns"] = data["turns"][count:]
        _save(data)
    return True


def forget(target: str) -> int:
    """Forget everything that mentions all the words of ``target``. Returns how many memories went."""

    wanted = words(target)
    if not wanted:
        return 0

    def keep(text):
        return not wanted <= words(text)

    with _lock:
        data = _load()
        before = len(data["memories"]) + len(data["days"]) + len(data["turns"])
        left = [memory for memory in data["memories"] if keep(memory["text"])]
        gone = len(data["memories"]) - len(left)
        days = {day: text for day, text in data["days"].items() if keep(text)}
        # Otherwise the learner would bring it straight back.
        turns = [turn for turn in data["turns"] if keep(f"{turn['user']} {turn.get('april', '')}")]
        if len(left) + len(days) + len(turns) == before:
            return 0
        gone = gone or 1
        data.update(memories=left, days=days, turns=turns, last_question=None)
        data["erased"] += 1
        _save(data)
    return gone


def erase() -> None:
    """Forget everything, but keep the settings."""

    with _lock:
        data = _load()
        _save(_empty() | {
            "learning": data["learning"], "asking": data["asking"],
            "next_id": data["next_id"], "erased": data["erased"] + 1,
        })


# ------------------------------------------------------------
# Questions
# ------------------------------------------------------------

def _count_question(data: dict, memory: dict, now: datetime) -> None:
    memory["times_asked"] = memory.get("times_asked", 0) + 1
    memory["asked_at"] = now.isoformat(timespec="seconds")
    data["questions"] = (data["questions"] + [memory["asked_at"]])[-20:]


def due_questions(data: dict, now: datetime) -> list[dict]:
    """What April could ask about now, best first."""

    today = now.date()
    found = []
    for memory in data["memories"]:
        ask_on = _day(memory.get("ask_on"))
        if not (memory.get("open") and memory.get("question") and ask_on) or memory.get("sensitive", True):
            continue
        asked = _day(memory["asked_at"]) if memory.get("asked_at") else None
        if (
            ask_on <= today <= ask_on + timedelta(days=21)
            and memory.get("times_asked", 0) < 2
            and (asked is None or today - asked >= timedelta(days=3))
        ):
            found.append(memory)
    # Something that just happened is more interesting than an old goal.
    return sorted(found, key=lambda memory: (memory.get("date") is not None, memory["ask_on"]), reverse=True)


def coming_up(data: dict, now: datetime) -> list[tuple[dict, str]]:
    """Plans for today and the next two days that April hasn't brought up, with what to ask."""

    found = []
    for memory in data["memories"]:
        about = _day(memory.get("date"))
        if (
            about is None or not memory.get("open") or not memory.get("before") or memory.get("before_asked")
            or memory.get("sensitive", True) or not 0 <= (about - now.date()).days <= 2
        ):
            continue
        # Added here, because "tomorrow" was a different day when it was saved.
        when = ("today", "tomorrow", f"on {about:%A}")[(about - now.date()).days]
        found.append((memory, f"{memory['before'].rstrip('? ')} {when}?"))
    return sorted(found, key=lambda pair: pair[0]["date"])


def _next_question(data: dict, now: datetime, gap: timedelta, daily: int | None) -> tuple[dict, str] | None:
    times = [datetime.fromisoformat(value) for value in data["questions"]]
    if (
        not data["asking"]
        or any(now - time < gap for time in times)
        or (daily is not None and sum(time.date() == now.date() for time in times) >= daily)
    ):
        return None
    for memory in due_questions(data, now):
        return memory, memory["question"]
    return next(iter(coming_up(data, now)), None)


def has_question(now: datetime, gap: timedelta, daily: int | None = None) -> bool:
    with _lock:
        return _next_question(_load(), now, gap, daily) is not None


def take_question(now: datetime, gap: timedelta, daily: int | None = None) -> str | None:
    """The best question to ask now, noted as asked. None if there is none or it's too soon."""

    with _lock:
        data = _load()
        found = _next_question(data, now, gap, daily)
        if found is None:
            return None
        memory, text = found
        at = now.isoformat(timespec="seconds")
        if text == memory["question"]:
            _count_question(data, memory, now)
        else:
            memory["before_asked"] = True
            data["questions"] = (data["questions"] + [at])[-20:]
        data["last_question"] = {"id": memory["id"], "text": text, "at": at}
        _save(data)
        return text


def take_small_talk(now: datetime, gap: timedelta) -> str | None:
    """A question that needs no memory, for when there is nothing special to ask."""

    with _lock:
        data = _load()
        last = data["small_talk_at"]
        if not data["asking"] or (last and now - datetime.fromisoformat(last) < gap):
            return None
        if 5 <= now.hour < 12:
            text = "What are you up to today?"
        elif 12 <= now.hour < 17:
            text = "How's your day going?"
        else:
            text = "How was your day?"
        data["small_talk_at"] = now.isoformat(timespec="seconds")
        data["last_question"] = {"id": None, "text": text, "at": data["small_talk_at"]}
        _save(data)
        return text


def _open_question(data: dict, now: datetime) -> dict | None:
    question = data["last_question"]
    if not isinstance(question, dict) or now - datetime.fromisoformat(question["at"]) > ANSWER_TIME:
        return None
    return {"id": question["id"], "text": question["text"]}


# ------------------------------------------------------------
# What the AI is told
# ------------------------------------------------------------

def _describe(memory: dict) -> str:
    about = _day(memory.get("date"))
    when = f" (date: {about:%A} {about.isoformat()})" if about else ""
    said = f" [said {str(memory.get('said_at'))[:10]}{'' if memory.get('open') else ', finished'}]"
    return f"- {memory['text']}{when}{said}"


def related(memories: list[dict], text: str) -> list[dict]:
    """Best match first; those with nothing in common are left out."""

    wanted = words(text)
    scored = [(len(wanted & words(memory["text"])), memory) for memory in memories]
    return [memory for score, memory in sorted(scored, key=lambda pair: -pair[0]) if score]


def context(message: str = "", now: datetime | None = None, everything: bool = False) -> str:
    """What April should know for this message. Never raises."""

    now = now or datetime.now()
    lines = [f"NOW: {now:%A}, {now:%Y-%m-%d %H:%M}"]
    try:
        with _lock:
            data = _load()
        asked = _open_question(data, now)
        if asked:
            lines += ["", f"YOU JUST ASKED THE USER: {asked['text']}", "This message may be the answer to it."]

        today = now.date()
        still_open = [memory for memory in data["memories"] if memory.get("open")]
        soon = sorted(
            (memory for memory in still_open
             if (day := _day(memory.get("date"))) and today <= day <= today + timedelta(days=14)),
            key=lambda memory: memory["date"],
        )
        recent = [memory for memory in reversed(still_open) if memory not in soon]
        picked, seen = [], set()
        for memory in related(data["memories"], message)[:8] + soon[:6] + recent[:60 if everything else 10]:
            if memory["id"] not in seen:
                seen.add(memory["id"])
                picked.append(_describe(memory))
        if picked:
            lines += ["", "WHAT THE USER TOLD YOU IN EARLIER CONVERSATIONS:"] + picked

        days = sorted(data["days"].items(), reverse=True)
        wanted = words(message)
        shown = days[:3] + [item for item in days[3:] if wanted & words(item[1]) or item[0] in message][:3]
        if shown:
            lines += ["", "WHAT YOU TALKED ABOUT:"] + [f"- {_day(day):%A} {day}: {text}" for day, text in shown]

        if data["asking"] and not asked:
            topics = due_questions(data, now)[:2]
            if topics:
                lines += ["", "If it fits naturally at the end of a casual answer, you may ask one of these:"]
                lines += [f"- {memory['question']}" for memory in topics]
        elif not data["asking"]:
            lines += ["", "The user doesn't want personal questions. Don't ask any."]
    except Exception as error:
        print(f"[MEMORY] Could not read the personal memory: {type(error).__name__}")
    text = "\n".join(lines)
    limit = CONTEXT_CHARS * (2 if everything else 1)
    return text if len(text) <= limit else text[:limit].rsplit("\n", 1)[0]
