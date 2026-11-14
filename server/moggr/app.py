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
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import calendar, cricket, hermes, intents, jobs, mcp_tools, songid
from .auth import COOKIE, Auth
from .events import Hub
from .pages import Pages, run_cmd
from .spotify import TRACK, Spotify, SpotifyError, changed
from .voice import CHUNK, Sentences, Voice, strip_wake, transcribe_cloud
from .weather import Weather

log = logging.getLogger("moggr")
# Zoro's fixed acknowledgements (deploy/hermes/SOUL-research.md says them word for word): kept as audio, so they
# play the moment they're said instead of after a TTS wait.
ACKS = ("On it, I'll send it to you on Telegram.", "On it, give me a minute.", "I couldn't start that.",
        "That's already running.", "Cancelled.", "Done.")
ASIDE_MAX = 12  # desk-only exchanges kept for Hermes's next turn
MAX_AUDIO = 2_000_000  # bytes; about 2 minutes of opus, far more than one request needs


def turn_id(request: Request) -> str:
    """The deck's X-Moggr-Turn header, so phone, deck and server log lines of one voice turn can be matched."""
    return re.sub(r"[^\w.-]", "", request.headers.get("x-moggr-turn", ""))[:40] or "-"


PUBLIC = {"/health", "/pair", "/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"}


