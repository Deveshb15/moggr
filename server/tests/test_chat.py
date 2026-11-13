import asyncio
import json

import httpx
import pytest

from moggr.events import Hub
from moggr.hermes import HermesError, parse_sse

from .conftest import sse, wait_for


async def _lines(*ls):
    for line in ls:
        yield line


def test_parse_sse_yields_deltas_and_skips_keepalive():
    async def run():
        lines = _lines(": keepalive", "event: response.output_text.delta",
                       'data: {"type": "response.output_text.delta", "delta": "Hi"}', "",
                       'data: {"type": "response.created"}',
                       'data: {"type": "response.output_text.delta", "delta": " there"}')
        return [d async for d in parse_sse(lines)]
    assert asyncio.run(run()) == ["Hi", " there"]


def test_parse_sse_raises_on_failure():
    async def run():
        return [d async for d in parse_sse(_lines('data: {"type": "response.failed"}'))]
    with pytest.raises(HermesError):
        asyncio.run(run())


def _record(client):
    events = []
    client.app.state.hub.publish = lambda type, **d: events.append({"type": type, **d})
    return events


def test_chat_relays_hermes_stream(make_client):
    seen = {}

    def hermes(req):
        seen["auth"] = req.headers["authorization"]
        seen["session"] = req.headers["x-hermes-session-key"]
        seen["input"] = json.loads(req.content)["input"]
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "Hello"},
                                             {"type": "response.output_text.delta", "delta": " Devesh"},
                                             {"type": "response.completed"}))
    c = make_client(hermes)
    events = _record(c)
    assert c.post("/api/chat", json={"text": "hi"}).status_code == 202
    assert wait_for(lambda: any(e["type"] == "transcript.done" for e in events))
    assert [e["type"] for e in events] == ["transcript.user", "transcript.delta", "transcript.delta", "transcript.done"]
    assert events[-1]["text"] == "Hello Devesh"
    assert seen.pop("input").startswith("[Desk time: ")
    assert seen["auth"] == "Bearer hk" and seen["session"].startswith("desk-")


def test_chat_reports_hermes_failure(make_client):
    c = make_client(lambda r: httpx.Response(502))
    events = _record(c)
    c.post("/api/chat", json={"text": "hi"})
    assert wait_for(lambda: any(e["type"] == "transcript.error" for e in events))


def test_chat_rejects_empty(make_client):
    assert make_client().post("/api/chat", json={"text": "  "}).status_code == 400


def test_hub_fans_out_to_all_subscribers():
    async def run():
        hub = Hub()
        a, b = hub.stream(), hub.stream()
        await anext(a), await anext(b)  # ": connected" registers both
        hub.publish("notification", body="x")
        return await anext(a), await anext(b)
    ra, rb = asyncio.run(run())
    assert '"notification"' in ra and ra == rb


def test_desk_session_rotates_after_quiet():
    from moggr.hermes import IDLE_RESET, Session
    now = [1_000_000.0]
    s = Session(clock=lambda: now[0])
    first = s.current()
    now[0] += IDLE_RESET - 1
    assert s.current() == first  # still talking
    now[0] += IDLE_RESET + 1
    assert s.current() != first  # long quiet: fresh, short context


def test_notifications_are_replayed_to_a_deck_that_reconnects():
    async def run():
        hub = Hub()
        hub.publish("notify", id="a", title="Stretch")
        hub.publish("transcript.delta", delta="x")  # chat events are live-only
        s = hub.stream()
        assert await anext(s) == ": connected\nretry: 15000\n\n"
        replay = json.loads((await anext(s))[6:])
        hub.publish("notify", id="b", title="Water")
        live = json.loads((await anext(s))[6:])
        return replay, live
    replay, live = asyncio.run(run())
    assert replay == {"type": "notify", "id": "a", "title": "Stretch", "replay": True}
    assert live["id"] == "b" and "replay" not in live
