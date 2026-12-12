"""Fast lane: clear desk commands handled by moggr itself, without a Hermes round-trip.

match() only accepts whole utterances of a known shape; anything else (or anything compound) returns None
and goes to Hermes. A missed match costs a few seconds; a wrong match does the wrong thing, so stay narrow.
"""
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .voice import strip_wake

# Spoken name -> deck app (deck/lib/route.js APP_NAMES).
APPS = {
    "home": "home", "home screen": "home", "music": "music", "spotify": "music", "player": "music",
    "clock": "clock", "clocks": "clock", "zoro": "zoro", "dashboard": "home",
    "weather": "weather", "world clock": "world", "world clocks": "world", "world time": "world",
    "focus": "focus", "focus timer": "focus", "timer": "focus", "apps": "apps", "android apps": "apps",
    "all apps": "launcher", "launcher": "launcher",
}
# Cities for "time in X" (the deck's world clocks plus a few common ones).
ZONES = {
    "here": os.environ.get("MOGGR_TZ") or "UTC", "bangalore": "Asia/Kolkata", "bengaluru": "Asia/Kolkata", "mumbai": "Asia/Kolkata",
    "india": "Asia/Kolkata", "delhi": "Asia/Kolkata", "new york": "America/New_York", "london": "Europe/London",
    "dubai": "Asia/Dubai", "san francisco": "America/Los_Angeles", "singapore": "Asia/Singapore",
    "tokyo": "Asia/Tokyo",
}
WORDS = {"five": 5, "ten": 10, "fifteen": 15, "twenty": 20, "twenty five": 25, "thirty": 30, "forty": 40,
         "forty five": 45, "fifty": 50, "sixty": 60, "an hour": 60, "one hour": 60, "half an hour": 30}
STEP = 15  # volume change for "louder" / "quieter"

# Ways of saying "that's all, Zoro". Anything not matched goes to Hermes, which answers and reopens the follow-up, so
# a missing dismissal feels like Zoro won't stop listening.
_END = (r"((ok|okay|oh|um|uh|no|nah|nope) )*("
        r"stop( it| talking| listening)?|cancel( that| it)?|never ?mind|forget (it|about it)|enough"
        r"|(be )?quiet|shut up|sh+|shush|hush|silence"
        r"|no|nope|nah|nothing( else)?|no thanks|no thank you"
        r"|(i )?(don'?t|do not) (need|want) anything( else)?"
        r"|(i'?m|i am|we'?re) (good|fine|done|ok|okay|all good|all set)|all good|all set|done"
        r"|(that'?s|that is|that'?ll be) (all|it|enough|fine)|not now|(maybe )?later"
        r"|thanks|thank you|thanks a lot|bye|bye bye|goodbye|good night|see you( later)?|go away|leave it|leave me alone"
        r")( (for now|right now|now|at the moment|thanks|thank you|zoro|bye))*")
# "What's this song?": named from Spotify if the desk is playing, else from a 10 s recording (deck action "song").
_SONG = (r"(what'?s|what is|which|what) (this|that|the) song( is (this|that|playing))?( playing)?|what song is (this|that|playing)"
         r"|(name|identify|recogni[sz]e) (this|that|the) song|what'?s playing( right now| now)?|what am i (listening|hearing) to"
         r"|who (sings|sang) (this|that)( song)?")
# "Zoro, what's this?": a front-camera snapshot goes to Hermes (deck action "look").
_LOOK = (r"((what'?s|what is) this( thing| object| here)?|look at this|(look|see) what i'?m holding|what am i holding"
         r"|what do you see|identify this|tell me what (this|it) is|(see|look at) this and tell me what (this|it) is"
         r"|(do you )?see this)( zoro)?")
_MIN = r"(\d{1,3}|" + "|".join(sorted(WORDS, key=len, reverse=True)) + r")"


def _minutes(s: str | None) -> int | None:
    if not s:
        return None
    n = int(s) if s.isdigit() else WORDS[s]
    return max(1, min(n, 180))


def normalize(text: str) -> str:
    t = text.lower().replace("’", "'")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = strip_wake(t)  # the wake word often lands in the transcript
    t = re.sub(r"^(please |can you |could you |would you )+", "", t)
    return re.sub(r" please$", "", t).strip()


