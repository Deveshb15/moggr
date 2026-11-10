import httpx

import asyncio
import json

from moggr.voice import CHUNK, Sentences, clean_transcript, speakable

from .conftest import sse


class FakeVoice:
    """Stands in for the speech models: returns canned text and fake WAV bytes."""
    def __init__(self, heard="what time is it", tts_fails=False):
        self.heard, self.tts_fails, self.spoken = heard, tts_fails, []

    def transcribe(self, audio):
        return self.heard

    def speak(self, text):
        if self.tts_fails:
            raise RuntimeError("tts down")
        self.spoken.append(text)
        return b"RIFF" + text.encode()


def hermes_ok(calls, reply="It's five. Want music?"):
    def handler(req):
        calls.append(req)
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": reply}))
    return handler


def turn(client, audio=b"o" * 2000, **params):
    r = client.post("/api/voice", content=audio, params=params, headers={"Content-Type": "audio/webm"})
    return r, [json.loads(line) for line in r.text.splitlines() if line]


def test_voice_turn_streams_heard_then_sentences_then_done(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="tell me a joke"))
    events = []
    c.app.state.hub.publish = lambda type, **d: events.append(type)
    r, lines = turn(c)
    assert r.headers["content-type"].startswith("application/x-ndjson")
    assert lines == [{"type": "heard", "text": "tell me a joke"}, {"type": "say", "text": "It's five."},
                     {"type": "say", "text": "Want music?"}, {"type": "done", "reply": "It's five. Want music?", "end": False}]
    assert len(calls) == 1
    assert events == ["transcript.user", "transcript.delta", "transcript.done"]


def test_fast_lane_command_skips_hermes(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="Open the dashboard."))
    published = []
    c.app.state.hub.publish = lambda type, **d: published.append((type, d))
    _, lines = turn(c)
    assert lines == [{"type": "heard", "text": "Open the dashboard."},
                     {"type": "done", "reply": "", "earcon": True, "end": True}]
    assert ("deck.command", {"action": "open", "app": "dash"}) in published
    assert calls == []


def test_stop_mid_conversation_ends_silently(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard="Stop."))
    _, lines = turn(c, follow_up="true")
    assert lines[-1] == {"type": "done", "reply": "", "earcon": False, "end": True}
    assert calls == []


def test_spoken_fast_lane_answer_keeps_conversation_open(make_client):
    c = make_client(voice=FakeVoice(heard="What time is it in Dubai?"))
    _, lines = turn(c)
    assert lines[1]["type"] == "say" and "in Dubai" in lines[1]["text"]
    assert lines[-1]["end"] is False


def test_closing_the_stream_mid_reply_frees_chat_lock(make_client):
    def hermes(req):
        return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "One. "},
                                             {"type": "response.output_text.delta", "delta": "Two. Three."}))
    c = make_client(hermes, voice=FakeVoice(heard="count"))

    async def run():
        gen = c.app.state.voice_events(b"o" * 2000, False)
        assert json.loads(await anext(gen))["type"] == "heard"
        assert json.loads(await anext(gen)) == {"type": "say", "text": "One."}
        assert c.app.state.chat_lock.locked()
        await gen.aclose()  # what Starlette does when the client disconnects
        return c.app.state.chat_lock.locked()
    assert asyncio.run(run()) is False


def test_speak_returns_wav_and_fails_soft(make_client):
    c = make_client(voice=FakeVoice())
    r = c.post("/api/speak", json={"text": "It's five."})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content.startswith(b"RIFF")
    assert c.post("/api/speak", json={"text": ""}).status_code == 400
    assert c.post("/api/speak", json={"text": "x" * (CHUNK * 2 + 1)}).status_code == 400
    assert make_client(voice=FakeVoice(tts_fails=True)).post("/api/speak", json={"text": "hi"}).status_code == 503


def test_silence_never_reaches_zoro(make_client):
    calls = []
    c = make_client(hermes_ok(calls), voice=FakeVoice(heard=""))
    assert turn(c)[1] == [{"type": "end", "no_speech": True}]
    assert turn(c, audio=b"")[1] == [{"type": "end", "no_speech": True}]
    assert calls == []


