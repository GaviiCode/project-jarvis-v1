"""Finds, plays and controls YouTube videos in the tab JARVIS has open."""

from __future__ import annotations

import re
import time
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import unquote, urljoin

from automation.browser import site_search_url
from automation.browser_control import BLANK_PAGES, BrowserProblem, _short

HOME = "https://www.youtube.com"
_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}

# How much of what was said must appear in a title or channel name.
GOOD_MATCH = 0.6
SURE_MATCH = 0.8

# Page controls that must not be mistaken for a video with that word in its title.
_CONTROLS = {
    "subscribe", "unsubscribe", "join", "like", "dislike", "share", "save", "download", "comments", "home", "shorts",
    "subscriptions", "history", "filters", "settings", "notifications", "menu", "search", "more", "show more",
    "show less", "sign in", "videos", "playlists", "popular", "latest", "oldest", "skip", "watch later", "library",
    "you", "explore", "create", "live", "posts", "about",
}
_FILLER = {
    "the", "a", "an", "of", "by", "to", "in", "on", "and", "for", "is", "video", "videos", "this", "that", "from",
    "with", "dollar", "dollars", "youtube",
}
_SIZES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}

# Every visible video on the page, in reading order. YouTube renames its CSS
# classes often, so this relies on links and on the card around them.
_VIDEOS_JS = """() => {
    const cards = 'yt-lockup-view-model, ytd-video-renderer, ytd-compact-video-renderer, ytd-grid-video-renderer, '
        + 'ytd-playlist-video-renderer, ytd-playlist-panel-video-renderer, ytm-shorts-lockup-view-model, '
        + 'ytd-reel-item-renderer, ytd-rich-item-renderer';
    const clean = text => (text || '').replace(/\\s+/g, ' ').trim();
    const playing = (location.href.match(/(?:[?&]v=|\\/shorts\\/)([\\w-]{11})/) || [])[1];
    const owner = /^\\/(@|channel\\/|c\\/)/.test(location.pathname) ? document.title.replace(/ - YouTube$/, '') : '';
    const found = new Map();
    for (const link of document.querySelectorAll('a[href*="/watch?v="], a[href*="/shorts/"]')) {
        const id = (link.href.match(/(?:[?&]v=|\\/shorts\\/)([\\w-]{11})/) || [])[1];
        const card = link.closest(cards);
        if (!id || id === playing || found.has(id) || !card || card.closest('ytd-ad-slot-renderer')) continue;
        const box = card.getBoundingClientRect();
        if (!box.width || !box.height) continue;
        const heading = card.querySelector('#video-title, h3, [class*="MetadataViewModelTitle"]');
        const title = clean(heading && (heading.innerText || heading.title));
        if (!title) continue;
        const named = card.querySelector('ytd-channel-name, #byline');
        const lines = card.innerText.split('\\n').map(clean).filter(Boolean);
        let channel = clean(named && named.innerText.trim().split('\\n')[0]);
        if (!channel) {
            const next = lines[lines.indexOf(title) + 1] || '';
            // Without a channel name, the views or the age come next.
            if (!/^[\\d.,]+\\s?[KMB]?(\\s+(views?|watching))?$|\\bago$|^[\\d:]+$/i.test(next)) channel = next;
        }
        const middle = box.top + box.height / 2;
        found.set(id, {
            id, title, channel: channel || owner, short: link.href.includes('/shorts/'),
            // Ordinary videos can have a list in their address too, so go by the badge.
            list: lines.some(line => /^(Mix|\\d+ (videos|lessons|episodes))$/i.test(line)),
            shown: middle > 56 && middle < innerHeight && box.left < innerWidth && box.right > 0,
        });
    }
    return [...found.values()];
}"""

_CHANNELS_JS = """() => [...document.querySelectorAll('a[href*="/@"]')]
    .filter(a => !a.closest('#guide, #guide-content, ytd-mini-guide-renderer') && a.getClientRects().length)
    .map(a => ({name: (a.innerText || '').trim().split('\\n')[0], href: a.getAttribute('href')}))
    .filter(a => a.name)"""

# Runs `body` with p (YouTube's own player) and v (the video element) in scope.
_PLAYER_JS = """(arg) => {
    const ids = location.pathname.startsWith('/shorts') ? ['shorts-player', 'movie_player'] : ['movie_player', 'shorts-player'];
    const p = ids.map(id => document.getElementById(id)).find(e => e && e.offsetWidth && e.getPlayerState);
    const v = p && p.querySelector('video');
    if (!v) return null;
    %s
}"""