def match(text: str) -> tuple | None:
    """Return (kind, arg) for a clear command, else None. Kinds: end, pause, resume, next, previous,
    volume, louder, quieter, play, open, focus, weather, time, battery, song, look, score."""
    t = normalize(text)
    if re.fullmatch(r"(what'?s|what is) (the )?(cricket |india'?s |india )?score( now)?|(cricket|match) score|how'?s india doing"
                    r"|(is there|any) (an )?india match( today| on)?|is india playing( today)?", t):
        return ("score", None)
    if re.fullmatch(_SONG, t):
        return ("song", None)
    if re.fullmatch(_LOOK, t):  # before the compound check: "see this and tell me what it is" is one ask
        return ("look", None)
    if not t or re.search(r"\b(and|then|also|after that|but)\b", t):
        return None  # compound or chatty: let Hermes handle it
    if re.fullmatch(_END, t):
        return ("end", None)
    if re.fullmatch(r"(pause|pause( the)? (music|song|spotify)|stop( the)? (music|song|spotify))", t):
        return ("pause", None)
    if re.fullmatch(r"(resume|unpause|continue|play|resume( the)? music|play( the)? music|play spotify|keep playing)", t):
        return ("resume", None)
    if re.fullmatch(r"(next|skip|skip it|skip this( one)?|(play )?(the )?next (song|track|one)|skip( this| the)? (song|track))", t):
        return ("next", None)
    if re.fullmatch(r"(previous|(play )?(the )?previous (song|track|one)|(play )?(the )?last (song|track)|go back a (song|track))", t):
        return ("previous", None)
    if m := re.fullmatch(r"(set )?(the )?volume (to )?(\d{1,3})( percent)?", t):
        return ("volume", min(100, int(m[4])))
    if re.fullmatch(r"(louder|turn it up|volume up|turn up( the)? (music|volume)|turn( the)? (music|volume) up)", t):
        return ("louder", STEP)
    if re.fullmatch(r"(quieter|softer|turn it down|volume down|turn down( the)? (music|volume)|turn( the)? (music|volume) down)", t):
        return ("quieter", STEP)
    if m := re.fullmatch(r"(start|begin|set|stop|end|cancel|reset|pause|resume) (a |the |my )?(focus|focus session|focus timer|timer|deep work)( for " + _MIN + r" minutes?| for " + _MIN + r")?", t):
        op = {"begin": "start", "set": "start", "end": "stop", "cancel": "stop", "reset": "stop", "resume": "start"}.get(m[1], m[1])
        return ("focus", (op, _minutes(m[5] or m[6]) if op == "start" else None))
    if m := re.fullmatch(r"(start )?(a |an )?" + _MIN + r" minutes? (focus|timer|focus session)", t):
        return ("focus", ("start", _minutes(m[3])))
    if m := re.fullmatch(r"focus( for " + _MIN + r" minutes?)?", t):
        return ("focus", ("start", _minutes(m[2])))
    if m := re.fullmatch(r"(open|show( me)?|go to|switch to|take me to|launch) (the |my )?(.+?)( app| screen| page)?", t):
        return ("open", APPS[m[4]]) if m[4] in APPS else None
    if m := re.fullmatch(r"(what'?s |what is |how'?s |how is )?(the )?weather( like)?( (in|at) (bangalore|bengaluru|mumbai))?( (today|now|right now|outside))?", t):
        return ("weather", m[6] and ("Mumbai" if m[6] == "mumbai" else "Bangalore"))  # no city: wherever the deck is
    if re.fullmatch(r"(how'?s |how is |what'?s |what is |check )?(the |your |my )?(deck'?s? |phone'?s? )?battery( level| life)?( like)?"
                    r"|how much battery( is left| do you have| left)?|(is the|are you) (deck |phone )?charging", t):
        return ("battery", None)
    if m := re.fullmatch(r"(what time is it|what'?s the time|what is the time|time|current time|tell me the time)( (in|at) (.+?))?( (right )?now)?", t):
        place = m[4] or "here"
        return ("time", place) if place in ZONES else None
    if m := re.fullmatch(r"(play|put on|play me|queue up) (some |the |a |my )?(.+?)( on spotify)?", t):
        q = m[3]
        if re.search(r"\byou (just )?(found|identified|named|heard|told|said|played|mentioned)\b|\b(previous|earlier|again|same)\b"
                     r"|\bthat (song|track|one)\b|\b(last|other) (song|track|one)\b", q):
            return None  # refers back to the conversation: Hermes knows what "that song" was, a Spotify search doesn't
        if q in ("music", "spotify", "it", "something", "anything", "a song", "songs"):
            return ("resume", None) if q in ("music", "spotify", "it") else None
        return ("play", q)
    return None


