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


def test_play_stays_on_the_active_device(tmp_path):
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [PHONE, MAC]})})
    asyncio.run(sp.play("spotify:playlist:abc"))
    assert ("PUT", "/v1/me/player") not in paths(calls)  # already playing there: no transfer to the Mac
    play = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/play"))
    assert play[2]["device_id"] == "ph1" and json.loads(play[3]) == {"context_uri": "spotify:playlist:abc"}


def test_play_goes_back_to_the_last_device_then_configured_then_mac(tmp_path):
    speaker = {"id": "sp1", "name": "Living Room", "type": "Speaker", "is_active": False}
    devices = {"devices": [MAC, speaker]}
    player = {"is_playing": False, "item": {"name": "t"}, "device": {"id": "sp1", "name": "Living Room", "is_active": True}}
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json=devices),
                                ("GET", "/v1/me/player"): httpx.Response(200, json=player)})
    asyncio.run(sp.now_playing())  # seen playing on the speaker; later it goes inactive after a long pause
    asyncio.run(sp.play())
    transfer = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player"))
    assert json.loads(transfer[3]) == {"device_ids": ["sp1"], "play": False}

    configured = {"id": "c1", "name": "Kitchen", "type": "Speaker", "is_active": False}
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [MAC, configured]})})
    sp.device_name = "kitchen"
    asyncio.run(sp.play())
    assert json.loads(next(c for c in calls if c[:2] == ("PUT", "/v1/me/player"))[3])["device_ids"] == ["c1"]

    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [MAC]})})
    sp._last_device = "gone"  # no longer listed: falls through
    asyncio.run(sp.play("spotify:playlist:abc"))
    p = paths(calls)
    assert p.index(("PUT", "/v1/me/player")) < p.index(("PUT", "/v1/me/player/play"))
    assert json.loads(next(c for c in calls if c[:2] == ("PUT", "/v1/me/player"))[3]) == {"device_ids": ["mac1"], "play": False}


def test_play_track_uses_uris(tmp_path):
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [{**MAC, "is_active": True}]})})
    asyncio.run(sp.play("spotify:track:t1"))
    play = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/play"))
    assert json.loads(play[3]) == {"uris": ["spotify:track:t1"]}
    assert ("PUT", "/v1/me/player") not in paths(calls)  # already active, no transfer


def test_no_devices_gives_readable_error(tmp_path):
    sp, _ = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": []})})
    with pytest.raises(SpotifyError, match="Open Spotify on the Mac"):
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


def test_music_that_stopped_during_a_conversation_plays_again_unless_asked_to_pause(tmp_path):
    state = {"v": 70, "playing": True}
    calls = []
    def volume(req):
        state["v"] = int(req.url.params["volume_percent"]); return httpx.Response(204)
    def pause(req):
        calls.append("pause"); state["playing"] = False; return httpx.Response(204)
    def play(req):
        calls.append("play"); state["playing"] = True; return httpx.Response(204)
    dev = httpx.Response(200, json={"devices": [{**MAC, "is_active": True}]})
    routes = {("GET", "/v1/me/player"): lambda r: httpx.Response(200, json=_player(state["v"], state["playing"])),
              ("PUT", "/v1/me/player/volume"): volume, ("PUT", "/v1/me/player/pause"): pause,
              ("PUT", "/v1/me/player/play"): play, ("GET", "/v1/me/player/devices"): dev}
    sp, _ = make(tmp_path, routes)
    asyncio.run(sp.duck())
    state["playing"] = False  # something else paused it while Zoro listened
    asyncio.run(sp.unduck())
    assert calls == ["play"] and state["v"] == 70
    asyncio.run(sp.duck())
    asyncio.run(sp.control("pause"))  # "Zoro, pause the music"
    asyncio.run(sp.unduck())
    assert calls == ["play", "pause"] and state["playing"] is False
    asyncio.run(sp.duck())  # already paused when the conversation started: stays paused
    asyncio.run(sp.unduck())
    assert calls == ["play", "pause"]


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


# ---- error kinds and the rate-limit gate ---------------------------------------------------------------

