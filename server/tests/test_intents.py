import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from moggr import intents
from moggr.intents import match
from moggr.spotify import SpotifyError


@pytest.mark.parametrize("said, expected", [
    ("Stop.", ("end", None)),
    ("Hey Zoro, stop", ("end", None)),
    ("Never mind", ("end", None)),
    ("Pause the music", ("pause", None)),
    ("Resume", ("resume", None)),
    ("Play music", ("resume", None)),
    ("Skip this song", ("next", None)),
    ("Previous track", ("previous", None)),
    ("Volume 30", ("volume", 30)),
    ("Set the volume to 150 percent", ("volume", 100)),
    ("Louder please", ("louder", 15)),
    ("Turn it down", ("quieter", 15)),
    ("Play lo-fi beats", ("play", "lo fi beats")),
    ("Put on Blinding Lights by The Weeknd", ("play", "blinding lights by the weeknd")),
    ("Play some jazz on Spotify", ("play", "jazz")),
    ("Open the dashboard", ("open", "home")),
    ("Show me the world clock", ("open", "world")),
    ("Zoro, go to music", ("open", "music")),
    ("Start focus for 50 minutes", ("focus", ("start", 50))),
    ("Start a focus session", ("focus", ("start", None))),
    ("Start a twenty five minute timer", ("focus", ("start", 25))),
    ("Set a timer for five minutes.", ("focus", ("start", 5))),
    ("Set a timer for 200 minutes", ("focus", ("start", 180))),
    ("Stop focus", ("focus", ("stop", None))),
    ("Pause the timer", ("focus", ("pause", None))),
    ("What's the weather in Mumbai?", ("weather", "Mumbai")),
    ("Weather", ("weather", None)),
    ("What's the weather in Bangalore?", ("weather", "Bangalore")),
    ("What time is it?", ("time", "here")),
    ("Time in Dubai", ("time", "dubai")),
    ("What's the time in New York right now?", ("time", "new york")),
    ("How's the battery?", ("battery", None)),
    ("Hey Zoro, battery level", ("battery", None)),
    ("How much battery is left?", ("battery", None)),
    ("Is the deck charging?", ("battery", None)),
])
def test_clear_commands_match(said, expected):
    assert match(said) == expected


@pytest.mark.parametrize("said", [
    "Stop it", "Stop listening", "Cancel that", "Forget it", "Shh", "Be quiet", "Shut up",
    "No", "Nope", "Nah", "No thanks", "No thank you", "No, that's all", "Nothing", "Nothing right now",
    "Nothing else, thanks", "I don't need anything right now", "I don't need anything", "Don't need anything else",
    "I don't want anything", "I'm good", "I'm good, thanks", "I'm fine for now", "All good", "I'm done", "Done",
    "That's all", "That's it, thanks", "That'll be all", "Not now", "Maybe later", "Thanks", "Thank you", "Thanks Zoro",
    "Okay, bye", "Bye", "Goodbye", "Good night", "Go away", "Leave it", "Leave me alone", "Hey Zoro, never mind",
    "Ezoro, I'm good.", "Hezoro, stop",
])
def test_dismissals_end_the_conversation(said):
    # each of these used to go to Hermes, which answered and reopened "Listening…"
    assert match(said) == ("end", None)


@pytest.mark.parametrize("said", [
    "No, play some jazz", "Thanks, what's the weather?", "I need a timer", "Not now, but remind me at five",
    "Stop the music", "Why did you stop?", "I'm good at chess", "Nothing is working on my laptop",
])
def test_requests_that_start_like_a_dismissal_are_not_one(said):
    assert match(said) != ("end", None)


@pytest.mark.parametrize("said", [
    "Play something chill and open music",  # compound: Hermes
    "Why did you stop?",
    "Can you tell me about focus techniques?",
    "Open the pod bay doors",                 # not a deck app
    "What time is it in Atlantis?",
    "Play something",                         # too vague to pick for you
    "Is it going to rain tomorrow?",
    "How do I make my laptop battery last longer?",  # a question for Hermes, not the deck's own battery
    "",
])
def test_everything_else_goes_to_hermes(said):
    assert match(said) is None


def test_spoken_time():
    t = datetime(2026, 11, 10, 13, 7, tzinfo=ZoneInfo("UTC"))
    assert intents.spoken_time("dubai", t) == "It's 5:07 PM in Dubai."
    assert intents.spoken_time("here", t) == "It's 6:37 PM."


