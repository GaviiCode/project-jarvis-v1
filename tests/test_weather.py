from datetime import datetime, timedelta

import pytest

from automation import updates, weather, weather_commands, weather_window
from automation.weather import Place, WeatherProblem, read_when
from brain.intent_parser import IntentParser

UTC = datetime(2026, 12, 29, 17, 30)  # a Tuesday
PUNE = Place("Pune", "Pune, Maharashtra, India", 18.52, 73.86)


def item(name, lat=0.0, lon=0.0, category="boundary", kind="administrative", importance=0.6, **address):
    return {
        "name": name, "display_name": f"{name}, X", "lat": str(lat), "lon": str(lon), "category": category,
        "type": kind, "importance": importance, "addresstype": "city", "address": address,
    }


MAP = {
    "Pune": [item("Pune", 18.52, 73.86, state="Maharashtra", country="India")],
    "Tokyo": [item("Tokyo", 35.68, 139.76, country="Japan")],
    "Leh": [
        item("Leh", 34.0, 77.66, country="India") | {"addresstype": "county"},
        item("Leh", 34.16, 77.58, "place", "city", state="Ladakh", country="India"),
    ],
    "Paris Texas": [item("Paris, Texas", 47.4, 19.0, "amenity", "bar", 0.0, country="Hungary")],
    "10001": [
        item("10001", category="place", kind="postcode", importance=0.1, country="Algeria"),
        item("10001", category="place", kind="postcode", importance=0.1, country="Guatemala"),
    ],
}
MAP |= {
    "Kolkatta": [item("Kolkatta", 35.0, 139.0, "amenity", "restaurant", 0.0, country="Japan") | {"addresstype": "amenity"}],
    "Jaypur": [item("Jaypur", 18.8, 82.5, importance=0.42, country="India")],
    "Jaipur, Rajasthan, India": [item("Jaipur", 26.9, 75.8, state="Rajasthan", country="India")],
    "Dhudike": [item("Dhudike", 30.8, 75.3, importance=0.2, state="Punjab", country="India")],
    "Kolkata, India": [item("Kolkata", 22.5, 88.3, importance=0.69, state="West Bengal", country="India")],
    "Ludiana": [item("Ludiana", 48.0, 16.0, "shop", "clothes", 0.0, country="Austria") | {"addresstype": "shop"}],
    "Salem": [item("Salem", 44.9, -123.0, state="Oregon", country="United States")],
    "Salem, India": [item("Salem", 11.6, 78.1, importance=0.5, state="Tamil Nadu", country="India")],
    "10001, Guatemala": [],
}
SPELLING = {
    "Ludiana": [
        {"properties": {"name": name, "osm_value": kind, "state": state, "country": country}, "geometry": {"coordinates": [75.8, 30.9]}}
        for name, kind, state, country in (("Lupiana", "village", "", "Spain"), ("Ludhiana", "city", "Punjab", "India"))
    ],
    "Zzqqyx": [{"properties": {"name": "Zug", "osm_value": "city", "country": "Switzerland"}, "geometry": {"coordinates": [8, 47]}}],
}
TOWNS = {
    "Paris": [
        {"name": "Paris", "admin1": "Ile-de-France", "country": "France", "country_code": "FR", "latitude": 48.8, "longitude": 2.3, "population": 2000000},
        {"name": "Paris", "admin1": "Texas", "country": "United States", "country_code": "US", "latitude": 33.6, "longitude": -95.5, "population": 24000},
    ],
}


