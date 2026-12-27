"""Asking April to list, switch, add or remove Groq keys."""

import math
import re

from config.groq_keys import NORMAL, SPECIAL, pool as shared_pool

ACTIONS = ("list_groq_keys", "select_groq_key", "add_groq_key", "remove_groq_key")

_WORDS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
_ORDINALS = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh "
    "twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth "
    "nineteenth twentieth"
).split()
_NUMBERS = {word: n for words in (_WORDS, _ORDINALS) for n, word in enumerate(words, 1)}
# Speech recognition often writes "key two" as "key to".
_NUMBERS.update({"to": 2, "too": 2, "for": 4})

_KIND = r"(?:(?:groq'?s?|grok'?s?|api|special|normal|regular) )*"
_ORDINAL = rf"(?:{'|'.join(_ORDINALS)}|\d+(?:st|nd|rd|th)|next)"
_NUMBER = rf"(?:{'|'.join(sorted(_NUMBERS, key=len, reverse=True))}|\d+(?:st|nd|rd|th)?|next)"
_OF = r"(?:(?:my|the|your) )?"
_SWITCH = r"(?:switch|change|use|select|activate|go|move|swap|start using)(?: over| back)?"

_WHICH_KEY = (
    rf"{_OF}{_KIND}key (?:number |no )?(?P<a>{_NUMBER})",
    rf"{_OF}{_KIND}(?P<b>{_ORDINAL}) {_KIND}key",
)
_SELECT = [
    re.compile(rf"{_SWITCH} (?:to )?{which}") for which in _WHICH_KEY
] + [
    re.compile(
        rf"{_SWITCH} {_OF}{_KIND}key to {_OF}{_KIND}(?:key )?(?:number |no )?"
        rf"(?P<a>{_NUMBER})(?: {_KIND}(?:one|key))?"
    ),
]
_SWITCH_ONLY = re.compile(rf"(?:switch|change|swap) {_OF}(?=.*(?:groq|grok|api)){_KIND}keys?")
_REMOVE = [re.compile(rf"(?:remove|delete|forget) {which}") for which in _WHICH_KEY]
_LIST = re.compile(
    rf"(?:list|show|tell)(?: me)?(?: all)?(?: of)? {_OF}{_KIND}keys|"
    rf"(?:which|what) {_KIND}key (?:are you|am i|is|are we)\b.*|"
    rf"(?:what|which) (?:is|are) (?:my|your|the (?:active|current)) (?:(?:active|current) )?{_KIND}keys?|"
    rf"how many {_KIND}keys (?:do|are|have)\b.*|{_KIND}keys? status"
)
_ADD = re.compile(rf"(?:add|save|store) (?:(?:a|an|another|new|this|my|the) )*{_KIND}key\b.*", re.S)
_POLITE = re.compile(
    r"^(?:(?:hey|ok|okay|april|jarvis|please|now|can you|could you|will you|would you|"
    r"i want you to|i want to|let's|lets) )+|(?: (?:please|now|instead|april|jarvis))+$"
)
_KEY = re.compile(r"\bgsk_\w{8,}")


def parse_command(message):
    """Return {"action", "arguments"}, or None if this isn't about Groq keys."""

    said = re.sub(r"[^\w\s']", " ", _KEY.sub(" ", str(message)).lower())
    said = _POLITE.sub("", re.sub(r"\s+", " ", said).strip())
    group = SPECIAL if re.search(r"\bspecial\b", said) else NORMAL
    secret = _KEY.search(str(message))

    # Anything containing a key stops here, so it never reaches the AI.
    if (secret and not re.match(r"(?:remove|delete|forget)\b", said)) or (
        _ADD.fullmatch(said) and re.search(r"\b(?:groq|grok)\b", said)
    ):
        return _command(
            "add_groq_key", key=secret.group() if secret else "", group=group
        )
    if _LIST.fullmatch(said):
        return _command("list_groq_keys")

    for action, patterns in (("select_groq_key", _SELECT), ("remove_groq_key", _REMOVE)):
        for pattern in patterns:
            match = pattern.fullmatch(said)
            if match:
                found = match.groupdict()
                number = _number(found.get("a") or found.get("b"))
                if number == "next" and action == "remove_groq_key":
                    return None
                return _command(action, number=number, group=group)
    if _SWITCH_ONLY.fullmatch(said):
        return _command("select_groq_key", number="next", group=group)
    return None