def test_zoro_failure_is_reported(make_client):
    _, lines = turn(make_client(lambda r: httpx.Response(502), voice=FakeVoice(heard="tell me a joke")))
    assert lines == [{"type": "heard", "text": "tell me a joke"}, {"type": "error", "error": "Zoro didn't answer"}]


def test_cloud_transcription_first_local_fallback(make_client, tmp_path):
    from moggr.app import create_app
    from fastapi.testclient import TestClient
    from .conftest import env

    def build(openai):
        def handler(req):
            if req.url.host == "api.openai.com":
                return openai(req)
            return httpx.Response(200, text=sse({"type": "response.output_text.delta", "delta": "Hi."}))
        app = create_app({**env(tmp_path), "OPENAI_API_KEY": "sk-test"},
                         httpx.AsyncClient(transport=httpx.MockTransport(handler)), FakeVoice(heard="local words"))
        c = TestClient(app, base_url="https://testserver")
        c.__enter__()
        c.get(f"/pair?code={app.state.auth.new_code()}", follow_redirects=False)
        return c

    seen = {}
    def ok(req):
        seen["body"] = req.content
        return httpx.Response(200, json={"text": " What's playing? Thank you."})
    assert turn(build(ok))[1][0] == {"type": "heard", "text": "What's playing?"}
    assert b"gpt-transcribe" in seen["body"] and b"Zoro" in seen["body"]
    assert turn(build(lambda r: httpx.Response(429)))[1][0] == {"type": "heard", "text": "local words"}


def test_limits_and_auth(make_client):
    c = make_client(voice=FakeVoice())
    assert c.post("/api/voice", content=b"x" * 2_000_001).status_code == 413
    unpaired = make_client(paired=False, voice=FakeVoice())
    assert unpaired.post("/api/voice", content=b"x").status_code == 401
    assert unpaired.post("/api/speak", json={"text": "hi"}).status_code == 401


def test_speakable_strips_markdown_and_caps_length():
    assert speakable("**Playing** [Lo-fi](https://x.y) now — `ok`") == "Playing Lo-fi now — ok"
    assert speakable("- one\n- two") == "one two"
    out = speakable("This is a sentence. " * 60)
    assert len(out) <= 700 and out.endswith(".")


def test_sentences_stream_as_soon_as_complete():
    s = Sentences()
    assert s.feed("Hi") == [] and s.feed(" there.") == []  # no space yet: might be "there.5"
    assert s.feed(" It is 3.5 deg") == ["Hi there."]
    assert s.feed("rees, see [docs](https://x.y).\n- next") == ["It is 3.5 degrees, see docs."]
    assert s.flush() == ["next"] and s.flush() == []
    long = Sentences()
    out = long.feed("This is a sentence that goes on. " * 40) + long.flush()
    assert sum(map(len, out)) < 760 and all(len(p) <= CHUNK * 2 for p in out)
    assert Sentences().feed("**") == []
    listed = Sentences()
    assert listed.feed("Three facts: 1. They have three hearts. 2. Blue blood. ") == ["Three facts: 1. They have three hearts.", "2. Blue blood."]
    opener = Sentences().feed("Octopuses have three hearts, two pump blood through the gills and one does the rest. ")
    assert opener == ["Octopuses have three hearts,", "two pump blood through the gills and one does the rest."]


def test_whisper_phantom_thank_you_is_dropped():
    assert clean_transcript("Thank you.") == ""
    assert clean_transcript(" thanks for watching!") == ""
    assert clean_transcript("What's the time in Mumbai? Thank you.") == "What's the time in Mumbai?"
    assert clean_transcript("Thank you for the help with the playlist") == "Thank you for the help with the playlist"
    assert clean_transcript("Play some lo-fi") == "Play some lo-fi"
    assert clean_transcript("Zoro, Spotify, lo-fi, Mumbai, Bangalore, dashboard, focus.") == ""  # echoed hint list
    assert clean_transcript("Huh?") == ""
    assert clean_transcript("Focus.") == "Focus."
    assert clean_transcript("Open the dashboard") == "Open the dashboard"
