import asyncio
import json

import httpx
import pytest

from moggr.spotify import Spotify, SpotifyError

MAC = {"id": "mac1", "name": "Devesh's MacBook", "type": "Computer", "is_active": False}
PHONE = {"id": "ph1", "name": "Moto", "type": "Smartphone", "is_active": True}


def make(tmp_path, routes, connected=True):
    """routes: {(method, path): response or callable}; records calls."""
    calls = []

    def handler(req):
        key = (req.method, req.url.path)
        calls.append(key + (req.url.params, req.content))
        if key == ("POST", "/api/token"):
            return httpx.Response(200, json={"access_token": f"tok{len(calls)}", "expires_in": 3600})
        res = routes.get(key, httpx.Response(204))
        return res(req) if callable(res) else res

    if connected:
        (tmp_path / "spotify.json").write_text(json.dumps({"refresh_token": "r"}))
    sp = Spotify(httpx.AsyncClient(transport=httpx.MockTransport(handler)), "id", "sec", "https://x/cb", tmp_path)
    return sp, calls


def paths(calls):
    return [(m, p) for m, p, *_ in calls]


def test_refreshes_token_on_401_and_retries_once(tmp_path):
    seen = []

    def player(req):
        seen.append(req.headers["authorization"])
        return httpx.Response(401) if len(seen) == 1 else httpx.Response(204)

    sp, calls = make(tmp_path, {("GET", "/v1/me/player"): player})
    assert asyncio.run(sp.now_playing()) is None
    assert paths(calls).count(("POST", "/api/token")) == 2  # initial + forced refresh
    assert seen[0] != seen[1]


def test_play_transfers_to_inactive_mac_first(tmp_path):
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [PHONE, MAC]})})
    asyncio.run(sp.play("spotify:playlist:abc"))
    p = paths(calls)
    assert p.index(("PUT", "/v1/me/player")) < p.index(("PUT", "/v1/me/player/play"))
    transfer = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player"))
    assert json.loads(transfer[3]) == {"device_ids": ["mac1"], "play": False}
    play = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/play"))
    assert play[2]["device_id"] == "mac1" and json.loads(play[3]) == {"context_uri": "spotify:playlist:abc"}


def test_play_track_uses_uris(tmp_path):
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [{**MAC, "is_active": True}]})})
    asyncio.run(sp.play("spotify:track:t1"))
    play = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/play"))
    assert json.loads(play[3]) == {"uris": ["spotify:track:t1"]}
    assert ("PUT", "/v1/me/player") not in paths(calls)  # already active, no transfer


def test_no_devices_gives_readable_error(tmp_path):
    sp, _ = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": []})})
    with pytest.raises(SpotifyError, match="open Spotify on the Mac"):
        asyncio.run(sp.control("play"))


