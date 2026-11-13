import pytest
from moggr.auth import COOKIE


def test_pairing_code_is_single_use(make_client):
    c = make_client(paired=False)
    code = c.app.state.auth.new_code()
    r = c.get(f"/pair?code={code}", follow_redirects=False)
    assert r.status_code == 303 and COOKIE in r.cookies
    c.cookies.clear()
    assert c.get(f"/pair?code={code}", follow_redirects=False).status_code == 401


def test_expired_pairing_code_rejected(make_client, monkeypatch):
    import moggr.auth
    c = make_client(paired=False)
    code = c.app.state.auth.new_code()
    monkeypatch.setattr(moggr.auth.time, "time", lambda: 10**12)
    assert c.get(f"/pair?code={code}", follow_redirects=False).status_code == 401


def test_unpaired_requests_are_rejected(make_client):
    c = make_client(paired=False)
    assert c.get("/api/weather").status_code == 401
    assert c.get("/events").status_code == 401
    assert c.post("/api/chat", json={"text": "hi"}).status_code == 401
    assert c.get("/").status_code == 401  # unpaired page
    assert c.get("/app.js").status_code == 401
    assert c.get("/health").status_code == 200
    assert c.get("/manifest.webmanifest").status_code == 200


def test_tampered_cookie_rejected(make_client):
    c = make_client(paired=False)
    c.cookies.set(COOKIE, "abcd.deadbeef")
    assert c.get("/api/weather").status_code == 401


def test_paired_device_gets_deck(make_client):
    c = make_client()
    r = c.get("/")
    assert r.status_code == 200 and "moggr" in r.text


def test_mcp_requires_bearer_even_with_cookie(make_client):
    c = make_client()
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    # Host as Hermes sends it; the SDK's DNS-rebinding guard rejects other hosts.
    hdrs = {"Accept": "application/json, text/event-stream", "Host": "127.0.0.1:8000"}
    assert c.post("/mcp/", json=body, headers=hdrs).status_code == 401
    r = c.post("/mcp/", json=body, headers={**hdrs, "Authorization": "Bearer mcp-token-123456"})
    assert r.status_code == 200
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert {"spotify_now_playing", "spotify_control", "spotify_search_play",
            "deck_open", "deck_focus", "desk_weather", "notify_deck"} <= names


def test_hermes_can_drive_the_deck(make_client):
    c = make_client()
    published = []
    c.app.state.hub.publish = lambda type, **d: published.append((type, d))
    hdrs = {"Accept": "application/json, text/event-stream", "Host": "127.0.0.1:8000",
            "Authorization": "Bearer mcp-token-123456"}

    def call(name, **args):
        body = {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": name, "arguments": args}}
        return c.post("/mcp/", json=body, headers=hdrs).json()["result"]["content"][0]["text"]
    assert call("deck_open", app="music") == "ok"
    assert call("deck_open", app="bogus").startswith("error")
    assert call("deck_focus", action="start", minutes=500) == "ok"
    assert published == [("deck.command", {"action": "open", "app": "music"}),
                         ("deck.command", {"action": "focus", "op": "start", "minutes": 180})]
    published.clear()
    assert call("notify_deck", title="Stretch", body="Time to stand up.") == "shown on the desk and spoken"
    assert call("notify_deck", title=" ").startswith("error")
    (kind, n), = published
    assert kind == "notify" and n["title"] == "Stretch" and n["speak"] is True
    assert n["say"] == ["Stretch.", "Time to stand up."] and len(n["id"]) == 12
    assert call("deck_battery") == "I don't know the deck's battery yet."
    assert c.post("/api/battery", json={"level": 0.42, "charging": False, "hours": 9}).json() == {"ok": True}
    assert call("deck_battery") == "The deck is at 42 percent, about 9 hours left."


@pytest.mark.parametrize("body", [{}, {"level": 1.5, "charging": False, "hours": 3}, {"level": 0.5, "charging": "no", "hours": 3},
                                  {"level": True, "charging": False, "hours": 3}, {"level": 0.5, "charging": False, "hours": 3.5}])
def test_bad_battery_reports_are_refused(make_client, body):
    assert make_client().post("/api/battery", json=body).status_code == 400


def test_battery_reports_need_a_paired_deck(make_client):
    assert make_client(paired=False).post("/api/battery", json={"level": 0.5, "charging": True, "hours": 1}).status_code == 401


def test_deck_files_are_revalidated_not_cached(make_client):
    c = make_client()
    assert c.get("/app.js").headers["cache-control"] == "no-cache"
    assert c.get("/").headers["cache-control"] == "no-cache"
