"""moggr-server: serves the deck, enforces device auth, relays chat to Hermes, hosts MCP tools."""
import asyncio
import base64
import hmac
import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import brands, calendar, hermes, intents, jobs, mcp_tools, router, scores, songid
from .journal import Journal
from .mac import ART_ID, MacLink
from .auth import COOKIE, Auth
from .events import Hub
from .pages import Pages, run_cmd
from .reports import latest, summary
from .spotify import TRACK, Spotify, SpotifyError, changed
from .voice import CHUNK, Sentences, Voice, strip_wake, transcribe_cloud, unfinished
from .weather import Weather
from .code import Code

log = logging.getLogger("moggr")
# Zoro's fixed acknowledgements (deploy/hermes/SOUL-research.md says them word for word): kept as audio, so they
# play the moment they're said instead of after a TTS wait.
ACKS = ("On it, I'll send it to you on Telegram.", "On it, I'll tell you when it's live.",
        "On it.", "I'll get back to you when I have something.", "On it, give me a minute.", "I couldn't start that.",
        "That's already running.", "Cancelled.", "Done.", "More on screen.", "Sorry?", *filter(None, router.ACKS.values()))
PENDING_MAX = 30   # undelivered desk exchanges prepended to one Hermes turn (older ones go in the idle flush)
FLUSH_IDLE = 180   # seconds without any voice/chat turn before pending desk exchanges are sent to Hermes on their own
FLUSH_CHECK = 60   # seconds between checks
FLUSH_MAX_BACKOFF = 1800
FLUSH_PROMPT = ("[Desk log, answered without you; treat it as part of this conversation and save anything worth "
                "remembering with your memory tool. Reply only OK.]")
# Added to every spoken question (not Telegram or typed chat): Zoro answers like Alexa, not like a chat window.
VOICE_RULES = ("[Spoken reply, read aloud: one short sentence, under 20 words. For an action, just confirm what you did "
               "(\"Done, reminder set for 6.\"). No greeting, no filler, no follow-up question or offer unless you "
               "truly need an answer.]")
MAX_AUDIO = 2_000_000  # bytes; about 2 minutes of opus, far more than one request needs


def turn_id(request: Request) -> str:
    """The deck's X-Moggr-Turn header, so phone, deck and server log lines of one voice turn can be matched."""
    return re.sub(r"[^\w.-]", "", request.headers.get("x-moggr-turn", ""))[:40] or "-"


PUBLIC = {"/health", "/pair", "/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"}


