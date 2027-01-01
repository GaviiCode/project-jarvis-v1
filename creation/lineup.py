"""Football line-ups. The AI picks the players, and they are placed here, so that none is missing or doubled."""

from __future__ import annotations

import re
from html import escape

from creation.writer import Job, ask_json

WIDTH, HEIGHT = 1080, 1440
_SHAPE = re.compile(r"\b\d(?:-\d){2,3}\b")


def wanted(request: str) -> bool:
    return bool(
        re.search(r"\bline[ -]?ups?\b|\bformations?\b|\b(?:starting )?(?:xi|eleven)\b|\bteams?\b|\bsquads?\b", request, re.I)
        and (_SHAPE.search(request) or re.search(r"\b(?:football|soccer|starting (?:xi|eleven))\b", request, re.I))
        and not re.search(r"\b(?:logo|badge|kit|jersey|mascot|american football|nfl)\b", request, re.I)
    )


def _check(data: dict, asked: str = "") -> dict:
    rows = [int(number) for number in re.findall(r"\d+", asked or str(data["formation"]))]
    players = [{"name": " ".join(str(one["name"]).split()), "number": str(one.get("number") or "")[:2],
                "position": str(one.get("position") or "")[:4]} for one in data["players"]]
    if sum(rows) != 10 or not 3 <= len(rows) <= 4 or min(rows) < 1 or max(rows) > 5:
        raise ValueError("not a formation")
    if len(players) != 11 or len({one["name"].lower() for one in players} - {""}) != 11:
        raise ValueError("not eleven different players")
    # Two legends may have worn the same number, but one team can't.
    used = set()
    free = [str(number) for number in range(2, 100) if str(number) not in {one["number"] for one in players}]
    for one in players:
        if one["number"] in used or not one["number"].isdigit():
            one["number"] = free.pop(0)
        used.add(one["number"])
    color = str(data.get("color") or "")
    return {"title": str(data["title"]), "rows": rows, "players": players,
            "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#c8102e"}


def plan(job: Job) -> dict:
    asked = _SHAPE.search(job.request)
    return ask_json(
        job, 'Give the football line-up the user wants, as {"title": "short title", "formation": "4-3-3", "color": "#c8102e", '
        '"players": [{"name": "Alisson", "number": 1, "position": "GK"}]}. Exactly 11 different real players, each in a '
        "position they really play. Order them as goalkeeper, then the defenders, then each further line up to the attack; "
        "within a line from the team's left side to its right side, so the left back is the first defender and the right back "
        "the last. name is the name on the shirt, number is one of theirs, used once, and color is the shirt's. If the user "
        "leaves the choice to you, pick the strongest team you can defend. Keep every player and number the user gives.",
        lambda data: _check(data, asked[0] if asked else ""),
    )


def svg(team: dict) -> str:
    red, green, blue = (int(team["color"][at:at + 2], 16) for at in (1, 3, 5))
    ink = "#111111" if red * 0.3 + green * 0.59 + blue * 0.11 > 150 else "#ffffff"
    parts = [f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#14532d"/>']
    left, top, right, bottom = 60, 190, WIDTH - 60, HEIGHT - 50
    stripe = (bottom - top) / 10
    parts += [f'<rect x="{left}" y="{top + stripe * n:.1f}" width="{right - left}" height="{stripe + 0.5:.1f}" '
              f'fill="{"#2e8b45" if n % 2 else "#2a8040"}"/>' for n in range(10)]
    middle, half = (top + bottom) / 2, WIDTH / 2
    lines = [f'<rect x="{left}" y="{top}" width="{right - left}" height="{bottom - top}"/>',
             f'<path d="M{left} {middle}H{right}"/>', f'<circle cx="{half}" cy="{middle}" r="110"/>']
    for edge, way in ((top, 1), (bottom, -1)):
        lines += [f'<path d="M{half - 250} {edge}v{170 * way}h500v{-170 * way}"/>', f'<path d="M{half - 115} {edge}v{65 * way}h230v{-65 * way}"/>',
                  f'<path d="M{half - 85} {edge + 170 * way}a100 75 0 0 {int(way < 0)} 170 0"/>']
    parts.append(f'<g fill="none" stroke="#ffffff" stroke-opacity=".6" stroke-width="4">{"".join(lines)}</g>')

    shape = "-".join(map(str, team["rows"]))
    title = re.sub(rf"\s*[(\[–:-]*\s*{shape}\s*[)\]]*", " ", team["title"]).strip() or "Line-up"
    size = min(58, 1500 / max(1, len(title)))
    parts.append(f'<text x="{half}" y="92" font-size="{size:.0f}" font-weight="700" fill="#fff" text-anchor="middle">{escape(title)}</text>'
                 f'<text x="{half}" y="150" font-size="38" fill="#d6f5df" text-anchor="middle">{shape}</text>')

    players = iter(team["players"])
    rows = [1, *team["rows"]]
    for line, count in enumerate(rows):
        y = bottom - 145 - line * (bottom - top - 285) / (len(rows) - 1)
        room = (right - left) / count
        for place in range(count):
            player = next(players)
            x = left + room * (place + 0.5)
            # The wings of a line stand a little further forward.
            lift = 34 * abs(place - (count - 1) / 2) / ((count - 1) / 2) if count > 2 else 0
            name = player["name"]
            letters = min(30, (min(room, 300) - 24) / (0.6 * len(name)))
            wide = len(name) * letters * 0.6 + 28
            at = y - lift
            parts.append(
                f'<circle cx="{x:.0f}" cy="{at:.0f}" r="46" fill="{team["color"]}" stroke="#fff" stroke-width="5"/>'
                f'<text x="{x:.0f}" y="{at + 14:.0f}" font-size="40" font-weight="700" fill="{ink}" text-anchor="middle">{escape(player["number"])}</text>'
                f'<rect x="{x - wide / 2:.0f}" y="{at + 56:.0f}" width="{wide:.0f}" height="42" rx="10" fill="#0b2e18" fill-opacity=".88"/>'
                f'<text x="{x:.0f}" y="{at + 87:.0f}" font-size="{letters:.1f}" font-weight="600" fill="#fff" text-anchor="middle">{escape(name)}</text>'
            )
            if player["position"]:
                parts.append(f'<text x="{x:.0f}" y="{at + 122:.0f}" font-size="20" fill="#e3f7e9" text-anchor="middle">{escape(player["position"])}</text>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}">{"".join(parts)}</svg>'