def test_errors_carry_a_kind(tmp_path):
    cases = [
        (httpx.Response(429, headers={"Retry-After": "7"}), "rate_limited"),
        (httpx.Response(403, json={"error": {"status": 403, "message": "Insufficient client scope"}}), "scope"),
        (httpx.Response(403, json={"error": {"status": 403, "message": "Premium required"}}), "forbidden"),
        (httpx.Response(404), "no_device"),
        (httpx.Response(500), "other"),
    ]
    for res, kind in cases:
        sp, _ = make(tmp_path, {("POST", "/v1/me/player/next"): res})
        with pytest.raises(SpotifyError) as e:
            asyncio.run(sp.control("next"))
        assert e.value.kind == kind, kind
        if kind == "rate_limited":
            assert e.value.retry_after == 7 and "7s" in str(e.value)


def test_token_failures_only_mean_expired_when_the_grant_is_bad(tmp_path):
    for status, kind in ((400, "expired"), (401, "expired"), (429, "rate_limited"), (503, "other")):
        def handler(req, status=status):
            return httpx.Response(status, headers={"Retry-After": "5"})
        sp = Spotify(httpx.AsyncClient(transport=httpx.MockTransport(handler)), "id", "sec", "https://x/cb", tmp_path)
        (tmp_path / "spotify.json").write_text(json.dumps({"refresh_token": "r"}))
        with pytest.raises(SpotifyError) as e:
            asyncio.run(sp.now_playing())
        assert e.value.kind == kind, status


def test_a_rate_limit_stops_every_call_until_it_passes(tmp_path):
    sp, calls = make(tmp_path, {("POST", "/v1/me/player/next"): httpx.Response(429, headers={"Retry-After": "30"})})
    with pytest.raises(SpotifyError):
        asyncio.run(sp.control("next"))
    n = len(calls)
    with pytest.raises(SpotifyError) as e:
        asyncio.run(sp.now_playing())  # e.g. a voice command meanwhile
    assert e.value.kind == "rate_limited" and 28 <= e.value.retry_after <= 31
    assert len(calls) == n  # answered locally, Spotify not called
    sp._limited_until = 0  # the window passed
    asyncio.run(sp.now_playing())
    assert len(calls) > n


def test_state_says_no_device_when_nothing_is_open(make_client):
    hits = []
    def handler(req):
        if req.url.path == "/api/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if req.url.path == "/v1/me/player/devices":
            hits.append(1)
            return httpx.Response(200, json={"devices": []})
        return httpx.Response(204)
    c = make_client(handler)
    sp = c.app.state.spotify
    sp._file.write_text(json.dumps({"refresh_token": "r"}))
    r = c.get("/api/spotify").json()
    assert r["now"] is None and r["kind"] == "no_device"
    c.get("/api/spotify")
    assert len(hits) == 1  # cached for 30 s, so idle polling doesn't double the calls


def test_state_reports_rate_limits(make_client):
    def handler(req):
        if req.url.path == "/api/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        return httpx.Response(429, headers={"Retry-After": "30"})
    c = make_client(handler)
    c.app.state.spotify._file.write_text(json.dumps({"refresh_token": "r"}))
    r = c.get("/api/spotify").json()
    assert r["connected"] and r["kind"] == "rate_limited" and r["retry_after"] == 30 and r["error"]


# ---- playback additions ------------------------------------------------------------------------------

def test_now_playing_has_uri_context_and_repeat(tmp_path):
    p = {"is_playing": True, "repeat_state": "context", "context": {"type": "album", "uri": "spotify:album:a"},
         "item": {"name": "t", "uri": "spotify:track:t", "artists": [], "album": {"images": []}}, "device": {}}
    sp, _ = make(tmp_path, {("GET", "/v1/me/player"): httpx.Response(200, json=p)})
    np = asyncio.run(sp.now_playing())
    assert np["uri"] == "spotify:track:t" and np["context"] == {"type": "album", "uri": "spotify:album:a"}
    assert np["repeat"] == "context"
    sp, _ = make(tmp_path, {("GET", "/v1/me/player"): httpx.Response(200, json={**p, "context": None})})
    assert asyncio.run(sp.now_playing())["context"] is None