def is_youtube(url: str) -> bool:
    match = re.match(r"https?://([^/:?#]+)", str(url or ""), re.IGNORECASE)
    return bool(match) and match.group(1).lower() in _HOSTS


# ------------------------------------------------------------
# Matching what was said to a title
# ------------------------------------------------------------

def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", str(text)).casefold()
    text = re.sub(r"[\u0300-\u036f'’]", "", text)
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    # "$1 million", "1M" and "$1,000,000" are all said the same way.
    text = re.sub(
        r"\b(\d+(?:\.\d+)?)\s*(k|thousand|m|million|b|billion)\b",
        lambda found: str(round(float(found.group(1)) * _SIZES[found.group(2)])), text,
    )
    return re.findall(r"[^\W_]+", text)


def score(said: str, title: str, channel: str = "") -> float:
    """How much of what was said appears in the title or channel, from 0 to 1.

    Speech recognition splits and misspells names, so "mister beast" style near
    misses and "mr beast" for "MrBeast" still count.
    """

    wanted = [word for word in _words(said) if word not in _FILLER] or _words(said)
    present = _words(f"{title} {channel}")
    if not wanted or not present:
        return 0.0
    points = [0.0] * len(wanted)
    for index, word in enumerate(wanted):
        if word in present:
            points[index] = 1.0
        elif not word.isdigit() and len(word) >= 4:
            closest = max(SequenceMatcher(None, word, other).ratio() for other in present)
            points[index] = closest if closest >= 0.8 else 0.0
        # "mr beast" said, "MrBeast" written, or the other way round
        for start, end in ((index, index + 2), (index, index + 3)):
            if end <= len(wanted) and "".join(wanted[start:end]) in present:
                points[start:end] = [1.0] * (end - start)
        if points[index] < 1 and any(
            word == "".join(present[at:at + size]) for size in (2, 3) for at in range(len(present) - size + 1)
        ):
            points[index] = 1.0
    return sum(points) / len(points)


def choose(videos: list[dict], title: str = "", channel: str = "") -> tuple[dict | None, float]:
    """The video that fits best, and how well it fits."""

    def rank(items, said):
        best, best_key = None, (0.0, False)
        for item in items:
            fit = score(said, item["title"], item["channel"]) if said else 1.0
            # A mix, playlist or Short only wins when it fits clearly better.
            fit_here = fit - (0.1 if item.get("list") or item.get("short") else 0)
            # Equal matches keep YouTube's own order, unless one is the exact title.
            exact = bool(said) and "".join(_words(said)) == "".join(_words(item["title"]))
            key = (round(fit_here, 2), exact)
            if key > best_key:
                best, best_key = (item, fit), key
        return best or (None, 0.0)

    if channel:
        theirs = [item for item in videos if score(channel, "", item["channel"]) >= SURE_MATCH]
        # "MrBeast" also fits "MrBeast 2", so the exact name comes first.
        name = "".join(_words(channel))
        exact = [item for item in theirs if "".join(_words(item["channel"])) == name]
        for items in (exact, theirs):
            best, fit = rank(items, title)
            if fit >= GOOD_MATCH:
                return best, fit
        if theirs:
            return rank(theirs, title)
        # "Stand by Me" has no channel in it, and a video about someone may
        # name them only in its title.
        return rank(videos, f"{title} by {channel}".strip())
    return rank(videos, title)


def _on_screen_first(videos: list[dict], title: str, channel: str, enough: float) -> tuple[dict | None, float]:
    """The best match, preferring what is on screen unless something further down fits better."""
    best, fit = choose([item for item in videos if item["shown"]], title, channel)
    other, other_fit = choose(videos, title, channel)
    return (best, fit) if fit >= enough and fit >= other_fit else (other, other_fit)


# ------------------------------------------------------------
# Commands
# ------------------------------------------------------------

def run(controller, arguments: dict) -> str:
    """Do one YouTube command and return the sentence to say."""

    name = str(arguments.get("do") or "")
    job = {"search": _search, "play": _play, "click": _click}.get(name)
    if job:
        return controller._call(lambda: job(controller, arguments))
    job = _PLAYER_COMMANDS.get(name)
    if job is None:
        return "I don't know how to do that on YouTube."

    def on_player():
        page = _youtube_page(controller)
        state = _player(page)
        if state is None:
            raise BrowserProblem(
                "Which video? Say its name, or say play the first video." if name == "resume"
                else "No video is open on YouTube."
            )
        return job(controller, page, state, arguments)

    return controller._call(on_player)