def forecast(offset, code=0, chance=10):
    """Hour h of day d is 10*d + h/10 degrees."""

    midnight = (UTC + timedelta(seconds=offset)).replace(hour=0, minute=0)
    hours = [midnight + timedelta(hours=hour) for hour in range(16 * 24)]
    days = [midnight + timedelta(days=day) for day in range(16)]
    return {
        "utc_offset_seconds": offset,
        "current": {
            "temperature_2m": 24.1, "apparent_temperature": 25.0, "relative_humidity_2m": 40, "weather_code": code,
            "wind_speed_10m": 9.6, "wind_gusts_10m": 20.2,
        },
        "hourly": {
            "time": [hour.isoformat() for hour in hours],
            "temperature_2m": [10 * (index // 24) + index % 24 / 10 for index in range(384)],
            "apparent_temperature": [5] * 384, "relative_humidity_2m": [50] * 384,
            "precipitation_probability": [chance + (index % 24 == 20) for index in range(384)],
            "weather_code": [code] * 384, "wind_speed_10m": [11] * 384,
        },
        "daily": {
            "time": [day.date().isoformat() for day in days], "weather_code": [code] * 16,
            "temperature_2m_max": [30 + day for day in range(16)], "temperature_2m_min": [15] * 16,
            "precipitation_probability_max": [chance] * 16, "wind_speed_10m_max": [14] * 16,
            "sunrise": [(day + timedelta(hours=7)).isoformat() for day in days],
            "sunset": [(day + timedelta(hours=18, minutes=5)).isoformat() for day in days],
        },
    }


@pytest.fixture
def online(monkeypatch):
    sky = {"code": 0, "chance": 10}
    calls = []

    def get(url, params, seconds, timeout=0):
        calls.append(params)
        if url == weather.PLACES_URL:
            return MAP.get(params["q"], [])
        if url == weather.SPELLING_URL:
            return {"features": SPELLING.get(params["q"], [])}
        if url == weather.TOWNS_URL:
            return {"results": TOWNS.get(params["name"], [])}
        return forecast(9 * 3600 if params["longitude"] > 100 else 19800, **sky)

    monkeypatch.setattr(weather, "_get", get)
    monkeypatch.setattr(weather, "_utc_now", lambda: UTC)
    return type("Online", (), {"sky": sky, "calls": calls})


def parse(text):
    return IntentParser().parse(text)


def say(text):
    entities = parse(text).entities
    assert weather_commands.is_weather_action(entities.get("action")), f"{text}: {entities}"
    return weather_commands.handle_weather_action(entities["action"], entities["arguments"])


# ------------------------------------------------------------
# Understanding
# ------------------------------------------------------------

@pytest.mark.parametrize("text, place, when, topic", [
    ("what's the weather in Paris tomorrow", "Paris", "tomorrow", ""),
    ("Will it rain in Tokyo on Friday?", "Tokyo", "on Friday", "rain"),
    ("weather this weekend in Leh", "Leh", "this weekend", ""),
    ("how hot is it in Dubai right now", "Dubai", "", ""),
    ("what's the temperature in Delhi at 5 pm", "Delhi", "at 5 pm", ""),
    ("look up the weather in Oslo", "Oslo", "", ""),
    ("April, what's the weather like in New York?", "New York", "", ""),
    ("what time is sunset in Oslo", "Oslo", "", "sunset"),
    ("Paris weather", "Paris", "", ""),
    ("what's London's weather", "London", "", ""),
    ("tell me the weather forecast for Pune, Maharashtra", "Pune, Maharashtra", "", ""),
    ("will it snow in Oslo tomorrow morning", "Oslo", "tomorrow morning", "snow"),
])
def test_questions_go_to_the_weather_tool(text, place, when, topic):
    intent = parse(text)
    assert (intent.intent, intent.entities["server"], intent.entities["tool"]) == ("mcp_tool", "web", "get_weather")
    assert intent.entities["arguments"] == {"place": place, "when": when, "units": "celsius", "topic": topic}


def test_fahrenheit():
    assert parse("temperature in Boston in Fahrenheit").entities["arguments"]["units"] == "fahrenheit"


@pytest.mark.parametrize("text", [
    "open the weather app", "remind me to check the weather at 5 pm", "play stormy weather", "search google for weather",
    "I love this weather", "I feel under the weather", "the weather in Paris is nice", "is it hot in here",
    "what's the cpu temperature", "what's the weather in Paris in January", "sales forecast for next week",
    "what's the temperature of the sun", "was it raining yesterday", "add weather check tomorrow at 5 pm",
    "what's the time in Paris", "how does weather work",
])
def test_other_sentences_are_left_alone(text):
    entities = parse(text).entities
    assert entities.get("tool") != "get_weather"
    assert not weather_commands.is_weather_action(entities.get("action"))


# ------------------------------------------------------------
# Places
# ------------------------------------------------------------

def test_the_town_is_used_instead_of_the_middle_of_its_district(online):
    assert weather.find_place("Leh") == Place("Leh", "Leh, Ladakh, India", 34.16, 77.58)


def test_a_town_and_state_beat_a_bar_of_that_name(online):
    assert weather.find_place("Paris Texas").label == "Paris, Texas, United States"


@pytest.mark.parametrize("region, fits", [("TX", True), ("Texas, USA", True), ("United States", True), ("Ohio", False)])
def test_regions(region, fits):
    assert weather._is_in(TOWNS["Paris"][1], region) is fits


def test_unknown_and_unclear_places_are_not_guessed(online):
    assert weather.report("Zzqqyx") == "I couldn't find a place called Zzqqyx. Please say it again, or name a bigger town nearby."
    assert weather.report("10001") == "More than one place has the postcode 10001. Please say the city."
    assert weather.report("95, 10") == "95, 10 isn't a point on the map."
    assert weather.report("") == "Which place do you want the weather for?"


def test_a_misheard_city_is_understood(online):
    assert weather.find_place("Ludiana").label == "Ludhiana, Punjab, India"


def test_the_ai_corrects_a_name_and_the_map_confirms_it(online):
    answers = {
        "Kolkatta": "Kolkata, Wrong State, India", "Jaypur": "Jaipur, Rajasthan, India", "Dhudike": "Dhudike, Goa, India",
        "Zzqqyx": "Paris, France", "Qwertopolis": "Qwertopolia, Nowhere", "Taj Mehal Agra": "NONE",
    }
    asked = []
    weather.use_ai(lambda text, prompt: asked.append(text) or answers[text])
    assert weather.find_place("Kolkatta", "India").label == "Kolkata, West Bengal, India"
    assert weather.find_place("Jaypur", "India").label == "Jaipur, Rajasthan, India"
    assert weather.find_place("Dhudike", "India").label == "Dhudike, Punjab, India"
    # Unlike what was said, or not on the map
    for text in ("Zzqqyx", "Qwertopolis", "Taj Mehal Agra"):
        with pytest.raises(WeatherProblem):
            weather.find_place(text)
    weather.find_place("Pune")
    assert "Pune" not in asked and "Kolkatta" not in asked  # one is right, the other is close to a famous city


@pytest.mark.parametrize("said, meant", [
    ("Sangroor", "Sangrur, India"), ("loo diana", "Ludhiana, India"), ("Manchestar", "Manchester, United Kingdom"),
    ("Pathankoat", "Pathankot, India"), ("Edinborough", "Edinburgh, United Kingdom"),
    ("Kualalampur", "Kuala Lumpur, Malaysia"), ("Shree Nagar", "Srinagar, India"), ("Philedelphia", "Philadelphia, United States"),
])
def test_famous_cities_are_recognised_without_the_internet(said, meant):
    assert weather._famous(said, "India", weather.VERY_ALIKE) == meant
    assert weather._famous("Zurik", "India", 0.65) == "Zurich, Switzerland"
    assert weather._famous("my left shoe", "India", weather.VERY_ALIKE) == ""


def test_a_broken_ai_or_spelling_service_is_no_problem(online, monkeypatch):
    weather.use_ai(lambda text, prompt: 1 / 0)
    assert weather.find_place("Ludiana").label == "Ludhiana, Punjab, India"
    get = weather._get

    def failing(url, *rest):
        if url == weather.SPELLING_URL:
            raise WeatherProblem("down")
        return get(url, *rest)

    monkeypatch.setattr(weather, "_get", failing)
    assert "couldn't find a place called Zzqqyx" in weather.report("Zzqqyx")


def test_the_answer_is_spoken_in_parts():
    from voice.voice_assistant import VoiceAssistant

    class Voice:
        spoken = []
        interrupt_event = type("Event", (), {"is_set": lambda self: False})()
        _speech_parts = staticmethod(VoiceAssistant._speech_parts)
        _emit_response_chunk = _finish_tts_session = lambda self, *_: None

        def _queue_speech(self, text):
            self.spoken.append(text)

    text = "Weather in Pune, Maharashtra, India: it's 24.1 degrees and clear, feeling like 25. Today's high is 30."
    VoiceAssistant._speak_and_finish(Voice(), text)
    assert Voice.spoken[0] == "Weather in Pune, Maharashtra, India:"
    assert " ".join(Voice.spoken) == text


def test_the_users_own_country_decides_between_towns_of_one_name(online):
    assert weather.find_place("Salem").label == "Salem, Oregon, United States"
    assert weather.find_place("Salem", "India").label == "Salem, Tamil Nadu, India"
    assert weather.find_place("Salem", "Norway").label == "Salem, Oregon, United States"
    assert weather.find_place("10001", "Guatemala").label == "10001, Guatemala"


# ------------------------------------------------------------
# Times
# ------------------------------------------------------------

NOW = datetime(2026, 12, 29, 15, 0)


@pytest.mark.parametrize("text, kind, start, hours", [
    ("tomorrow", "day", (30, 0), 24), ("tonight", "part", (29, 21), 9), ("tomorrow morning", "part", (30, 6), 6),
    ("in the morning", "part", (30, 6), 6), ("in the evening", "part", (29, 17), 5), ("at 5 pm", "hour", (29, 17), 1),
    ("in 2 hours", "hour", (29, 17), 1), ("tomorrow at 9 am", "hour", (30, 9), 1), ("this week", "days", (29, 0), 168),
    ("next 3 days", "days", (29, 0), 72), ("on thursday", "day", (31, 0), 24), ("tomorrow in the evening", "part", (30, 17), 5),
])
def test_times(text, kind, start, hours):
    span = read_when(text, NOW)
    assert (span.kind, span.start, span.end - span.start) == (kind, datetime(2026, 12, *start), timedelta(hours=hours))


def test_weekends_and_next_week():
    assert read_when("this weekend", NOW).start == datetime(2027, 1, 2)
    assert read_when("next weekend", NOW).start == datetime(2027, 1, 9)
    assert read_when("next week", NOW).start == datetime(2027, 1, 4)
    sunday = datetime(2027, 1, 3, 10)
    assert read_when("this weekend", sunday).end == datetime(2027, 1, 4)


def test_unknown_times_are_refused():
    with pytest.raises(WeatherProblem):
        read_when("whenever", NOW)


def test_the_past_and_the_far_future(online):
    assert "not the past" in weather.report("Pune", "yesterday")
    assert "16 days ahead" in weather.report("Pune", "on 14 March")
    assert "16 days ahead" in weather.report("Pune", "next month")


# ------------------------------------------------------------
# Answers
# ------------------------------------------------------------

def test_now(online):
    assert weather.report("Pune") == (
        "Weather in Pune, Maharashtra, India: it's 24.1 degrees and clear, feeling like 25. Today's high is 30 and the low is 15, "
        "with wind at 10 kilometres per hour. The chance of rain or snow for the rest of the day is 10 percent."
    )


def test_tomorrow_is_the_places_own_tomorrow(online):
    # In Tokyo it is already Wednesday, so tomorrow there is Thursday, the second day of its forecast.
    assert "On Thursday" not in weather.report("Tokyo", "tomorrow")
    assert "high of 31" in weather.report("Tokyo", "tomorrow")
    assert "high of 31" in weather.report("Tokyo", "on Thursday")
    assert "high of 32" in weather.report("Pune", "on Thursday")


def test_an_hour(online):
    # Day 1 at 17:00
    assert "tomorrow at 5 pm: 12 degrees" in weather.report("Pune", "tomorrow at 5 pm")


def test_rain(online):
    assert weather.report("Pune", "tomorrow", topic="rain").startswith("Probably not.")
    online.sky.update(code=61, chance=80)
    assert weather.report("Pune", "tomorrow", topic="rain") == (
        "Yes, rain is likely in Pune, Maharashtra, India tomorrow. The chance is highest around 8 pm, at 81 percent."
    )
    assert weather.report("Pune", topic="rain") == "Yes, there is light rain in Pune, Maharashtra, India right now."
    assert weather.report("Pune", "tomorrow", topic="snow").startswith("No snow is expected")


def test_sunset_wind_and_units(online):
    assert weather.report("Pune", "tomorrow", topic="sunset").startswith("Sunset in Pune, Maharashtra, India is at 6:05 pm tomorrow")
    assert "gusts of 20" in weather.report("Pune", topic="wind")
    assert "degrees Fahrenheit" in weather.report("Pune", units="fahrenheit")
    assert online.calls[-1]["temperature_unit"] == "fahrenheit"


def test_several_days(online):
    lines = weather.report("Pune", "next 3 days").splitlines()
    assert len(lines) == 4 and lines[1] == "Tuesday: clear, 15 to 30, 10 percent chance of rain or snow."


def test_no_internet_is_said_plainly():
    assert weather.report("Pune") == "I couldn't reach the weather service. Please check the internet connection."


# ------------------------------------------------------------
# The home place
# ------------------------------------------------------------

def test_home_is_asked_for_once_and_answers_the_question(online):
    assert say("will it rain tomorrow") == weather_commands.QUESTION
    answer = say("I live in Pune")
    assert answer.startswith("I'll use Pune, Maharashtra, India as your home place. Probably not. The chance of rain in Pune tomorrow")
    assert weather_commands.home() == PUNE
    arguments = parse("what's the weather").entities["arguments"]
    assert arguments["place"] == "18.52, 73.86" and arguments["name"] == "Pune" and arguments["_jarvis_home"]


def test_an_unknown_home_is_asked_for_again(online):
    say("what's the weather")
    assert "couldn't find" in say("Zzqqyx")
    assert weather_commands.home() is None
    assert "Pune" in say("Pune")


@pytest.mark.parametrize("text", ["open notepad", "tell me a joke", "what's 2 plus 2", "play some music", "remind me at 5 pm to call mum"])
def test_another_command_drops_the_question(text):
    say("what's the weather")
    assert not weather_commands.is_weather_action(parse(text).entities.get("action"))
    assert parse("Pune").intent == "chat"


def test_no_and_old_questions(monkeypatch):
    say("what's the weather")
    assert say("no thanks").startswith("Okay.")
    say("what's the weather")
    later = weather_commands.time.monotonic() + weather_commands.QUESTION_SECONDS + 1
    monkeypatch.setattr(weather_commands.time, "monotonic", lambda: later)
    assert parse("Pune").intent == "chat"


def test_home_can_be_changed_told_and_forgotten(online):
    assert say("set my home to Pune") == "I'll use Pune, Maharashtra, India as your home place."
    assert say("what's my home place") == "Your home place is Pune, Maharashtra, India."
    say("forget my home place")
    assert weather_commands.home() is None


def test_updates_start_with_the_weather_at_home(online, monkeypatch):
    monkeypatch.setattr(updates, "_mail", lambda: "Mail.")
    monkeypatch.setattr(updates, "upcoming_events", lambda: "Events.")
    monkeypatch.setattr(updates, "_reminders", lambda: "Reminders.")
    assert updates.give_updates() == "Mail.\nEvents.\nReminders."
    weather_commands._save_home(PUNE)
    assert updates.give_updates().startswith("Weather in Pune: it's 24.1 degrees and clear")
    monkeypatch.setattr(weather_commands, "home_update", lambda: 1 / 0)
    assert updates.give_updates() == "I couldn't check the weather.\nMail.\nEvents.\nReminders."


def test_the_tool_is_offered_by_the_mcp_server(online):
    from automation import web_mcp_server

    assert web_mcp_server.get_weather("Pune", "tomorrow").startswith("Weather in Pune, Maharashtra, India tomorrow:")


# ------------------------------------------------------------
# The Google window
# ------------------------------------------------------------

@pytest.fixture
def shown(monkeypatch):
    places = []
    monkeypatch.setattr(weather_window, "show", places.append)
    return places


def test_asking_about_the_weather_shows_the_same_place_on_google(online, shown):
    weather_commands._save_home(PUNE)
    ready = weather_commands.prepare(parse("weather in Salem tomorrow").entities["arguments"])
    assert ready == {
        "place": "11.600000, 78.100000", "name": "Salem, Tamil Nadu, India", "when": "tomorrow", "units": "celsius", "topic": "",
    }
    home = weather_commands.prepare(parse("what's the weather").entities["arguments"])
    assert home["name"] == "Pune" and "_jarvis_home" not in home
    assert "couldn't find" in weather_commands.prepare({"place": "Zzqqyx"})
    weather_commands.prepare({"place": "Tokyo"}, show=False)
    assert shown == ["Salem, Tamil Nadu, India", "Pune, Maharashtra, India"]
    assert weather_window.forecast_url(shown[1]).endswith("q=weather+in+Pune%2C+Maharashtra%2C+India")


@pytest.mark.parametrize("text", [
    "close the weather window", "Close the weather.", "April, close the Google weather forecast", "close that weather page", "hide the forecast",
])
def test_the_window_can_be_closed_by_asking(text, monkeypatch):
    assert say(text) == "The weather window isn't open."
    monkeypatch.setattr(weather_window, "close", lambda: True)
    assert say(text) == "Closed the weather window."


def test_close_it_means_the_weather_only_while_it_is_in_front(monkeypatch):
    assert parse("close it").entities.get("action") != "weather_close_window"
    monkeypatch.setattr(weather_window, "in_front", lambda: True)
    assert parse("close it").entities["action"] == "weather_close_window"
    assert parse("close this window").entities["action"] == "weather_close_window"
    assert parse("close notepad").entities.get("action") != "weather_close_window"


def test_only_aprils_own_window_is_closed(monkeypatch):
    from control import actions
    from vision import screen

    closed = []
    here = screen.Window(7, "weather in Pune - Google Search", "chrome.exe", "Chrome_WidgetWin_1", (0, 0, 9, 9), 42)
    gone = screen.Window(7, "", "", "", (0, 0, 0, 0), 0)
    monkeypatch.setattr(screen, "read_window", lambda handle: gone if closed else here)
    monkeypatch.setattr(actions, "_change_window", lambda window, change: closed.append((window.handle, change)))
    assert not weather_window.close()  # April opened nothing
    monkeypatch.setattr(weather_window, "_window", (7, 41))  # the handle now belongs to another program
    assert not weather_window.close() and closed == []
    monkeypatch.setattr(weather_window, "_window", (7, 42))
    assert weather_window.close() and closed == [(7, "close")]


def test_text_chat_keeps_the_home_place_private(online, shown, monkeypatch):
    from api import server

    class Tool:
        name = "get_weather"

    class Text:
        text = "In Pune it's warm."

    class Result:
        content = [Text()]

    class Assistant:
        intent_parser = IntentParser()
        sent = []

        class mcp_registry:
            get_tool = staticmethod(lambda server, tool: Tool)

        def execute_mcp_tool(self, server, tool, arguments):
            self.sent.append(arguments)
            return Result()

    monkeypatch.setattr(server, "voice_assistant", Assistant())
    monkeypatch.setattr(server, "voice_available", True)
    assert server.handle_text_local_command("what's the weather", local=False) == server.NAME_A_PLACE
    weather_commands._save_home(PUNE)
    assert server.handle_text_web_command("what's the weather", local=False) == server.NAME_A_PLACE
    assert Assistant.sent == []
    reply = server.handle_text_web_command("what's the weather", local=True)
    assert isinstance(reply, server.PageReply) and reply == "In Pune it's warm."
    assert "_jarvis_home" not in Assistant.sent[0]
    assert shown == ["Pune, Maharashtra, India"]
    assert not isinstance(server.handle_text_web_command("weather in Tokyo", local=False), server.PageReply)
    assert len(shown) == 1  # nobody outside this PC can open windows on it
