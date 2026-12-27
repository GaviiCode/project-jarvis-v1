"""Decide which questions deserve a special Groq key and the best model.

Simple word rules, so the choice costs no time and no extra AI request.
"""

import re

TASKS = ("hard", "coding", "writing")

_BEST = re.compile(
    r"^\s*(?:please\s+)?(?:use|with|using)\s+(?:your|the)\s+(?:best|strongest|smartest|special)\s+model"
    r"\s*(?:[:,.-]|\bto\b|\band\b|\bfor this\b[:,]?)?\s*(?=\S)",
    re.I,
)

_LANGUAGES = (
    r"python|javascript|typescript|java|c\+\+|c#|rust|golang|php|ruby|kotlin|swift|"
    r"sql|html|css|react|node(?:\.?js)?|bash|powershell|regex"
)
_CODING = re.compile(
    r"```|\btraceback\b|\bstack ?trace\b|\bsyntax ?error\b|\b\w+(?:Error|Exception)\b:|"
    r"\b(?:write|fix|debug|refactor|explain|optimi[sz]e|create|build|make|review|convert|"
    r"test|code|help|finish|need|give)\b.{0,60}"
    rf"(?:\b(?:code|coding|script|function|program|algorithm|sql query|unit tests?|bug)\b|"
    rf"\b(?:{_LANGUAGES})(?!\w))",
    re.I | re.S,
)
_WRITING = re.compile(
    r"\b(?:proofread|rephrase|rewrite|reword|summari[sz]e)\b|"
    r"\b(?:write|draft|compose|edit|improve|create|make|prepare|help)\b.{0,60}"
    r"\b(?:e-?mail|essay|letter|report|article|blog|speech|story|poem|paragraph|resume|cv|"
    r"proposal|summary|application|caption|presentation|review|post)\b",
    re.I | re.S,
)
_HARD = re.compile(
    r"\b(?:in (?:more )?(?:detail|depth)|step by step|thorough(?:ly)?|pros and cons|"
    r"trade-?offs?|advantages and disadvantages|analy[sz]e|analysis|compare|evaluate|"
    r"prove|derive|solve|equation|integral|derivative|probability|theorem|strategy)\b|"
    r"\bexplain\b.{0,20}\b(?:how|why|difference)\b|"
    r"\b(?:make|create|give me|write|build|help me) (?:me )?(?:an? |my )?(?:\w+ ){0,3}plan\b|"
    r"\bplan (?:out|a|an|my)\b",
    re.I | re.S,
)
_LONG = 60  # words


def route(message, tasks=TASKS):
    """Return (message, task). task is None for everyday questions.

    "Use your best model: ..." always counts; those words are then removed.
    """

    asked = _BEST.match(message)
    if asked:
        return message[asked.end():], "best"

    for task, matches in (
        ("coding", _CODING.search(message)),
        ("writing", _WRITING.search(message)),
        ("hard", _HARD.search(message) or len(message.split()) >= _LONG),
    ):
        if matches and task in tasks:
            return message, task
    return message, None
