"""YouTube phrases, title matching, and the page logic against a pretend YouTube."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from automation import web_commands, youtube
from automation.browser_control import BrowserController, BrowserProblem, BrowserUnavailable
from automation.youtube_phrases import parse_youtube
from brain import intent_parser
from brain.intent_parser import IntentParser


def parsed(text, on_youtube=True):
    found = parse_youtube(text, on_youtube)
    if found:
        found.pop("action")
        found.pop("video", None)
    return found


# ------------------------------------------------------------
# Phrases
# ------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("search mrbeast", {"do": "search", "query": "mrbeast"}),
    ("April, can you search for lofi music please", {"do": "search", "query": "lofi music"}),
    ("search youtube for lofi", {"do": "search", "query": "lofi"}),
    ("search how to cook rice on youtube", {"do": "search", "query": "how to cook rice"}),
    ("search for videos about black holes", {"do": "search", "query": "black holes"}),
    ("look up funny cat videos", {"do": "search", "query": "funny cat videos"}),
    ("search mrbeast and play the first video", {"do": "search", "query": "mrbeast", "position": 1}),
    ("click this video I Survived 100 Days", {"do": "click", "title": "I Survived 100 Days"}),
    ("click on the video called Stand by Me", {"do": "click", "title": "Stand", "channel": "Me"}),
    ("click the squid game video", {"do": "click", "title": "squid game"}),
    ("click the first video", {"do": "click", "position": 1}),
    ("open the third one", {"do": "click", "position": 3}),
    ("click video number two", {"do": "click", "position": 2}),
    ("open the video about black holes", {"do": "click", "title": "black holes"}),
    ("play this video by mr beast", {"do": "play", "channel": "mr beast"}),
    ("play squid game in real life by mrbeast", {"do": "play", "title": "squid game in real life", "channel": "mrbeast"}),
    ("play this video squid game by mrbeast", {"do": "play", "title": "squid game", "channel": "mrbeast"}),
    ("play mrbeast's latest video", {"do": "play", "latest": True, "channel": "mrbeast"}),
    ("play the latest video by mrbeast", {"do": "play", "latest": True, "channel": "mrbeast"}),
    ("watch the newest mkbhd video", {"do": "play", "latest": True, "channel": "mkbhd"}),
    ("play the second video by mrbeast", {"do": "play", "position": 2, "channel": "mrbeast"}),
    ("play minecraft", {"do": "play", "title": "minecraft"}),
    ("pause", {"do": "pause"}),
    ("stop the video", {"do": "pause"}),
    ("play", {"do": "resume"}),
    ("play the video", {"do": "resume"}),
    ("resume", {"do": "resume"}),
    ("full screen", {"do": "fullscreen", "on": True}),
    ("make the video fullscreen", {"do": "fullscreen", "on": True}),
    ("full screen video", {"do": "fullscreen", "on": True}),
    ("put it in full-screen mode", {"do": "fullscreen", "on": True}),
    ("exit full screen", {"do": "fullscreen", "on": False}),
    ("volume up", {"do": "volume", "change": 10}),
    ("increase the volume", {"do": "volume", "change": 10}),
    ("increase the volume by 20", {"do": "volume", "change": 20}),
    ("decrease the volume a bit", {"do": "volume", "change": -5}),
    ("turn it down", {"do": "volume", "change": -10}),
    ("turn the volume down a lot", {"do": "volume", "change": -25}),
    ("make it louder", {"do": "volume", "change": 10}),
    ("a bit louder", {"do": "volume", "change": 5}),
    ("set the volume to 50 percent", {"do": "volume", "level": 50}),
    ("increase the volume to 80%", {"do": "volume", "level": 80}),
    ("full volume", {"do": "volume", "level": 100}),
    ("mute", {"do": "mute", "on": True}),
    ("unmute the video", {"do": "mute", "on": False}),
    ("next video", {"do": "next"}),
    ("play the next video", {"do": "next"}),
    ("previous video", {"do": "previous"}),
    ("skip the ad", {"do": "skip_ad"}),
    ("skip forward 30 seconds", {"do": "seek", "by": 30}),
    ("skip ten seconds", {"do": "seek", "by": 10}),
    ("go back 10 seconds", {"do": "seek", "by": -10}),
    ("rewind", {"do": "seek", "by": -10}),
    ("fast forward one minute", {"do": "seek", "by": 60}),
    ("go to 2:30", {"do": "seek", "to": 150}),
    ("skip to 2 minutes and 5 seconds", {"do": "seek", "to": 125}),
    ("restart the video", {"do": "seek", "to": 0}),
    ("set speed to 1.5", {"do": "speed", "rate": 1.5}),
    ("play at 2x speed", {"do": "speed", "rate": 2.0}),
    ("normal speed", {"do": "speed", "rate": 1.0}),
    ("speed up the video", {"do": "speed", "change": 0.25}),
    ("turn on captions", {"do": "captions", "on": True}),
    ("turn subtitles off", {"do": "captions", "on": False}),
    ("what video is this", {"do": "what"}),
])
def test_phrases_on_youtube(text, expected):
    assert parsed(text) == expected


@pytest.mark.parametrize("text", [
    "yes", "stop", "go back", "scroll down", "open notepad", "open spotify", "press enter", "close the tab",
    "play blinding lights on spotify", "play some music", "play the song hello", "pause the music", "next song",
    "search google for mrbeast", "search the web for cats", "search my emails for invoices", "find my keys",
    "search wikipedia for whales", "search for shoes on amazon", "look up the weather", "what's the weather",
    "set a reminder to watch a video at 5 pm", "open google", "start my day", "tell me about mrbeast",
])
def test_not_youtube_even_while_it_is_open(text):
    assert parsed(text) is None


@pytest.mark.parametrize("text", [
    "pause", "search mrbeast", "play minecraft", "volume up", "full screen", "click save", "play", "next", "mute",
    "search youtube for lofi", "click the first video", "play the video on my desktop", "play video games with me",
    "start a video call", "watch out", "play holiday.mp4", "search for a good video editor",
])
def test_needs_youtube_to_be_open(text):
    assert parsed(text, on_youtube=False) is None


@pytest.mark.parametrize("text, expected", [
    ("play squid game by mrbeast on youtube", {"do": "play", "title": "squid game", "channel": "mrbeast"}),
    ("open youtube and play lofi beats", {"do": "play", "title": "lofi beats"}),
    ("play the latest mrbeast video", {"do": "play", "latest": True, "channel": "mrbeast"}),
    ("play a video by mrbeast", {"do": "play", "channel": "mrbeast"}),
    ("pause the video", {"do": "pause"}),
])
def test_works_from_anywhere_when_a_video_or_youtube_is_named(text, expected):
    assert parsed(text, on_youtube=False) == expected


def test_routing_depends_on_the_open_page(monkeypatch):
    parser = IntentParser()

    def route(text, url):
        monkeypatch.setattr(intent_parser.browser_controller, "current_url", lambda: url)
        entities = parser.parse(text).entities
        return entities.get("arguments", {}).get("do") or entities.get("tool")

    watching = "https://www.youtube.com/watch?v=abcdefghijk"
    assert route("play minecraft", watching) == "play"
    assert route("play minecraft", "") == "searchSpotify"
    assert route("set the volume to 40", watching) == "volume"
    assert route("set the volume to 40", "https://github.com") == "setVolume"
    assert route("search mrbeast", watching) == "search"
    assert route("open youtube", watching) == "open_in_browser"
    # A stopped PC task still gets "continue" first.
    assert route("continue", watching) == "resume"
    monkeypatch.setattr(intent_parser.pc_agent, "can_continue", lambda: True)
    assert route("continue", watching) != "resume"


# ------------------------------------------------------------
# Matching
# ------------------------------------------------------------

def video(title, channel="", **more):
    return {"id": title, "title": title, "channel": channel, "shown": True, "short": False, **more}


LIST = [
    video("$456,000 Squid Game In Real Life!", "MrBeast"),
    video("I Survived 50 Hours In Antarctica", "MrBeast"),
    video("$1 vs $1,000,000 Hotel Room!", "MrBeast"),
    video("Squid Game but it's my school", "Someone Else"),
    video("Stand by Me", "Ben E. King"),
]


@pytest.mark.parametrize("title, channel, index", [
    ("squid game", "mr beast", 0),
    ("squid game in real life", "", 0),
    ("squid game my school", "", 3),
    ("i survived 50 ours in antartica", "", 1),
    ("1 dollar vs 1 million dollar hotel room", "", 2),
    ("stand", "me", 4),
    ("", "mister beast", 0),
])
def test_choose(title, channel, index):
    assert youtube.choose(LIST, title, channel)[0] is LIST[index]


def test_better_match_further_down_beats_a_weaker_one_on_screen():
    videos = [video("I Recreated Video Games in Real Life"),
              video("$250,000 Hunger Games In Real Life", shown=False)]
    assert youtube._on_screen_first(videos, "hunger games in real life", "", 0.6)[0] is videos[1]


def test_exact_channel_name_comes_first():
    videos = [video("A", "MrBeast 2"), video("B", "MrBeast")]
    assert youtube.choose(videos, "", "mr beast")[0] is videos[1]
    assert youtube.choose(videos, "a", "mr beast")[0] is videos[0]


def test_equal_matches_keep_youtubes_order_and_shorts_come_last():
    videos = [video("Despacito", short=True), video("Luis Fonsi - Despacito ft. Daddy Yankee"), video("Despacito cover")]
    assert youtube.choose(videos, "despacito")[0] is videos[1]


def test_unrelated_words_do_not_match():
    assert youtube.choose(LIST, "minecraft speedrun")[1] < youtube.GOOD_MATCH


def test_only_real_youtube_addresses_count():
    assert youtube.is_youtube("https://www.youtube.com/watch?v=1")
    for url in ("https://music.youtube.com/", "https://youtube.com.evil.example/", "https://a.b/?u=youtube.com", ""):
        assert not youtube.is_youtube(url)


def test_without_control_the_results_still_open(monkeypatch):
    opened = []

    def fail(*_args):
        raise BrowserUnavailable("The token is missing.")

    monkeypatch.setattr(web_commands.youtube, "run", fail)
    monkeypatch.setattr(web_commands, "_open_normally", opened.append)
    reply = web_commands.handle_web_action("browser_control", {"action": "youtube", "do": "play", "title": "lofi"})
    assert opened == ["https://www.youtube.com/results?search_query=lofi"]
    assert "results for lofi" in reply and "can't click" in reply


# ------------------------------------------------------------
# A pretend YouTube in a real, hidden browser
# ------------------------------------------------------------

def card(video_id, title, channel):
    return (f'<ytd-video-renderer style="display:block;height:90px"><h3><a href="/watch?v={video_id}">{title}</a></h3>'
            f'<ytd-channel-name>{channel}</ytd-channel-name></ytd-video-renderer>')


RESULTS = (
    '<title>YouTube</title><div style="height:60px"><button onclick="document.title=\'home\'">Home</button></div>'
    '<a href="/@MrBeast">MrBeast</a><a href="/@mkbhd">Marques Brownlee</a>'
    + card("aaaaaaaaaaa", "Home Tour", "Someone") + card("bbbbbbbbbbb", "Squid Game In Real Life", "MrBeast")
    + '<div style="height:3000px"></div>' + card("ccccccccccc", "Far Down The Page", "MrBeast")
)
WATCH = """<title>Watch</title><input id="box"><div id="movie_player" style="width:300px;height:200px">
<video></video></div><script>
const p = document.getElementById('movie_player'), v = p.querySelector('video');
let paused = true, volume = 50, muted = false, rate = 1, now = 100;
Object.defineProperty(v, 'paused', {get: () => paused});
Object.defineProperty(v, 'currentTime', {get: () => now});
Object.defineProperty(v, 'duration', {get: () => 300});
Object.assign(p, {getPlayerState: () => 1, playVideo: () => { paused = false; }, pauseVideo: () => { paused = true; },
  getVolume: () => volume, setVolume: x => { volume = x; }, isMuted: () => muted, mute: () => { muted = true; },
  unMute: () => { muted = false; }, getPlaybackRate: () => rate, setPlaybackRate: x => { rate = x; },
  seekTo: x => { now = x; }, getVideoData: () => ({title: 'A Title', author: 'A Channel',
    video_id: new URLSearchParams(location.search).get('v')})});