def create_app(env: dict | None = None, client: httpx.AsyncClient | None = None, voice: Voice | None = None) -> FastAPI:
    env = env or os.environ
    owner = env.get("MOGGR_OWNER") or "User"  # how turns are labelled for Hermes's memory
    tz = ZoneInfo(env.get("MOGGR_TZ") or "UTC")
    data = Path(env.get("MOGGR_DATA", "data"))
    data.mkdir(parents=True, exist_ok=True)
    deck = Path(env.get("MOGGR_DECK", Path(__file__).resolve().parents[2] / "deck"))
    # Keep TLS connections (OpenAI is ~250 ms away) alive between voice turns.
    http = client or httpx.AsyncClient(limits=httpx.Limits(keepalive_expiry=120))
    auth = Auth(env["MOGGR_SECRET"], data)
    hub = Hub()
    weather = Weather(http, data)
    spotify = Spotify(http, env.get("SPOTIFY_CLIENT_ID", ""), env.get("SPOTIFY_CLIENT_SECRET", ""),
                      env.get("SPOTIFY_REDIRECT_URI", ""), data, env.get("SPOTIFY_DEVICE", ""))
    mcp_token = env["MOGGR_MCP_TOKEN"]
    mac_token = env.get("MOGGR_MAC_TOKEN", "")  # the Mac helper's bearer; no token, no /mac routes
    if mac_token:
        spotify.mac = MacLink()
    brand_marks = brands.Brands(http, data / "brands")
    pages = None
    if env.get("MOGGR_PAGES_PROJECT"):  # Cloudflare Pages: a separate site from the deck, so its cookie never applies
        pages = Pages(http, data / "pages", env["MOGGR_PAGES_PROJECT"], env["MOGGR_PAGES_URL"],
                      {k: env[k] for k in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID") if env.get(k)},
                      env.get("MOGGR_TELEGRAM_TO", ""), env.get("MOGGR_HERMES_BIN", "hermes"))
    reports = Path(env["MOGGR_HERMES_HOME"]) / "cron" / "output" if env.get("MOGGR_HERMES_HOME") else None
    meetings: dict = {}  # the calendar watcher's latest read, for the todays_meetings tool
    match: dict = {}     # the scores watcher's latest match, for "what's the score"
    code = None
    if pages and env.get("MOGGR_CODE_SPOOL"):  # Claude Code jobs (deploy/coder): need Pages for the deploy
        async def tell(text: str):
            if not env.get("MOGGR_TELEGRAM_TO"):
                return
            status, out = await run_cmd([env.get("MOGGR_HERMES_BIN", "hermes"), "send", "--to",
                                         env["MOGGR_TELEGRAM_TO"], text], {}, 30)
            if status != 0:
                log.warning("code news not sent to Telegram (%s): %s", status, out[-300:])
        code = Code(Path(env["MOGGR_CODE_SPOOL"]), data / "code.json", pages, tell,
                    lambda title, body: mcp_tools.notify(hub, title, body, present_only=True))
    mcp_app = mcp_tools.build(spotify, weather, hub, pages, reports, data / "notes.jsonl", meetings,
                              code).streamable_http_app(streamable_http_path="/", stateless_http=True,
                                                           json_response=True)
    voice = voice or Voice(Path(env.get("MOGGR_MODELS", "models")), env.get("MOGGR_STT_MODEL", "small.en"))
    chat_lock = asyncio.Lock()
    session = hermes.Session()
    # Turns the desk answers itself (fast lane, router, song ID) never reach Hermes. The journal keeps them on disk and
    # hands them to Hermes with the next question (so "play the song you just found" works), or on their own after a
    # quiet spell, so Hermes's memory misses nothing.
    journal = Journal(data / "desk-journal.jsonl")
    flush = {"task": None, "last_turn": time.monotonic(), "next": 0.0, "backoff": FLUSH_IDLE}

    recent: list[str] = []  # this conversation's turns (all routes), for the router's context
    unclear = {"streak": 0}  # "Sorry?" once; a second unclear turn in a row ends the conversation quietly

    def remember(said: str, answered: str):
        journal.add(f"{owner}: {said} | Desk: {answered}")
    tasks: set[asyncio.Task] = set()
    early: dict[str, tuple[float, asyncio.Future]] = {}  # text -> its synthesis, started when the "say" went out
    ack_pieces = {p for a in ACKS for p in (lambda s: s.feed(a + " ") + s.flush())(Sentences())}  # as a reply's opener
    ready: dict[str, bytes] = {}  # ack piece -> WAV

    def piece_wav(text: str) -> bytes:
        if text in ready:
            return ready[text]
        wav = voice.speak(text)
        if text in ack_pieces:
            ready[text] = wav  # also fills the cache lazily if the startup warm-up failed
        return wav

    def warm_acks():
        for piece in sorted(ack_pieces):
            try:
                piece_wav(piece)
            except Exception:
                log.exception("ack warm-up failed")
                return

    def voice_log(turn: str, **fields):
        """One line per voice turn (what Zoro heard, how it was handled, what it said, timings), for reviewing."""
        # ponytail: a JSONL file per day, never pruned (text only, ~100 KB a day of talk); prune if it grows.
        now = datetime.now(tz)
        try:
            (data / "voice").mkdir(exist_ok=True)
            with open(data / "voice" / f"{now:%Y-%m-%d}.jsonl", "a") as f:
                f.write(json.dumps({"at": f"{now:%H:%M:%S}", "turn": turn, **fields}) + "\n")
        except OSError:
            log.exception("voice log failed")

    def background(coro):
        task = asyncio.create_task(coro)
        tasks.add(task)  # keep a reference so the task isn't garbage-collected mid-run
        task.add_done_callback(tasks.discard)

    @asynccontextmanager
    async def lifespan(app):
        if env.get("MOGGR_VOICE_WARM") == "1":
            background(asyncio.to_thread(voice.warm))  # load speech models now, not on the first request
            background(asyncio.to_thread(warm_acks))
        background(spotify_push())
        background(flush_loop())
        if env.get("MOGGR_HERMES_HOME"):  # research reports: a deck notice once Hermes has delivered to Telegram
            background(jobs.watch(Path(env["MOGGR_HERMES_HOME"]) / "cron" / "jobs.json", research_notice))
            # meeting reminders: does nothing until Google is connected in Hermes (google_token.json)
            cals = [c.strip() for c in env.get("MOGGR_CALENDARS", "primary").split(",") if c.strip()]
            background(calendar.watch(Path(env["MOGGR_HERMES_HOME"]), cals, hub.publish, meeting_soon, state=meetings))
        if code:
            background(code.watch())
        if env.get("MOGGR_CRICKET", "1") == "1":  # a big match's live score on the desk, shown and never spoken
            background(scores.watch(http, hub.publish, state=match, watching=lambda: hub.listening))
        async with mcp_app.router.lifespan_context(mcp_app):  # mounted sub-apps don't run their own lifespan
            yield
        for task in list(tasks):
            task.cancel()
        await http.aclose()

    def research_notice(outcome: str, topic: str, job_id: str = ""):
        """A background task ended: its first line on the deck (spoken only while Devesh is there), all of it on
        Telegram. A task that stopped for him says so."""
        line = summary(latest(reports, job_id)) if outcome == "sent" and reports else ""
        if outcome != "sent":
            title, body = f"{topic} failed", "Details are on Telegram."
        elif line.lower().startswith("needs you"):
            need = line.split(":", 1)[-1].strip()
            title, body = f"{topic} needs you", need[:1].upper() + need[1:] or "Details are on Telegram."
        else:
            title, body = topic, line or "It's on Telegram."
        mcp_tools.notify(hub, title, body, present_only=True)

    def meeting_soon(event: dict):
        at = event["start"].astimezone(tz).strftime("%-I:%M %p")
        mcp_tools.notify(hub, "Meeting in 5 minutes", f"{event['title']} at {at}.")
        if env.get("MOGGR_TELEGRAM_TO"):
            background(run_cmd([env.get("MOGGR_HERMES_BIN", "hermes"), "send", "--to", env["MOGGR_TELEGRAM_TO"],
                                f"Meeting in 5 minutes: {event['title']} at {at}"], {}, 30))

    async def flush_once():
        """Send pending desk exchanges to Hermes on their own (no speech, nothing on the deck)."""
        sent = journal.pending()
        async with chat_lock:
            async for _ in hermes.stream_reply(http, env.get("HERMES_URL", "http://127.0.0.1:8642"), env["HERMES_KEY"],
                                               FLUSH_PROMPT + "\n" + "\n".join(line for _, line in sent), session.current()):
                pass
        journal.mark([i for i, _ in sent])
        log.info("desk journal flushed lines=%d", len(sent))

    async def flush_loop():
        while True:
            await asyncio.sleep(FLUSH_CHECK)
            now = time.monotonic()
            if (not journal.pending() or chat_lock.locked() or now - flush["last_turn"] < FLUSH_IDLE
                    or now < flush["next"]):
                continue
            flush["task"] = asyncio.create_task(flush_once())
            try:
                await flush["task"]
                flush["backoff"] = FLUSH_IDLE
            except asyncio.CancelledError:
                if not flush["task"].cancelled():
                    raise  # the loop itself is being stopped
            except Exception as e:  # Hermes down or anything else: wait longer each time, never stop the loop
                flush["next"] = time.monotonic() + flush["backoff"]
                flush["backoff"] = min(flush["backoff"] * 2, FLUSH_MAX_BACKOFF)
                log.warning("desk journal flush failed: %s", e)
            finally:
                flush["task"] = None

    async def make_way():
        """A voice or chat turn arrived: it goes first. A running flush is cancelled (its lines stay pending)."""
        flush["last_turn"] = time.monotonic()
        if (t := flush["task"]) and not t.done():
            t.cancel()
            await asyncio.wait([t])

    async def converse(text: str, image: str | None = None, hint: str = ""):
        """One Hermes turn (caller holds chat_lock): streams deltas to the deck and yields them. Raises HermesError.
        image: a data URL sent along with the text (the camera's "what's this")."""
        hub.publish("transcript.user", text=text)
        reply = ""
        try:
            # Hermes has no clock of its own; the desk's local time makes "in 20 minutes" or "what day is it" work.
            stamp = datetime.now(tz).strftime("%a %d %b %Y, %-I:%M %p %Z")
            sent = journal.pending(PENDING_MAX)
            earlier = ("[Earlier on the desk, answered without you; treat it as part of this conversation:\n"
                       + "\n".join(line for _, line in sent) + "]\n") if sent else ""
            async for delta in hermes.stream_reply(http, env.get("HERMES_URL", "http://127.0.0.1:8642"),
                                                   env["HERMES_KEY"],
                                                   f"{earlier}[Desk time: {stamp}] {text}" + (f"\n{hint}" if hint else ""),
                                                   session.current(), image):
                reply += delta
                hub.publish("transcript.delta", delta=delta)
                yield delta
        except hermes.HermesError as e:
            hub.publish("transcript.error", error=str(e))
            raise
        journal.mark([i for i, _ in sent])  # only now: a turn cut off midway may not have reached Hermes's history
        hub.publish("transcript.done", text=reply)

    async def fast_lane(text: str, follow_up: bool) -> dict | None:
        """Handle a clear command without Hermes; None when it isn't one."""
        intent = intents.match(text)
        if not intent:
            return None
        try:
            res = await intents.run(intent, spotify=spotify, weather=weather, publish=hub.publish, follow_up=follow_up,
                                    battery=hub.battery, cricket=match)
        except Exception:
            log.exception("fast-lane %s failed", intent[0])
            res = {"say": "That didn't work.", "end": True}
        res["kind"] = intent[0]  # for the log line
        if res.get("handoff"):
            return res  # Hermes answers it, and converse() shows it in the transcript
        hub.publish("transcript.user", text=text)
        hub.publish("transcript.done", text=res.get("say") or "Done.")
        if intent[0] != "end":
            remember(text, res.get("say") or f"done ({intent[0]})")
        return res

    async def warm_openai():
        try:
            await http.head("https://api.openai.com/v1/models", timeout=5,
                            headers={"Authorization": f"Bearer {env['OPENAI_API_KEY']}"})
        except httpx.HTTPError:
            pass

    async def hear(audio: bytes, turn: str, ctype: str = "audio/webm") -> str:
        t = time.perf_counter()
        via = "cloud"
        try:
            if not env.get("OPENAI_API_KEY"):
                via = "local"
            else:
                try:
                    return await transcribe_cloud(http, env["OPENAI_API_KEY"], audio, ctype=ctype)
                except Exception as e:  # outage, timeout, quota: local Whisper still works
                    log.warning("voice turn=%s stt cloud failed after %dms (%s); using local whisper",
                                turn, (time.perf_counter() - t) * 1000, type(e).__name__)
                    via = "local"
            return await asyncio.to_thread(voice.transcribe, audio)
        finally:
            log.info("voice turn=%s stt=%dms via=%s", turn, (time.perf_counter() - t) * 1000, via)

    def synth_early(text: str, after: asyncio.Future | None) -> asyncio.Future:
        """Start synthesizing a piece as soon as it's sent; /api/speak picks the result up."""
        now = time.monotonic()
        for k in [k for k, (at, _) in early.items() if now - at > 60]:  # never fetched (e.g. an error page)
            early.pop(k)[1].cancel()

        if text in ready:
            task = asyncio.get_running_loop().create_future()
            task.set_result(ready[text])
            early[text] = (now, task)
            return task

        async def run():
            if after:
                await asyncio.wait([after])  # in order: Kokoro's lock doesn't queue fairly
            return await asyncio.to_thread(piece_wav, text)
        task = asyncio.create_task(run())
        task.add_done_callback(lambda t: t.cancelled() or t.exception())  # a failure surfaces in /api/speak
        early[text] = (now, task)
        return task

    async def name_song(audio: bytes, ctype: str) -> str:
        """The deck's ~10 s recording after "what's this song?": name it and play it."""
        try:
            song = await songid.identify(http, audio, ctype, env.get("AUDD_API_TOKEN", ""))
        except songid.SongIdError as e:
            log.warning("song id failed: %s", e)
            return "I couldn't check that song right now."
        if not song or not song["title"]:
            return "I couldn't tell what song that is."
        name = f"{song['title']} by {song['artist']}" if song["artist"] else song["title"]
        if not song["uri"]:  # not on Spotify here: a search would play some other track or playlist
            return f"That's {name}."
        try:
            await spotify.play(song["uri"])
        except SpotifyError:
            return f"That's {name}."
        return f"That's {name}. Playing it."

    async def voice_events(audio: bytes, follow_up: bool, turn: str = "-", ctype: str = "audio/webm",
                           mode: str = "", prefix: str = ""):
        """NDJSON events for one voice turn: heard -> say* -> done, or end / error.
        An image body is the camera's "what's this" (no speech to hear); mode "song" is a recording to name.
        If the deck disconnects (you interrupted), the generator is closed: Hermes's stream and the lock are released."""
        line = lambda **d: json.dumps(d) + "\n"
        t0, last, said = time.perf_counter(), None, []
        ms = lambda: int((time.perf_counter() - t0) * 1000)

        def say(piece: str) -> str:
            nonlocal last
            last = synth_early(piece, last)
            said.append(piece)
            log.info("voice turn=%s say=%d at=%dms chars=%d", turn, len(said), ms(), len(piece))
            return line(type="say", text=piece)

        if len(audio) < 1000 and not prefix:  # an empty or cut-off recording: treat as silence
            yield line(type="end", no_speech=True)
            return
        image = f"data:{ctype};base64,{base64.b64encode(audio).decode()}" if ctype.startswith("image/") else None
        try:
            async with chat_lock:
                if mode == "song":
                    hub.publish("transcript.user", text="(what's this song?)")
                    reply = await name_song(audio, ctype)
                    log.info("voice turn=%s song=%dms", turn, ms())
                    hub.publish("transcript.done", text=reply)
                    remember("What's this song? (the desk listened to the room)", reply)
                    split = Sentences()
                    for piece in split.feed(reply + " ") + split.flush():
                        yield say(piece)
                    yield line(type="done", reply=reply, end=False)  # stay listening: "play it", "add it to likes"
                    return
                try:
                    text = "What is this I'm showing you? Answer in one or two short spoken sentences." if image \
                        else await hear(audio, turn, ctype) if len(audio) >= 1000 else ""
                    if ctype.startswith("audio/wav"):  # the phone's own wake-turn recording starts with "Hey Zoro"
                        text = strip_wake(text)
                    if prefix:  # the first half, said before a thinking pause
                        text = f"{prefix} {text}".strip()
                except Exception:
                    log.exception("transcription failed")
                    yield line(type="error", error="couldn't hear that")
                    return
                if len(text) < 2:
                    log.info("voice turn=%s no speech", turn)
                    voice_log(turn, heard=text, lane="none", ms=ms())
                    yield line(type="end", no_speech=True)
                    return
                if not image and not prefix and unfinished(text):  # cut off mid-sentence: listen for the rest
                    log.info("voice turn=%s unfinished at=%dms", turn, ms())
                    voice_log(turn, heard=text, lane="more", ms=ms())
                    yield line(type="more", text=text)
                    return
                yield line(type="heard", text="What's this?" if image else text)
                hint = ""
                res = None if image else await fast_lane(text, follow_up)
                if res is not None and res.get("handoff"):  # the desk couldn't do it alone: Zoro takes over
                    log.info("voice turn=%s lane=fast kind=%s handoff", turn, res.get("kind"))
                    yield say(res["handoff"])
                    hint = ("[Spotify's search is rate limited right now, so spotify_search_play won't work. "
                            "Find the song's open.spotify.com link with web search and play it with spotify_play_link.]")
                    res = None
                if not follow_up:
                    recent.clear()  # a new conversation
                if res is not None:
                    log.info("voice turn=%s lane=fast kind=%s at=%dms", turn, res.get("kind"), ms())
                    split = Sentences()
                    for piece in split.feed(res.get("say", "") + " ") + split.flush():
                        yield say(piece)
                    yield line(type="done", reply=res.get("say", ""), earcon=bool(res.get("earcon")), end=res["end"],
                               **({"action": res["action"]} if res.get("action") else {}))
                    log.info("voice turn=%s done=%dms", turn, ms())
                    voice_log(turn, heard=text, lane="fast", kind=res.get("kind"), said=res.get("say", ""), ms=ms())
                    recent.append(f"{owner}: {text} | Zoro: {res.get('say') or 'done'}")
                    return
                # Code decides first; the fast model only sees what code can't place (see router.py).
                ack = ""
                if not image and not hint:
                    key = router.guard(text)
                    if key and not follow_up:
                        route = ("HERMES", key)
                    else:  # follow-ups go through the router even on a guard hit: it may veto TV talk with IGNORE
                        route = await router.route(http, env.get("ANTHROPIC_API_KEY", ""), text, follow_up=follow_up,
                                                   recent=recent[-6:], memory=router.memory_text(env.get("MOGGR_HERMES_HOME")))
                        if key and route[0] != "IGNORE":
                            route = ("HERMES", key)
                    log.info("voice turn=%s route=%s at=%dms", turn, " ".join(route[:2]), ms())
                    if route[0] == "IGNORE":
                        voice_log(turn, heard=text, lane="ignore", ms=ms())
                        yield line(type="end", no_speech=True)
                        return
                    if route[0] == "UNCLEAR":
                        unclear["streak"] += 1
                        voice_log(turn, heard=text, lane="unclear", ms=ms())
                        if unclear["streak"] > 1:  # twice in a row: stop asking
                            unclear["streak"] = 0
                            yield line(type="end", no_speech=True)
                            return
                        yield say("Sorry?")
                        yield line(type="done", reply="Sorry?", end=False)
                        return
                    unclear["streak"] = 0
                    if route[0] == "SELF":
                        reply = route[2]
                        split = Sentences(limit=2)
                        for piece in split.feed(reply + " ") + split.flush():
                            yield say(piece)
                        hub.publish("transcript.user", text=text)
                        hub.publish("transcript.done", text=reply)
                        remember(text, reply)
                        recent.append(f"{owner}: {text} | Zoro: {reply}")
                        yield line(type="done", reply=reply, end=False)
                        voice_log(turn, heard=text, lane="self", category=route[1], said=reply, ms=ms())
                        return
                    ack = router.ACKS[route[1]]
                    if ack:
                        yield say(ack)  # pre-synthesized: plays at once while Hermes works
                current = (f"[This needs current information. Today is {datetime.now(tz):%A %d %B %Y}. "
                           "Search for today's or the most recent results (put the date in the query), use the newest "
                           "result, and if it isn't from today, say its date.]") if ack and route[1] in ("news", "score", "search") else ""
                hints = [h for h in (hint, VOICE_RULES, current,
                                     f'[The desk already said "{ack}" aloud. Start with the answer.]' if ack else "") if h]
                split, reply, first = Sentences(limit=2), "", None
                try:
                    async for delta in converse(text, image, "\n".join(hints)):
                        if not reply:
                            first = ms()
                            log.info("voice turn=%s lane=hermes first_text=%dms", turn, first)
                        reply += delta
                        for piece in split.feed(delta):
                            yield say(piece)
                except hermes.HermesError as e:
                    voice_log(turn, heard=text, lane="hermes", error=str(e), ms=ms())
                    yield line(type="error", error="Zoro didn't answer")
                    return
                for piece in split.flush():
                    yield say(piece)
                if split.more:
                    yield say("More on screen.")
                yield line(type="done", reply=reply, end=False)
                log.info("voice turn=%s done=%dms", turn, ms())
                recent.append(f"{owner}: {text} | Zoro: {reply[:200]}")
                voice_log(turn, heard="What's this? (photo)" if image else text, lane="hermes", ack=ack, said=reply,
                          first_text_ms=first, ms=ms())
        except GeneratorExit:  # you interrupted: nobody will fetch the rest
            for piece in said:
                if hit := early.pop(piece, None):
                    hit[1].cancel()
            raise

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.auth, app.state.hub, app.state.spotify = auth, hub, spotify
    app.state.voice_events, app.state.chat_lock, app.state.early = voice_events, chat_lock, early  # for tests

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/mcp"):
            given = request.headers.get("authorization", "")
            if not hmac.compare_digest(given, f"Bearer {mcp_token}"):
                return JSONResponse({"error": "unauthorized"}, 401)
        elif path.startswith("/mac/"):
            given = request.headers.get("authorization", "")
            if not mac_token or not hmac.compare_digest(given, f"Bearer {mac_token}"):
                return JSONResponse({"error": "unauthorized"}, 401)
        elif path not in PUBLIC and not auth.valid_token(request.cookies.get(COOKIE)):
            if path == "/":
                return FileResponse(deck / "unpaired.html", status_code=401)
            return JSONResponse({"error": "unpaired"}, 401)
        response = await call_next(request)
        # Deck files change on every deploy; make the WebView revalidate instead of running stale code.
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.get("/health")
    async def health():
        # Readable cross-origin so the phone's offline page can tell "app up" from a proxy error.
        return JSONResponse({"ok": True}, headers={"Access-Control-Allow-Origin": "*"})

    @app.get("/pair")
    async def pair(code: str = ""):
        token = auth.redeem(code)
        if not token:
            return JSONResponse({"error": "invalid or used pairing code"}, 401)
        r = RedirectResponse("/", 303)
        r.set_cookie(COOKIE, token, max_age=10 * 365 * 86400, httponly=True, secure=True, samesite="lax")
        return r

    @app.get("/events")
    async def events():
        return StreamingResponse(hub.stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/battery")
    async def battery(body: dict):
        """The deck reports its battery when it changes, so Zoro can answer "how's the battery?"."""
        level, charging, hours = body.get("level"), body.get("charging"), body.get("hours")
        if not (isinstance(level, (int, float)) and not isinstance(level, bool) and 0 <= level <= 1
                and isinstance(charging, bool) and type(hours) is int and 0 <= hours <= 200):
            return JSONResponse({"error": "bad battery report"}, 400)
        hub.battery = {"level": float(level), "charging": charging, "hours": hours, "at": int(time.time())}
        return {"ok": True}

    @app.post("/api/chat")
    async def chat(body: dict):
        await make_way()
        text = str(body.get("text", "")).strip()[:2000]
        if not text:
            return JSONResponse({"error": "empty"}, 400)
        if chat_lock.locked():
            return JSONResponse({"error": "busy"}, 409)

        async def run():
            async with chat_lock:
                if await fast_lane(text, follow_up=False) is None:
                    try:
                        async for _ in converse(text):
                            pass
                    except hermes.HermesError:
                        pass  # already published as transcript.error

        background(run())
        return JSONResponse({"ok": True}, 202)

    @app.post("/api/voice")
    async def voice_turn(request: Request, follow_up: bool = False):
        await make_way()
        """Raw audio body (webm/opus) -> NDJSON stream. The deck fetches /api/speak for each "say" as it arrives."""
        t, turn = time.perf_counter(), turn_id(request)
        audio = await request.body()
        log.info("voice turn=%s recv=%dms bytes=%d follow_up=%s", turn, (time.perf_counter() - t) * 1000, len(audio),
                 follow_up)
        if len(audio) > MAX_AUDIO:
            return JSONResponse({"error": "too long"}, 413)
        if chat_lock.locked():
            return JSONResponse({"error": "busy"}, 409)
        ctype = request.headers.get("content-type", "audio/webm")
        mode = request.headers.get("x-moggr-mode", "")
        prefix = unquote(request.headers.get("x-moggr-prefix", ""))[:500]  # the start of a question cut by a pause
        return StreamingResponse(voice_events(audio, follow_up, turn, ctype, mode, prefix), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.post("/api/speak")
    async def speak(request: Request, body: dict):
        text = str(body.get("text", "")).strip()
        if not text or len(text) > CHUNK * 2:
            return JSONResponse({"error": "bad length"}, 400)
        t, hit = time.perf_counter(), early.pop(text, None)
        try:
            wav = await (hit[1] if hit else asyncio.to_thread(piece_wav, text))
        except Exception:
            log.exception("speech synthesis failed")  # the reply is still on screen
            return JSONResponse({"error": "tts failed"}, 503)
        log.info("speak turn=%s chars=%d ready=%dms early=%s", turn_id(request), len(text),
                 (time.perf_counter() - t) * 1000, bool(hit))
        return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.get("/api/weather")
    async def get_weather():
        return await weather.get()

    @app.post("/api/location")
    async def location(body: dict):
        """The deck says where the phone is (city level), so the weather, AQI and Zoro follow it."""
        lat, lon, name = body.get("lat"), body.get("lon"), body.get("name", "")
        num = lambda v, top: isinstance(v, (int, float)) and not isinstance(v, bool) and -top <= v <= top
        if not (num(lat, 90) and num(lon, 180) and isinstance(name, str) and len(name) <= 60 and name.isprintable()):
            return JSONResponse({"error": "bad location"}, 400)
        weather.set_here(float(lat), float(lon), name.strip())
        return {"ok": True}

    watched = {"at": 0.0}  # when a deck last asked for Spotify itself: it stops asking while hidden or asleep

    async def spotify_push(every: float = 1.0, idle_after: float = 75.0, playing_every: float = 10.0,
                           idle_every: float = 60.0):
        """Watch Spotify here and push only real changes over /events, so the deck needn't poll.
        Runs only while a deck is connected and has asked recently. With the Mac helper online it does nothing (the
        helper pushes). Otherwise it asks the Web API every 10 s while playing and every 60 s when not: polling every
        2 s all day got the app blocked by Spotify for ~5 hours on 2026-11-14."""
        last, last_at, next_at = None, 0.0, 0.0
        while True:
            await asyncio.sleep(every)
            if not hub.listening or time.monotonic() - watched["at"] > idle_after or (spotify.mac and spotify.mac.online()):
                last, next_at = None, 0.0  # resync with a full push when a deck is back or the Mac goes away
                continue
            if time.monotonic() < next_at:
                continue
            try:
                body = await current_spotify()
            except Exception:
                log.exception("spotify push failed")
                next_at = time.monotonic() + idle_every
                continue
            now = time.monotonic()
            np = body.get("now") or {}
            left = (np.get("duration_ms", 0) - np.get("progress_ms", 0)) / 1000 + 1 if np.get("is_playing") else idle_every
            next_at = now + (body["retry_after"] if body.get("kind") == "rate_limited" and body.get("retry_after")
                             else min(playing_every if np.get("is_playing") else idle_every, max(1.0, left)))
            if changed(last, body, (now - last_at) * 1000):
                hub.publish("spotify", **body)
            last, last_at = body, now  # compare each poll with the one before, so drift never adds up to a "seek"

    async def current_spotify() -> dict:
        if not spotify.connected:
            return {"connected": False}
        try:
            now = await spotify.now_playing()
            if now is None and await spotify.no_device():
                return {"connected": True, "now": None, **SpotifyError(
                    "No Spotify device found. Open Spotify on the Mac or a speaker.", "no_device").body()}
            return {"connected": True, "now": now}
        except SpotifyError as e:
            return {"connected": True, **e.body()}

    @app.get("/api/spotify")
    async def spotify_state():
        watched["at"] = time.monotonic()
        if spotify.mac and spotify.mac.online():
            return {"connected": True, "now": spotify.mac.now_playing()}
        return await current_spotify()

    @app.post("/mac/state")
    async def mac_state(body: dict):
        """The Mac helper: what's playing on the Mac changed (or a heartbeat)."""
        keep = {k: body[k] for k in ("title", "artist", "album", "app", "playing", "duration", "elapsed", "art_id", "uri",
                                     "volume", "shuffle", "repeat", "site")
                if k in body and isinstance(body[k], (str, int, float, bool))}
        state = {k: v[:300] if isinstance(v, str) else v for k, v in keep.items()}
        state["brand"] = await brand_marks.lookup(state.get("site"), state.get("app"))
        spotify.mac.update(state)
        hub.publish("spotify", connected=True, now=spotify.mac.now_playing())
        # it keeps only the last ARTS covers: a song played hours ago comes back without its cover, so ask for it again
        return {"ok": True, "need_art": bool(state.get("art_id")) and state["art_id"] not in spotify.mac.arts}

    @app.post("/mac/art")
    async def mac_art(request: Request, id: str):
        """The Mac helper: the picture behind an art_id (a YouTube thumbnail, an album cover), sent once."""
        mime = request.headers.get("content-type", "")
        data = await request.body()
        if not ART_ID.fullmatch(id) or mime not in ("image/jpeg", "image/png", "image/webp") or not 0 < len(data) <= 1_000_000:
            return JSONResponse({"error": "bad artwork"}, 400)
        spotify.mac.put_art(id, mime, data)
        if spotify.mac.state.get("art_id") == id:  # the song it belongs to is showing: give the deck its picture
            hub.publish("spotify", connected=True, now=spotify.mac.now_playing())
        return {"ok": True}

    @app.get("/api/mac/art/{art_id}")
    async def mac_art_get(art_id: str):
        got = spotify.mac.arts.get(art_id) if spotify.mac else None
        if not got:
            return JSONResponse({"error": "no such artwork"}, 404)
        return Response(got[1], media_type=got[0], headers={"Cache-Control": "private, max-age=86400, immutable"})

    @app.get("/api/mac/logo/{slug}.svg")
    async def mac_logo(slug: str):
        svg = await brand_marks.svg(slug)
        if svg is None:
            return JSONResponse({"error": "no such logo"}, 404)
        return Response(svg, media_type="image/svg+xml", headers={  # used as a CSS mask only: never let it run script
            "Cache-Control": "private, max-age=604800", "Content-Security-Policy": "default-src 'none'; sandbox"})

    @app.get("/api/mac/recent")
    async def mac_recent():
        return {"items": spotify.mac.recent if spotify.mac else []}

    @app.get("/mac/commands")
    async def mac_commands(wait: float = 25):
        """The Mac helper's long-poll for playback commands."""
        return await spotify.mac.take(max(0.0, min(wait, 30.0)))

    app.state.spotify_push, app.state.watched = spotify_push, watched  # for tests

    @app.get("/api/spotify/playlists")
    async def spotify_playlists():
        try:
            return {"playlists": await spotify.playlists()}
        except SpotifyError as e:
            return {"playlists": [], **e.body()}

    # Browse and library routes sit above the POST /api/spotify/{action} catch-all, which would swallow them.
    @app.get("/api/spotify/search")
    async def spotify_search(q: str = ""):
        try:
            return {"results": await spotify.search(q)}
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.post("/api/spotify/queue")
    async def spotify_queue(body: dict | None = None):
        uri = str((body or {}).get("uri", ""))
        if not TRACK.fullmatch(uri):
            return JSONResponse({"error": "not a Spotify song"}, 400)
        try:
            await spotify.add_to_queue(uri)
            return {"ok": True}
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.get("/api/spotify/upnext")
    async def spotify_upnext(queue_only: bool = False):
        try:
            return await spotify.up_next(queue_only)
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.get("/api/spotify/devices")
    async def spotify_devices():
        try:
            return {"devices": await spotify.devices()}
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.get("/api/spotify/saved")
    async def spotify_is_saved(uri: str = ""):
        if not TRACK.fullmatch(uri):
            return JSONResponse({"error": "not a Spotify song"}, 400)
        try:
            return {"saved": await spotify.is_saved(uri)}
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.post("/api/spotify/saved")
    async def spotify_set_saved(body: dict | None = None):
        body = body or {}
        uri = str(body.get("uri", ""))
        if not TRACK.fullmatch(uri):
            return JSONResponse({"error": "not a Spotify song"}, 400)
        try:
            await spotify.set_saved(uri, bool(body.get("saved")))
            return {"ok": True}
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.post("/api/duck")
    async def duck():  # called when a conversation starts
        if env.get("OPENAI_API_KEY"):  # open the connection now so the first transcription skips the TLS handshake
            background(warm_openai())
        try:
            await spotify.duck()
        except SpotifyError:
            pass  # no music, no Spotify: nothing to duck
        return {"ok": True}

    @app.post("/api/unduck")
    async def unduck():
        try:
            await spotify.unduck()
        except SpotifyError:
            pass
        return {"ok": True}

    @app.post("/api/spotify/{action}")
    async def spotify_action(action: str, body: dict | None = None):
        body = body or {}
        try:
            if action == "play" and body.get("uri"):
                offset = body.get("offset")
                if not str(body["uri"]).startswith("spotify:") or (offset and not TRACK.fullmatch(str(offset))):
                    return JSONResponse({"error": "not a Spotify link"}, 400)
                await spotify.play(str(body["uri"]), str(offset) if offset else None)
            else:
                await spotify.control(action, body.get("value"))
            return {"ok": True}
        except SpotifyError as e:
            return JSONResponse(e.body(), 400)

    @app.get("/spotify/login")
    async def spotify_login():
        nonce = secrets.token_hex(8)
        return RedirectResponse(spotify.authorize_url(f"{nonce}.{auth.sign(nonce)}"))

    @app.get("/spotify/callback")
    async def spotify_callback(code: str = "", state: str = "", error: str = ""):
        nonce, _, sig = state.partition(".")
        if error or not code or not auth.verify(nonce, sig):
            return JSONResponse({"error": error or "bad state"}, 400)
        try:
            await spotify.exchange(code)
        except SpotifyError as e:
            return JSONResponse({"error": str(e)}, 400)
        return RedirectResponse("/", 303)

    app.mount("/mcp", mcp_app)

    @app.get("/")
    async def index():
        return FileResponse(deck / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/", StaticFiles(directory=deck), name="deck")
    return app


def main():  # uvicorn factory entrypoint: uvicorn moggr.app:main --factory
    # uvicorn only configures its own loggers; without this the moggr.* timing lines never reach the journal
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    return create_app()