def _youtube_page(controller, start: bool = False):
    """The YouTube tab, brought to the front."""

    page = controller._live_page(start=start)
    controller._pending = None
    if not is_youtube(page.url):
        others = [item for item in controller._context.pages if is_youtube(item.url)]
        if others:
            page = controller._page = others[-1]
        elif not start:
            raise BrowserProblem("YouTube isn't open. Say open YouTube first.")
        elif page.url not in BLANK_PAGES:
            page = controller._new_page()
    page.bring_to_front()
    return page


def _load(controller, page, url: str) -> None:
    controller._choices = []
    try:
        controller._goto(page, url)
    except Exception as error:
        if "Timeout" not in str(error):
            raise BrowserProblem(f"YouTube would not load: {_short(error)}") from None


def _videos(page, wait: float = 0) -> list[dict]:
    """Videos on the page, waiting for the list to stop growing if asked."""

    deadline, before = time.monotonic() + wait, -1
    while True:
        try:
            found = page.evaluate(_VIDEOS_JS)
        except Exception:
            found = []  # The page was still changing.
        if (found and len(found) == before) or time.monotonic() >= deadline:
            return found
        before = len(found)
        page.wait_for_timeout(400)


def _results(controller, page, query: str) -> list[dict]:
    _load(controller, page, site_search_url(HOME, query))
    return _videos(page, 10)


def _search(controller, arguments: dict) -> str:
    query = str(arguments.get("query") or "").strip()
    page = _youtube_page(controller, start=True)
    videos = _results(controller, page, query)
    if not videos:
        return f"I searched YouTube for {query}, but no videos showed up."
    if arguments.get("position"):
        return _open(controller, page, _at(videos, arguments["position"]))
    return f"Here are the YouTube results for {query}."


def _play(controller, arguments: dict) -> str:
    title, channel = str(arguments.get("title") or ""), str(arguments.get("channel") or "")
    page = _youtube_page(controller, start=True)

    if arguments.get("position"):
        return _click(controller, arguments)
    if not title and not channel:
        state = _player(page)
        if state is None:
            raise BrowserProblem("Which video? Say its name, or say play the first video.")
        return _resume(controller, page, state, arguments)
    if arguments.get("latest"):
        return _play_latest(controller, page, channel)

    # What is already on the page wins, when it is clearly what was meant.
    best, fit = _on_screen_first(_videos(page, 1), title, channel, SURE_MATCH)
    if best is None or fit < SURE_MATCH:
        query = f"{title} {channel}".strip()
        videos = _results(controller, page, query)
        if not videos:
            raise BrowserProblem(f"I couldn't find any videos for {query}.")
        best, fit = choose(videos, title, channel)
        if best is None or fit < GOOD_MATCH:
            return "I couldn't find that exactly. " + _open(controller, page, best or videos[0])
    return _open(controller, page, best)


def _play_latest(controller, page, channel: str) -> str:
    if not channel:
        raise BrowserProblem("Whose latest video should I play?")
    videos = _results(controller, page, channel)
    said = "".join(_words(channel))
    handle, best_fit = "", (0.0, 0.0)
    for item in page.evaluate(_CHANNELS_JS):
        found = re.match(r"(?:https?://[^/]+)?/@([^/?#]+)", item["href"])
        if not found:
            continue
        # MKBHD is listed as "Marques Brownlee", so the @name counts too.
        for name in (item["name"], unquote(found.group(1))):
            fit = (score(channel, name), SequenceMatcher(None, said, "".join(_words(name))).ratio())
            if fit > best_fit:
                handle, best_fit = found.group(1), fit
    if best_fit[0] >= SURE_MATCH:
        _load(controller, page, urljoin(HOME, f"/@{handle}/videos"))
        newest = _videos(page, 10)
        if newest:
            return _open(controller, page, newest[0])
    best, _ = choose(videos, "", channel)
    if best is None:
        raise BrowserProblem(f"I couldn't find a channel called {channel}.")
    return f"I couldn't open {channel}'s channel, so this may not be the latest. " + _open(controller, page, best)


def _at(videos: list[dict], position: int) -> dict:
    index = position - 1 if position > 0 else len(videos) + position
    if not 0 <= index < len(videos):
        raise BrowserProblem(f"I can only see {len(videos)} videos here.")
    return videos[index]