class FakeSpotify:
    def __init__(self, playing=True, fail=False):
        self.playing, self.fail, self.calls = playing, fail, []

    async def now_playing(self):
        return {"is_playing": self.playing}

    async def control(self, action, value=None):
        if self.fail:
            raise SpotifyError("No Spotify device found. Open Spotify on the Mac.")
        self.calls.append(action)

    async def play_query(self, q):
        self.calls.append(("play", q))
        return "Blinding Lights by The Weeknd"


class FakeWeather:
    async def get(self):
        return {"cities": [{"city": "Bangalore", "temp": 24, "label": "Partly cloudy", "hi": 29, "lo": 19}]}


def run(intent, follow_up=False, **kw):
    published = []
    sp = kw.pop("spotify", FakeSpotify())
    res = asyncio.run(intents.run(intent, spotify=sp, weather=FakeWeather(), follow_up=follow_up,
                                  publish=lambda t, **d: published.append((t, d))))
    return res, sp, published


def test_stop_pauses_music_only_as_the_first_turn():
    res, sp, _ = run(("end", None))
    assert res == {"end": True} and sp.calls == ["pause"]
    res, sp, _ = run(("end", None), follow_up=True)
    assert res == {"end": True} and sp.calls == []


def test_commands_end_with_a_chime_and_deck_commands_are_published():
    res, _, pub = run(("open", "music"))
    assert res == {"earcon": True, "end": True} and pub == [("deck.command", {"action": "open", "app": "music"})]
    _, _, pub = run(("focus", ("start", 50)))
    assert pub == [("deck.command", {"action": "focus", "op": "start", "minutes": 50})]
    res, sp, _ = run(("play", "blinding lights"))
    assert res == {"say": "Playing Blinding Lights by The Weeknd.", "end": True}


def test_questions_are_spoken_and_keep_the_conversation_open():
    res, _, _ = run(("weather", "Bangalore"))
    assert res["end"] is False and res["say"] == "It's 24 degrees and partly cloudy in Bangalore. High of 29, low of 19."
    res, _, _ = run(("weather", "Mumbai"))
    assert "can't reach" in res["say"]
    res, _, _ = run(("weather", None))  # no city named: the first entry, wherever the deck is
    assert res["say"].startswith("It's 24 degrees and partly cloudy in Bangalore.")


def test_stop_stays_quiet_when_spotify_is_offline():
    class Offline(FakeSpotify):
        async def now_playing(self):
            raise SpotifyError("Spotify isn't connected yet. Tap Connect Spotify on the deck.")
    res, _, _ = run(("end", None), spotify=Offline())
    assert res == {"end": True}


def test_spotify_errors_are_spoken_briefly():
    res, _, _ = run(("next", None), spotify=FakeSpotify(fail=True))
    assert res == {"say": "No Spotify device found.", "end": True}


def test_battery_is_answered_from_the_decks_last_report():
    ask = lambda b: asyncio.run(intents.run(("battery", None), spotify=None, weather=None, publish=None,
                                            follow_up=False, battery=b))
    assert ask(None) == {"say": "I don't know the deck's battery yet.", "end": False}
    assert ask({"level": 0.64, "charging": False, "hours": 14})["say"] == "The deck is at 64 percent, about 14 hours left."
    assert ask({"level": 0.8, "charging": True, "hours": 17})["say"] == "The deck is at 80 percent and charging."


def test_song_and_look_phrases():
    for t in ("what's this song", "Hey Zoro, what song is this?", "what's playing", "name that song",
              "who sings this"):
        assert match(t) == ("song", None), t
    for t in ("what's this", "what is this thing", "look at this", "can you see this and tell me what it is",
              "what am I holding", "Zoro, what do you see?"):
        assert match(t) == ("look", None), t
    for t in ("what is that", "play a song", "what's the time"):
        assert match(t) not in (("song", None), ("look", None)), t


def test_cricket_score_is_answered_from_the_live_feed():
    for t in ("what's the score", "Hey Zoro, what's the cricket score?", "is India playing today", "how's India doing"):
        assert match(t) == ("score", None), t
    run = lambda state: asyncio.run(intents.run(("score", None), spotify=None, weather=None, publish=None,
                                                follow_up=False, cricket=state))["say"]
    assert run({"score": "India 245/6 * v Australia"}) == "India 245 for 6 versus Australia."
    assert run({}) == "No big match is on right now."


def test_play_requests_that_refer_back_go_to_hermes():
    for t in ("play the song you just found", "play the previous song that you found", "play that song again",
              "play the same one"):
        assert match(t) is None, t
    assert match("play Shape of You") == ("play", "Shape of You".lower())
    assert match("play last christmas") == ("play", "last christmas")