def test_offset_seek_repeat_and_transfer(tmp_path):
    sp, calls = make(tmp_path, {("GET", "/v1/me/player/devices"): httpx.Response(200, json={"devices": [{**MAC, "is_active": True}]})})
    asyncio.run(sp.play("spotify:album:a", offset="spotify:track:t"))
    play = next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/play"))
    assert json.loads(play[3]) == {"context_uri": "spotify:album:a", "offset": {"uri": "spotify:track:t"}}
    asyncio.run(sp.control("seek", -50))
    assert next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/seek"))[2]["position_ms"] == "0"
    asyncio.run(sp.control("repeat", "track"))
    assert next(c for c in calls if c[:2] == ("PUT", "/v1/me/player/repeat"))[2]["state"] == "track"
    with pytest.raises(SpotifyError):
        asyncio.run(sp.control("repeat", "loop"))
    asyncio.run(sp.control("transfer", "sp1"))
    t = [c for c in calls if c[:2] == ("PUT", "/v1/me/player")][-1]
    assert json.loads(t[3]) == {"device_ids": ["sp1"], "play": True}


def test_play_route_validates_the_offset(make_client):
    c = make_client()
    r = c.post("/api/spotify/play", json={"uri": "spotify:album:a", "offset": "https://evil"})
    assert r.status_code == 400


# ---- search, queue, up next -------------------------------------------------------------------------

def test_search_normalizes_all_kinds(tmp_path):
    data = {
        "tracks": {"items": [None, {"name": "Song", "uri": "spotify:track:s", "artists": [{"name": "A"}],
                                    "album": {"uri": "spotify:album:al", "images": [{"url": "https://i/s"}]}}]},
        "albums": {"items": [{"name": "Album", "uri": "spotify:album:al", "artists": [{"name": "A"}], "images": None}]},
        "artists": {"items": [{"name": "A", "uri": "spotify:artist:a", "images": []}]},
        "playlists": {"items": [{"name": "Ed", "uri": "spotify:playlist:e", "owner": {"id": "spotify"}},
                                {"name": "Mine", "uri": "spotify:playlist:m", "owner": {"id": "me", "display_name": "Me"}}]},
    }
    sp, calls = make(tmp_path, {("GET", "/v1/search"): httpx.Response(200, json=data)})
    rows = asyncio.run(sp.search("  song  "))
    assert [r["kind"] for r in rows] == ["track", "album", "artist", "playlist"]
    assert rows[0]["context_uri"] == "spotify:album:al" and rows[0]["sub"] == "A" and rows[0]["image"] == "https://i/s"
    assert rows[1]["image"] is None and rows[3]["name"] == "Mine"
    q = next(c for c in calls if c[:2] == ("GET", "/v1/search"))[2]
    assert q["q"] == "song" and q["limit"] == "10"
    n = len(calls)
    assert asyncio.run(sp.search("   ")) == [] and len(calls) == n


def test_queue_and_saved_routes_are_not_swallowed_by_the_action_route(make_client):
    seen = []
    def handler(req):
        seen.append((req.method, req.url.path))
        if req.url.path == "/api/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600,
                                             "scope": "user-library-read user-library-modify"})
        return httpx.Response(204)
    c = make_client(handler)
    c.app.state.spotify._file.write_text(json.dumps({"refresh_token": "r"}))
    assert c.post("/api/spotify/queue", json={"uri": "spotify:track:abc"}).json() == {"ok": True}
    assert ("POST", "/v1/me/player/queue") in seen
    assert c.post("/api/spotify/saved", json={"uri": "spotify:track:abc", "saved": True}).json() == {"ok": True}
    assert ("PUT", "/v1/me/library") in seen
    assert c.post("/api/spotify/queue", json={"uri": "spotify:album:x"}).status_code == 400


def _np(ctx_type, ctx_uri, track):
    return httpx.Response(200, json={"is_playing": True, "context": {"type": ctx_type, "uri": ctx_uri},
                                     "item": {"name": track, "uri": f"spotify:track:{track}", "artists": []},
                                     "device": {}})


def _t(n):
    return {"name": n, "uri": f"spotify:track:{n}", "artists": [{"name": "A"}], "type": "track"}


