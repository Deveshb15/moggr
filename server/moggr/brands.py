"""Brand marks for what plays on the Mac: netflix.com -> Netflix's logo and red, Spotify -> its logo and green.
From Simple Icons (CC0, https://simpleicons.org): the index and each SVG are fetched once from jsDelivr and kept in
MOGGR_DATA/brands, so a brand costs one download ever. Sites it doesn't know just get no brand."""
import json
import logging
import re
import time
from pathlib import Path

import httpx

log = logging.getLogger("moggr.brands")
VERSION = "16.37.0"  # pinned: slugs and colours don't move under us
CDN = f"https://cdn.jsdelivr.net/npm/simple-icons@{VERSION}"
SLUG = re.compile(r"[a-z0-9]{2,40}")
APPS = {"com.spotify.client": "spotify", "com.apple.Music": "applemusic", "com.apple.podcasts": "applepodcasts",
        "com.netflix.Netflix": "netflix", "tv.twitch.studio": "twitch"}  # Mac apps (no site to go by)


def candidates(host: str) -> list[str]:
    """Slugs to try for a host, most specific first: music.youtube.com -> youtubemusic, youtube."""
    labels = [x for x in host.lower().split(".") if x and x != "www"]
    if len(labels) < 2:
        return []
    base, subs = labels[-2], labels[:-2]
    return [c for s in subs for c in (base + s, s + base)] + [base]


class Brands:
    def __init__(self, http: httpx.AsyncClient, root: Path):
        self.http, self.root = http, root
        self._index: dict[str, dict] | None = None
        self._retry_at = 0.0  # after a failed download of the index: don't hold up every Mac report trying again

    async def _get(self, path: str) -> bytes | None:
        try:
            r = await self.http.get(f"{CDN}/{path}", timeout=15)
            r.raise_for_status()
            return r.content
        except httpx.HTTPError as e:
            log.info("brands: %s not fetched (%s)", path, type(e).__name__)
            return None

    async def index(self) -> dict[str, dict]:
        if self._index is None:
            f = self.root / "simple-icons.json"
            if not f.exists() and time.monotonic() < self._retry_at:
                return {}
            raw = f.read_bytes() if f.exists() else await self._get("data/simple-icons.json")
            try:
                index = {i["slug"]: {"name": i["title"], "hex": i["hex"]} for i in json.loads(raw or b"") if "slug" in i}
            except (ValueError, TypeError, KeyError):
                self._retry_at = time.monotonic() + 600
                return {}  # offline or a bad download: no brands now, try again in 10 minutes
            if not f.exists():
                self.root.mkdir(parents=True, exist_ok=True)
                f.write_bytes(raw)
            self._index = index
        return self._index

    async def lookup(self, site: str | None = None, app: str | None = None) -> dict | None:
        """{"slug", "name", "hex"} for the site (else the app), or None."""
        idx = await self.index()
        for slug in candidates(site) if site else [APPS[app]] if app in APPS else []:
            if slug in idx:
                return {"slug": slug, **idx[slug]}
        return None

    async def svg(self, slug: str) -> bytes | None:
        if not SLUG.fullmatch(slug) or slug not in await self.index():
            return None
        f = self.root / f"{slug}.svg"
        if f.exists():
            return f.read_bytes()
        data = await self._get(f"icons/{slug}.svg")
        if data and data.lstrip().startswith(b"<svg"):
            f.write_bytes(data)
            return data
        return None