def _command(action, **arguments):
    return {"action": action, "arguments": arguments}


def _number(word):
    if word == "next":
        return word
    return _NUMBERS.get(word) or int(re.match(r"\d+", word).group())


def is_groq_key_action(action):
    return action in ACTIONS


def handle_groq_key_action(action, arguments, providers, pool=None):
    """Do it and return what April says. Never includes a key."""

    pool = pool or shared_pool
    arguments = arguments if isinstance(arguments, dict) else {}
    group = arguments.get("group", NORMAL)
    groq = providers.providers["groq"]
    model = groq.model_for(group)
    kind = "special key" if group == SPECIAL else "key"

    if action == "list_groq_keys":
        return _describe(pool, groq, providers)

    if action == "add_groq_key":
        if not arguments.get("key"):
            return (
                "Type the key in the chat after 'add groq key', or put it in the "
                ".env file. Don't say it out loud."
            )
        try:
            key = pool.add(arguments["key"], group)
        except ValueError as error:
            return str(error)
        return f"Added as Groq {kind} {key.number}."

    keys = pool.keys(group)
    if not keys:
        return f"You have no Groq {kind}s yet. Add them to the .env file."

    number = arguments.get("number")
    if number == "next":
        number = pool.active(group).number % len(keys) + 1
    if not isinstance(number, int) or not 1 <= number <= len(keys):
        return f"There is no Groq {kind} {number}. You have {len(keys)}."
    key = keys[number - 1]

    if action == "remove_groq_key":
        try:
            pool.remove(key)
        except ValueError as error:
            return str(error)
        return f"Groq {kind} {number} was removed."

    rest = pool.rest_seconds(key, model)
    if rest == math.inf:
        return f"Groq rejected {kind} {number}, so I can't use it. Check that it's still valid."
    pool.set_active(key)
    reply = f"Now using Groq {kind} {number} with {_short(model)}"
    reply += " for special tasks." if group == SPECIAL else "."
    if rest:
        reply = (
            f"I selected Groq {kind} {number}, but it has run out for about "
            f"{_duration(rest)}, so I'll use another one."
        )
    return reply + _other_provider(providers)


def _describe(pool, groq, providers):
    parts = []
    for group in (NORMAL, SPECIAL):
        keys = pool.keys(group)
        kind = "special" if group == SPECIAL else "normal"
        if not keys:
            parts.append(f"You have no {kind} Groq keys.")
            continue
        model = groq.model_for(group)
        ready = pool.candidates(group, model)
        parts.append(
            f"You have {len(keys)} {kind} Groq key{'s' * (len(keys) > 1)}. "
            + (
                f"I'm using number {ready[0].number} with {_short(model)}."
                if ready
                else "None can be used right now."
            )
        )
        for key in keys:
            rest = pool.rest_seconds(key, model)
            if rest == math.inf:
                parts.append(f"Groq rejected number {key.number}.")
            elif rest:
                parts.append(f"Number {key.number} has run out for about {_duration(rest)}.")
    return " ".join(parts) + _other_provider(providers)


def _other_provider(providers):
    if providers.manual_mode and providers.get_provider_name().lower() != "groq":
        return (
            f" But you've set me to answer with {providers.get_provider_name()}. "
            "Say 'switch to Groq' to use Groq."
        )
    return ""


def _short(model):
    return model.rsplit("/", 1)[-1]


def _duration(seconds):
    if seconds < 90:
        amount, unit = math.ceil(seconds), "second"
    elif seconds < 5400:
        amount, unit = round(seconds / 60), "minute"
    else:
        amount, unit = round(seconds / 3600), "hour"
    return f"{amount} {unit}{'s' * (amount != 1)}"