document.addEventListener('keydown', e => { if (e.key === 'f' && e.target.id !== 'box')
  document.fullscreenElement ? document.exitFullscreen() : p.requestFullscreen(); });
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        page = WATCH if self.path.startswith("/watch") else RESULTS
        if self.path in ("/@MrBeast/videos", "/@mkbhd/videos"):
            page = "<title>MrBeast - YouTube</title>" + card("ddddddddddd", "Brand New", "")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(page.encode())

    def log_message(self, *_args):
        pass


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    controller = BrowserController(tmp_path_factory.mktemp("profile"), headless=True)
    try:
        controller.open("about:blank")
    except BrowserUnavailable as error:
        pytest.skip(f"No Chrome or Edge to test with: {error}")
    yield controller, f"http://127.0.0.1:{server.server_port}"
    controller.close()
    server.shutdown()


@pytest.fixture
def tube(shared, monkeypatch):
    controller, home = shared
    monkeypatch.setattr(youtube, "HOME", home)
    monkeypatch.setattr(youtube, "is_youtube", lambda url: url.startswith(home))
    monkeypatch.setattr(youtube, "site_search_url", lambda site, query: f"{home}/results?q={query}")

    def say(text):
        return web_commands.youtube.run(controller, parse_youtube(text, True))

    say.controller, say.home = controller, home
    controller.open(home + "/", new_tab=False)
    return say


