"""The link to the helper on Devesh's Mac (mac/helper/zoro_mac.py). The helper connects out: it POSTs what's playing
on the Mac when it changes and long-polls for playback commands. While it's online, Spotify playback goes through it
instead of the Spotify Web API (spotify.py), so the desk never polls Spotify."""
import asyncio
import re
import time
from collections import OrderedDict

ONLINE = 40  # seconds since the helper last checked in; it long-polls every ~25 s
STALE = 60   # seconds after which a queued command is dropped instead of run
OPS = {"play", "pause", "toggle", "next", "previous", "play_uri", "open", "volume", "seek", "shuffle", "repeat"}
ART_ID = re.compile(r"[0-9a-f]{8,40}")
ARTS = 40     # artworks kept in memory (~50 KB each), enough for Recent's covers
RECENT = 12   # Spotify songs kept for the Music shelf


class MacLink:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._seen = float("-inf")
        self.state: dict = {}
        self._queue: asyncio.Queue = asyncio.Queue()
        self.arts: OrderedDict[str, tuple[str, bytes]] = OrderedDict()  # art_id -> (mime, bytes)
        self.recent: list[dict] = []  # Spotify songs that played on the Mac, newest first, for the Music shelf

    def online(self) -> bool:
        return self._clock() - self._seen < ONLINE

    def update(self, state: dict) -> None:
        self.state, self._seen = state, self._clock()
        uri = state.get("uri")
        if state.get("title") and isinstance(uri, str) and uri.startswith("spotify:track:"):
            row = {"name": state["title"], "sub": state.get("artist", ""), "uri": uri, "image": self.art_url(state)}
            self.recent = [row, *[r for r in self.recent if r["uri"] != uri]][:RECENT]

    def put_art(self, art_id: str, mime: str, data: bytes) -> None:
        self.arts[art_id] = (mime, data)
        self.arts.move_to_end(art_id)
        while len(self.arts) > ARTS:
            self.arts.popitem(last=False)
        for r in self.recent:  # a cover uploaded just after its song was reported
            if r["image"] is None and self.state.get("uri") == r["uri"] and self.state.get("art_id") == art_id:
                r["image"] = f"/api/mac/art/{art_id}"

    def art_url(self, state: dict) -> str | None:
        """Where the deck loads the artwork from: this server, so the face can read its colours."""
        art_id = state.get("art_id")
        return f"/api/mac/art/{art_id}" if art_id in self.arts else None

    def send(self, op: str, **args) -> None:
        if op not in OPS:
            raise ValueError(f"unknown mac op {op!r}")
        if op == "volume":  # known now, not when the helper next reports: unduck compares against it
            self.state["volume"] = args.get("value")
        self._queue.put_nowait((self._clock(), {"op": op, **args}))

    async def take(self, wait: float) -> list[dict]:
        """The helper's long-poll: queued commands, or [] after `wait` seconds."""
        self._seen = self._clock()
        items = []
        if self._queue.empty():  # (wait_for with no time left gives up even when an item is waiting)
            try:
                items.append(await asyncio.wait_for(self._queue.get(), wait))
            except TimeoutError:
                return []
        while not self._queue.empty():
            items.append(self._queue.get_nowait())
        self._seen = now = self._clock()
        return [cmd for at, cmd in items if now - at < STALE]  # sent just before the Mac slept: don't run it on wake

    def now_playing(self) -> dict | None:
        """The Mac's player in Spotify.now_playing's shape (plus "app"), or None when nothing is playing."""
        s = self.state
        if not s.get("title"):
            return None
        return {
            "is_playing": bool(s.get("playing")), "title": s["title"], "artist": s.get("artist", ""),
            "art": self.art_url(s), "uri": s.get("uri"), "context": None,
            "progress_ms": int(float(s.get("elapsed") or 0) * 1000), "duration_ms": int(float(s.get("duration") or 0) * 1000),
            "shuffle": bool(s.get("shuffle")), "repeat": s.get("repeat") or "off", "app": s.get("app", ""),
            "site": s.get("site"),
            "brand": {"name": b["name"], "hex": b["hex"], "logo": f"/api/mac/logo/{b['slug']}.svg"} if (b := s.get("brand")) else None,
            "device": {"name": "Mac", "volume": s.get("volume")},
        }