def _click(controller, arguments: dict) -> str:
    title, channel = str(arguments.get("title") or ""), str(arguments.get("channel") or "")
    position, video = arguments.get("position"), arguments.get("video")
    page = _youtube_page(controller)

    if position and controller._choices and not channel:
        return controller._click_now("", position)
    videos = _videos(page, 3)
    if position:
        shown = [item for item in videos if item["shown"]] or videos
        if channel:
            shown = [item for item in videos if score(channel, "", item["channel"]) >= SURE_MATCH]
        if not shown:
            raise BrowserProblem("I can't see any videos here." if not channel
                                 else f"I can't see any videos by {channel} here.")
        return _open(controller, page, _at(shown, position))
    if not title and not channel:
        raise BrowserProblem("Which video? Say its name, or say click the first video.")

    said = " by ".join(part for part in (title, channel) if part)
    if not video and title.lower() in _CONTROLS:
        return controller._click_now(title, None)
    best, fit = _on_screen_first(videos, title, channel, GOOD_MATCH)
    if best is not None and fit >= (GOOD_MATCH if video else SURE_MATCH):
        return _open(controller, page, best)
    if video:
        raise BrowserProblem(f"I can't see a video called {said} on this page. Say play {said}, and I'll look for it.")
    return controller._click_now(said, None)


def _open(controller, page, video: dict) -> str:
    """Click a video, make sure it plays, and say which one it is."""

    controller._choices = []
    links = page.locator(f'a[href*="{video["id"]}"]')
    # The title is clicked because a preview can cover the picture.
    link = next(iter(controller._find((
        lambda: page.locator(f'h3 a[href*="{video["id"]}"], a#video-title[href*="{video["id"]}"]'),
        lambda: links,
    ))), None)
    try:
        if link is not None:
            controller._act(page, lambda: link.click(timeout=3000))
    except Exception:
        pass
    if video["id"] not in page.url:
        _load(controller, page, f"{HOME}/{'shorts/' if video['short'] else 'watch?v='}{video['id']}")

    name = video["title"][:90] + (f" by {video['channel'][:40]}" if video["channel"] else "")
    if _start_playing(page):
        return f"Playing {name}."
    return f"I opened {name}, but it hasn't started playing. Say play to try again."


def _start_playing(page, wait: float = 10) -> bool:
    deadline, asked = time.monotonic() + wait, 0.0
    while time.monotonic() < deadline:
        state = _player(page)
        # Just after a click the player can still hold the previous video.
        if state and state["id"] and state["id"] not in page.url:
            state = None
        if state and not state["paused"]:
            return True
        # Give YouTube's own autoplay a moment before asking.
        if state and time.monotonic() - asked > 2:
            if asked:
                _in_player(page, "p.playVideo(); return true;")
            asked = time.monotonic()
        page.wait_for_timeout(300)
    return False


# ------------------------------------------------------------
# Player controls
# ------------------------------------------------------------

def _in_player(page, body: str, argument=None):
    try:
        return page.evaluate(_PLAYER_JS % body, argument)
    except Exception as error:
        if re.search("context was destroyed|navigation", str(error), re.IGNORECASE):
            return None
        raise BrowserProblem(f"YouTube's player didn't respond: {_short(error)}") from None


def _player(page) -> dict | None:
    return _in_player(page, """return {
        paused: v.paused, volume: p.getVolume(), muted: p.isMuted(), rate: p.getPlaybackRate(),
        time: v.currentTime, length: v.duration || 0, ad: p.classList.contains('ad-showing'),
        full: !!document.fullscreenElement, title: (p.getVideoData && p.getVideoData().title) || '',
        channel: (p.getVideoData && p.getVideoData().author) || '',
        id: (p.getVideoData && p.getVideoData().video_id) || '',
    };""")


def _key(page, key: str) -> None:
    """Press a YouTube shortcut, making sure it isn't typed into a box."""
    page.evaluate("() => document.activeElement && document.activeElement.blur()")
    page.keyboard.press(key)


def _pause(controller, page, state, arguments) -> str:
    _in_player(page, "p.pauseVideo();")
    return "Paused."


def _resume(controller, page, state, arguments) -> str:
    if not state["paused"]:
        return "It's already playing."
    _in_player(page, "p.playVideo();")
    return "Playing." if _start_playing(page, 5) else "I couldn't get the video to play."


def _volume(controller, page, state, arguments) -> str:
    level = arguments.get("level")
    if level is None:
        level = (0 if state["muted"] else state["volume"]) + arguments.get("change", 0)
    level = max(0, min(100, int(round(level))))
    _in_player(page, "p.setVolume(arg); if (arg > 0) p.unMute();", level)
    return f"Volume is at {level} percent."


def _mute(controller, page, state, arguments) -> str:
    _in_player(page, "arg ? p.mute() : p.unMute();", bool(arguments.get("on")))
    return "Muted." if arguments.get("on") else "Unmuted."


