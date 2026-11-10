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
SCOPES = "user-read-playback-state user-modify-playback-state user-read-currently-playing playlist-read-private"
ACTIONS = {"play", "pause", "toggle", "next", "previous", "volume", "shuffle"}
KINDS = {"track", "playlist", "album", "artist"}


def _names_song(title: str, query: str) -> bool:
    """True when the request names this song ("blinding lights by the weeknd"), not a mood ("lo-fi beats")."""
    name = title.lower().split(" (")[0].split(" - ")[0].strip()
    return len(name) * 2 >= len(query) and re.search(rf"\b{re.escape(name)}\b", query.lower()) is not None


class SpotifyError(Exception):
    """Message is safe to show the user / the agent."""


class Spotify:
    def __init__(self, client: httpx.AsyncClient, client_id: str, client_secret: str,
                 redirect_uri: str, data_dir: Path, device_name: str = ""):
        self._c = client
        self._id, self._secret, self.redirect_uri = client_id, client_secret, redirect_uri
        self._file = data_dir / "spotify.json"
        self.device_name = device_name.lower()
        self._access, self._expires = "", 0.0
        self._ducked_from: int | None = None  # volume before Zoro started listening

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
        if r.status_code != 200:
            raise SpotifyError("Spotify login expired — reconnect Spotify on the deck")
        return r.json()

    def _store(self, refresh: str) -> None:
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"refresh_token": refresh}))
        os.chmod(tmp, 0o600)
        tmp.replace(self._file)

    def _set_access(self, tok: dict) -> None:
        self._access, self._expires = tok["access_token"], time.time() + tok.get("expires_in", 3600) - 60
        if tok.get("refresh_token"):  # Spotify may rotate it
            self._store(tok["refresh_token"])

    async def _token(self, force: bool = False) -> str:
        if not self.connected:
            raise SpotifyError("Spotify isn't connected yet — tap Connect Spotify on the deck")
        if force or not self._access or time.time() > self._expires:
            refresh = json.loads(self._file.read_text())["refresh_token"]
            self._set_access(await self._token_request({"grant_type": "refresh_token",
                                                        "refresh_token": refresh}))
        return self._access

    async def api(self, method: str, path: str, **kw) -> httpx.Response:
        for attempt in (0, 1):
            headers = {"Authorization": f"Bearer {await self._token(force=attempt == 1)}"}
            r = await self._c.request(method, f"{API}{path}", headers=headers, timeout=10, **kw)
            if r.status_code != 401:
                break
        if r.status_code == 429:
            raise SpotifyError(f"Spotify rate limit — try again in {r.headers.get('Retry-After', 'a few')}s")
        if r.status_code == 403:
            raise SpotifyError("Spotify refused that action (needs Premium or isn't allowed)")
        if r.status_code == 404 and path.startswith("/me/player"):
            raise SpotifyError("No Spotify device found — open Spotify on the Mac")
        if r.status_code >= 400:
            raise SpotifyError(f"Spotify error {r.status_code}")
        return r

    # ---- playback -----------------------------------------------------------
    async def now_playing(self) -> dict | None:
        r = await self.api("GET", "/me/player")
        if r.status_code == 204 or not r.content:
            return None
        p = r.json()
        item = p.get("item") or {}
        images = (item.get("album") or {}).get("images") or [{}]
        return {
            "is_playing": p.get("is_playing", False),
            "title": item.get("name", ""),
            "artist": ", ".join(a["name"] for a in item.get("artists", [])),
            "art": images[0].get("url"),
            "progress_ms": p.get("progress_ms") or 0,
            "duration_ms": item.get("duration_ms") or 0,
            "shuffle": p.get("shuffle_state", False),
            "device": {"name": (p.get("device") or {}).get("name"),
                       "volume": (p.get("device") or {}).get("volume_percent")},
        }

    async def playlists(self, limit: int = 12) -> list[dict]:
        r = await self.api("GET", "/me/playlists", params={"limit": limit})
        return [{"name": p["name"], "uri": p["uri"], "image": ((p.get("images") or [{}])[0] or {}).get("url")}
                for p in r.json().get("items", []) if p]

    async def target_device(self) -> dict:
        devices = (await self.api("GET", "/me/player/devices")).json().get("devices", [])
        pick = (next((d for d in devices if self.device_name and d["name"].lower() == self.device_name), None)
                or next((d for d in devices if d["type"] == "Computer"), None)
                or next((d for d in devices if d["is_active"]), None))
        if not pick:
            raise SpotifyError("No Spotify device found — open Spotify on the Mac")
        return pick

    async def play(self, uri: str | None = None) -> None:
        dev = await self.target_device()
        if not dev["is_active"]:
            await self.api("PUT", "/me/player", json={"device_ids": [dev["id"]], "play": False})
        body = {}
        if uri:
            body = {"uris": [uri]} if uri.startswith("spotify:track:") else {"context_uri": uri}
        await self.api("PUT", "/me/player/play", params={"device_id": dev["id"]}, json=body)

    async def control(self, action: str, value: int | bool | None = None) -> None:
        if action not in ACTIONS:
            raise SpotifyError(f"Unknown action {action!r}")
        if action == "play":
            return await self.play()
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

    async def duck(self, to: int = 20) -> None:
        """Lower the music while Zoro listens and speaks."""
        np = await self.now_playing()
        vol = (np or {}).get("device", {}).get("volume")
        if not np or not np["is_playing"] or vol is None or vol <= to:
            return
        self._ducked_from = vol
        await self.control("volume", to)

    async def unduck(self, to: int = 20) -> None:
        """Restore the music volume, unless someone changed it meanwhile (e.g. "Zoro, volume 50")."""
        before, self._ducked_from = self._ducked_from, None
        if before is None:
            return
        np = await self.now_playing()
        if np and np["device"]["volume"] == to:
            await self.control("volume", before)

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