def test_up_next_album_has_queue_then_album_from_current(tmp_path):
    album = {"name": "Al", "images": [{"url": "https://i/al"}], "tracks": {"items": [_t("a"), _t("b"), _t("c")]}}
    sp, calls = make(tmp_path, {
        ("GET", "/v1/me/player/queue"): httpx.Response(200, json={"queue": [_t("q"), None]}),
        ("GET", "/v1/me/player"): _np("album", "spotify:album:al", "b"),
        ("GET", "/v1/albums/al"): httpx.Response(200, json=album),
    })
    out = asyncio.run(sp.up_next())
    assert [r["name"] for r in out["queue"]] == ["q"] and not out["queue"][0]["playable"]
    assert out["context"]["name"] == "Al" and [r["name"] for r in out["context"]["rows"]] == ["b", "c"]
    assert out["context"]["current"] == 0 and out["context"]["rows"][0]["image"] == "https://i/al"
    asyncio.run(sp.up_next())
    assert paths(calls).count(("GET", "/v1/albums/al")) == 1  # cached
    assert asyncio.run(sp.up_next(queue_only=True))["context"] is None


def test_up_next_playlist_pages_until_current_and_skips_local(tmp_path):
    def items(req):
        off = int(req.url.params["offset"])
        if off == 0:
            page = [{"item": _t(f"p{i}")} for i in range(99)] + [{"item": {**_t("local"), "is_local": True}}]
            return httpx.Response(200, json={"items": page, "next": "more"})
        return httpx.Response(200, json={"items": [{"track": _t("cur")}, {"item": _t("after")}, None], "next": None})
    sp, calls = make(tmp_path, {
        ("GET", "/v1/me/player/queue"): httpx.Response(200, json={"queue": []}),
        ("GET", "/v1/me/player"): _np("playlist", "spotify:playlist:pl", "cur"),
        ("GET", "/v1/playlists/pl"): httpx.Response(200, json={"name": "Mine"}),
        ("GET", "/v1/playlists/pl/items"): items,
    })
    out = asyncio.run(sp.up_next())
    assert [r["name"] for r in out["context"]["rows"]] == ["cur", "after"]
    assert paths(calls).count(("GET", "/v1/playlists/pl/items")) == 2
    sp._contexts["spotify:playlist:pl"] = (0.0, *sp._contexts["spotify:playlist:pl"][1:])  # 10 min later
    asyncio.run(sp.up_next())
    assert paths(calls).count(("GET", "/v1/playlists/pl/items")) == 4  # refetched after expiry


def test_up_next_followed_playlist_falls_back_and_rate_limit_does_not(tmp_path):
    base = {("GET", "/v1/me/player/queue"): httpx.Response(200, json={"queue": [_t("q")]}),
            ("GET", "/v1/me/player"): _np("playlist", "spotify:playlist:pl", "x"),
            ("GET", "/v1/playlists/pl"): httpx.Response(200, json={"name": "Theirs"})}
    sp, _ = make(tmp_path, {**base, ("GET", "/v1/playlists/pl/items"): httpx.Response(403, json={"error": {"message": "Forbidden"}})})
    out = asyncio.run(sp.up_next())
    assert out["context"] is None and "own" in out["note"] and out["queue"][0]["name"] == "q"
    sp, _ = make(tmp_path, {**base, ("GET", "/v1/playlists/pl/items"): httpx.Response(429, headers={"Retry-After": "9"})})
    with pytest.raises(SpotifyError) as e:
        asyncio.run(sp.up_next())
    assert e.value.kind == "rate_limited"
    sp, _ = make(tmp_path, {**base, ("GET", "/v1/me/player"): _np("artist", "spotify:artist:a", "x")})
    out = asyncio.run(sp.up_next())
    assert out["context"] is None and out["note"] is None and len(out["queue"]) == 1


# ---- library ------------------------------------------------------------------------------------------

def test_like_needs_the_library_scopes(tmp_path):
    def handler(req):
        if req.url.path == "/api/token":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600, "scope": "user-read-playback-state"})
        return httpx.Response(200, json=[True])
    (tmp_path / "spotify.json").write_text(json.dumps({"refresh_token": "r"}))
    sp = Spotify(httpx.AsyncClient(transport=httpx.MockTransport(handler)), "id", "sec", "https://x/cb", tmp_path)
    asyncio.run(sp._token())  # an old token from before the reconnect
    with pytest.raises(SpotifyError) as e:
        asyncio.run(sp.is_saved("spotify:track:t"))
    assert e.value.kind == "scope"
    sp._granted = {"user-library-read", "user-library-modify"}
    assert asyncio.run(sp.is_saved("spotify:track:t")) is True