def create_app(env: dict | None = None, client: httpx.AsyncClient | None = None, voice: Voice | None = None) -> FastAPI:
    env = env or os.environ
    data = Path(env.get("MOGGR_DATA", "data"))
    data.mkdir(parents=True, exist_ok=True)
    deck = Path(env.get("MOGGR_DECK", Path(__file__).resolve().parents[2] / "deck"))
    # Keep TLS connections (OpenAI is ~250 ms away) alive between voice turns.
    http = client or httpx.AsyncClient(limits=httpx.Limits(keepalive_expiry=120))
    auth = Auth(env["MOGGR_SECRET"], data)
    hub = Hub()
    weather = Weather(http)
    spotify = Spotify(http, env.get("SPOTIFY_CLIENT_ID", ""), env.get("SPOTIFY_CLIENT_SECRET", ""),
                      env.get("SPOTIFY_REDIRECT_URI", ""), data, env.get("SPOTIFY_DEVICE", ""))
    mcp_token = env["MOGGR_MCP_TOKEN"]
    pages = None
    if env.get("MOGGR_PAGES_PROJECT"):  # Cloudflare Pages: a separate site from the deck, so its cookie never applies
        pages = Pages(http, data / "pages", env["MOGGR_PAGES_PROJECT"], env["MOGGR_PAGES_URL"],
                      {k: env[k] for k in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID") if env.get(k)},
                      env.get("MOGGR_TELEGRAM_TO", ""), env.get("MOGGR_HERMES_BIN", "hermes"))
    reports = Path(env["MOGGR_HERMES_HOME"]) / "cron" / "output" if env.get("MOGGR_HERMES_HOME") else None
    meetings: dict = {}  # the calendar watcher's latest read, for the todays_meetings tool
    match: dict = {}     # the cricket watcher's latest India score, for "what's the score"
    mcp_app = mcp_tools.build(spotify, weather, hub, pages, reports, data / "notes.jsonl", meetings).streamable_http_app(streamable_http_path="/", stateless_http=True,
                                                           json_response=True)
    voice = voice or Voice(Path(env.get("MOGGR_MODELS", "models")), env.get("MOGGR_STT_MODEL", "small.en"))
    chat_lock = asyncio.Lock()
    session = hermes.Session()
    # Turns the desk answers itself (fast lane, song ID) never reach Hermes. They're kept here and handed to Hermes
    # with the next question, so "play the song you just found" works. Server memory only; ASIDE_MAX newest.
    aside: list[str] = []

    def remember(said: str, answered: str):
        aside.append(f"Devesh: {said} | Desk: {answered}")
        del aside[:-ASIDE_MAX]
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
        if env.get("MOGGR_HERMES_HOME"):  # research reports: a deck notice once Hermes has delivered to Telegram
            background(jobs.watch(Path(env["MOGGR_HERMES_HOME"]) / "cron" / "jobs.json", research_notice))
            # meeting reminders: does nothing until Google is connected in Hermes (google_token.json)
            cals = [c.strip() for c in env.get("MOGGR_CALENDARS", "primary").split(",") if c.strip()]
            background(calendar.watch(Path(env["MOGGR_HERMES_HOME"]), cals, hub.publish, meeting_soon, state=meetings))
        if env.get("MOGGR_CRICKET", "1") == "1":  # India's live score on the desk, wickets read aloud
            background(cricket.watch(http, hub.publish, lambda score: mcp_tools.notify(hub, "Wicket", cricket.spoken(score)),
                                     state=match))
        async with mcp_app.router.lifespan_context(mcp_app):  # mounted sub-apps don't run their own lifespan
            yield
        for task in list(tasks):
            task.cancel()
        await http.aclose()

    def research_notice(outcome: str, topic: str):
        if outcome == "sent":
            mcp_tools.notify(hub, "Research ready", f"{topic} is on Telegram.")
        else:
            mcp_tools.notify(hub, "Research failed", f"{topic}. Details are on Telegram.")

    def meeting_soon(event: dict):
        at = event["start"].astimezone(ZoneInfo("Asia/Kolkata")).strftime("%-I:%M %p")
        mcp_tools.notify(hub, "Meeting in 5 minutes", f"{event['title']} at {at}.")
        if env.get("MOGGR_TELEGRAM_TO"):
            background(run_cmd([env.get("MOGGR_HERMES_BIN", "hermes"), "send", "--to", env["MOGGR_TELEGRAM_TO"],
                                f"Meeting in 5 minutes: {event['title']} at {at}"], {}, 30))

    async def converse(text: str, image: str | None = None):
        """One Hermes turn (caller holds chat_lock): streams deltas to the deck and yields them. Raises HermesError.
        image: a data URL sent along with the text (the camera's "what's this")."""
        hub.publish("transcript.user", text=text)
        reply = ""
        try:
            # Hermes has no clock of its own; the desk's local time makes "in 20 minutes" or "what day is it" work.
            stamp = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%a %d %b %Y, %-I:%M %p IST")
            sent = list(aside)
            earlier = ("[Earlier on the desk, answered without you; treat it as part of this conversation:\n"
                       + "\n".join(sent) + "]\n") if sent else ""
            async for delta in hermes.stream_reply(http, env.get("HERMES_URL", "http://127.0.0.1:8642"),
                                                   env["HERMES_KEY"], f"{earlier}[Desk time: {stamp}] {text}",
                                                   session.current(), image):
                if sent:  # Hermes has it now (in its session history); don't send it again
                    del aside[:len(sent)]
                    sent = []
                reply += delta
                hub.publish("transcript.delta", delta=delta)
                yield delta
        except hermes.HermesError as e:
            hub.publish("transcript.error", error=str(e))
            raise
        hub.publish("transcript.done", text=reply)

    async def fast_lane(text: str, follow_up: bool) -> dict | None:
        """Handle a clear command without Hermes; None when it isn't one."""
        intent = intents.match(text)
        if not intent:
            return None
        hub.publish("transcript.user", text=text)
        try:
            res = await intents.run(intent, spotify=spotify, weather=weather, publish=hub.publish, follow_up=follow_up,
                                    battery=hub.battery, cricket=match)
        except Exception:
            log.exception("fast-lane %s failed", intent[0])
            res = {"say": "That didn't work.", "end": True}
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
                           mode: str = ""):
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

        if len(audio) < 1000:  # an empty or cut-off recording: treat as silence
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
                        else await hear(audio, turn, ctype)
                    if ctype.startswith("audio/wav"):  # the phone's own wake-turn recording starts with "Hey Zoro"
                        text = strip_wake(text)
                except Exception:
                    log.exception("transcription failed")
                    yield line(type="error", error="couldn't hear that")
                    return
                if len(text) < 2:
                    log.info("voice turn=%s no speech", turn)
                    yield line(type="end", no_speech=True)
                    return
                yield line(type="heard", text="What's this?" if image else text)
                if not image and (res := await fast_lane(text, follow_up)) is not None:
                    log.info("voice turn=%s lane=fast at=%dms", turn, ms())
                    split = Sentences()
                    for piece in split.feed(res.get("say", "") + " ") + split.flush():
                        yield say(piece)
                    yield line(type="done", reply=res.get("say", ""), earcon=bool(res.get("earcon")), end=res["end"],
                               **({"action": res["action"]} if res.get("action") else {}))
                    log.info("voice turn=%s done=%dms", turn, ms())
                    return
                split, reply = Sentences(), ""
                try:
                    async for delta in converse(text, image):
                        if not reply:
                            log.info("voice turn=%s lane=hermes first_text=%dms", turn, ms())
                        reply += delta
                        for piece in split.feed(delta):
                            yield say(piece)
                except hermes.HermesError:
                    yield line(type="error", error="Zoro didn't answer")
                    return
                for piece in split.flush():
                    yield say(piece)
                yield line(type="done", reply=reply, end=False)
                log.info("voice turn=%s done=%dms", turn, ms())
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
        return StreamingResponse(voice_events(audio, follow_up, turn, ctype, mode), media_type="application/x-ndjson",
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

    watched = {"at": 0.0}  # when a deck last asked for Spotify itself: it stops asking while hidden or asleep

    async def spotify_push(every: float = 2.0, idle_after: float = 75.0):
        """Watch Spotify here and push only real changes over /events, so the deck needn't poll every 2 s
        (each poll woke the phone's Wi-Fi). Runs only while a deck is connected and has asked recently."""
        last, last_at = None, 0.0
        while True:
            await asyncio.sleep(every)
            if not hub.listening or time.monotonic() - watched["at"] > idle_after:
                last = None  # resync with a full push when a deck is back
                continue
            try:
                body = await current_spotify()
            except Exception:
                log.exception("spotify push failed")
                continue
            now = time.monotonic()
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
        return await current_spotify()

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
