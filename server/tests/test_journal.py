import asyncio
import json
import time

import httpx
from fastapi.testclient import TestClient

from moggr import app as app_module
from moggr.app import create_app
from moggr.journal import Journal

from .conftest import env, sse, wait_for
from .test_voice import FakeVoice


def test_journal_survives_restarts_and_forgets_what_was_delivered(tmp_path):
    j = Journal(tmp_path / "j.jsonl")
    a, b = j.add("Devesh: pause | Desk: done (pause)"), j.add("Devesh: next | Desk: done (next)")
    j.mark([a])
    with open(tmp_path / "j.jsonl", "a") as f:
        f.write('{"id": "torn')  # a crash mid-write
    again = Journal(tmp_path / "j.jsonl")
    assert again.pending() == [(b, "Devesh: next | Desk: done (next)")]
    assert again.pending(1) == again.pending() and Journal(tmp_path / "missing" / "j.jsonl").pending() == []


def build(tmp_path, handler, heard="open the dashboard"):
    fake = FakeVoice(heard=heard)
    app = create_app(env(tmp_path), httpx.AsyncClient(transport=httpx.MockTransport(handler)), fake)
    c = TestClient(app, base_url="https://testserver")
    c.fake = fake
    c.__enter__()
    c.get(f"/pair?code={app.state.auth.new_code()}", follow_redirects=False)
    return c


def voice(c, heard):
    c.app.state  # noqa: keeps the client alive
    return c.post("/api/voice", content=b"o" * 2000, headers={"Content-Type": "audio/webm"})


def hermes_recorder(calls, fail=False):
    def handler(req):
        calls.append(json.loads(req.content)["input"])
        if fail:
            return httpx.Response(500)
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "Okay."}))
    return handler


def test_desk_turns_reach_hermes_once_and_survive_failures_and_restarts(tmp_path):
    calls = []
    c = build(tmp_path, hermes_recorder(calls, fail=True))
    voice(c, "open the dashboard")  # fast lane: journaled
    c.fake.heard = "tell me a joke"
    voice(c, "tell me a joke")  # Hermes fails: the desk line stays pending
    assert "open the dashboard" in calls[0]
    calls2 = []
    c2 = build(tmp_path, hermes_recorder(calls2), heard="tell me a joke")  # a restart, same data dir
    voice(c2, "tell me a joke")
    voice(c2, "tell me a joke")
    assert "open the dashboard" in calls2[0] and "open the dashboard" not in calls2[1]


def test_quiet_desk_turns_are_flushed_to_hermes_on_their_own(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "FLUSH_IDLE", 0)
    monkeypatch.setattr(app_module, "FLUSH_CHECK", 0.05)
    calls = []
    c = build(tmp_path, hermes_recorder(calls))
    published = []
    c.app.state.hub.publish = lambda type, **d: published.append(type)
    voice(c, "open the dashboard")
    published.clear()
    assert wait_for(lambda: calls)
    assert calls[0].startswith(app_module.FLUSH_PROMPT) and "open the dashboard" in calls[0]
    assert published == []  # nothing on the deck, nothing spoken
    time.sleep(0.2)
    assert len(calls) == 1  # delivered: not sent again


def test_a_voice_turn_during_a_flush_is_answered_not_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "FLUSH_IDLE", 0)
    monkeypatch.setattr(app_module, "FLUSH_CHECK", 0.05)
    flushing, calls = [], []

    async def handler(req):
        body = json.loads(req.content)["input"]
        calls.append(body)
        if body.startswith(app_module.FLUSH_PROMPT):
            flushing.append(1)
            await asyncio.sleep(5)  # a slow memory-saving turn
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "Okay."}))
    c = build(tmp_path, handler)
    voice(c, "open the dashboard")
    assert wait_for(lambda: flushing)
    c.fake.heard = "tell me a joke"
    r = voice(c, "tell me a joke")
    assert r.status_code == 200 and '"done"' in r.text
    assert "open the dashboard" in calls[-1]  # the cancelled flush's line rode along with the real turn


def test_more_than_a_turn_can_carry_is_split_between_turn_and_flush(tmp_path, monkeypatch):
    calls = []
    c = build(tmp_path, hermes_recorder(calls), heard="tell me a joke")
    j = Journal(tmp_path / "desk-journal.jsonl")
    for n in range(40):
        j.add(f"Devesh: thing {n} | Desk: ok")
    c2 = build(tmp_path, hermes_recorder(calls), heard="tell me a joke")  # loads the 40 from disk
    voice(c2, "tell me a joke")
    assert "thing 39" in calls[0] and "thing 10" in calls[0] and "thing 9 " not in calls[0]
    assert len(Journal(tmp_path / "desk-journal.jsonl").pending()) == 10


def test_a_failing_flush_backs_off(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "FLUSH_IDLE", 0.2)
    monkeypatch.setattr(app_module, "FLUSH_CHECK", 0.02)
    times = []

    def handler(req):
        times.append(time.monotonic())
        return httpx.Response(500)
    c = build(tmp_path, handler)
    voice(c, "open the dashboard")
    assert wait_for(lambda: len(times) >= 3, timeout=5)
    assert times[2] - times[1] > (times[1] - times[0]) * 1.5  # each retry waits longer