def test_clicks_the_named_video_and_plays_it(tube):
    assert tube("click this video squid game") == "Playing Squid Game In Real Life by MrBeast."
    assert tube.controller.current_url().endswith("/watch?v=bbbbbbbbbbb")


def test_buttons_and_videos_further_down(tube):
    # "Home" is the button, not the video called "Home Tour".
    assert tube("click home") == 'Clicked "Home".'
    assert "Far Down The Page" in tube("click the video far down the page")


def test_by_place_and_missing(tube):
    with pytest.raises(BrowserProblem, match="can't see a video called unicorns"):
        tube("click the video unicorns")
    assert "Squid Game" in tube("click the second video")


def test_search_then_play(tube):
    assert tube("search mrbeast") == "Here are the YouTube results for mrbeast."
    assert tube.controller.current_url().endswith("/results?q=mrbeast")
    assert "Squid Game" in tube("play a video by mr beast")
    # Nothing on the watch page fits, so it searches first.
    assert "Home Tour" in tube("play home tour")


def test_latest_video_comes_from_the_channel(tube):
    assert tube("play the latest mrbeast video") == "Playing Brand New by MrBeast."
    tube("play the latest video by mkbhd")
    assert tube.controller.current_url().endswith("ddddddddddd")


def test_controls(tube):
    with pytest.raises(BrowserProblem, match="No video is open"):
        tube("pause")
    tube("click the first video")
    assert tube("pause") == "Paused."
    assert tube("play") == "Playing."
    assert tube("volume up") == "Volume is at 60 percent."
    assert tube("volume down a lot") == "Volume is at 35 percent."
    tube("mute")
    assert tube("volume up") == "Volume is at 10 percent."
    assert tube("go forward 30 seconds") == "Now at 2:10."
    assert tube("speed up") == "Playing at 1.25 times speed."
    assert tube("what video is this") == "This is A Title by A Channel."
    tube.controller._call(lambda: tube.controller._page.focus("#box"))
    assert tube("full screen") == "The video is full screen."
    assert tube("exit full screen") == "Left full screen."
    assert tube.controller._call(lambda: tube.controller._page.input_value("#box")) == ""


def test_controls_find_youtube_in_another_tab(tube):
    tube("click the first video")
    tube.controller.open("about:blank#other")
    tube.controller._call(lambda: tube.controller._new_page())
    assert tube("pause the video") == "Paused."
