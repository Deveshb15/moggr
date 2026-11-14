import asyncio
import json

import httpx

from moggr import brands

INDEX = [{"title": "Netflix", "slug": "netflix", "hex": "E50914"}, {"title": "YouTube", "slug": "youtube", "hex": "FF0000"},
         {"title": "YouTube Music", "slug": "youtubemusic", "hex": "FF0000"}, {"title": "Spotify", "slug": "spotify", "hex": "1ED760"}]


def make(tmp_path, calls):
    def handler(req):
        calls.append(str(req.url))
        if req.url.path.endswith("simple-icons.json"):
            return httpx.Response(200, json=INDEX)
        if req.url.path.endswith("/netflix.svg"):
            return httpx.Response(200, text='<svg role="img"><path d="M5 0"/></svg>')
        return httpx.Response(404)
    return brands.Brands(httpx.AsyncClient(transport=httpx.MockTransport(handler)), tmp_path / "brands")


def test_sites_and_apps_map_to_brands_most_specific_first(tmp_path):
    b = make(tmp_path, [])
    look = lambda **k: asyncio.run(b.lookup(**k))
    assert look(site="netflix.com")["name"] == "Netflix"
    assert look(site="music.youtube.com")["slug"] == "youtubemusic"
    assert look(site="m.youtube.com")["slug"] == "youtube"
    assert look(app="com.spotify.client")["hex"] == "1ED760"
    assert look(site="hotstar.com") is None and look(app="com.brave.Browser") is None and look() is None


def test_index_and_logos_are_downloaded_once(tmp_path):
    calls = []
    b = make(tmp_path, calls)
    assert asyncio.run(b.svg("netflix")).startswith(b"<svg")
    asyncio.run(b.svg("netflix"))
    again = make(tmp_path, calls)  # a restart: both come from disk
    assert asyncio.run(again.svg("netflix")).startswith(b"<svg")
    assert len(calls) == 2
    assert asyncio.run(b.svg("../etc")) is None and asyncio.run(b.svg("youtube")) is None  # bad slug; CDN 404


def test_a_failed_index_download_is_not_retried_on_every_report(tmp_path):
    calls = []

    def down(req):
        calls.append(1)
        return httpx.Response(503)
    b = brands.Brands(httpx.AsyncClient(transport=httpx.MockTransport(down)), tmp_path / "brands")
    assert asyncio.run(b.lookup(site="netflix.com")) is None
    assert asyncio.run(b.lookup(site="netflix.com")) is None
    assert len(calls) == 1
