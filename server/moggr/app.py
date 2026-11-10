"""moggr-server: serves the deck, enforces device auth, relays chat to Hermes, hosts MCP tools."""
import asyncio
import hmac
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import hermes, mcp_tools
from .auth import COOKIE, Auth
from .events import Hub
from .spotify import Spotify, SpotifyError
from .voice import CHUNK, Voice, chunks
from .weather import Weather

log = logging.getLogger("moggr")
MAX_AUDIO = 2_000_000  # bytes; about 2 minutes of opus, far more than one request needs

PUBLIC = {"/health", "/pair", "/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"}


def create_app(env: dict | None = None, client: httpx.AsyncClient | None = None, voice: Voice | None = None) -> FastAPI:
    env = env or os.environ
    data = Path(env.get("MOGGR_DATA", "data"))
    data.mkdir(parents=True, exist_ok=True)
    deck = Path(env.get("MOGGR_DECK", Path(__file__).resolve().parents[2] / "deck"))
    http = client or httpx.AsyncClient()
    auth = Auth(env["MOGGR_SECRET"], data)
    hub = Hub()
    weather = Weather(http)
    spotify = Spotify(http, env.get("SPOTIFY_CLIENT_ID", ""), env.get("SPOTIFY_CLIENT_SECRET", ""),
                      env.get("SPOTIFY_REDIRECT_URI", ""), data, env.get("SPOTIFY_DEVICE", ""))
    mcp_token = env["MOGGR_MCP_TOKEN"]
    mcp_app = mcp_tools.build(spotify).streamable_http_app(streamable_http_path="/", stateless_http=True,
                                                           json_response=True)
    voice = voice or Voice(Path(env.get("MOGGR_MODELS", "models")), env.get("MOGGR_STT_MODEL", "small.en"))
    chat_lock = asyncio.Lock()
    tasks: set[asyncio.Task] = set()

    def background(coro):
        task = asyncio.create_task(coro)
        tasks.add(task)  # keep a reference so the task isn't garbage-collected mid-run
        task.add_done_callback(tasks.discard)

    @asynccontextmanager
    async def lifespan(app):
        if env.get("MOGGR_VOICE_WARM") == "1":
            background(asyncio.to_thread(voice.warm))  # load speech models now, not on the first request
        async with mcp_app.router.lifespan_context(mcp_app):  # mounted sub-apps don't run their own lifespan
            yield
        await http.aclose()

    async def converse(text: str) -> str | None:
        """One turn with Zoro (caller holds chat_lock). Streams to the deck; returns the reply, or None on failure."""
        hub.publish("transcript.user", text=text)
        reply = ""
        try:
            async for delta in hermes.stream_reply(http, env.get("HERMES_URL", "http://127.0.0.1:8642"),
                                                   env["HERMES_KEY"], text):
                reply += delta
                hub.publish("transcript.delta", delta=delta)
            hub.publish("transcript.done", text=reply)
            return reply
        except hermes.HermesError as e:
            hub.publish("transcript.error", error=str(e))
            return None

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.auth, app.state.hub = auth, hub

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
        return {"ok": True}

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

    @app.post("/api/chat")
    async def chat(body: dict):
        text = str(body.get("text", "")).strip()[:2000]
        if not text:
            return JSONResponse({"error": "empty"}, 400)
        if chat_lock.locked():
            return JSONResponse({"error": "busy"}, 409)

        async def run():
            async with chat_lock:
                await converse(text)

        background(run())
        return JSONResponse({"ok": True}, 202)

    @app.post("/api/voice")
    async def voice_turn(request: Request):
        """Raw audio body (webm/opus from the deck) -> text -> Zoro. The deck then fetches /api/speak per chunk."""
        audio = await request.body()
        if len(audio) < 1000:  # an empty or cut-off recording: treat as silence
            return {"text": "", "no_speech": True}
        if len(audio) > MAX_AUDIO:
            return JSONResponse({"error": "too long"}, 413)
        if chat_lock.locked():
            return JSONResponse({"error": "busy"}, 409)
        async with chat_lock:
            try:
                text = await asyncio.to_thread(voice.transcribe, audio)
            except Exception:
                log.exception("transcription failed")
                return JSONResponse({"error": "couldn't hear that"}, 422)
            if len(text) < 2:
                return {"text": "", "no_speech": True}
            reply = await converse(text)
        if reply is None:
            return JSONResponse({"text": text, "error": "Zoro didn't answer"}, 502)
        return {"text": text, "reply": reply, "speak": chunks(reply)}

    @app.post("/api/speak")
    async def speak(body: dict):
        text = str(body.get("text", "")).strip()
        if not text or len(text) > CHUNK * 2:
            return JSONResponse({"error": "bad length"}, 400)
        try:
            wav = await asyncio.to_thread(voice.speak, text)
        except Exception:
            log.exception("speech synthesis failed")  # the reply is still on screen
            return JSONResponse({"error": "tts failed"}, 503)
        return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.get("/api/weather")
    async def get_weather():
        return await weather.get()

    @app.get("/api/spotify")
    async def spotify_state():
        if not spotify.connected:
            return {"connected": False}
        try:
            return {"connected": True, "now": await spotify.now_playing()}
        except SpotifyError as e:
            return {"connected": True, "error": str(e)}

    @app.get("/api/spotify/playlists")
    async def spotify_playlists():
        try:
            return {"playlists": await spotify.playlists()}
        except SpotifyError as e:
            return {"playlists": [], "error": str(e)}

    @app.post("/api/duck")
    async def duck():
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
                if not str(body["uri"]).startswith("spotify:"):
                    return JSONResponse({"error": "not a Spotify link"}, 400)
                await spotify.play(str(body["uri"]))
            else:
                await spotify.control(action, body.get("value"))
            return {"ok": True}
        except SpotifyError as e:
            return JSONResponse({"error": str(e)}, 400)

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
    return create_app()