def spoken_battery(b: dict | None) -> str:
    if not b:
        return "I don't know the deck's battery yet."
    pct = round(b["level"] * 100)
    if b["charging"]:
        return f"The deck is at {pct} percent and charging."
    return f"The deck is at {pct} percent, about {b['hours']} hours left."


def spoken_time(place: str, now: datetime | None = None) -> str:
    now = (now or datetime.now(ZoneInfo("UTC"))).astimezone(ZoneInfo(ZONES[place]))
    clock = now.strftime("%-I:%M %p")
    return f"It's {clock}." if place == "here" else f"It's {clock} in {place.title()}."


async def run(intent: tuple, *, spotify, weather, publish, follow_up: bool, battery: dict | None = None,
              cricket: dict | None = None) -> dict:
    """Carry out a matched command. Returns {"say": text?, "earcon": bool?, "end": bool}:
    commands end the conversation (a chime, or a short spoken confirmation); questions keep it open."""
    from .spotify import SpotifyError
    kind, arg = intent
    try:
        if kind == "end":
            # "Hey Zoro, stop" with music on means the music; mid-conversation it means Zoro.
            try:
                if not follow_up and ((await spotify.now_playing()) or {}).get("is_playing"):
                    await spotify.control("pause")
            except SpotifyError:
                pass  # no music to stop: just end quietly
            return {"end": True}
        if kind in ("pause", "next", "previous"):
            await spotify.control(kind)
            return {"earcon": True, "end": True}
        if kind == "resume":
            await spotify.control("play")
            return {"earcon": True, "end": True}
        if kind == "volume":
            await spotify.set_volume(arg)
            return {"earcon": True, "end": True}
        if kind in ("louder", "quieter"):
            await spotify.nudge_volume(arg if kind == "louder" else -arg)
            return {"earcon": True, "end": True}
        if kind == "play":
            try:
                return {"say": f"Playing {await spotify.play_query(arg)}.", "end": True}
            except SpotifyError as e:
                if e.kind == "rate_limited":  # Spotify's search is blocked: Zoro finds the song's link on the web
                    return {"handoff": "Spotify's search is down, so I'm finding it another way.", "end": False}
                raise
        if kind == "open":
            publish("deck.command", action="open", app=arg)
            return {"earcon": True, "end": True}
        if kind == "focus":
            op, minutes = arg
            publish("deck.command", action="focus", op=op, minutes=minutes)
            return {"earcon": True, "end": True}
        if kind == "weather":
            cities = (await weather.get())["cities"]
            city = next((c for c in cities if c["city"] == arg), None) if arg else (cities or [None])[0]
            if not city:
                return {"say": "I can't reach the weather right now.", "end": False}
            where = "here" if city["city"] == "Here" else f"in {city['city']}"
            return {"say": f"It's {city['temp']} degrees and {city['label'].lower()} {where}. "
                           f"High of {city['hi']}, low of {city['lo']}."
                           + (f" Air quality is {city['aqi_label'].lower()}, {city['aqi']}." if "aqi" in city else ""),
                    "end": False}
        if kind == "score":
            from .scores import spoken
            score = (cricket or {}).get("score")
            return {"say": f"{spoken(score)}." if score else "No big match is on right now.", "end": False}
        if kind == "song":
            try:
                now = await spotify.now_playing()
            except SpotifyError:
                now = None
            if now and now.get("is_playing") and now.get("title"):
                return {"say": f"This is {now['title']} by {now['artist']}.", "end": False}
            return {"say": "Listening.", "end": False, "action": "song"}
        if kind == "look":
            return {"say": "Show me.", "end": False, "action": "look"}
        if kind == "time":
            return {"say": spoken_time(arg), "end": False}
        if kind == "battery":
            return {"say": spoken_battery(battery), "end": False}
    except SpotifyError as e:
        return {"say": str(e).split(". ")[0].rstrip(".") + ".", "end": True}
    raise ValueError(f"unknown intent {kind}")
