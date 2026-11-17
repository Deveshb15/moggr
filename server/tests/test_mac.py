import asyncio
import json

import httpx
import pytest

from moggr.mac import ONLINE, MacLink

from .conftest import env as base_env

TOKEN = {"Authorization": "Bearer mac-token-123"}


@pytest.fixture
def mac_client(tmp_path, monkeypatch):
    """A paired deck client with the Mac helper configured; every outbound HTTP call is recorded."""
    from fastapi.testclient import TestClient
    from moggr.app import create_app
    from moggr.spotify import Spotify
    monkeypatch.setattr(Spotify, "connected", property(lambda self: True))
    calls = []

    def handler(req):
        calls.append(str(req.url))
        if "/search" in str(req.url):
            return httpx.Response(200, json={"tracks": {"items": [{"name": "Kesariya", "uri": "spotify:track:k1",
                                                                   "artists": [{"name": "Arijit Singh"}]}]},
                                             "playlists": {"items": []}})
        if "accounts.spotify.com" in str(req.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return httpx.Response(204)
    (tmp_path / "spotify.json").write_text(json.dumps({"refresh_token": "r"}))
    app = create_app({**base_env(tmp_path), "MOGGR_MAC_TOKEN": "mac-token-123"},
                     httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return TestClient(app, base_url="https://testserver"), calls


def test_mac_routes_need_the_token(mac_client):
    c, _ = mac_client
    assert c.post("/mac/state", json={}).status_code == 401
    assert c.get("/mac/commands?wait=0", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/mac/commands?wait=0", headers=TOKEN).json() == []


def test_mac_state_is_pushed_to_the_deck_in_spotifys_shape(mac_client):
    c, _ = mac_client
    published = []
    c.app.state.hub.publish = lambda type, **d: published.append((type, d))
    c.post("/mac/state", headers=TOKEN, json={"title": "Hercules review", "artist": "Crossfader", "playing": True,
                                              "app": "com.brave.Browser", "elapsed": 48, "duration": 736, "evil": [1]})
    kind, body = published[-1]
    assert kind == "spotify" and body["now"]["title"] == "Hercules review" and body["now"]["is_playing"] is True
    assert body["now"]["app"] == "com.brave.Browser" and body["now"]["progress_ms"] == 48000
    assert "evil" not in c.app.state.spotify.mac.state


def test_the_helper_is_asked_again_for_a_cover_the_server_no_longer_has(mac_client):
    c, _ = mac_client
    song = {"title": "head first", "playing": True, "art_id": "d25647a1db43907c"}
    assert c.post("/mac/state", headers=TOKEN, json=song).json()["need_art"] is True
    c.post("/mac/art?id=d25647a1db43907c", headers={**TOKEN, "Content-Type": "image/jpeg"}, content=b"jpg")
    assert c.post("/mac/state", headers=TOKEN, json=song).json()["need_art"] is False
    assert c.post("/mac/state", headers=TOKEN, json={"title": "x"}).json()["need_art"] is False


def test_with_the_mac_online_playback_goes_there_and_spotify_is_not_polled(mac_client):
    c, calls = mac_client
    sp = c.app.state.spotify
    c.post("/mac/state", headers=TOKEN, json={"title": "Iraada", "artist": "Niyam", "playing": True, "volume": 70})
    assert asyncio.run(sp.now_playing())["title"] == "Iraada"
    asyncio.run(sp.control("pause"))
    asyncio.run(sp.control("volume", 150))
    assert asyncio.run(sp.play_query("kesariya")) == "Kesariya by Arijit Singh"
    sent = c.get("/mac/commands?wait=0", headers=TOKEN).json()
    assert sent == [{"op": "pause"}, {"op": "volume", "value": 100}, {"op": "play_uri", "uri": "spotify:track:k1"}]
    assert [u for u in calls if "api.spotify.com" in u and "/search" not in u] == []  # one search, no player calls


def test_offline_mac_falls_back_to_the_web_api():
    clock = [0.0]
    link = MacLink(clock=lambda: clock[0])
    assert not link.online()
    link.update({"title": "x"})
    assert link.online()
    clock[0] = ONLINE + 1
    assert not link.online()
    with pytest.raises(ValueError):
        link.send("rm -rf")


def test_volume_is_known_at_once_and_old_commands_are_dropped():
    clock = [0.0]
    link = MacLink(clock=lambda: clock[0])
    link.update({"title": "x", "volume": 70})
    link.send("volume", value=20)
    assert link.now_playing()["device"]["volume"] == 20  # unduck sees it before the helper reports
    link.send("play")
    clock[0] = 61  # the Mac slept and woke a minute later
    assert asyncio.run(link.take(0)) == []


def test_long_poll_returns_queued_commands_or_nothing():
    async def go():
        link = MacLink()
        assert await link.take(0.01) == []
        link.send("next")
        link.send("play_uri", uri="spotify:track:a")
        return await link.take(1)
    assert asyncio.run(go()) == [{"op": "next"}, {"op": "play_uri", "uri": "spotify:track:a"}]


def test_fallback_polling_is_slow(make_client, monkeypatch):
    import time
    from moggr.spotify import Spotify
    c = make_client()
    app = c.app
    monkeypatch.setattr(Spotify, "connected", property(lambda self: True))
    calls = []

    async def now_playing():
        calls.append(1)
        return {"title": "Aarzu", "is_playing": True, "progress_ms": 0, "duration_ms": 200_000}
    app.state.spotify.now_playing = now_playing
    app.state.hub._subs.add(object())
    app.state.watched["at"] = time.monotonic()

    async def run():
        task = asyncio.create_task(app.state.spotify_push(every=0.01, idle_after=60))
        await asyncio.sleep(0.2)
        task.cancel()
    asyncio.run(run())
    assert len(calls) == 1  # playing: the next look is 10 s away, not 2 s


def test_play_link_tool_plays_the_exact_song_on_the_mac(mac_client):
    c, calls = mac_client
    c.post("/mac/state", headers=TOKEN, json={"title": "x", "playing": False})
    from moggr import mcp_tools
    tools = mcp_tools.build(c.app.state.spotify, None, c.app.state.hub)
    out = str(asyncio.run(tools.call_tool("spotify_play_link", {"link": "https://open.spotify.com/track/5B9qVIyjqeWkeOAp2tJgqL?si=x"})))
    assert "playing spotify:track:5B9qVIyjqeWkeOAp2tJgqL" in out
    assert c.get("/mac/commands?wait=0", headers=TOKEN).json() == [{"op": "play_uri", "uri": "spotify:track:5B9qVIyjqeWkeOAp2tJgqL"}]
    assert "error" in str(asyncio.run(tools.call_tool("spotify_play_link", {"link": "https://evil.example/x"})))
    assert [u for u in calls if "api.spotify.com" in u] == []


def test_artwork_is_stored_once_and_served_to_the_deck(mac_client):
    c, _ = mac_client
    published = []
    c.app.state.hub.publish = lambda type, **d: published.append(d)
    c.post("/mac/state", headers=TOKEN, json={"title": "Lofi beats", "app": "com.brave.Browser", "playing": True,
                                              "art_id": "abc12345"})
    assert published[-1]["now"]["art"] is None  # not uploaded yet
    assert c.post("/mac/art?id=abc12345", headers={**TOKEN, "Content-Type": "image/jpeg"}, content=b"\xff\xd8jpg").json() == {"ok": True}
    assert published[-1]["now"]["art"] == "/api/mac/art/abc12345"  # pushed again with the picture
    assert c.post("/mac/art?id=../etc", headers={**TOKEN, "Content-Type": "image/jpeg"}, content=b"x").status_code == 400
    assert c.post("/mac/art?id=abc12345", headers={**TOKEN, "Content-Type": "text/html"}, content=b"<x>").status_code == 400
    assert c.post("/mac/art?id=abc12345", content=b"x").status_code == 401
    assert c.app.state.spotify.mac.arts["abc12345"] == ("image/jpeg", b"\xff\xd8jpg")


def test_recent_keeps_spotify_songs_newest_first_without_repeats():
    link = MacLink()
    for title, uri in (("A", "spotify:track:aaaaaaaaaa"), ("B", "spotify:track:bbbbbbbbbb"), ("A", "spotify:track:aaaaaaaaaa")):
        link.update({"title": title, "artist": "x", "uri": uri})
    link.update({"title": "YouTube video", "app": "com.brave.Browser"})  # not replayable: not in Recent
    assert [r["name"] for r in link.recent] == ["A", "B"]


def test_spotify_seek_shuffle_and_repeat_go_to_the_mac(mac_client):
    c, calls = mac_client
    sp = c.app.state.spotify
    c.post("/mac/state", headers=TOKEN, json={"title": "Iraada", "playing": True, "shuffle": True, "repeat": "off"})
    assert asyncio.run(sp.now_playing())["shuffle"] is True
    asyncio.run(sp.control("seek", 90_500))
    asyncio.run(sp.control("shuffle", False))
    asyncio.run(sp.control("repeat", "context"))
    assert c.get("/mac/commands?wait=0", headers=TOKEN).json() == [
        {"op": "seek", "value": 90}, {"op": "shuffle", "value": False}, {"op": "repeat", "value": True}]
    assert [u for u in calls if "api.spotify.com" in u] == []