def test_search_skips_spotify_owned_playlists(tmp_path):
    items = [{"name": "Lofi Girl (editorial)", "uri": "spotify:playlist:ed", "owner": {"id": "spotify"}},
             None,
             {"name": "lofi beats", "uri": "spotify:playlist:user", "owner": {"id": "someone"}}]
    sp, calls = make(tmp_path, {
        ("GET", "/v1/search"): httpx.Response(200, json={"playlists": {"items": items}}),
        ("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [{**MAC, "is_active": True}]}),
    })
    assert asyncio.run(sp.search_play("lo-fi")) == "lofi beats"
    play = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/play"))
    assert json.loads(play[3]) == {"context_uri": "spotify:playlist:user"}


def test_rate_limit_and_bad_input(tmp_path):
    sp, _ = make(tmp_path, {("POST", "/v1/me/player/next"): httpx.Response(429, headers={"Retry-After": "7"})})
    with pytest.raises(SpotifyError, match="7s"):
        asyncio.run(sp.control("next"))
    with pytest.raises(SpotifyError):
        asyncio.run(sp.control("rm -rf"))
    with pytest.raises(SpotifyError):
        asyncio.run(sp.search_play("x", kind="podcast"))


def test_volume_is_clamped(tmp_path):
    sp, calls = make(tmp_path, {})
    asyncio.run(sp.control("volume", 150))
    vol = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/volume"))
    assert vol[2]["volume_percent"] == "100"


def test_not_connected(tmp_path):
    sp, _ = make(tmp_path, {}, connected=False)
    assert not sp.connected
    with pytest.raises(SpotifyError, match="isn't connected"):
        asyncio.run(sp.now_playing())


def test_callback_rejects_forged_state(make_client):
    c = make_client()
    assert c.get("/spotify/callback?code=abc&state=nonce.badsig").status_code == 400


def test_playlists_include_cover_art_and_tolerate_missing_images(tmp_path):
    items = [{"name": "Focus", "uri": "spotify:playlist:a", "images": [{"url": "https://i/a.jpg"}]},
             {"name": "Empty", "uri": "spotify:playlist:b", "images": None}, None]
    sp, _ = make(tmp_path, {("GET", "/v1/me/playlists"): httpx.Response(200, json={"items": items})})
    assert asyncio.run(sp.playlists()) == [
        {"name": "Focus", "uri": "spotify:playlist:a", "image": "https://i/a.jpg"},
        {"name": "Empty", "uri": "spotify:playlist:b", "image": None}]


def _player(volume, playing=True):
    return {"is_playing": playing, "item": {"name": "t", "artists": [], "album": {"images": []}},
            "device": {"name": "Mac", "volume_percent": volume}}


def test_duck_lowers_then_restores_volume(tmp_path):
    vols = []
    state = {"v": 70}
    def player(req):
        return httpx.Response(200, json=_player(state["v"]))
    def volume(req):
        state["v"] = int(req.url.params["volume_percent"]); vols.append(state["v"]); return httpx.Response(204)
    sp, _ = make(tmp_path, {("GET", "/v1/me/player"): player, ("PUT", "/v1/me/player/volume"): volume})
    asyncio.run(sp.duck())
    asyncio.run(sp.unduck())
    assert vols == [20, 70]


def test_unduck_respects_a_volume_change_made_meanwhile(tmp_path):
    state = {"v": 70}
    vols = []
    def volume(req):
        state["v"] = int(req.url.params["volume_percent"]); vols.append(state["v"]); return httpx.Response(204)
    sp, _ = make(tmp_path, {("GET", "/v1/me/player"): lambda r: httpx.Response(200, json=_player(state["v"])),
                            ("PUT", "/v1/me/player/volume"): volume})
    asyncio.run(sp.duck())
    state["v"] = 50  # "Zoro, volume 50" while ducked
    asyncio.run(sp.unduck())
    assert vols == [20]


def test_duck_does_nothing_when_paused_or_already_quiet(tmp_path):
    vols = []
    sp, _ = make(tmp_path, {("GET", "/v1/me/player"): lambda r: httpx.Response(200, json=_player(70, playing=False)),
                            ("PUT", "/v1/me/player/volume"): lambda r: vols.append(1) or httpx.Response(204)})
    asyncio.run(sp.duck())
    asyncio.run(sp.unduck())
    assert vols == []


def _search(tracks, playlists):
    return httpx.Response(200, json={"tracks": {"items": tracks}, "playlists": {"items": playlists}})


def test_play_query_picks_the_named_song_else_a_playlist(tmp_path):
    song = {"name": "Blinding Lights", "uri": "spotify:track:bl", "artists": [{"name": "The Weeknd"}]}
    short = {"name": "Lo", "uri": "spotify:track:lo", "artists": [{"name": "X"}]}
    mood = {"name": "lofi beats to study", "uri": "spotify:playlist:lf", "owner": {"id": "someone"}}
    editorial = {"name": "Lofi Girl", "uri": "spotify:playlist:ed", "owner": {"id": "spotify"}}
    dev = httpx.Response(200, json={"devices": [{**MAC, "is_active": True}]})
    sp, calls = make(tmp_path, {("GET", "/v1/search"): _search([short, song], [mood]), ("GET", "/v1/me/player/devices"): dev})
    assert asyncio.run(sp.play_query("blinding lights by the weeknd")) == "Blinding Lights by The Weeknd"
    sp, calls = make(tmp_path, {("GET", "/v1/search"): _search([short], [None, editorial, mood]), ("GET", "/v1/me/player/devices"): dev})
    assert asyncio.run(sp.play_query("lo-fi beats")) == "lofi beats to study"  # not the song "Lo", not editorial
    sp, _ = make(tmp_path, {("GET", "/v1/search"): _search([], [])})
    with pytest.raises(SpotifyError):
        asyncio.run(sp.play_query("zzzz"))


def test_volume_commands_while_ducked_set_the_restored_level(tmp_path):
    sp, calls = make(tmp_path, {})
    sp._ducked_from = 60
    asyncio.run(sp.nudge_volume(15))
    assert sp._ducked_from == 75 and ("PUT", "/v1/me/player/volume") not in paths(calls)
    asyncio.run(sp.set_volume(130))
    assert sp._ducked_from == 100
    sp._ducked_from = None
    asyncio.run(sp.set_volume(40))
    vol = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/volume"))
    assert vol[2]["volume_percent"] == "40"
