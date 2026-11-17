"""Spotify Web API: server-side Authorization Code flow, playback on the Mac's Connect device."""
import base64
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

API = "https://api.spotify.com/v1"
ACCOUNTS = "https://accounts.spotify.com"
SCOPES = ("user-read-playback-state user-modify-playback-state user-read-currently-playing playlist-read-private"
          " user-library-read user-library-modify")
LIBRARY_SCOPES = {"user-library-read", "user-library-modify"}
ACTIONS = {"play", "pause", "toggle", "next", "previous", "volume", "shuffle", "seek", "repeat", "transfer"}
REPEAT = {"off", "context", "track"}
TRACK = re.compile(r"spotify:track:[A-Za-z0-9]+")
_LINK = re.compile(r"(?:spotify:|https?://open\.spotify\.com/(?:intl-[a-z-]+/)?)(track|album|playlist|artist)[:/]([A-Za-z0-9]{10,40})")


def link_uri(link: str) -> str | None:
    """A Spotify URI from a spotify: URI or an open.spotify.com link (with or without ?si=…); None otherwise."""
    m = _LINK.match(link.strip())
    return f"spotify:{m[1]}:{m[2]}" if m else None
KINDS = {"track", "playlist", "album", "artist"}


def _names_song(title: str, query: str) -> bool:
    """True when the request names this song ("blinding lights by the weeknd"), not a mood ("lo-fi beats")."""
    name = title.lower().split(" (")[0].split(" - ")[0].strip()
    return len(name) * 2 >= len(query) and re.search(rf"\b{re.escape(name)}\b", query.lower()) is not None


class SpotifyError(Exception):
    """Message is safe to show the user / the agent. `kind` lets the deck pick what to show and do:
    expired, rate_limited, no_device, forbidden, scope or other."""

    def __init__(self, message: str, kind: str = "other", retry_after: int | None = None):
        super().__init__(message)
        self.kind, self.retry_after = kind, retry_after

    def body(self) -> dict:
        b = {"error": str(self), "kind": self.kind}
        if self.retry_after is not None:
            b["retry_after"] = self.retry_after
        return b


def _retry_after(r: httpx.Response) -> int:
    try:
        return max(1, int(r.headers.get("Retry-After", "")))
    except ValueError:
        return 30


def _image(images) -> str | None:
    return ((images or [{}])[0] or {}).get("url")


def _row(t: dict, image: str | None = None) -> dict:
    """A song for the deck's lists (search, up next)."""
    return {"name": t.get("name", ""), "sub": ", ".join(a["name"] for a in t.get("artists") or []),
            "image": image or _image((t.get("album") or {}).get("images")), "uri": t.get("uri"),
            "playable": t.get("is_playable", True) is not False and bool(t.get("uri"))}


