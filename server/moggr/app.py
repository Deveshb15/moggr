"""moggr-server: serves the deck, enforces device auth, relays chat to Hermes, hosts MCP tools."""
import asyncio
import hmac
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import hermes, mcp_tools
from .auth import COOKIE, Auth
from .events import Hub
from .spotify import Spotify, SpotifyError
from .weather import Weather

PUBLIC = {"/health", "/pair", "/manifest.webmanifest", "/sw.js", "/icon-192.png", "/icon-512.png"}


def create_app(env: dict | None = None, client: httpx.AsyncClient | None = None) -> FastAPI:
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
    chat_lock = asyncio.Lock()
    tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(app):
        async with mcp_app.router.lifespan_context(mcp_app):  # mounted sub-apps don't run their own lifespan
            yield
        await http.aclose()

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
        return await call_next(request)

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
                hub.publish("transcript.user", text=text)
                reply = ""
                try:
                    async for delta in hermes.stream_reply(http, env.get("HERMES_URL", "http://127.0.0.1:8642"),
                                                           env["HERMES_KEY"], text):
                        reply += delta
                        hub.publish("transcript.delta", delta=delta)
                    hub.publish("transcript.done", text=reply)
                except hermes.HermesError as e:
                    hub.publish("transcript.error", error=str(e))

        task = asyncio.create_task(run())
        tasks.add(task)  # keep a reference so the task isn't garbage-collected mid-run
        task.add_done_callback(tasks.discard)
        return JSONResponse({"ok": True}, 202)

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