def test_save_and_unsave(tmp_path):
    sp, calls = make(tmp_path, {})
    asyncio.run(sp.set_saved("spotify:track:t", True))
    asyncio.run(sp.set_saved("spotify:track:t", False))
    lib = [c for c in calls if c[1] == "/v1/me/library"]
    assert [c[0] for c in lib] == ["PUT", "DELETE"] and lib[0][2]["uris"] == "spotify:track:t"
    assert "user-library-modify" in sp.authorize_url("s") and "user-library-read" in sp.authorize_url("s")


def test_changed_ignores_the_position_moving_on_but_not_a_seek_a_pause_or_a_new_song():
    from moggr.spotify import changed
    song = lambda **k: {"connected": True, "now": {"title": "Aarzu", "is_playing": True, "progress_ms": 10_000, **k}}
    assert changed(None, song(), 0)
    assert not changed(song(), song(progress_ms=12_000), 2000)  # just playing on
    assert changed(song(), song(progress_ms=60_000), 2000)      # a seek elsewhere
    assert changed(song(), song(is_playing=False), 2000)        # paused
    assert changed(song(), song(title="Teri Yaad"), 2000)       # next song
    assert not changed(song(is_playing=False), song(is_playing=False), 2000)  # paused stays put
    assert changed({"connected": True, "now": None}, song(), 2000)
    assert not changed({"connected": True, "now": None}, {"connected": True, "now": None}, 2000)
    assert changed({"connected": True, "now": None}, {"connected": True, "now": None, "kind": "no_device"}, 2000)


def test_the_server_pushes_spotify_changes_only_while_a_deck_watches(make_client, monkeypatch):
    import asyncio
    import time
    from moggr.spotify import Spotify
    c = make_client()
    app = c.app
    sp, hub = app.state.spotify, app.state.hub
    monkeypatch.setattr(Spotify, "connected", property(lambda self: True))
    calls, song = [], {"title": "Aarzu", "is_playing": True, "progress_ms": 0, "duration_ms": 200_000}

    async def now_playing():
        calls.append(1)
        return dict(song)
    sp.now_playing = now_playing
    published = []
    hub.publish = lambda type, **d: published.append((type, d))

    async def run(seconds):
        task = asyncio.create_task(app.state.spotify_push(every=0.01, idle_after=60, playing_every=0.01))
        await asyncio.sleep(seconds)
        task.cancel()

    hub._subs.add(object())  # a deck on /events
    asyncio.run(run(0.1))
    assert calls == [] and published == []  # connected, but it hasn't asked for Spotify: hidden or asleep
    app.state.watched["at"] = time.monotonic()
    asyncio.run(run(0.1))
    assert len(calls) > 3 and [t for t, _ in published] == ["spotify"]  # one push, then nothing new
    assert published[0][1]["now"]["title"] == "Aarzu"
    hub._subs.clear()
    calls.clear()
    asyncio.run(run(0.1))
    assert calls == []  # no deck connected: no Spotify calls at all


def test_asking_for_spotify_marks_the_deck_as_watching(make_client):
    c = make_client()
    before = c.app.state.watched["at"]
    c.get("/api/spotify")
    assert c.app.state.watched["at"] > before


def test_spotify_links_become_uris():
    from moggr.spotify import link_uri
    assert link_uri("https://open.spotify.com/track/5B9qVIyjqeWkeOAp2tJgqL?si=abc") == "spotify:track:5B9qVIyjqeWkeOAp2tJgqL"
    assert link_uri("https://open.spotify.com/intl-en/album/4Ui2Rz7qTo7Ug9l9GsIpdG") == "spotify:album:4Ui2Rz7qTo7Ug9l9GsIpdG"
    assert link_uri("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M") == "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"
    assert link_uri("https://evil.example/track/5B9qVIyjqeWkeOAp2tJgqL") is None
    assert link_uri("kesariya") is None