class Spotify:
    def __init__(self, client: httpx.AsyncClient, client_id: str, client_secret: str,
                 redirect_uri: str, data_dir: Path, device_name: str = ""):
        self._c = client
        self._id, self._secret, self.redirect_uri = client_id, client_secret, redirect_uri
        self._file = data_dir / "spotify.json"
        self.device_name = device_name.lower()
        self._access, self._expires = "", 0.0
        self._ducked_from: int | None = None  # volume before Zoro started listening
        self._resume = False  # music was playing when Zoro started listening: play it again if it stopped meanwhile
        self._limited_until = 0.0  # Spotify said "slow down": nobody calls it again before this
        self._granted: set[str] | None = None  # scopes the current token has; None until the first token
        self._last_device: str | None = None  # the device last seen playing, so play goes back there
        self._no_device: tuple[float, bool] = (0.0, False)  # cached "no device at all" check while idle
        self._contexts: dict[str, tuple[float, str, list[dict], bool]] = {}  # uri -> (at, name, rows, complete)
        self.mac = None  # MacLink: while the Mac helper is online, playback goes there, not to the Web API

    # ---- auth ---------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self._file.exists()

    def authorize_url(self, state: str) -> str:
        return f"{ACCOUNTS}/authorize?" + urlencode({
            "client_id": self._id, "response_type": "code", "redirect_uri": self.redirect_uri,
            "scope": SCOPES, "state": state})

    async def exchange(self, code: str) -> None:
        tok = await self._token_request({"grant_type": "authorization_code", "code": code,
                                         "redirect_uri": self.redirect_uri})
        self._store(tok["refresh_token"])
        self._set_access(tok)

    async def _token_request(self, form: dict) -> dict:
        basic = base64.b64encode(f"{self._id}:{self._secret}".encode()).decode()
        r = await self._c.post(f"{ACCOUNTS}/api/token", data=form, timeout=10,
                               headers={"Authorization": f"Basic {basic}"})
        if r.status_code in (400, 401):  # invalid_grant: the refresh token was revoked
            raise SpotifyError("Spotify login expired. Reconnect Spotify on the deck.", "expired")
        if r.status_code == 429:
            raise SpotifyError("Spotify is busy. Trying again shortly.", "rate_limited", _retry_after(r))
        if r.status_code != 200:
            raise SpotifyError("Couldn't reach Spotify's sign-in. Trying again shortly.")
        return r.json()

    def _store(self, refresh: str) -> None:
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"refresh_token": refresh}))
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)

    def _set_access(self, tok: dict) -> None:
        self._access, self._expires = tok["access_token"], time.time() + tok.get("expires_in", 3600) - 60
        if tok.get("scope") is not None:
            self._granted = set(tok["scope"].split())
        if tok.get("refresh_token"):  # Spotify may rotate it
            self._store(tok["refresh_token"])

    async def _token(self, force: bool = False) -> str:
        if not self.connected:
            raise SpotifyError("Spotify isn't connected yet. Tap Connect Spotify on the deck.")
        if force or not self._access or time.time() > self._expires:
            refresh = json.loads(self._file.read_text())["refresh_token"]
            self._set_access(await self._token_request({"grant_type": "refresh_token",
                                                        "refresh_token": refresh}))
        return self._access

    async def api(self, method: str, path: str, **kw) -> httpx.Response:
        wait = self._limited_until - time.time()
        if wait > 0:  # every caller (deck, voice, agent) waits out a rate limit here, without calling Spotify
            raise SpotifyError("Spotify is busy. Trying again shortly.", "rate_limited", int(wait) + 1)
        for attempt in (0, 1):
            headers = {"Authorization": f"Bearer {await self._token(force=attempt == 1)}"}
            r = await self._c.request(method, f"{API}{path}", headers=headers, timeout=10, **kw)
            if r.status_code != 401:
                break
        if r.status_code == 429:
            wait = _retry_after(r)
            self._limited_until = time.time() + wait
            raise SpotifyError(f"Spotify rate limit. Try again in {wait}s.", "rate_limited", wait)
        if r.status_code == 403:
            if "scope" in r.text.lower():
                raise SpotifyError("Reconnect Spotify on the deck to allow this", "scope")
            raise SpotifyError("Spotify refused that action (needs Premium or isn't allowed)", "forbidden")
        if r.status_code == 404 and path.startswith("/me/player"):
            raise SpotifyError("No Spotify device found. Open Spotify on the Mac.", "no_device")
        if r.status_code >= 400:
            raise SpotifyError(f"Spotify error {r.status_code}")
        return r

    # ---- playback -----------------------------------------------------------
    def _on_mac(self) -> bool:
        return self.mac is not None and self.mac.online()

    async def now_playing(self) -> dict | None:
        if self._on_mac():
            return self.mac.now_playing()
        r = await self.api("GET", "/me/player")
        if r.status_code == 204 or not r.content:
            return None
        p = r.json()
        item = p.get("item") or {}
        images = (item.get("album") or {}).get("images") or [{}]
        dev = p.get("device") or {}
        if dev.get("id") and dev.get("is_active", True):
            self._last_device = dev["id"]
        ctx = p.get("context") or {}
        return {
            "is_playing": p.get("is_playing", False),
            "title": item.get("name", ""),
            "artist": ", ".join(a["name"] for a in item.get("artists", [])),
            "art": images[0].get("url"),
            "uri": item.get("uri"),
            "context": {"type": ctx.get("type"), "uri": ctx.get("uri")} if ctx.get("uri") else None,
            "progress_ms": p.get("progress_ms") or 0,
            "duration_ms": item.get("duration_ms") or 0,
            "shuffle": p.get("shuffle_state", False),
            "repeat": p.get("repeat_state") or "off",
            "device": {"name": dev.get("name"), "volume": dev.get("volume_percent")},
        }

    async def no_device(self) -> bool:
        """Nothing playing: is that because no Spotify app is open at all? Checked at most every 30 s."""
        at, none = self._no_device
        if time.time() - at > 30:
            none = not (await self.api("GET", "/me/player/devices")).json().get("devices")
            self._no_device = (time.time(), none)
        return none

    async def playlists(self, limit: int = 12) -> list[dict]:
        r = await self.api("GET", "/me/playlists", params={"limit": limit})
        return [{"name": p["name"], "uri": p["uri"], "image": ((p.get("images") or [{}])[0] or {}).get("url")}
                for p in r.json().get("items", []) if p]

    async def devices(self) -> list[dict]:
        devices = (await self.api("GET", "/me/player/devices")).json().get("devices", [])
        return [{"id": d["id"], "name": d["name"], "type": d.get("type"), "is_active": d.get("is_active", False),
                 "volume_supported": d.get("supports_volume", True), "restricted": d.get("is_restricted", False)}
                for d in devices if d and d.get("id")]

    async def target_device(self) -> dict:
        """Where play goes: what's playing, else where it last played, else the configured device, else a Mac."""
        devices = (await self.api("GET", "/me/player/devices")).json().get("devices", [])
        pick = (next((d for d in devices if d["is_active"]), None)
                or next((d for d in devices if d["id"] == self._last_device), None)
                or next((d for d in devices if self.device_name and d["name"].lower() == self.device_name), None)
                or next((d for d in devices if d["type"] == "Computer"), None))
        if not pick:
            raise SpotifyError("No Spotify device found. Open Spotify on the Mac.", "no_device")
        return pick

    async def play(self, uri: str | None = None, offset: str | None = None) -> None:
        """`offset`: a song inside the `uri` album/playlist to start from, so the rest of it plays after."""
        if self._on_mac():  # the Mac's Spotify app plays it (and opens first if it's closed)
            if uri:
                self.mac.send("play_uri", uri=offset or uri, **({"context": uri} if offset else {}))
            else:
                self.mac.send("play")
            return
        dev = await self.target_device()
        if not dev["is_active"]:
            await self.api("PUT", "/me/player", json={"device_ids": [dev["id"]], "play": False})
        body = {}
        if uri:
            body = {"uris": [uri]} if uri.startswith("spotify:track:") else {"context_uri": uri}
            if offset and "context_uri" in body:
                body["offset"] = {"uri": offset}
        await self.api("PUT", "/me/player/play", params={"device_id": dev["id"]}, json=body)

    async def control(self, action: str, value: int | bool | None = None) -> None:
        if action not in ACTIONS:
            raise SpotifyError(f"Unknown action {action!r}")
        if action in ("pause", "toggle"):
            self._resume = False  # asked for: a conversation's end must not undo it
        if action == "play":
            return await self.play()
        if self._on_mac() and action in ("pause", "toggle", "next", "previous", "volume", "seek", "shuffle", "repeat"):
            if action == "volume":
                return self.mac.send("volume", value=max(0, min(100, int(value or 0))))
            if action == "seek":
                return self.mac.send("seek", value=max(0, int(value or 0)) // 1000)  # ms here, seconds on the Mac
            if action == "shuffle":
                return self.mac.send("shuffle", value=bool(value))
            if action == "repeat":
                return self.mac.send("repeat", value=value not in (None, "off"))  # Spotify's Mac app: on or off
            return self.mac.send(action)
        if action == "toggle":
            np = await self.now_playing()
            return await self.control("pause" if np and np["is_playing"] else "play")
        if action == "pause":
            await self.api("PUT", "/me/player/pause")
        elif action in ("next", "previous"):
            await self.api("POST", f"/me/player/{action}")
        elif action == "volume":
            await self.api("PUT", "/me/player/volume", params={"volume_percent": max(0, min(100, int(value or 0)))})
        elif action == "shuffle":
            await self.api("PUT", "/me/player/shuffle", params={"state": str(bool(value)).lower()})
        elif action == "seek":
            await self.api("PUT", "/me/player/seek", params={"position_ms": max(0, int(value or 0))})
        elif action == "repeat":
            if value not in REPEAT:
                raise SpotifyError(f"repeat must be one of {sorted(REPEAT)}")
            await self.api("PUT", "/me/player/repeat", params={"state": value})
        elif action == "transfer":
            if not value or not isinstance(value, str):
                raise SpotifyError("transfer needs a device id")
            await self.api("PUT", "/me/player", json={"device_ids": [value], "play": True})

    async def duck(self, to: int = 20) -> None:
        """Lower the music while Zoro listens and speaks."""
        np = await self.now_playing()
        self._resume = bool(np and np["is_playing"])
        vol = (np or {}).get("device", {}).get("volume")
        if not self._resume or vol is None or vol <= to:
            return
        self._ducked_from = vol
        await self.control("volume", to)

    async def unduck(self, to: int = 20) -> None:
        """Restore the music volume, unless someone changed it meanwhile (e.g. "Zoro, volume 50"), and play it again
        if it stopped during the conversation without being asked to (asking to pause or stop clears _resume)."""
        before, self._ducked_from = self._ducked_from, None
        resume, self._resume = self._resume, False
        if before is None and not resume:
            return
        np = await self.now_playing()
        if before is not None and np and np["device"]["volume"] == to:
            await self.control("volume", before)
        if resume and np and not np["is_playing"]:
            await self.play()

    async def set_volume(self, vol: int) -> None:
        """Set the music volume; while Zoro has the music ducked, it becomes the level restored afterwards."""
        vol = max(0, min(100, vol))
        if self._ducked_from is not None:
            self._ducked_from = vol
        else:
            await self.control("volume", vol)

    async def nudge_volume(self, delta: int) -> None:
        base = self._ducked_from
        if base is None:
            base = ((await self.now_playing()) or {}).get("device", {}).get("volume") or 50
        await self.set_volume(base + delta)

    async def play_query(self, query: str) -> str:
        """Play what was asked for: the matching song when its name is in the request, else the top playlist."""
        r = await self.api("GET", "/search", params={"q": query, "type": "track,playlist", "limit": 10})
        data = r.json()
        tracks = [t for t in data.get("tracks", {}).get("items", []) if t]
        playlists = [p for p in data.get("playlists", {}).get("items", [])
                     if p and (p.get("owner") or {}).get("id") != "spotify"]  # editorial lists are blocked
        song = next((t for t in tracks if _names_song(t["name"], query)), None)
        if song:
            await self.play(song["uri"])
            return f"{song['name']} by {song['artists'][0]['name']}" if song.get("artists") else song["name"]
        pick = (playlists or tracks or [None])[0]
        if not pick:
            raise SpotifyError(f"Nothing found on Spotify for {query!r}")
        await self.play(pick["uri"])
        return pick["name"]

    async def search_play(self, query: str, kind: str = "playlist") -> str:
        if kind not in KINDS:
            raise SpotifyError(f"kind must be one of {sorted(KINDS)}")
        r = await self.api("GET", "/search", params={"q": query, "type": kind, "limit": 10})
        items = [i for i in r.json().get(f"{kind}s", {}).get("items", []) if i]
        if kind == "playlist":  # Spotify-owned editorial playlists are blocked for new API apps
            items = [i for i in items if (i.get("owner") or {}).get("id") != "spotify"]
        if not items:
            raise SpotifyError(f"Nothing found on Spotify for {query!r}")
        await self.play(items[0]["uri"])
        return items[0]["name"]

    # ---- browse -------------------------------------------------------------
    async def search(self, query: str) -> list[dict]:
        """Songs, albums, artists and playlists for the deck's search, best first per kind. Plays nothing."""
        q = query.strip()[:100]
        if not q:
            return []
        data = (await self.api("GET", "/search", params={"q": q, "type": "track,album,artist,playlist",
                                                          "limit": 10})).json()
        out = []
        for t in [i for i in data.get("tracks", {}).get("items", []) if i]:
            album = t.get("album") or {}
            out.append({"kind": "track", **_row(t), "context_uri": album.get("uri")})
        for a in [i for i in data.get("albums", {}).get("items", []) if i]:
            out.append({"kind": "album", "name": a.get("name", ""), "image": _image(a.get("images")),
                        "sub": ", ".join(x["name"] for x in a.get("artists") or []), "uri": a.get("uri")})
        for a in [i for i in data.get("artists", {}).get("items", []) if i]:
            out.append({"kind": "artist", "name": a.get("name", ""), "sub": "Artist",
                        "image": _image(a.get("images")), "uri": a.get("uri")})
        for p in [i for i in data.get("playlists", {}).get("items", []) if i]:
            if (p.get("owner") or {}).get("id") == "spotify":  # editorial lists are blocked for new API apps
                continue
            out.append({"kind": "playlist", "name": p.get("name", ""), "image": _image(p.get("images")),
                        "sub": (p.get("owner") or {}).get("display_name") or "Playlist", "uri": p.get("uri")})
        return out

    async def add_to_queue(self, uri: str) -> None:
        await self.api("POST", "/me/player/queue", params={"uri": uri})

    async def queue(self) -> list[dict]:
        q = (await self.api("GET", "/me/player/queue")).json().get("queue") or []
        return [{**_row(t, _image((t.get("album") or {}).get("images") or t.get("images"))), "playable": False}
                for t in q if t]

    async def _context_rows(self, ctx: dict, current: str | None) -> tuple[str, list[dict]]:
        """An album's or playlist's songs; cached ~10 min so edits to your playlists show up soon."""
        uri, kind = ctx["uri"], ctx["type"]
        at, name, rows, complete = self._contexts.get(uri, (0.0, "", [], False))
        if time.time() - at > 600 or (not complete and current and current not in {r["uri"] for r in rows}):
            cid = uri.rsplit(":", 1)[-1]
            if kind == "album":
                a = (await self.api("GET", f"/albums/{cid}")).json()
                name, art = a.get("name", ""), _image(a.get("images"))
                rows = [_row(t, art) for t in (a.get("tracks") or {}).get("items", []) if t]
                complete = True
            else:
                name = (await self.api("GET", f"/playlists/{cid}", params={"fields": "name"})).json().get("name", "")
                rows, complete = [], False
                for page in range(5):  # page until the current song shows up, at most ~500 songs
                    r = (await self.api("GET", f"/playlists/{cid}/items",
                                        params={"limit": 100, "offset": page * 100})).json()
                    for it in r.get("items") or []:
                        t = (it or {}).get("item") or (it or {}).get("track")  # "item" since Feb 2026
                        if t and t.get("type", "track") == "track" and not t.get("is_local"):
                            rows.append(_row(t))
                    if not r.get("next") or page == 4:  # the end, or as far as we go: don't page again
                        complete = True
                        break
                    if current and any(x["uri"] == current for x in rows):
                        break  # found it; later songs are fetched if playback gets past these
            self._contexts[uri] = (time.time(), name, rows, complete)
        return name, rows

    async def up_next(self, queue_only: bool = False) -> dict:
        """What plays next: Spotify's own queue, then (full view) the album or your playlist from this song on."""
        out = {"queue": await self.queue(), "context": None, "note": None}
        if queue_only:
            return out
        np = await self.now_playing()
        ctx = (np or {}).get("context")
        if not ctx or ctx["type"] not in ("album", "playlist"):
            return out
        try:
            name, rows = await self._context_rows(ctx, np.get("uri"))
        except SpotifyError as e:
            if e.kind not in ("forbidden", "scope", "other"):
                raise  # a rate limit is the whole answer, not a fallback
            out["note"] = "Spotify only lists songs in playlists you own"
            return out
        idx = next((i for i, r in enumerate(rows) if r["uri"] == np.get("uri")), None)
        if idx is None:
            out["context"] = {"name": name, "uri": ctx["uri"], "rows": rows[:100], "current": None}
            if len(rows) >= 500:
                out["note"] = "This playlist is long. Showing its first songs."
        else:
            out["context"] = {"name": name, "uri": ctx["uri"], "rows": rows[idx:idx + 100], "current": 0}
        return out

    # ---- library ------------------------------------------------------------
    def _need_library(self) -> None:
        if self._granted is not None and not LIBRARY_SCOPES <= self._granted:
            raise SpotifyError("Reconnect Spotify on the deck to enable likes", "scope")

    async def is_saved(self, uri: str) -> bool:
        self._need_library()
        r = await self.api("GET", "/me/library/contains", params={"uris": uri})
        return bool((r.json() or [False])[0])

    async def set_saved(self, uri: str, on: bool) -> None:
        self._need_library()
        await self.api("PUT" if on else "DELETE", "/me/library", params={"uris": uri})


def changed(prev: dict | None, cur: dict, elapsed_ms: float, slack_ms: int = 3000) -> bool:
    """Whether a fresh /api/spotify answer is news for the deck: anything other than the position moving on
    as expected (a seek, a skip or a pause elsewhere shows as the position jumping by more than slack)."""
    if prev is None:
        return True
    a, b = prev.get("now") or {}, cur.get("now") or {}
    strip = lambda d, n: {**d, "now": {k: v for k, v in n.items() if k != "progress_ms"} if n else d.get("now")}
    if strip(prev, a) != strip(cur, b):
        return True
    if not b:
        return False
    expected = a.get("progress_ms", 0) + (elapsed_ms if a.get("is_playing") else 0)
    return abs(b.get("progress_ms", 0) - expected) > slack_ms