def _fullscreen(controller, page, state, arguments) -> str:
    wanted = bool(arguments.get("on"))
    done = "The video is full screen." if wanted else "Left full screen."
    if state["full"] == wanted:
        return done
    button = page.locator("#movie_player .ytp-fullscreen-button, #shorts-player .ytp-fullscreen-button")
    # Browsers only allow full screen after a real key press or click.
    for attempt in (lambda: _key(page, "f"), lambda: button.first.click(timeout=2000)):
        try:
            attempt()
        except Exception:
            continue
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            page.wait_for_timeout(100)
            if page.evaluate("() => !!document.fullscreenElement") == wanted:
                return done
    return "YouTube didn't let me change full screen."


def _seek(controller, page, state, arguments) -> str:
    if state["ad"]:
        return "An ad is playing, so I can't move the video yet."
    target = arguments["to"] if "to" in arguments else state["time"] + arguments.get("by", 0)
    target = max(0, min(target, max(0, state["length"] - 1)) if state["length"] else target)
    _in_player(page, "p.seekTo(arg, true);", target)
    if arguments.get("to") == 0:
        return "Playing from the start."
    minutes, seconds = divmod(int(target), 60)
    return f"Now at {minutes}:{seconds:02d}."


def _speed(controller, page, state, arguments) -> str:
    rate = arguments.get("rate") or state["rate"] + arguments.get("change", 0)
    rate = max(0.25, min(2.0, rate))
    _in_player(page, "p.setPlaybackRate(arg);", rate)
    return "Playing at normal speed." if rate == 1 else f"Playing at {rate:g} times speed."


def _captions(controller, page, state, arguments) -> str:
    wanted = bool(arguments.get("on"))
    pressed = """const b = p.querySelector('.ytp-subtitles-button');
        return b && b.offsetWidth !== 0 ? b.getAttribute('aria-pressed') : null;"""
    now = _in_player(page, pressed)
    if now is None:
        return "This video has no captions."
    if (now == "true") != wanted:
        _key(page, "c")
        page.wait_for_timeout(500)
        if (_in_player(page, pressed) == "true") != wanted:
            return "Captions aren't available for this video."
    return f"Captions are {'on' if wanted else 'off'}."


def _skip_ad(controller, page, state, arguments) -> str:
    if not state["ad"]:
        return "No ad is playing."
    button = controller._find((lambda: page.locator(
        ".ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern"
    ),))
    if not button:
        return "This ad can't be skipped yet."
    try:
        button[0].click(timeout=2000)
    except Exception:
        return "I couldn't skip the ad."
    return "Skipped the ad."


def _next(controller, page, state, arguments) -> str:
    before = page.url
    controller._act(page, lambda: _key(page, "ArrowDown" if "/shorts/" in before else "Shift+N"))
    deadline = time.monotonic() + 2
    while page.url == before and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    if page.url == before:
        # YouTube ignores its shortcuts for a moment after a video opens.
        _in_player(page, "const b = p.querySelector('.ytp-next-button'); if (b) b.click();")
    return _after_moving(page, before, "There is no next video.")


def _previous(controller, page, state, arguments) -> str:
    before = page.url
    try:
        page.go_back(wait_until="commit", timeout=3000)
    except Exception:
        pass  # YouTube changes pages without a load, so this can time out.
    return _after_moving(page, before, "There is no previous video.")


def _after_moving(page, before: str, otherwise: str) -> str:
    deadline = time.monotonic() + 4
    while page.url == before and time.monotonic() < deadline:
        page.wait_for_timeout(100)
    if page.url == before:
        return otherwise
    if not re.search(r"/watch|/shorts/|/live/", page.url):
        return "Went back to the previous page."
    playing = _start_playing(page)
    return ("Playing " if playing else "Opened ") + _name(_player(page)) + "."


def _name(state: dict | None) -> str:
    if not state or not state["title"]:
        return "the video"
    return state["title"][:90] + (f" by {state['channel'][:40]}" if state["channel"] else "")


def _skip(controller, page, state, arguments) -> str:
    return (_skip_ad if state["ad"] else _next)(controller, page, state, arguments)


def _what(controller, page, state, arguments) -> str:
    return f"This is {_name(state)}."


_PLAYER_COMMANDS = {
    "pause": _pause, "resume": _resume, "volume": _volume, "mute": _mute, "fullscreen": _fullscreen,
    "seek": _seek, "speed": _speed, "captions": _captions, "skip_ad": _skip_ad, "skip": _skip,
    "next": _next, "previous": _previous, "what": _what,
}
